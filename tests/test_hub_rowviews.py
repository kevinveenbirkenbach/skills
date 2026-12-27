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
PLACED = r"""
const RowViews = require(process.argv[1]);
let seed = 7;
const random = (most) => { seed = (seed * 48271) % 2147483647; return seed % most; };
const out = {turned: 0, moved: 0, pushed: 0, unheld: 0, lost: 0};
const [ROOM, GAP, ACROSS] = [900, 8, 2];
const shownOf = (list, kept, must) => {
  const keys = list.map((one) => one.key);
  const found = RowViews.place(kept, RowViews.anchorOf(kept.keys, keys), must === null ? -1 : keys.indexOf(must), (start) => RowViews.pages(list.map((one) => one.height), ROOM, GAP, ACROSS, start));
  const [first, last] = RowViews.span(found.pages[found.page]);
  Object.assign(kept, {keys: keys.slice(first, last), away: found.away, first});
  return found;
};
for (let round = 0; round < 500; round += 1) {
  const list = Array.from({length: 60}, (_, at) => ({key: `k${at}`, height: 80 + random(380)}));
  const news = (at) => list.unshift({key: `n${at}`, height: 80 + random(380)});
  const kept = {keys: [], away: false, first: 0};
  const {pages} = shownOf(list, kept, null);
  const seen = new Set(pages.flatMap((page) => list.slice(...RowViews.span(page)).map((one) => one.key)));
  out.lost += list.filter((one) => !seen.has(one.key)).length;
  const top = [...kept.keys];
  const held = top[top.length - 1];
  news("top");
  shownOf(list, kept, held);
  out.unheld += kept.keys.includes(held) ? 0 : 1;
  out.pushed += kept.keys.indexOf(held) - top.indexOf(held) > 1 ? 1 : 0;
  const at = 1 + random(pages.length - 1);
  Object.assign(kept, {keys: [list[RowViews.span(pages[at])[0]].key], away: true});
  shownOf(list, kept, null);
  const before = kept.keys.join();
  out.turned += 1;
  [0, 1, 2, 3].forEach((one) => {
    news(one);
    shownOf(list, kept, one % 2 ? kept.keys[kept.keys.length - 1] : null);
    out.moved += kept.keys.join() === before ? 0 : 1;
  });
}
process.stdout.write(JSON.stringify(out));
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

    def test_a_page_that_begins_at_an_entry_is_full_and_the_ones_before_it_hold_the_rest(self):
        natural, inside, columns = asked(["pages", [32] * 10, 100, 0, 1, 3], ["pages", [32] * 10, 100, 0, 1, 4], ["pages", [32] * 14, 100, 0, 2, 7])
        self.assertEqual(natural, [[[0, 3]], [[3, 6]], [[6, 9]], [[9, 10]]])
        self.assertEqual(inside, [[[0, 3]], [[3, 4]], [[4, 7]], [[7, 10]]])
        self.assertEqual(columns, [[[0, 3], [3, 6]], [[6, 7]], [[7, 10], [10, 13]], [[13, 14]]])

    def test_off_the_first_page_no_arrival_moves_the_page_and_on_it_one_arrival_moves_it_by_one_entry(self):
        done = subprocess.run(["node", "-e", PLACED, str(MODULE)], capture_output=True, text=True, timeout=60, check=True)
        found = json.loads(done.stdout)
        self.assertGreater(found["turned"], 200, found)
        self.assertEqual((found["moved"], found["pushed"], found["unheld"], found["lost"]), (0, 0, 0, 0), found)

    def test_groups_keep_their_places_and_a_new_one_stands_first(self):
        groups = [{"who": who} for who in ("Mail", "Stage", "Docs", "Skills")]
        (kept, plain) = asked(["steady", groups, ["Docs", "Skills", "Gone", "Stage"]], ["steady", groups, []])
        self.assertEqual([group["who"] for group in kept], ["Mail", "Docs", "Skills", "Stage"])
        self.assertEqual(plain, groups)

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
