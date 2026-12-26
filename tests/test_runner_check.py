from __future__ import annotations

import hashlib
import re
import subprocess
import unittest

from hub_support import REPO_ROOT

CHECK = REPO_ROOT / "scripts" / "runner-check.sh"
STEPS = REPO_ROOT / "scripts" / "runner-root"
ORDER = ["user", "subids", "linger", "daemon", "unit", "code", "policy", "groups", "council"]
SCRIPTS = {"user": "user.sh", "subids": "subids.sh", "linger": "linger.sh", "daemon": "daemon.sh", "unit": "unit.sh", "code": "unit.sh", "policy": "policy.sh", "groups": "groups.sh", "council": "council.sh"}
STATE = re.compile(r"(done|todo)  ([a-z]+): ")


class TestRunnerCheck(unittest.TestCase):
    def test_every_step_is_listed_in_order_and_each_missing_one_carries_its_pinned_row(self):
        done = subprocess.run(["bash", str(CHECK)], capture_output=True, text=True, timeout=60, check=False)
        lines = done.stdout.splitlines()
        states = [(found[1], found[2], at) for at, line in enumerate(lines) if (found := STATE.match(line))]
        self.assertEqual([name for _, name, _ in states], ORDER, done.stdout)
        todo = [(name, at) for state, name, at in states if state == "todo"]
        self.assertEqual(done.returncode, 1 if todo else 0, done.stdout)
        for name, at in todo:
            with self.subTest(step=name):
                row = lines[at + 1]
                digest = hashlib.sha256((STEPS / SCRIPTS[name]).read_bytes()).hexdigest()
                self.assertTrue(row.startswith("      row (NEEDS YOU IN CLI): sudo install -m 0700 "), row)
                self.assertIn(digest, row)
                self.assertIn(f"sudo bash /root/kvb-runner-{SCRIPTS[name]}", row)
        repo_digest = hashlib.sha256((STEPS / "repo.sh").read_bytes()).hexdigest()
        self.assertIn(repo_digest, lines[-1])
        self.assertNotIn("sudo", lines[-1])


if __name__ == "__main__":
    unittest.main()
