from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB
from kvb_orchestrator import queue_order

QUEUE_TAB = HUB / "templates" / "queuetab.js"
PROBE = r"""
const Q = require(process.argv[1]);
const job = (id, status, position, extra = {}) => ({id, kind: "test", agent: "Stage", task: "work/a", status, position, reason: "", eta_s: null, override: false, class: "feature", ...extra});
const row = Q.cards([job("w3", "waiting", 3), job("a1", "active", null), job("w1", "waiting", 1, {title: "A long title that the card shows on one line"}), job("a2", "active", null), job("w2", "waiting", 2)]);
const waiting = row.filter((card) => card.status === "waiting").length;
const free = (need, have) => Q.delta(need, have).tone;
const still = {hover: false, focus: false, sheet: false, reduced: false};
const byId = Object.fromEntries(row.map((card) => [card.id, card]));
const hotfix = Q.cards([job("h1", "waiting", 1, {class: "hotfix"}), job("f1", "waiting", 2), job("f2", "waiting", 3)]);
console.log(JSON.stringify({
  order: row.map((card) => card.id),
  badges: row.map((card) => Q.badge(card, waiting)),
  title: [byId.w1.headline, byId.w3.headline],
  tones: [free(100, 99.9), free(100, 100), free(100, 104.9), free(100, 105), free(100, 300), free(null, 5), free(5, null), free(0, 0)],
  bars: Q.bars({needs: {cpu_percent: 40, ram_bytes: 4e9, disk_bytes: 2e9}, free: {cpu_percent: 41, ram_bytes: 3.5e9, disk_bytes: 9e9}}).map((bar) => [bar.key, bar.tone, bar.need, bar.free, bar.delta]),
  bare: Q.bars({}).map((bar) => bar.tone),
  next: Q.next(row).id,
  none: Q.next(Q.cards([job("a1", "active", null)])),
  glide: {
    off: Q.glide("off", still), slow: Q.glide("slow", still), normal: Q.glide("normal", still), junk: Q.glide("fast", still),
    holds: ["hover", "focus", "sheet", "reduced"].map((key) => Q.glide("normal", {...still, [key]: true})),
  },
  kept: ["slow", "normal", "off", "fast", null, 3].map(Q.carousel),
  moves: [
    Q.moveArgv(hotfix[2], hotfix[1]), Q.moveArgv(hotfix[1], hotfix[0]), Q.moveArgv(hotfix[1], hotfix[1]),
    Q.moveArgv(byId.a1, byId.w1), Q.moveArgv(byId.w1, byId.a1), Q.moveArgv(null, byId.w1),
  ],
  cancels: [Q.cancelArgv("w1", "  frees\nthe slot  "), Q.cancelArgv("w1", "   "), Q.cancelArgv("w1", "--session s1"), Q.cancelArgv("w1", "x".repeat(400))[4].length,
    Q.cancelArgv("w1", ["a", "b", "c", "d"].join(String.fromCodePoint(0x202e)).replace("c", String.fromCodePoint(0x2028) + "c").replace("d", String.fromCodePoint(7) + "d"))],
  loop: [Q.nextLeft(0, 300, 1000, 200), Q.nextLeft(600, 300, 1000, 200), Q.nextLeft(700, 300, 1000, 200), Q.nextLeft(699, 300, 1000, 200)],
  edges: [Q.edges(0, 300, 1000), Q.edges(350, 300, 1000), Q.edges(700, 300, 1000), Q.edges(0, 300, 300)],
  follow: [Q.following(700, 300, 1000), Q.following(500, 300, 1000)],
}));
"""


class TestQueueCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(QUEUE_TAB)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_the_row_runs_first_then_waits_by_position_and_each_badge_names_its_place(self):
        self.assertEqual(self.data["order"], ["a1", "a2", "w1", "w2", "w3"])
        self.assertEqual([badge["text"] for badge in self.data["badges"]], ["▶", "▶", "#1", "#2", "#3"])
        self.assertEqual(self.data["badges"][3]["title"], "Position 2 of 3 in the queue")

    def test_the_card_title_is_the_whole_title_or_the_id(self):
        self.assertEqual(self.data["title"], ["A long title that the card shows on one line", "w3"])

    def test_the_delta_is_short_below_the_need_close_within_5_percent_and_room_above(self):
        self.assertEqual(self.data["tones"], ["short", "close", "close", "room", "room", "unknown", "unknown", "room"])
        self.assertEqual(self.data["bars"], [["cpu_percent", "close", "40 %", "41 %", "1 %"], ["ram_bytes", "short", "4 GB", "3.5 GB", "−0.5 GB"], ["disk_bytes", "room", "2 GB", "9 GB", "7 GB"]])
        self.assertEqual(self.data["bare"], ["unknown"] * 3)

    def test_the_strip_names_the_first_waiting_job_and_nothing_while_none_waits(self):
        self.assertEqual((self.data["next"], self.data["none"]), ("w1", None))

    def test_the_carousel_moves_only_switched_on_and_stands_still_on_every_hold(self):
        glide = self.data["glide"]
        self.assertEqual((glide["off"], glide["junk"]), (None, None))
        self.assertGreater(glide["slow"], glide["normal"])
        self.assertEqual(glide["holds"], [None] * 4)
        self.assertEqual(self.data["kept"], ["slow", "normal", "off", "off", "off", "off"])

    def test_a_drop_signs_a_move_only_inside_one_band_between_two_waiting_jobs(self):
        self.assertEqual(self.data["moves"], [["move", "f2", "--before", "f1"], None, None, None, None, None])

    def test_cancel_needs_a_reason_on_one_line_without_controls_or_a_leading_dash(self):
        line, empty, dashed, cut, cleaned = self.data["cancels"]
        self.assertEqual(line, ["cancel", "w1", "--operator", "--reason", "frees the slot"])
        self.assertIsNone(empty)
        self.assertEqual(dashed[4], "session s1")
        self.assertEqual(cut, 300)
        self.assertEqual(cleaned[4], "a b c d")

    def test_the_row_steps_one_card_loops_at_the_end_and_shows_its_edges(self):
        self.assertEqual(self.data["loop"], [200, 700, 0, 0])
        self.assertEqual(self.data["edges"], [{"before": False, "beyond": True}, {"before": True, "beyond": True}, {"before": True, "beyond": False}, {"before": False, "beyond": False}])
        self.assertEqual(self.data["follow"], [True, False])


class TestQueueJobNeeds(unittest.TestCase):
    def test_needs_free_and_the_move_pin_pass_bounded_and_a_row_without_them_keeps_its_shape(self):
        row = {"id": "test-1", "status": "waiting", "position": 1, "moved": "test-2", "needs": {"cpu_percent": 40.5, "ram_bytes": 4e9, "disk_bytes": -1, "extra": 9},
               "free": {"cpu_percent": None, "ram_bytes": "x", "disk_bytes": 5e9}}
        job = queue_order.queue_job(row)
        self.assertEqual((job["moved"], job["needs"], job["free"]), ("test-2", {"cpu_percent": 40.5, "ram_bytes": 4e9, "disk_bytes": None}, {"cpu_percent": None, "ram_bytes": None, "disk_bytes": 5e9}))
        bare = queue_order.queue_job({"id": "test-1", "moved": None, "needs": [1], "free": "lots"})
        self.assertFalse({"moved", "needs", "free"} & set(bare))


if __name__ == "__main__":
    unittest.main()
