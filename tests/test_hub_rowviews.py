from __future__ import annotations

import itertools
import json
import subprocess
import unittest

from hub_support import HUB

MODULE = HUB / "templates" / "rowviews.js"
PROBE = r"""
const RowViews = require(process.argv[1]);
const calls = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(calls.map(([name, ...args]) => RowViews[name](...args))));
"""
VIEWS = ["lines", "split", "cards", "grouped", "columns", "timeline"]


def asked(*calls: list) -> list:
    """Args:
        calls: [function name, argument, ...] per call of the RowViews module.

    Returns:
        What each call answered, in order.
    """
    done = subprocess.run(["node", "-e", PROBE, str(MODULE)], input=json.dumps(calls), capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


class TestRowViews(unittest.TestCase):
    def test_an_unknown_stored_view_reads_as_lines_and_the_steps_run_around_the_six(self):
        self.assertEqual(asked(*[["viewOf", view] for view in (*VIEWS, "tiles", "", None, 3)]), [*VIEWS, "lines", "lines", "lines", "lines"])
        self.assertEqual(asked(*[["step", view, 1] for view in VIEWS]), [*VIEWS[1:], "lines"])
        self.assertEqual(asked(*[["step", view, -1] for view in VIEWS]), ["timeline", *VIEWS[:-1]])
        self.assertEqual(asked(["step", "tiles", 1], ["step", "tiles", -1]), ["split", "timeline"])

    def test_a_page_ends_where_the_room_left_is_smaller_than_the_next_entry_needs(self):
        even, tall, gapped, alone, none = asked(
            ["pack", [32] * 10, 100, 0], ["pack", [32, 32, 300, 32, 32, 32, 32], 100, 0], ["pack", [40, 40, 40, 40], 100, 10], ["pack", [500], 100, 0], ["pack", [], 100, 0])
        self.assertEqual(even, [[0, 3], [3, 6], [6, 9], [9, 10]])
        self.assertEqual(tall, [[0, 2], [2, 3], [3, 6], [6, 7]])
        self.assertEqual(gapped, [[0, 2], [2, 4]])
        self.assertEqual(alone, [[0, 1]])
        self.assertEqual(none, [[0, 0]])

    def test_one_tall_entry_leaves_the_pages_of_the_others_as_full_as_before(self):
        plain, mixed = asked(["pack", [32] * 30, 320, 0], ["pack", [32] * 10 + [400] + [32] * 20, 320, 0])
        self.assertEqual(plain, [[0, 10], [10, 20], [20, 30]])
        self.assertEqual(mixed, [[0, 10], [10, 11], [11, 21], [21, 31]])

    def test_half_a_pixel_of_rounding_never_costs_a_page_its_last_entry(self):
        fits, over = asked(["pack", [33.4, 33.4, 33.4], 100, 0], ["pack", [33.6, 33.6, 33.6], 100, 0])
        self.assertEqual((fits, over), ([[0, 3]], [[0, 2], [2, 3]]))

    def test_the_page_of_an_entry_is_the_one_that_holds_it_and_an_index_outside_takes_the_nearest(self):
        bounds = [[0, 3], [3, 4], [4, 9]]
        self.assertEqual(asked(*[["pageOf", bounds, at] for at in (-1, 0, 2, 3, 4, 8, 9, 50)]), [0, 0, 0, 1, 2, 2, 2, 2])

    def test_the_median_is_the_height_an_unmeasured_entry_counts_as(self):
        self.assertEqual(asked(["median", []], ["median", [32]], ["median", [32, 32, 400, 32, 32]], ["median", [30, 34]], ["median", [9, 1, 5]]), [0, 32, 32, 32, 5])

    def test_as_many_entries_stand_side_by_side_as_the_least_width_allows_and_never_none(self):
        self.assertEqual(asked(*[["across", width, 420, 8] for width in (0, 300, 420, 847, 848, 1276, 1880)]), [1, 1, 1, 1, 2, 3, 4])

    def test_groups_keep_the_order_of_the_newest_entry_and_the_order_inside(self):
        rows = [{"who": "Docs", "n": 1}, {"who": "Skills", "n": 2}, {"who": "Docs", "n": 3}, {"who": "", "n": 4}, {"who": "Skills", "n": 5}]
        (found,) = asked(["groups", rows])
        self.assertEqual([(group["who"], [row["n"] for row in group["rows"]]) for group in found], [("Docs", [1, 3]), ("Skills", [2, 5]), ("", [4])])
        self.assertEqual(asked(["groups", []]), [[]])

    def test_marks_that_would_overlap_become_one_and_every_entry_stays_in_exactly_one_mark(self):
        apart, close, edge, same = asked(
            ["marks", [0, 500, 1000], [0, 1000], 222, 22], ["marks", [1000, 0, 10, 20, 990], [0, 1000], 222, 22], ["marks", [-50, 2000], [0, 1000], 222, 22], ["marks", [5, 5, 5], [0, 0], 100, 22])
        self.assertEqual(apart, [{"x": 0, "at": [0]}, {"x": 100, "at": [1]}, {"x": 200, "at": [2]}])
        self.assertEqual([mark["at"] for mark in close], [[1, 2, 3], [4, 0]])
        self.assertEqual([mark["x"] for mark in edge], [0, 200])
        self.assertEqual([mark["at"] for mark in same], [[0, 1, 2]])
        for marks, count in ((apart, 3), (close, 5), (edge, 2), (same, 3)):
            self.assertEqual(sorted(at for mark in marks for at in mark["at"]), list(range(count)))
            self.assertTrue(all(two["x"] - one["x"] >= 22 for one, two in itertools.pairwise(marks)), marks)


if __name__ == "__main__":
    unittest.main()
