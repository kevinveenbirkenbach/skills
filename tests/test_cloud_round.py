from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUND = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts" / "cloud_round.sh"
LIMIT = 6144
TRICKY = "Keep \"$HOME\", 'quotes', `ticks` and $(touch pwned) literal.\nSecond line.\n"


def real_token() -> str:
    return "ghp_" + "".join("aB3dE5gH7jK9mN1pQ2rS4tU6"[index % 24] for index in range(36))


class CloudRoundCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.claude = stub("cloud/claude.py", self.base / "bin" / "claude")
        self.calls = self.base / "calls.jsonl"
        self.logs = self.base / "logs"

    def brief(self, name: str, text: str) -> tuple[str, str]:
        path = self.base / f"{name}.txt"
        path.write_text(text, encoding="utf-8")
        return str(path), hashlib.sha256(path.read_bytes()).hexdigest()

    def lane(self, branch: str, name: str, text: str) -> tuple[str, str, str]:
        path, digest = self.brief(name, f"Push only {branch}.\n{text}")
        return branch, digest, path

    def run_round(self, claude: Path | None, *lanes: tuple[str, str, str]) -> subprocess.CompletedProcess:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base), "FAKE_CLAUDE_CALLS": str(self.calls)}
        if claude:
            env["KVB_CLAUDE"] = str(claude)
        argv = ["bash", str(ROUND), str(self.logs), *(item for lane in lanes for item in lane)]
        return subprocess.run(argv, env=env, cwd=self.base, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False, timeout=60)

    def recorded(self) -> list[list[str]]:
        return [json.loads(line) for line in self.calls.read_text(encoding="utf-8").splitlines()] if self.calls.exists() else []


class TestStart(CloudRoundCase):
    def test_good_lanes_start_one_session_each_with_their_brief_and_print_each_url(self):
        first = self.lane("cloud/fix-a", "a", TRICKY)
        padding = LIMIT - len(b"Push only cloud/fix-b.\n")
        second = self.lane("cloud/fix-b", "b", "x" * padding)
        self.assertEqual(Path(second[2]).stat().st_size, LIMIT)
        done = self.run_round(self.claude, first, second)
        self.assertEqual(done.returncode, 0, done.stderr)
        texts = [Path(lane[2]).read_text(encoding="utf-8").rstrip("\n") for lane in (first, second)]
        self.assertEqual(self.recorded(), [["--cloud", text] for text in texts])
        self.assertEqual(done.stdout.splitlines(), ["lane cloud/fix-a: https://claude.ai/code/session_fake0", "lane cloud/fix-b: https://claude.ai/code/session_fake1"])
        self.assertFalse((self.base / "pwned").exists())
        self.assertIn("session_fake0", (self.logs / "fix-a.log").read_text(encoding="utf-8", errors="replace"))

    def test_a_lane_whose_start_prints_no_session_url_fails_the_round_after_every_start(self):
        failing = stub("exit/1.sh", self.base / "bin" / "failing")
        done = self.run_round(failing, self.lane("cloud/fix-a", "a", "one"), self.lane("cloud/fix-b", "b", "two"))
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.count("no session URL"), 2)

    def test_a_round_without_the_claude_command_is_refused(self):
        done = self.run_round(None, self.lane("cloud/fix-a", "a", "one"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("KVB_CLAUDE", done.stderr)


class TestGuards(CloudRoundCase):
    def test_each_guard_refuses_before_any_lane_starts(self):
        good = self.lane("cloud/good", "good", "fine")
        cases = {
            "not its pin": lambda: ("cloud/fix-b", hashlib.sha256(b"other").hexdigest(), self.lane("cloud/fix-b", "b", "two")[2]),
            "over 6144": lambda: self.lane("cloud/fix-b", "b", "x" * LIMIT),
            "already belongs to another lane": lambda: self.lane("cloud/good", "b", "two"),
            "does not name its branch": lambda: ("cloud/fix-b", *self.brief("b", "Push only cloud/other.\n")[::-1]),
            "leaks.py exit 1": lambda: self.lane("cloud/fix-b", "b", f'TOKEN = "{real_token()}"\n'),
            "is no sha256": lambda: ("cloud/fix-b", "abc", self.lane("cloud/fix-b", "b", "two")[2]),
        }
        for message, bad in cases.items():
            with self.subTest(message=message):
                self.calls.unlink(missing_ok=True)
                shutil.rmtree(self.logs, ignore_errors=True)
                done = self.run_round(self.claude, good, bad())
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn(message, done.stderr)
                self.assertEqual(self.recorded(), [])

    def test_a_branch_outside_cloud_topic_is_refused(self):
        good = self.lane("cloud/good", "good", "fine")
        for branch in ("feature/x", "cloud/", "cloud/a..b", "cloud/a/b", "cloud/x.lock", "cloud/-x", "Cloud/x"):
            with self.subTest(branch=branch):
                self.calls.unlink(missing_ok=True)
                shutil.rmtree(self.logs, ignore_errors=True)
                done = self.run_round(self.claude, good, self.lane(branch, "b", "two"))
                self.assertEqual(done.returncode, 2)
                self.assertIn("is not cloud/<topic>", done.stderr)
                self.assertEqual(self.recorded(), [])

    def test_a_branch_whose_log_already_holds_a_session_is_refused_so_a_rerun_starts_nothing(self):
        lane = self.lane("cloud/fix-a", "a", "one")
        self.assertEqual(self.run_round(self.claude, lane).returncode, 0)
        done = self.run_round(self.claude, lane)
        self.assertEqual(done.returncode, 2)
        self.assertIn("already holds a session", done.stderr)
        self.assertEqual(len(self.recorded()), 1)


if __name__ == "__main__":
    unittest.main()
