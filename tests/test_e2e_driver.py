from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from stubs import stub

PROBE = Path(__file__).resolve().parent / "e2e" / "probes" / "discard.mjs"


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDiscard(unittest.TestCase):
    def test_a_profile_a_child_of_the_browser_still_writes_to_is_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = stub("browser/writes-late.sh", Path(folder) / "bin" / "browser")
            done = subprocess.run(["node", str(PROBE), str(binary), str(Path(folder) / "profile")], capture_output=True, text=True, timeout=60, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(done.stdout), {"ended": "SIGTERM", "gone": True})


if __name__ == "__main__":
    unittest.main()
