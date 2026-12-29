from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB

HARBOUR = HUB / "templates" / "harbour"
PROBE = Path(__file__).resolve().parent / "probes" / "island_pace.js"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestIslandPace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sources = (HARBOUR / "motion" / "pace.js", HARBOUR / "island" / "page.js")
        run = subprocess.run(
            ["node", str(PROBE), *map(str, sources)],
            capture_output=True,
            text=True,
            check=True,
        )
        cls.frames = json.loads(run.stdout)

    def test_a_fast_display_draws_the_island_thirty_times_a_second_and_ten_on_a_hot_processor(
        self,
    ):
        self.assertAlmostEqual(self.frames["cool"], 30, delta=1)
        self.assertAlmostEqual(self.frames["hot"], 10, delta=1)

    def test_under_reduced_motion_the_island_stands_still_until_something_changes(self):
        self.assertEqual(self.frames["calm"], 0)
        for change in ("camera", "zoom", "poll", "resize", "picture"):
            with self.subTest(change=change):
                self.assertEqual(self.frames[change], 1)

    def test_the_island_moves_again_once_reduced_motion_ends_and_lets_go_when_it_closes(
        self,
    ):
        self.assertAlmostEqual(self.frames["again"], 30, delta=1)
        self.assertEqual(self.frames["listening"], 0)


if __name__ == "__main__":
    unittest.main()
