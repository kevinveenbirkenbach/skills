"""Agent logs default to <council root>/logs/<agent>/ (Store request, pick 55df2992)."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
COUNCILROOT = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "councilroot.py"


class TestAgentLogs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "council"

    def logs(self, *args: str, session: str = "") -> subprocess.CompletedProcess:
        env = {"HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.root), "PATH": os.environ.get("PATH", ""), **({"CLAUDE_CODE_SESSION_ID": session} if session else {})}
        return subprocess.run([sys.executable, str(COUNCILROOT), "logs", *args], capture_output=True, text=True, env=env, check=False)

    def test_logs_creates_the_agents_folder_with_mode_700_and_prints_it(self):
        done = self.logs("Main 2.0")
        self.assertEqual(done.returncode, 0, done.stderr)
        folder = Path(done.stdout.strip())
        self.assertEqual(folder, self.root / "logs" / "Main 2.0")
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)

    def test_without_an_agent_the_session_name_names_the_folder(self):
        sessions = self.home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "1.json").write_text(json.dumps({"sessionId": "abc", "name": "Flow"}), encoding="utf-8")
        self.assertEqual(Path(self.logs(session="abc").stdout.strip()).name, "Flow")
        self.assertEqual(Path(self.logs(session="zzz").stdout.strip()).name, "zzz")
        self.assertEqual(Path(self.logs().stdout.strip()).name, "unknown")

    def test_unsafe_characters_never_leave_the_logs_folder(self):
        folder = Path(self.logs("../../etc/x").stdout.strip())
        self.assertEqual(folder.parent, self.root / "logs")

    def test_a_link_in_place_of_the_agents_folder_is_refused(self):
        (self.root / "logs").mkdir(parents=True, mode=0o700)
        (self.root / "logs" / "Flow").symlink_to(self.home)
        self.assertNotEqual(self.logs("Flow").returncode, 0)


class TestExpireLogs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / "council"
        self.agent = self.root / "logs" / "Flow"
        (self.agent / "ci").mkdir(parents=True)
        self.old = time.time() - 15 * 86400

    def aged(self, path: Path, when: float) -> Path:
        path.write_text("x", encoding="utf-8")
        os.utime(path, (when, when))
        return path

    def expire(self) -> subprocess.CompletedProcess:
        env = {"HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.root), "PATH": os.environ.get("PATH", "")}
        return subprocess.run([sys.executable, str(COUNCILROOT), "expire-logs"], capture_output=True, text=True, env=env, check=False)

    def test_agent_files_older_than_14_days_go_and_newer_ones_stay(self):
        stale = self.aged(self.agent / "ci" / "run.log", self.old)
        fresh = self.aged(self.agent / "card.md", time.time() - 13 * 86400)
        done = self.expire()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("deleted 1 ", done.stdout)
        self.assertFalse(stale.exists())
        self.assertTrue(fresh.exists())

    def test_queue_job_logs_and_linked_targets_stay(self):
        job = self.aged(self.root / "logs" / "abc-1.log", self.old)
        outside = self.aged(self.home / "keep.log", self.old)
        (self.agent / "link.log").symlink_to(outside)
        (self.root / "logs" / "Linked").symlink_to(self.home)
        self.expire()
        self.assertTrue(job.exists())
        self.assertTrue(outside.exists())
        self.assertTrue((self.agent / "link.log").is_symlink())


if __name__ == "__main__":
    unittest.main()
