from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from fixture_rules import UNREACHABLE, staged_diff

HERE = Path(__file__).resolve().parent


class TestNoTestReachesTheAccountRules(unittest.TestCase):
    def test_the_suite_refuses_the_account_rules_root_and_never_touches_the_account_rule_cache(self):
        with self.assertRaises(AssertionError) as raised:
            staged_diff.rules_root()
        self.assertEqual(str(raised.exception), UNREACHABLE)
        self.assertFalse(staged_diff.CACHE.is_relative_to(staged_diff.ACCOUNT_HOME))

    def test_every_shared_test_entry_and_harness_subprocess_refuses_the_account_rules_root(self):
        for entry in ("hub_support", "runner_once", "hook_once"):
            with self.subTest(entry=entry):
                probe = f"import {entry}, staged_diff; staged_diff.rules_root()"
                done = subprocess.run([sys.executable, "-c", probe], cwd=HERE, capture_output=True, text=True, timeout=60, check=False)
                self.assertNotEqual(done.returncode, 0, done.stdout)
                self.assertIn(UNREACHABLE, done.stderr)


if __name__ == "__main__":
    unittest.main()
