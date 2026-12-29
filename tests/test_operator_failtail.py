"""Exercise operator.py run keeping the masked tail of a failed row's output in a 0600 log."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _operator_support import RUN_SECONDS

REPO_ROOT = Path(__file__).resolve().parents[1]
OPERATOR = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts" / "operator.py"
LONG_CALLS = {outcome: {"channel": "call", "content": "full"} for outcome in ("success", "failure", "cancel")}
FAKE_TOKEN = "gh" + "p_" + "Ab1Cd2" * 6
TOKEN_ECHO = 't=Ab1Cd2; echo "gh""p_$t$t$t$t$t$t"'
SHELL = "/bin/sh"
WARNED = re.compile(
    r"(?:/bin/)?sh: (?:\d+: )?|can't access tty; job control turned off"
    r"|cannot set terminal process group \(-?\d+\): Inappropriate ioctl for device|no job control in this shell"
)


class TestFailTail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.root = self.base / "council"
        self.work = self.base / "work"
        self.work.mkdir()
        sessions = self.home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")
        self.root.mkdir()
        (self.root / "feedback.json").write_text(json.dumps(LONG_CALLS), encoding="utf-8")
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.root), "CLAUDE_CODE_SESSION_ID": "s1", "SHELL": SHELL}
        self.logs = self.home / ".local" / "state" / "agents-shared" / "operator-logs"

    def _operator(self, *args: str, answers: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), *args], input=answers, capture_output=True, text=True, env=self.env, cwd=self.base, check=False, timeout=RUN_SECONDS)

    def _ran(self, slug: str, command: str) -> subprocess.CompletedProcess:
        added = self._operator("add", slug, "--dir", str(self.work), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator", answers="")
        self.assertEqual(added.returncode, 0, added.stderr)
        ran = self._operator("run", answers="y\n")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return ran

    def _kept(self, slug: str) -> list[str]:
        """Returns:
            The lines of the slug's log without the job-control warnings `sh -i`
            prints when its stdin is no terminal, as in these runs. On a busy
            machine a line of the command lands in the middle of such a warning.
        """
        lines = (self.logs / f"{slug}.log").read_text(encoding="utf-8").splitlines()
        return [left for left in (WARNED.sub("", line) for line in lines) if left]

    def test_a_failed_row_leaves_a_0600_log_with_exactly_its_last_60_lines(self):
        ran = self._ran("long", "seq 1 120; (exit 3)")
        self.assertIn("120", ran.stdout)
        log = self.logs / "long.log"
        numbers = self._kept("long")
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 60)
        self.assertGreaterEqual(len(numbers), 58)
        self.assertEqual(numbers, [str(number) for number in range(121 - len(numbers), 121)])
        self.assertEqual((log.stat().st_mode & 0o777, self.logs.stat().st_mode & 0o777), (0o600, 0o700))
        again = self._ran("long", "seq 1 2; (exit 4)")
        self.assertIn("failed operator/long: exit 4", again.stdout)
        self.assertEqual(self._kept("long"), ["1", "2"])

    def test_a_secret_in_the_output_is_masked_in_the_log(self):
        ran = self._ran("leak", f'echo "PASSWORD=hunter-$((6 * 7))"; {TOKEN_ECHO} >&2; echo "db_secret: two words"; (exit 1)')
        self.assertIn("hunter-42", ran.stdout)
        self.assertIn(FAKE_TOKEN, ran.stderr)
        self.assertEqual(sorted(self._kept("leak")), ["PASSWORD=[masked]", "[masked]", "db_secret: [masked]"])

    def test_a_succeeding_row_leaves_no_log(self):
        ran = self._ran("fine", "seq 1 3")
        self.assertIn("done", ran.stdout)
        self.assertFalse(self.logs.exists())

    def test_failed_where_names_the_log_and_the_call_holds_no_output(self):
        ran = self._ran("where", f'echo "PASSWORD=hunter-$((6 * 7))"; echo "out-$((8 * 9))"; {TOKEN_ECHO} >&2; (exit 2)')
        self.assertIn("failed operator/where: exit 2", ran.stdout)
        log = str(self.logs / "where.log")
        register = json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))
        self.assertEqual(register["operator/where"]["failed"], {"why": "exit 2", "where": log})
        shown = self._operator("show", "where", answers="")
        self.assertIn(f"output: {log}", shown.stdout.splitlines())
        listed = json.loads(self._operator("list", "--json", answers="").stdout)
        self.assertIn(f"output: {log};", listed[0]["waits"])
        text = json.loads((self.root / "news.jsonl").read_text(encoding="utf-8"))["text"]
        self.assertIn(f"Its output stays with the operator: {log}.", text)
        for output in ("hunter-42", "out-72", FAKE_TOKEN, "[masked]"):
            with self.subTest(output=output):
                self.assertNotIn(output, text)


if __name__ == "__main__":
    unittest.main()
