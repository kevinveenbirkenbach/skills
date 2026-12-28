from __future__ import annotations

import sys
import unittest

from test_cloud_round import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts"))
import cloud_use

NOW = 1_800_000_000.0
HOUR = 3600
DAY = 24 * HOUR
RESETS = NOW + 3 * DAY


def measured(*figures: tuple[float, float]) -> dict:
    """Args:
        figures: (hours ago, percent), the oldest first.
    """
    use = None
    for hours, week in figures:
        use = cloud_use.noted(use, week, RESETS, NOW - hours * HOUR)
    return use


class TestForecast(unittest.TestCase):
    def test_one_figure_is_carried_on_at_the_pace_of_the_week_so_far(self):
        found = cloud_use.forecast("account-1", measured((0, 60.0)), NOW)
        self.assertEqual((found["week"], found["level"], found["out"]), (60.0, "open", NOW + 4 * DAY * 40 / 60))

    def test_the_pace_of_the_last_day_counts_more_than_the_week(self):
        found = cloud_use.forecast("account-1", measured((10, 40.0), (0, 60.0)), NOW)
        self.assertEqual(found["out"], NOW + 20 * HOUR)
        self.assertIsNone(cloud_use.forecast("account-1", measured((10, 59.0), (0, 60.0)), NOW)["out"])
        self.assertIsNone(cloud_use.forecast("account-1", measured((10, 60.0), (0, 60.0)), NOW)["out"])

    def test_a_figure_of_hours_ago_brakes_by_what_it_is_now(self):
        found = cloud_use.forecast("account-1", measured((12, 63.0), (2, 83.0)), NOW)
        self.assertEqual((found["week"], found["level"]), (87.0, "warning"))
        self.assertIn("87 percent", found["reason"])

    def test_an_old_figure_and_one_of_a_week_that_ended_are_none(self):
        for use, now, word in ((None, NOW, "nobody measured"), (measured((7, 10.0)), NOW, "for 7 hours nobody measured"), (measured((0, 10.0)), RESETS, "a new week began")):
            with self.subTest(word=word):
                found = cloud_use.forecast("account-1", use, now)
                self.assertEqual((found["level"], found["week"]), ("unknown", None))
                self.assertIn(word, found["reason"])

    def test_a_figure_of_an_earlier_moment_changes_nothing_and_one_of_another_week_begins_anew(self):
        use = measured((2, 50.0), (1, 70.0))
        self.assertEqual(cloud_use.noted(use, 99.0, RESETS, NOW - 1.5 * HOUR), use)
        for days in (-2, 7):
            self.assertEqual(cloud_use.noted(use, 1.0, RESETS + days * DAY, NOW), {"resets": RESETS + days * DAY, "points": [[NOW, 1.0]]})

    def test_the_word_of_an_agent_ends_no_week_early_and_begins_the_next_one_once_it_is_over(self):
        use = {**measured((1, 91.0)), "here": 0}
        for week, resets in ((91.5, NOW + 90), (0.0, RESETS + 4 * DAY), (0.0, RESETS)):
            use = cloud_use.heard(use, week, resets, NOW)
            self.assertEqual((use["resets"], use["points"][-1]), (RESETS, [NOW, 91.5]))
        self.assertEqual(cloud_use.heard(use, 1.0, RESETS + 7 * DAY, RESETS + 60)["points"], [[RESETS + 60, 1.0]])

    def test_a_figure_read_here_stands_against_every_word_of_an_agent_from_before(self):
        use = cloud_use.read_here(cloud_use.heard(None, 95.0, RESETS, NOW - HOUR), 2.0, RESETS + 4 * DAY, NOW)
        for measured_at in (NOW - HOUR, NOW):
            self.assertEqual(cloud_use.heard(use, 95.0, RESETS, measured_at), use)
        self.assertEqual(cloud_use.heard(use, 95.0, RESETS, NOW + 60)["points"][-1], [NOW + 60, 95.0])

    def test_the_points_of_a_day_stay_few(self):
        use = measured(*((hours / 60, 50.0) for hours in range(3000, -1, -1)))
        self.assertLessEqual(len(use["points"]), DAY / cloud_use.APART + 2)
        self.assertGreaterEqual(use["points"][0][0], NOW - DAY)


if __name__ == "__main__":
    unittest.main()
