"""A row is tried before it reaches the operator (requirement 455)."""

from __future__ import annotations

import os
import shutil
import unittest
from pathlib import Path

import test_operator as base
from hub_support import REPO_ROOT
from kvb_orchestrator import handover, skill_scripts

SEEN = Path(shutil.which("true"))


class Tried(unittest.TestCase):
    _feedback_settings = base.TestOperator._feedback_settings
    _run = base.TestOperator._run
    _out = base.TestOperator._out
    _open = base.TestOperator._open
    _feed = base.TestOperator._feed
    _register = base.TestOperator._register

    def setUp(self):
        base.TestOperator.setUp(self)

    def add(self, slug: str, command: str, *flags: str, folder: Path | None = None):
        return self._run("add", slug, "--dir", str(folder or self.base), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator", *flags)

    def refused(self, command: str, words: str, *flags: str, folder: Path | None = None) -> None:
        """Asserts that add refuses the row with these words and leaves the register as it was."""
        register = self.root / "rasci.json"
        held = register.read_bytes() if register.exists() else None
        done = self.add("tried", command, *flags, folder=folder)
        self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
        self.assertIn(words, done.stderr)
        self.assertEqual(register.read_bytes() if register.exists() else None, held)

    def taken(self, command: str, *flags: str, folder: Path | None = None) -> str:
        """Returns the reason the row shows, once add took it without a word."""
        done = self.add("tried", command, *flags, folder=folder)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "added operator/tried\n", ""))
        self.assertEqual(self._open(), ["operator/tried"])
        return self._register()["operator/tried"]["description"]


class TestLocal(Tried):
    def test_a_command_that_cannot_run_here_is_refused_with_its_reason_and_reaches_no_card(self):
        missing = f"names no file: {self.base}/gone.sh does not exist"
        for command, words in (
            ("true && if true; then", "does not parse as a shell command"), ("true && nowhere x", "names no program on PATH ('nowhere')"), ("true | nowhere", "names no program on PATH ('nowhere')"),
            ("bash -c 'nowhere x'", "('nowhere')"), ("timeout 5 nowhere", "('nowhere')"), ("bash gone.sh", missing), ("bash -eu ./gone.sh 1", missing),
            (f"python3 -I {self.base}/gone.sh", missing), ("source gone.sh", missing), (f"cd / && bash {self.base}/gone.sh", missing), ("wc -l < gone.sh", missing), ("cd /nowhere && true", "names no folder: /nowhere does not exist"),
        ):
            with self.subTest(command=command):
                self.refused(command, words)
        self.refused("true", "names no folder: /nowhere does not exist", folder=Path("/nowhere"))
        for command in ("true && if true; then true; fi", "true && echo x", "echo $(true)", "bash -c 'true x'", "timeout 5 true", "wc -l < /etc/passwd", "cd / && true", "echo x | python3 - a b"):
            with self.subTest(command=command):
                self.assertEqual(self.taken(command), "r")

    def test_a_pinned_file_with_another_checksum_is_refused_and_with_its_own_it_is_taken(self):
        script = base.stub("exit/0.sh", self.base / "step.sh")
        self.refused(f"bash {script}", f"pinned file {script} differs from its pin", "--pin", f"{script}={'0' * 64}")
        self.taken(f"bash {script}", "--pin", f"{script}={base.operator_script.hashlib.sha256(script.read_bytes()).hexdigest()}")

    def test_what_an_earlier_step_makes_or_only_the_shell_knows_is_no_finding(self):
        for command in (
            "cp /etc/passwd made.sh && bash made.sh", "echo true > made.sh && bash made.sh", "mkdir -p made && cd made && true", "command -v nowhere && nowhere x", "f() { true; }; f", "PATH=/opt/x:$PATH; nowhere",
            "X=nowhere; $X", "for x in a b; do echo $x; done | cat", "[[ -f x && b ]] || true", "case x in a|b) true;; c) true;; esac", "A=(a b); echo $A", "echo 'a & b' && true",
        ):
            with self.subTest(command=command):
                self.taken(f"true && {command}")

    def test_a_program_that_waits_for_an_answer_is_refused_unless_it_is_answered_or_a_terminal_runs_it(self):
        for name in ("apt-get", "crontab", "vim"):
            (self.bin / name).symlink_to(SEEN)
        for command, words in (
            ("apt-get install jq", "runs apt-get install, which waits for an answer; answer it with -y"), ("git commit --amend", "answer it with -m"), ("git -C . tag -s v1", "runs git tag"),
            ("git rebase -i HEAD~2", "runs git rebase"), ("true && crontab -e", "runs crontab"), ("vim notes", "runs vim, which waits for an answer; write a step that asks nothing"), ("true && read answer", "runs read, which waits for a line nobody types"),
        ):
            with self.subTest(command=command):
                self.refused(command, words)
        for command in ("apt-get install -qy jq", "git commit --amend --no-edit", "git -C . tag --list", "git rebase main", "crontab -l", "EDITOR=true git commit --amend", "git -c core.editor=true commit --amend", "git -c sequence.editor=: rebase -i --autosquash HEAD~1", "echo a | while read line; do echo $line; done", "echo y | apt-get install jq"):
            with self.subTest(command=command):
                self.taken(command)
        self.taken("apt-get install jq", "--cli")
        self.assertTrue(self._register()["operator/tried"]["terminal"])

    def test_a_gated_row_says_what_is_missing_now_and_is_still_refused_for_what_time_cannot_mend(self):
        done = self.add("later", "bash gone.sh", "--in", "1h")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"operator: not tried: names no file: {self.base}/gone.sh does not exist; that may change until its gate opens", done.stderr)
        self.assertIn("[not tried: names no file:", self._register()["operator/later"]["description"])
        self.assertEqual(self.add("never", "true && if true; then", "--in", "1h").returncode, 2)

    def test_a_decision_is_no_command_and_the_hub_whose_container_holds_nothing_of_the_host_adds_untried(self):
        asked = self._run("add", "pick", "--dir", str(self.base), "--command", "is it (done?", "--reason", "r", "--check", "decision", "--option", "Yes=y", "--option", "No=n")
        self.assertEqual(asked.returncode, 0, asked.stderr)
        spec = {"slug": "handed", "dir": "/home/op", "command": "bash /home/op/gone.sh", "reason": "r", "check": "manual"}
        done = skill_scripts.Scripts(REPO_ROOT / "skills", self.root, self.home).run(skill_scripts.OPERATOR_SCRIPT, handover.add_args(spec, "review:0123456789abcdef", "One", "s1", False))
        self.assertEqual((done["code"], done["stdout"]), (0, "added operator/handed\n"), done["stderr"])


class TestHidden(unittest.TestCase):
    @unittest.skipIf(os.geteuid() == 0, "root looks into every folder")
    def test_a_folder_that_keeps_this_process_out_is_no_missing_file(self):
        trial = base.operator_script.TRIAL
        self.assertIn("cannot be looked at here", str(trial.file_problem("/root/x", trial.NO_FILE)))


if __name__ == "__main__":
    unittest.main()
