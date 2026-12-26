from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
SEEN = "row.ts > seen"
PROBE = r"""
const vm = require("vm");
const [code] = JSON.parse(process.argv[1]);
const storage = {};
const context = {
  stored: (key, fallback) => (Object.hasOwn(storage, key) ? JSON.parse(storage[key]) : fallback), keep: (key, value) => { storage[key] = JSON.stringify(value); }, roomRewind: () => null,
};
vm.runInNewContext(`${code}\nglobalThis.probe = {rowAct, rowMarkPicked, rowGroupNews};`, context);
const {rowAct, rowMarkPicked, rowGroupNews} = context.probe;
const rows = [["c", 30, "s1"], ["b", 20, "s2"], ["a", 10, "s1"]].map(([key, ts, who]) => ({key, ts, who}));
let draws = 0;
const box = {name: "all", at: {}, group: null, marked: null, open: "", rows, byKey: new Map(rows.map((row) => [row.key, row])), frame: {view: "cards"}, words: {pager: "stream"}, redraw: () => { draws += 1; }, body: {querySelectorAll: () => []}};
const stop = (cls, dataset) => ({dataset: {stop: "x", ...dataset}, classList: {contains: (name) => name === cls}, closest: () => ({dataset: {stops: "main"}})});
const out = {};
rowAct(box, stop("row-card", {row: "a"}));
out.card = [draws, box.open];
box.frame.view = "timeline";
rowAct(box, stop("rows-mark", {mark: "b\u0001c", who: "s1"}));
out.picked = [rowMarkPicked(box, "s1", ["b", "c", "d"]), rowMarkPicked(box, "s1", ["d"]), rowMarkPicked(box, "s2", ["b"])];
rowAct(box, stop("rows-mark", {mark: "b\u0001c\u0001d", who: "s1"}));
out.let = box.marked;
box.frame.view = "grouped";
const group = (who) => ({who, rows: box.rows.filter((row) => row.who === who)});
const news = () => ["s1", "s2"].map((who) => rowGroupNews(box, group(who)));
out.never = news();
rowAct(box, stop("row-group", {group: "s1"}));
out.opened = news();
box.rows = [{key: "d", ts: 40, who: "s1"}, ...rows];
out.later = news();
out.other = rowGroupNews({...box, name: "radio"}, group("s1"));
console.log(JSON.stringify(out));
"""


def probed(swapped: tuple[str, str]) -> dict:
    """Args:
        swapped: (old, new) text of the sources; two equal ones for the sources as they are.
    """
    code = "\n".join((TEMPLATES / name).read_text(encoding="utf-8") for name in ("page-rowacts.js", "page-rowgrouped.js"))
    done = subprocess.run(["node", "-e", PROBE, json.dumps([code.replace(*swapped)])], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRowActs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(("", ""))

    def test_a_click_on_a_card_draws_nothing(self):
        self.assertEqual(self.data["card"], [0, ""])

    def test_a_mark_an_entry_joined_stays_the_picked_one_and_is_let_go_by_a_second_click(self):
        self.assertEqual(self.data["picked"], [True, False, False])
        self.assertIsNone(self.data["let"])

    def test_a_group_counts_what_came_since_it_was_opened_last_in_that_box(self):
        self.assertEqual((self.data["never"], self.data["opened"], self.data["later"], self.data["other"]), ([2, 1], [0, 1], [1, 1], 3))

    def test_negative_control_a_group_that_counts_every_entry_fails_the_check(self):
        self.assertNotEqual(probed((SEEN, "true"))["opened"], [0, 1])


if __name__ == "__main__":
    unittest.main()
