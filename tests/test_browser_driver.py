from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import REPO_ROOT

DRIVER = REPO_ROOT / "tests" / "e2e" / "driver.mjs"
DISCARD = REPO_ROOT / "tests" / "browser_discard.mjs"
HELPER = REPO_ROOT / "tests" / "fixtures" / "stubs" / "browser" / "keeps-writing.sh"


class TestDiscard(unittest.TestCase):
    def test_a_profile_a_helper_still_writes_to_is_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run(["node", str(DISCARD), str(DRIVER), str(Path(folder) / "profile"), str(HELPER)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "false"), done.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
