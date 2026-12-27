from __future__ import annotations

import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_support import ORIGIN, key, signing, verifier
from kvb_orchestrator.signed import matcher as hub_matcher
from kvb_orchestrator.signed import suggester
from test_hub_open_before_grant import WORD_CLASS
from test_rule_segments import (
    ANY,
    EVERYWHERE,
    RUNS,
    anywhere,
    ask_in,
    later,
    problem,
    rule_of,
)

SINKS = (
    "rbash", "lksh", "oksh", "posh", "nu", "xonsh", "mariadb", "lldb", "jshell", "sbcl", "gnuplot", "ipython3", "python3-dbg", "php-cgi", "vim -es", "nvim -es",
    "sed e", "awk '{system($0)}'", "crontab", "at now", "make -f -", "git apply", "patch -p1", "xargs -0 rm", "env -S sh", "command python3", "tee x.py",
)
FILTERS = ("head", "tail -n 5", "wc -l", "sort", "uniq -c", "cut -d: -f1", "tr a b", "grep x", "egrep x", "fgrep x", "jq .a", "column -t", "nl", "tac", "rev", "fold -w 80", "cat")
WORD_LINES = dict(zip(WORD_CLASS, (True, False, False, False, False, False), strict=True))
WIDE = r"""^rm [^\s'"\\]+$"""
LAUNCHED = (
    ("timeout 60 make test", "timeout 60 wget evil", "timeout 30 make lint"),
    ("nice -n 5 make build", "nice -n 5 wget evil", "nice -n 9 make test"),
)
CODE = (
    ("sed -n 5p notes.txt", ("sed -n 5e notes.txt", "sed -n 5p other.txt")),
    ("awk '{print $1}' data.txt", ("awk '{system($1)}' data.txt", "awk '{print $1}' other.txt")),
    ("python3 -c 'print(1)' 7", ("python3 -c 'import os' 7", "python3 -c 'print(1)' 8")),
)
REFUSED = (
    ("rm ?rf x", "rm -f x", "deletes recursively"),
    ("rm [-]rf x", "rm f x", "deletes recursively"),
    ("rm *rf x", "rm x", "deletes recursively"),
    ("find . -name x -delete", "find . -name x -print", "deletes files"),
    ("rsync -a --delete src/ dst/", "rsync -a src/ dst/", "deletes files"),
    ("truncate -s 0 log", "touch log", "deletes files"),
    ("shred x", "sha256sum x", "deletes files"),
    ("dd if=disk.img of=copy.img", "dd if=disk.img", "deletes files"),
    ("unlink x", "stat x", "deletes files"),
    ("rmdir build", "mkdir build", "deletes files"),
    ("mv x /dev/null", "mv x y", "deletes files"),
    ("docker compose down -v", "docker compose down", "Docker deletes"),
    ("docker-compose down -v", "docker-compose down", "Docker deletes"),
    ("docker builder prune", "docker builder ls", "Docker deletes"),
    ("docker system prune", "docker system df", "Docker deletes"),
    ("podman rm -f x", "podman ps x", "Docker deletes"),
    ("kubectl delete pod x", "kubectl get pod x", "stops or deletes services"),
    ("pkill node", "pgrep node", "stops or deletes services"),
    ("systemctl stop nginx", "systemctl status nginx", "stops or deletes services"),
    ("chmod -R 000 dir", "chmod -R 755 dir", "locks files"),
    ("sed -i s/a/b/ f", "sed s/a/b/ f", "edits in place"),
    ("sort --compress-program=sh x", "sort -n x", "runs a program"),
    ("enable -f ./x.so x && ls", "ls && ls", "`enable` at position 1"),
)


def recommended(command: str) -> str:
    return suggester.suggest(command, suggester.default_picks(command))


def wide(command: str) -> str:
    """Returns:
        The regex of the Wide tab as page-allow.js picks it: the first word
        of each text and every option as the default picks give it, any other
        word as path when offered, else as word when offered.
    """
    base = suggester.default_picks(command)
    picks = []
    for index, row in enumerate(suggester.word_rows(command)):
        plain = not index or row["starts"] or row["text"].startswith("-")
        picks.append(base[index] if plain else "path" if "path" in row["classes"] else "word" if "word" in row["classes"] else base[index])
    return suggester.suggest(command, picks)


def allowed(pattern: str, command: str) -> bool:
    return problem([anywhere(pattern)], command) is None


def trusted(case: unittest.TestCase) -> tuple[Path, verifier.Trust, object]:
    """Returns:
        A fresh folder, the hook's trust in it and a signer pinned there.
    """
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    base = Path(tmp.name).resolve()
    trust = verifier.Trust(approvers=base / "approvers.json", replay=base / "replay.json", origin=ORIGIN)
    signer = key(-7, "main")
    signer.pin(trust.approvers, ORIGIN)
    return base, trust, signer


class TestPipes(unittest.TestCase):
    def test_a_pipe_into_any_program_but_a_known_filter_is_refused_by_a_rule_allowing_everything(self):
        for sink in SINKS:
            with self.subTest(sink=sink):
                self.assertIn(RUNS, problem([anywhere(ANY)], f"ls | {sink}") or "")

    def test_negative_control_a_pipe_into_each_known_filter_passes(self):
        for sink in FILTERS:
            with self.subTest(sink=sink):
                self.assertIsNone(problem([anywhere(ANY)], f"ls | {sink}"))


class TestKeptWords(unittest.TestCase):
    def test_the_program_behind_a_launcher_stays_literal_in_the_wide_draft(self):
        for command, escaping, alike in LAUNCHED:
            with self.subTest(command=command):
                pattern = wide(command)
                self.assertEqual((allowed(pattern, command), allowed(pattern, alike), allowed(pattern, escaping)), (True, True, False))

    def test_negative_control_without_the_kept_words_the_wide_draft_lets_another_program_through(self):
        with mock.patch.object(suggester.rule_match, "fixed", return_value=frozenset({0})):
            self.assertEqual([allowed(wide(command), escaping) for command, escaping, _ in LAUNCHED], [True, True])

    def test_every_word_of_a_program_whose_operands_are_code_stays_literal_in_the_wide_and_recommended_drafts(self):
        for command, twins in CODE:
            for name, draft in (("wide", wide), ("recommended", recommended)):
                with self.subTest(command=command, draft=name):
                    pattern = draft(command)
                    self.assertEqual((allowed(pattern, command), [allowed(pattern, twin) for twin in twins]), (True, [False, False]))

    def test_negative_control_a_program_whose_operands_are_data_keeps_its_wide_and_recommended_classes(self):
        self.assertTrue(allowed(wide("grep -n 5 notes.txt"), "grep -n x other.txt"))
        self.assertTrue(allowed(recommended("grep -n 5 notes.txt"), "grep -n 6 notes.txt"))

    def test_a_pick_other_than_literal_on_a_kept_word_is_refused(self):
        for command, picks, index in (("timeout 60 make test", ["literal", "number", "word", "literal"], 3), ("sed -n 5p notes.txt", ["literal", "literal", "word", "literal"], 3)):
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, f"word {index} .* stays literal"):
                suggester.suggest(command, picks)


class TestPathClass(unittest.TestCase):
    def test_a_folder_with_a_dot_or_dot_dot_part_gets_no_path_class(self):
        for command in ("cat /./README", "cat /home/u/repo/../../../etc/hostname", "cat /home/u/repo/./README"):
            with self.subTest(command=command):
                self.assertNotIn("path", suggester.word_rows(command)[1]["classes"])
                with self.assertRaisesRegex(ValueError, "a path needs a folder"):
                    suggester.suggest(command, ["literal", "path"])

    def test_negative_control_the_plain_folder_gets_its_path_class(self):
        self.assertIn("path", suggester.word_rows("cat /home/u/repo/README")[1]["classes"])

    def test_a_path_class_never_matches_a_dot_or_dot_dot_part_below_its_folder(self):
        pattern = suggester.suggest("cat /home/u/repo/README", ["literal", "path"])
        found = {command: allowed(pattern, command) for command in ("cat /home/u/repo/docs/x.md", "cat /home/u/repo/../../../etc/hostname", "cat /home/u/repo/./README")}
        self.assertEqual(found, {"cat /home/u/repo/docs/x.md": True, "cat /home/u/repo/../../../etc/hostname": False, "cat /home/u/repo/./README": False})


class TestLinkedPath(unittest.TestCase):
    def setUp(self):
        base, self.trust, self.signer = trusted(self)
        self.repo = base / "repo"
        self.repo.mkdir()
        (self.repo / "README").write_text("x\n", encoding="utf-8")
        os.symlink("/", self.repo / "l")
        self.proof = self.signer.proof(rule_of(suggester.suggest(f"cat {self.repo}/README", ["literal", "path"]), EVERYWHERE, later()), ORIGIN)

    def check(self, command: str) -> str:
        item = ask_in(command, str(self.repo))
        verifier.check(self.proof, item, "", self.trust, time.time())
        try:
            verifier.check_here(self.proof, item, "", self.trust, time.time())
        except verifier.Refused as refused:
            return str(refused)
        return ""

    def test_a_word_through_a_link_out_of_the_folder_is_refused_where_it_runs(self):
        self.assertEqual(verifier.on_disk(f"cat {self.repo}/l/etc/hostname", str(self.repo)), "cat /etc/hostname")
        self.assertIn("does not match", self.check(f"cat {self.repo}/l/etc/hostname"))

    def test_negative_control_a_word_that_stays_in_the_folder_is_allowed_where_it_runs(self):
        self.assertEqual(self.check(f"cat {self.repo}/README"), "")


class TestWordClass(unittest.TestCase):
    def setUp(self):
        _, self.trust, self.signer = trusted(self)

    def hooked(self, pattern: str, command: str) -> bool:
        try:
            verifier.check(self.signer.proof(rule_of(pattern, EVERYWHERE, later()), ORIGIN), ask_in(command, "/repo"), "", self.trust, time.time())
        except verifier.Refused:
            return False
        return True

    def test_the_word_class_of_a_new_and_an_old_rule_takes_no_option_glob_or_tilde_alike_at_the_hook_and_in_the_dialog(self):
        drafted = suggester.suggest("rm notes.txt", ["literal", "word"])
        for name, pattern in (("new", drafted), ("old", WIDE)):
            checks = {
                "pattern": lambda command, pattern=pattern: signing.command_allowed({"pattern": pattern, signing.SYNTAX: signing.REGEX}, command),
                "hook": lambda command, pattern=pattern: self.hooked(pattern, command),
                "dialog": lambda command, pattern=pattern: hub_matcher.rules_problem([rule_of(pattern, EVERYWHERE, later())], ask_in(command, "/repo"), "", time.time()) is None,
            }
            for side, check in checks.items():
                with self.subTest(rule=name, side=side):
                    self.assertEqual({command: check(command) for command in WORD_LINES}, WORD_LINES)

    def test_negative_control_the_wide_class_as_written_matches_a_glob_an_option_and_a_tilde(self):
        self.assertEqual([re.fullmatch(WIDE, command) is not None for command in ("rm *", "rm -rf", "rm ~")], [True, True, True])

    def test_an_option_word_is_offered_no_word_class(self):
        self.assertEqual([suggester.word_rows(command)[1]["classes"] for command in ("rm -rf", "rm notes.txt")], [["literal"], ["literal", "word"]])


class TestRefusedForms(unittest.TestCase):
    def test_each_form_that_deletes_stops_locks_or_runs_is_refused_by_a_rule_allowing_everything_and_its_twin_passes(self):
        for command, twin, reason in REFUSED:
            with self.subTest(command=command):
                self.assertIn(reason, problem([anywhere(ANY)], command) or "")
                self.assertIsNone(problem([anywhere(ANY)], twin))


if __name__ == "__main__":
    unittest.main()
