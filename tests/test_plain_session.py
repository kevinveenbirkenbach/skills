from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

import _plain_session
import conftest

REPO_ROOT = Path(__file__).resolve().parents[1]
IGNORED = REPO_ROOT / "tests" / "fixtures" / "ignored_signals.py"


class TestSignals(unittest.TestCase):
    def setUp(self):
        for number in _plain_session.SIGNALS:
            self.addCleanup(signal.signal, number, signal.signal(number, signal.SIG_IGN))

    def ignored(self) -> str:
        return subprocess.run([sys.executable, str(IGNORED)], capture_output=True, text=True, timeout=30, check=True).stdout.strip()

    def test_a_program_of_a_test_hears_signals_the_session_was_started_without(self):
        self.assertEqual(self.ignored(), "[True, True, True]")
        _plain_session.hears_signals()
        self.assertEqual(self.ignored(), "[False, False, False]")
        for number in _plain_session.SIGNALS:
            os.kill(os.getpid(), number)

    def test_a_handler_that_stands_is_kept(self):
        signal.signal(signal.SIGINT, signal.default_int_handler)
        _plain_session.hears_signals()
        self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)


class TestVariables(unittest.TestCase):
    def test_a_test_sees_no_variable_of_the_session_it_runs_in(self):
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true", "CLAUDE_CODE_SESSION_ID": "s1", "KVB_KEPT": "1"}):
            _plain_session.drops_variables()
            self.assertEqual(([name for name in os.environ if name.startswith("CLAUDE")], os.environ["KVB_KEPT"]), ([], "1"))


class TestLacks(unittest.TestCase):
    def lacks(self, git: str, *, keygen: str | None, user: int) -> list[str]:
        with unittest.mock.patch.object(_plain_session.shutil, "which", return_value=keygen), unittest.mock.patch.object(_plain_session.os, "geteuid", return_value=user):
            return _plain_session.lacks(git)

    def test_a_machine_with_all_of_it_lacks_nothing(self):
        self.assertEqual(self.lacks(shutil.which("true"), keygen="/usr/bin/ssh-keygen", user=1000), [])

    def test_each_need_is_named(self):
        for git in ("/nowhere/git", shutil.which("false")):
            with self.subTest(git=git):
                named = [f"git 2.44 or newer at {git}", "ssh-keygen on the PATH", "a user other than root, who may read and write what a test locks"]
                self.assertEqual(self.lacks(git, keygen=None, user=0), named)

    def summary(self, failed: list[object], lacks: list[str]) -> list[str]:
        lines: list[str] = []
        with unittest.mock.patch.object(_plain_session, "lacks", return_value=lacks):
            conftest.pytest_terminal_summary(SimpleNamespace(stats={"failed": failed}, write_line=lines.append))
        return lines

    def test_the_end_of_a_red_run_says_what_the_machine_lacks(self):
        self.assertEqual(self.summary([object()], ["ssh-keygen on the PATH", "another"]), ["Tests can be red for this machine alone. They need: ssh-keygen on the PATH; another."])
        self.assertEqual((self.summary([], ["another"]), self.summary([object()], [])), ([], []))


class TestLimit(unittest.TestCase):
    def test_a_test_that_never_ends_is_named_and_ends_the_run_as_failed(self):
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "faulthandler_timeout=1", "tests/fixtures/never_ends.py"]
        ended = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual((ended.returncode, "in test_never_ends" in ended.stderr), (1, True), ended.stderr)


if __name__ == "__main__":
    unittest.main()
