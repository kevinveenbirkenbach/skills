"""The profile of a browser spec leaves while the browser still writes to it."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which("node")
SCRIPT = Path(__file__).resolve().parent / "late_profile.mjs"
WRITES_MS = 150


@unittest.skipUnless(NODE, "no node")
class TestBrowserProfile(unittest.TestCase):
    def test_a_file_written_after_the_browser_ended_keeps_no_profile(self):
        done = subprocess.run([NODE, str(SCRIPT), str(WRITES_MS)], capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        self.assertEqual(json.loads(done.stdout), {"left": False, "ended": "SIGTERM"})


if __name__ == "__main__":
    unittest.main()
