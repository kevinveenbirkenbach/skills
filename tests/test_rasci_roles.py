"""Every task of the register gets its responsible and its one accountable party."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RASCI = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"


class TestRasciRoles(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.root = Path(held.name) / "council"

    def _run(self, *args: str) -> str:
        env = {"PATH": os.defpath, "HOME": str(self.root.parent), "AGENTS_COUNCIL_ROOT": str(self.root)}
        done = subprocess.run([sys.executable, str(RASCI), *args], capture_output=True, text=True, env=env, check=False, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stderr

    def _roles(self, task: str) -> dict[str, str]:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))[task]["roles"]

    def test_the_worker_gets_the_letters_nobody_holds(self):
        self._run("set", "work/a", "--worker", "Skills")
        self.assertEqual(self._roles("work/a"), {"Skills": "RA"})
        self._run("role", "work/b", "Operator", "A")
        self._run("set", "work/b", "--worker", "Skills")
        self.assertEqual(self._roles("work/b"), {"Operator": "A", "Skills": "R"})

    def test_a_worker_that_names_no_agent_stays_a_gap(self):
        said = self._run("set", "work/a", "--worker", "subagent Explore (haiku)")
        self.assertEqual(self._roles("work/a"), {})
        self.assertIn("gap: work/a has 0 A", said)
        self.assertIn("gap: work/a has no R", said)

    def test_a_filled_task_reports_no_gap(self):
        self._run("kr", "work/a", "add", "the test is green")
        self.assertNotIn("gap:", self._run("set", "work/a", "--worker", "Skills"))

    def test_the_accountable_letter_moves_and_is_never_held_twice(self):
        self._run("set", "work/a", "--worker", "Skills")
        self._run("role", "work/a", "Operator", "A")
        self.assertEqual(self._roles("work/a"), {"Operator": "A", "Skills": "R"})
        self._run("role", "work/a", "EOC", "AC")
        self.assertEqual(self._roles("work/a"), {"EOC": "AC", "Skills": "R"})


if __name__ == "__main__":
    unittest.main()
