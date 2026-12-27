from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = """
const O = require(process.argv[1]);
const Nav = require(process.argv[2]);
console.log(JSON.stringify({
  tabs: Nav.subViews("rules").map(({id}) => id),
  empty: O.summaries({}),
  full: O.summaries({rules: [1, 2, 3], schedules: [1], diffs: {commit: "risk", "commit-tree": "risk", review: "risk", ask: "risk", command: "risk", threshold: 400}}),
  mixed: O.summaries({diffs: {commit: "files", review: "risk", threshold: 50}}).diffs,
}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestControlsOverview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "controlsoverview.js"), str(TEMPLATES / "nav.js")], capture_output=True, text=True, check=True)
        cls.found = json.loads(done.stdout)

    def test_every_controls_tab_but_the_overview_has_a_line(self):
        ids = [one for one in self.found["tabs"] if one != "overview"]
        self.assertEqual(sorted(self.found["empty"]), sorted(ids))

    def test_loaded_data_turns_a_hint_into_counts(self):
        full = self.found["full"]
        self.assertEqual((full["rules"], full["schedules"], full["diffs"]), ("3 rules", "1 timer", "all risk · fold above 400 lines"))
        self.assertEqual(self.found["mixed"], "mixed modes · fold above 50 lines")

    def test_negative_control_without_data_each_line_is_its_hint(self):
        self.assertEqual(self.found["empty"]["schedules"], "Timers of the skills, the hub, Claude Code and the system")


if __name__ == "__main__":
    unittest.main()
