from __future__ import annotations

import hashlib
import json
import os
import pty
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from release_cut.fixture import (
    CUT,
    FOREIGN,
    NASTY,
    OPERATOR,
    PLUGIN_FILES,
    ROWS,
    SLOT,
    TAG,
    UPSTREAM,
    ZERO_SEVERITIES,
    Fixture,
    digest,
    load,
)


class TestRow(Fixture):
    def setUp(self):
        super().setUp()
        self.add_github()

    def github_refuses(self, refs: str) -> None:
        """Args:
            refs: the shell pattern of the refs no push may change there.
        """
        hook = self.github / "hooks" / "update"
        hook.write_text(f'#!/bin/sh\ncase "$1" in {refs}) exit 1 ;; esac\n', encoding="utf-8")
        hook.chmod(0o755)

    def run_on_a_terminal(self) -> int:
        """Returns:
            The exit code of a new row on a terminal where only Enter is
            pressed.
        """
        command = self.row_command()
        ours, theirs = pty.openpty()
        try:
            os.write(ours, b"\n")
            return self.run_pinned(command, [], theirs)
        finally:
            os.close(ours)
            os.close(theirs)

    def test_the_row_runs_no_hook_of_the_repository(self):
        ran = self.hooked()
        self.assertEqual(self.run_on_a_terminal(), 0)
        self.assertFalse(ran.exists())

    def test_a_row_is_refused_before_the_audit_while_the_plugin_names_the_tag_of_another_bump(self):
        self.plugin({PLUGIN_FILES[1]: "v1.0.1"})
        code, document = self.row()
        self.assertEqual((code, document["state"], self.ran()), (1, "refused", None))
        self.assertIn("names v1.0.1, not the minor release after v1.0.0", document["reason"])
        self.plugin({})
        self.assertIn("pkgmgr", self.row_command())

    def test_on_a_terminal_the_row_asks_nothing_and_releases(self):
        self.assertEqual(self.run_on_a_terminal(), 0)
        self.assertIn("refs/tags/v1.1.0", self.git("ls-remote", "origin"))

    def test_negative_control_a_pkgmgr_that_may_ask_releases_nothing_and_only_the_proof_turns_the_row_red(self):
        script = self.cut.with_name("release-row.sh")
        asking = script.read_text(encoding="utf-8").replace(" </dev/null", "")
        for text, code in ((asking, 3), (asking.rstrip("\n").rpartition("\n")[0] + "\n", 0)):
            with self.subTest(code=code):
                script.write_text(text, encoding="utf-8")
                self.assertEqual(self.run_on_a_terminal(), code)
                self.assertEqual(self.git("ls-remote", "origin"), "")

    def test_a_branch_that_takes_only_pull_requests_counts_once_the_tag_is_out(self):
        self.github_refuses("refs/heads/*")
        self.assertEqual(self.run_row(self.row_command()), 0)
        self.assertNotIn("refs/heads/", self.git("ls-remote", "origin"))

    def test_a_tag_that_never_left_the_checkout_ends_with_1_and_once_pushed_with_0_without_a_second_release(self):
        self.github_refuses("*")
        command = self.row_command()
        self.assertEqual(self.run_row(command), 1)
        self.assertIn("v1.1.0", self.git("tag"))
        self.github_refuses("nothing")
        self.git("push", "-q", "origin", "v1.1.0")
        self.assertEqual(self.run_row(command), 0)
        self.assertEqual(len(self.releases()), 1)

    def test_a_tag_behind_a_commit_nobody_audited_ends_with_1(self):
        self.pkgmgr_commits("late.py", "CHANGELOG.md")
        self.assertEqual(self.run_row(self.row_command()), 1)
        self.assertIn("refs/tags/v1.1.0", self.git("ls-remote", "origin"))

    def test_the_proof_asks_the_remote_pkgmgr_pushes_to(self):
        cut = load(self.cut)
        with unittest.mock.patch.dict(os.environ, self.env):
            self.assertEqual(cut.push_remote(self.repo), "origin")
            for key in ("branch.main.remote", "remote.pushDefault", "branch.main.pushRemote"):
                with self.subTest(key=key):
                    self.git("config", key, f"by-{key}")
                    self.assertEqual(cut.push_remote(self.repo), f"by-{key}")

    def test_the_printed_row_is_no_terminal_row_though_its_message_and_cut_py_name_programs_that_ask(self):
        self.message.write_text("Fixed:\n\n- Rows: sudo and gpg ask on the terminal\n", encoding="utf-8")
        self.respond(self.attestation(), 0)
        words = shlex.split(self.row()[1]["row"])
        council, sessions = self.tmp / "council", self.tmp / ".claude" / "sessions"
        council.mkdir()
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text('{"sessionId": "s1", "name": "One"}', encoding="utf-8")
        python = Path(sys.executable).resolve()
        loose = [python] if os.access(python, os.W_OK) or os.access(python.parent, os.W_OK) else []
        added = subprocess.run(
            [sys.executable, str(OPERATOR), *words[2:], *(part for path in (self.pkgmgr, *loose) for part in ("--pin", f"{path}={digest(path)}"))],
            env={**self.env, "AGENTS_COUNCIL_ROOT": str(council), "CLAUDE_CODE_SESSION_ID": "s1"}, capture_output=True, text=True, check=False,
        )
        self.assertEqual(added.returncode, 0, added.stderr)
        (row,) = json.loads((council / "rasci.json").read_text(encoding="utf-8")).values()
        self.assertIn("sudo", row["title"])
        self.assertNotIn("terminal", row)

    def test_a_green_attestation_gives_one_release_row(self):
        command = self.row_command()
        words = shlex.split(command)
        self.assertEqual(Path(words[1]), self.cut.with_name("release-row.sh"))
        self.assertEqual((words[2], words[3]), (digest(self.cut), str(self.cut)))
        self.assertEqual(words[6:10], [str(self.repo), self.tree(), str(self.pkgmgr), "minor"])
        self.assertTrue(command.endswith(" $'Fixed:\\n\\n- App: prints two'"))
        self.assertTrue(command.isprintable())
        self.assertEqual(self.run_row(command), 0)
        self.assertEqual(self.releases(), [["minor", "--no-publish", "-m", "Fixed:\n\n- App: prints two"]])

    def test_the_row_names_the_slug_dir_tree_and_message_digest(self):
        self.respond(self.attestation(), 0)
        words = shlex.split(self.row()[1]["row"])
        self.assertEqual(words[2:4], ["add", f"release-repo-{self.tree()[:12]}"])
        self.assertEqual(words[words.index("--dir") + 1], str(self.repo))
        reason = words[words.index("--reason") + 1]
        self.assertIn(self.tree(), reason)
        self.assertIn(hashlib.sha256(b"Fixed:\n\n- App: prints two").hexdigest(), reason)

    def test_the_row_pins_its_script_and_cut_and_runs_their_checked_copies(self):
        command, pins = self.row_pins()
        script = self.cut.with_name("release-row.sh")
        self.assertEqual(pins, [f"{script}={digest(script)}", f"{self.cut}={digest(self.cut)}"])
        self.assertEqual(self.run_pinned(command, pins, subprocess.DEVNULL), 0)
        self.assertEqual(len(self.releases()), 1)
        with script.open("a", encoding="utf-8") as handle:
            handle.write("true\n")
        self.assertEqual(self.run_pinned(command, pins, subprocess.DEVNULL), 126)
        self.assertEqual(len(self.releases()), 1)

    def test_the_row_releases_the_attested_tree_only(self):
        command = self.row_command()
        (self.repo / "app.py").write_text("print(3)\n", encoding="utf-8")
        self.assertEqual(self.run_row(command), 1)
        self.git("commit", "-q", "-am", "after the audit")
        self.assertEqual(self.run_row(command), 1)
        self.assertEqual(self.releases(), [])

    def test_the_row_refuses_a_changed_installed_cut_before_its_verify(self):
        command = self.row_command()
        with self.cut.open("a", encoding="utf-8") as handle:
            handle.write("raise SystemExit(0)\n")
        self.assertEqual(self.run_row(command), 1)
        self.assertEqual(self.releases(), [])

    def test_the_row_script_refuses_a_missing_argument(self):
        argv = shlex.split(self.row_command())[:-1]
        self.assertEqual(subprocess.run(argv, env=self.env, capture_output=True, check=False).returncode, 2)
        self.assertEqual(self.releases(), [])

    def test_no_row_names_an_installed_row_script_unlike_the_running_one(self):
        worktree = self.tmp / "worktree" / "kvb-release-cut"
        shutil.copytree(self.cut.parent, worktree / "scripts")
        shutil.copy(self.pin_file, worktree / "pin.json")
        with (worktree / "scripts" / "release-row.sh").open("a", encoding="utf-8") as handle:
            handle.write("true\n")
        self.respond(self.attestation(), 0)
        code, document = self.cut_at(worktree / "scripts" / "cut.py", "row", "--bump", "minor", "--message", str(self.message), "--pkgmgr", str(self.pkgmgr))
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("release-row.sh differs", document["reason"])

    def test_a_cut_outside_the_installed_skill_gives_no_row(self):
        alien = self.tmp / "worktree" / "kvb-release-cut"
        (alien / "scripts").mkdir(parents=True)
        (alien / "scripts" / "cut.py").write_text(self.cut.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        for script in (CUT.with_name("probe.py"), CUT.with_name("mainlock.py"), *CUT.parent.glob("*.sh")):
            shutil.copy(script, alien / "scripts" / script.name)
        shutil.copy(self.pin_file, alien / "pin.json")
        self.respond(self.attestation(), 0)
        code, document = self.cut_at(alien / "scripts" / "cut.py", "row", "--bump", "minor", "--message", str(self.message), "--pkgmgr", str(self.pkgmgr))
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("install the skills", document["reason"])

    def test_a_pkgmgr_without_the_fix_stops_before_the_row_and_names_the_version(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr_reports("2.5.0")
        code, document = self.row()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn(self.minimum, document["reason"])
        self.assertIn(str(self.pkgmgr), document["reason"])
        self.assertNotIn("row", document)

    def test_a_pkgmgr_printing_a_plain_version_gives_the_row(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr.write_text(f"#!{sys.executable}\nprint({self.minimum!r})\n", encoding="utf-8")
        code, document = self.row()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertIn("row", document)

    def test_a_root_pkgmgr_resolves_to_no_repository_gives_no_row(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr_manages(self.tmp / "elsewhere")
        code, document = self.row()
        self.assertEqual((code, document["state"]), (1, "refused"), document)
        self.assertIn(str(self.repo), document["reason"])
        self.assertNotIn("row", document)
        self.assertEqual(self.releases(), [])

    def test_a_root_inside_a_configured_repository_gives_the_row(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr_manages(self.tmp)
        code, document = self.row()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertIn("row", document)

    def test_no_row_without_a_green_attestation(self):
        self.respond(self.attestation(coverage={"covered": 2, "deferred": 1}), 0)
        code, document = self.row()
        self.assertEqual((code, document["state"]), (1, "partial"))
        self.assertNotIn("row", document)


class TestMessage(unittest.TestCase):
    def setUp(self):
        self.cut = load(CUT)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.mark = self.tmp / "executed"
        self.text = NASTY.format(mark=self.mark)

    def shell(self, flags: list[str], word: str) -> bytes:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp)}
        return subprocess.run(["bash", "--norc", "--noprofile", *flags, f"printf %s {word}"], env=env, capture_output=True, check=True).stdout

    def test_the_message_round_trips_byte_exact_and_never_runs(self):
        for flags in (["-c"], ["-ic"]):
            with self.subTest(flags=flags):
                self.assertEqual(self.shell(flags, self.cut.ansi_c(self.text)), self.text.encode("utf-8"))
                self.assertFalse(self.mark.exists())

    def test_the_probe_sees_execution_under_double_quotes(self):
        self.shell(["-c"], json.dumps(self.text))
        self.assertTrue(self.mark.exists())

    def test_no_word_in_angle_brackets_reaches_operator_py(self):
        self.assertTrue(SLOT.search(self.text))
        self.assertIsNone(SLOT.search(self.cut.ansi_c(self.text)))

    def test_a_control_character_is_refused(self):
        with self.assertRaises(self.cut.Refused):
            self.cut.ansi_c("Fixed:\x07")


class TestJudge(unittest.TestCase):
    def setUp(self):
        self.cut = load(CUT)
        self.request = {"tree": "t" * 40, "range": f"{'a' * 40}..HEAD", "profile": "quick", "budget": 20, "upstream": UPSTREAM}
        self.base = {
            **self.request,
            "invocations": 2,
            "verdicts": {"confirmed": 0, "needs_validation": 0, "rejected": 0},
            "severities": dict(ZERO_SEVERITIES),
            "coverage": {"covered": 1},
            "accepted": [],
            "tokens": 10,
            "minutes": 1,
            "verdict": "pass",
            "medusa": {},
            "sha256": {},
        }

    def state(self, **changes) -> str:
        try:
            return self.cut.judged({**self.base, **changes}, self.request)["state"]
        except self.cut.Refused:
            return "refused"

    def test_a_matching_pass_is_green(self):
        self.assertEqual(self.state(), "green")

    def test_a_forged_or_retagged_range_is_refused(self):
        for value in ("b" * 40 + "..HEAD", f"{TAG}..HEAD"):
            with self.subTest(range=value):
                self.assertEqual(self.state(range=value), "refused")

    def test_a_budget_of_another_type_is_refused(self):
        for value in (True, "20", 20.0):
            with self.subTest(budget=value):
                self.assertEqual(self.state(budget=value), "refused")

    def test_a_plan_without_verdict_is_no_pass(self):
        document = {key: self.base[key] for key in ("tree", "range", "profile", "budget", "upstream")}
        plan = {**document, "out": "/x", "files": [], "deleted": [], "seeds": [], "skill": "SKILL.md", "medusa": {}, "pinned": [], "carry": None, "carried": [], "sources": {}, "git": {}}
        self.assertEqual(self.cut.judged(plan, self.request)["state"], "plan")

    def test_deferred_units_are_partial(self):
        self.assertEqual(self.state(coverage={"covered": 1, "deferred": 2}), "partial")

    def test_an_upstream_mismatch_is_refused(self):
        for value in (FOREIGN, None):
            with self.subTest(upstream=value):
                self.assertEqual(self.state(upstream=value), "refused")

    def test_needs_validation_under_a_pass_blocks(self):
        self.assertEqual(self.state(verdicts={"confirmed": 0, "needs_validation": 1, "rejected": 0}), "blocked")

    def test_a_count_that_is_no_whole_number_is_refused(self):
        for value in ("", None, False, 0.0, "2", -1):
            with self.subTest(value=value):
                self.assertEqual(self.state(verdicts={"confirmed": 0, "needs_validation": value, "rejected": 0}), "refused")
                self.assertEqual(self.state(severities=dict(ZERO_SEVERITIES) | {"critical": value}), "refused")
                self.assertEqual(self.state(coverage={"covered": 1, "deferred": value}), "refused")

    def test_coverage_states_are_whitelisted(self):
        cases = {"blocked": "blocked", "planned": "refused", "in_progress": "refused", "Deferred": "refused", "not_applicable": "green"}
        for status, expected in cases.items():
            with self.subTest(status=status):
                self.assertEqual(self.state(coverage={"covered": 1, status: 2}), expected)
        self.assertEqual(self.state(coverage={}), "refused")

    def test_a_verdict_spelled_otherwise_is_refused(self):
        for value in ("PASS", "pass ", None):
            with self.subTest(verdict=value):
                self.assertEqual(self.state(verdict=value), "refused")

    def test_unknown_or_missing_keys_are_refused(self):
        self.assertEqual(self.state(**{"verdict ": "blocked"}), "refused")
        document = {key: value for key, value in self.base.items() if key != "verdicts"}
        with self.assertRaises(self.cut.Refused):
            self.cut.judged(document, self.request)

    def test_a_docs_only_skip_is_green_only_with_every_count_zero(self):
        skipped = {"verdict": "skipped: docs-only", "coverage": {}, "invocations": 0, "tokens": 0, "minutes": 0}
        self.assertEqual(self.state(**skipped), "green")
        dirty = (
            {"verdicts": {"confirmed": 0, "needs_validation": 5, "rejected": 0}},
            {"severities": dict(ZERO_SEVERITIES) | {"critical": 9}},
            {"coverage": {"deferred": 4}},
            {"invocations": 1},
            {"tokens": 5},
            {"accepted": ROWS},
        )
        for changes in dirty:
            with self.subTest(changes=changes):
                self.assertEqual(self.state(**{**skipped, **changes}), "refused")



if __name__ == "__main__":
    unittest.main()
