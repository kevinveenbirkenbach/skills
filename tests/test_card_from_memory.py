from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest

from _security_support import REPO_ROOT, SecurityCase
from kvb_org_queue.support import Commands

BLOCK = REPO_ROOT / "skills" / "kvb-check-score" / "scripts" / "block.py"


class TestCardFromMemory(unittest.TestCase):
    limits, git, write, stored = SecurityCase.limits, SecurityCase.git, SecurityCase.write, SecurityCase.stored
    write_config, entries, wait_for = Commands.write_config, Commands.entries, Commands.wait_for

    def setUp(self):
        Commands.setUp(self)
        queued = self.env
        SecurityCase.setUp(self)
        (self.base / "council").symlink_to(self.root)
        self.env = {**queued, **self.env, "AGENTS_COUNCIL_ROOT": str(self.root), "HOME": queued["HOME"]}
        self.write("app.py", "a = 1  # MARK-MEDIUM\n")
        self.write("tool.js", "b\n")
        self.git("add", "-A")

    def grants(self, some: bool) -> None:
        self.cfg["thresholds_gb"] = dict.fromkeys(("warn", "stop", "critical"), 0 if some else 10**9)
        self.write_config()

    def card(self) -> subprocess.Popen:
        argv = [sys.executable, str(BLOCK), "--repo", str(self.repo), "--base", "HEAD", "--fix", "95", "--break", "2", "--queue", str(BLOCK.parents[2] / "kvb-org-queue" / "scripts" / "queue.py"), "--task", "work/a", "--session", "s1"]
        call = subprocess.Popen(argv, cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(call.communicate)
        self.addCleanup(call.kill)
        return call

    def made(self) -> str:
        call = self.card()
        out, err = call.communicate(timeout=60)
        self.assertEqual(call.returncode, 3, err)
        return out

    def scanned(self) -> list[str]:
        path = self.bin / "seen.json"
        if not path.exists():
            return []
        files = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        return files

    def waited(self) -> str:
        """Returns:
            what the card printed after it stood in the queue, scanned
            nothing there, and got its place.
        """
        self.grants(False)
        call = self.card()
        self.wait_for(lambda: call.poll() is not None or [e["status"] for e in self.entries()] == ["waiting"])
        self.assertIsNone(call.poll())
        self.assertEqual(self.scanned(), [])
        self.grants(True)
        out, err = call.communicate(timeout=60)
        self.assertEqual((call.returncode, self.entries()), (3, []), err)
        return out

    def test_a_card_whose_files_are_all_kept_is_made_while_the_queue_grants_nothing_and_an_edited_file_makes_it_wait(self):
        first = self.made()
        self.assertEqual(self.scanned(), ["app.py", "tool.js"])
        self.grants(False)
        self.assertEqual((self.made(), self.scanned(), self.entries()), (first, [], []))
        self.write("tool.js", "c\n")
        self.git("add", "-A")
        waited = self.waited()
        self.assertEqual(self.scanned(), ["tool.js"])
        self.assertIn("Security: 90 %", first)
        self.assertIn("Security: 90 %", waited)

    def test_a_card_waits_and_scans_everything_again_once_the_kept_answers_ran_out(self):
        first = self.made()
        self.scanned()
        self.stored(f"UPDATE records SET at = {time.time() - 25 * 3600} WHERE section = 'scans'")
        self.assertEqual((self.waited(), self.scanned()), (first, ["app.py", "tool.js"]))

    def test_a_card_waits_and_scans_everything_again_when_the_store_cannot_be_read(self):
        first = self.made()
        self.scanned()
        (self.root / "review.sqlite3").write_bytes(b"no database" * 500)
        self.assertEqual((self.waited(), self.scanned()), (first, ["app.py", "tool.js"]))


if __name__ == "__main__":
    unittest.main()
