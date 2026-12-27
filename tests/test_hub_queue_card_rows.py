from __future__ import annotations

import json
import subprocess
import time
import unittest

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import queue_order
from test_hub_queue_overlay import NEW_QUEUE, ROWS, board_council, fake_queue

QUEUE_TAB = HUB / "templates" / "queuetab.js"
NOW = 10000
TIMES = {
    "q-1": {"enqueued": NOW - 1200, "granted": NOW - 600, "start_eta_s": None, "run_s": 1200, "eta_source": "own"},
    "q-2": {"enqueued": NOW - 600, "granted": None, "start_eta_s": 300, "run_s": 600, "eta_source": "own"},
    "q-4": {"enqueued": NOW - 300, "granted": None, "start_eta_s": None, "run_s": None, "eta_source": None},
    "q-3": {"enqueued": NOW - 60, "granted": None, "start_eta_s": 900, "run_s": 240, "eta_source": "kind"},
}
PROBE = r"""
const Q = require(process.argv[1]);
const now = Number(process.argv[2]);
const job = (id, status, times) => ({id, kind: "test", status, ...times});
const jobs = {
  waiting: job("w1", "waiting", {enqueued: now - 600, start_eta_s: 300, run_s: 600, eta_source: "own"}),
  unknown: job("w2", "waiting", {enqueued: now - 120, start_eta_s: null, run_s: null, eta_source: null}),
  running: job("r1", "active", {enqueued: now - 1200, granted: now - 600, run_s: 1200, eta_source: "own"}),
  over: job("r2", "active", {enqueued: now - 2000, granted: now - 1600, run_s: 600, eta_source: "kind"}),
  blind: job("r3", "active", {enqueued: now - 100, granted: now - 50, run_s: null, eta_source: null}),
  bare: job("x", "waiting", {}),
};
const each = (fn) => Object.fromEntries(Object.entries(jobs).map(([name, row]) => [name, fn(row)]));
console.log(JSON.stringify({
  rows: Q.MINI,
  bars: each((row) => Q.bar(row, now).parts.map((part) => [part.part, part.share])),
  text: Q.bar(jobs.over, now).text,
  rings: each((row) => Q.ring(row, now)),
  times: each((row) => {
    const found = Q.times(row, now);
    return [found.queued, found.since, found.start, found.end, found.approx, found.tip.split(":")[0]];
  }),
  badges: [Q.badge({status: "active", position: null}, 3), Q.badge({status: "waiting", position: 2}, 3), Q.badge({status: "waiting", position: null}, 3)].map((mark) => [mark.text, mark.title]),
  positions: Q.cards([{id: "a", status: "active", position: "run"}, {id: "b", status: "waiting", position: 1}, {id: "c", status: "waiting", position: "x"}]).map((card) => card.position),
}));
"""


class TestQueueCardTimes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(QUEUE_TAB), str(NOW)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_every_mini_card_has_the_six_parts_of_299_in_order(self):
        self.assertEqual(self.data["rows"], ["face", "title", "dot", "bar", "reason", "start"])

    def test_a_waiting_bar_has_two_parts_a_running_one_three_and_an_overrun_a_red_part(self):
        self.assertEqual(self.data["bars"], {
            "waiting": [["waited", 40.0], ["wait", 20.0]],
            "unknown": [["waited", 100.0]],
            "running": [["waited", 33.3], ["ran", 33.3], ["left", 33.3]],
            "over": [["waited", 20.0], ["ran", 30.0], ["over", 50.0]],
            "blind": [["waited", 100.0]],
            "bare": [],
        })
        self.assertEqual(self.data["text"], "Waited 7 min, Ran 10 min, Past its ETA 17 min")

    def test_the_ring_reads_ran_over_ran_plus_remaining_full_and_red_past_the_eta_and_turns_without_one(self):
        self.assertEqual(self.data["rings"], {
            "waiting": None, "unknown": None, "bare": None,
            "running": {"percent": 50, "over": False, "spin": False},
            "over": {"percent": 100, "over": True, "spin": False},
            "blind": {"percent": None, "over": False, "spin": True},
        })

    def test_the_times_are_epoch_seconds_and_a_fallback_eta_is_marked_with_its_source(self):
        self.assertEqual(self.data["times"], {
            "waiting": [NOW - 600, None, NOW + 300, NOW + 900, False, "ETA"],
            "unknown": [NOW - 120, None, None, None, False, ""],
            "running": [NOW - 1200, NOW - 600, NOW - 600, NOW + 600, False, "ETA"],
            "over": [NOW - 2000, NOW - 1600, NOW - 1600, NOW - 1000, True, "≈ ETA"],
            "blind": [NOW - 100, NOW - 50, NOW - 50, None, False, ""],
            "bare": [None, None, None, None, False, ""],
        })

    def test_the_badge_shows_the_run_or_the_queue_position(self):
        self.assertEqual(self.data["badges"], [["▶", "Running now, ahead of every waiting job"], ["#2", "Position 2 of 3 in the queue"], ["#–", "Position – of 3 in the queue"]])
        self.assertEqual(self.data["positions"], [None, 1, None])


class TestQueueRowTimes(unittest.TestCase):
    def test_a_row_carries_its_times_bounded_and_an_older_row_none_of_them(self):
        job = queue_order.queue_job({"id": "q-1", "status": "waiting", "enqueued": 5.0, "granted": None, "start_eta_s": 60, "run_s": -1, "eta_source": "own-few"})
        self.assertEqual({key: job[key] for key in ("enqueued", "granted", "start_eta_s", "run_s", "eta_source")},
                         {"enqueued": 5.0, "granted": None, "start_eta_s": 60.0, "run_s": None, "eta_source": "own-few"})
        self.assertIsNone(queue_order.queue_job({"id": "q-1", "enqueued": 5, "eta_source": "guess"})["eta_source"])
        self.assertFalse({"enqueued", "granted", "start_eta_s", "run_s", "eta_source"} & set(queue_order.queue_job({"id": "q-2"})))


class TestHubQueueCardRows(HubCase):
    def test_the_state_carries_the_times_of_a_stubbed_queue_list(self):
        self.write_council(board_council(time.time()))
        rows = [{**row, **TIMES[row["id"]]} for row in ROWS]
        self.httpd.hub.queue_order.script = fake_queue(self.state.parent / "fake-skills", NEW_QUEUE, rows)
        shown = {job["id"]: {key: job[key] for key in TIMES[job["id"]]} for job in self.snapshot()["queue_jobs"]}
        self.assertEqual(shown, {job_id: {key: float(value) if isinstance(value, int) else value for key, value in times.items()} for job_id, times in TIMES.items()})


if __name__ == "__main__":
    unittest.main()
