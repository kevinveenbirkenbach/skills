from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from _operator_support import RUN_SECONDS
from stubs import stub

PINS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-operator" / "scripts" / "pins.py"
RUNNING = 75
PATIENCE = 10.0


class PinnedRunsOnce(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(self.base / "home")}
        self.record = self.base / "record.txt"
        self.release = self.base / "release"

    def script(self, name: str) -> Path:
        return stub("skills/operator/hold-until-released.sh", self.base / name / "hold.sh")

    def argv(self, script: Path) -> list[str]:
        digest = hashlib.sha256(script.read_bytes()).hexdigest()
        return [sys.executable, "-I", str(PINS), "run", "--pin", str(script), digest, "--", "sh", str(script), str(self.record), str(self.release)]

    def starts(self) -> int:
        return len(self.record.read_text(encoding="utf-8").splitlines()) if self.record.exists() else 0

    def started(self, script: Path, before: int) -> subprocess.Popen:
        held = subprocess.Popen(self.argv(script), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(held.wait)
        self.addCleanup(held.kill)
        self.addCleanup(self.release.touch)
        deadline = time.monotonic() + PATIENCE
        while self.starts() == before and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.starts(), before + 1)
        return held

    def run_once(self, script: Path) -> subprocess.CompletedProcess:
        return subprocess.run(self.argv(script), env=self.env, capture_output=True, text=True, check=False, timeout=RUN_SECONDS)

    def test_a_second_start_while_the_first_runs_refuses_naming_the_holder_and_runs_nothing(self):
        script = self.script("row")
        first = self.started(script, 0)
        second = self.run_once(script)
        self.assertEqual(second.returncode, RUNNING, second.stderr)
        self.assertIn(f"hold.sh already runs (pid {first.pid} since", second.stderr)
        self.assertEqual(self.starts(), 1)
        self.release.touch()
        self.assertEqual(first.wait(PATIENCE), 0)
        self.assertEqual(self.run_once(script).returncode, 0)
        self.assertEqual(self.starts(), 2)

    def test_a_killed_run_leaves_no_lock_behind(self):
        script = self.script("row")
        first = self.started(script, 0)
        first.kill()
        first.wait(PATIENCE)
        self.release.touch()
        self.assertEqual(self.run_once(script).returncode, 0)
        self.assertEqual(self.starts(), 2)

    def test_rows_with_other_pinned_scripts_run_beside_each_other(self):
        first = self.started(self.script("one"), 0)
        second = self.started(self.script("two"), 1)
        self.release.touch()
        self.assertEqual((first.wait(PATIENCE), second.wait(PATIENCE)), (0, 0))


if __name__ == "__main__":
    unittest.main()
