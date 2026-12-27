from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

LIGHTS = Path(__file__).resolve().parents[1] / "orchestrator" / "templates" / "branchlights.js"
PROBE = """
const L = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify(cases.map((entry) => {
  const shown = L.lights(entry);
  return {tones: Object.fromEntries(shown.map((light) => [light.key, light.tone])), worst: L.worst(shown)};
})));
"""
MERGED = {"state": "merged-clean", "merged_by": "ancestor", "merged_into": "main", "upstream": "origin/x", "ahead": 0, "gone": False, "worktrees": []}
CASES = [
    MERGED,
    {**MERGED, "worktrees": [{"state": "changed", "staged": 1, "unstaged": 0, "untracked": 0}]},
    {**MERGED, "worktrees": [{"state": "changed", "staged": 0, "unstaged": 0, "untracked": 2}]},
    {**MERGED, "worktrees": [{"state": "clean", "staged": 0, "unstaged": 0, "untracked": 0}], "merged_by": "pr", "ahead": 2, "upstream_merged": False},
    {**MERGED, "upstream": "", "upstream_merged": True},
    {"state": "unmerged", "merged_by": None, "upstream": "", "ahead": 0, "gone": False, "worktrees": [], "upstream_merged": False},
    {**MERGED, "gone": True},
]


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBranchLights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(LIGHTS), json.dumps(CASES)], capture_output=True, text=True, timeout=60, check=True)
        cls.found = json.loads(done.stdout)

    def test_each_column_reads_its_colour_from_the_tree_fields(self):
        self.assertEqual([case["tones"] for case in self.found], [
            {"tree": "neutral", "merge": "ok", "remote": "ok", "upstream": "neutral"},
            {"tree": "bad", "merge": "ok", "remote": "ok", "upstream": "neutral"},
            {"tree": "warn", "merge": "ok", "remote": "ok", "upstream": "neutral"},
            {"tree": "ok", "merge": "warn", "remote": "warn", "upstream": "warn"},
            {"tree": "neutral", "merge": "ok", "remote": "neutral", "upstream": "ok"},
            {"tree": "neutral", "merge": "bad", "remote": "bad", "upstream": "bad"},
            {"tree": "neutral", "merge": "ok", "remote": "neutral", "upstream": "neutral"},
        ])

    def test_a_row_takes_its_worst_light_so_a_change_that_would_be_lost_marks_it_red(self):
        self.assertEqual([case["worst"] for case in self.found], ["ok", "bad", "warn", "warn", "ok", "bad", "ok"])


if __name__ == "__main__":
    unittest.main()
