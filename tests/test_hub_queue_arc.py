from __future__ import annotations

import json
import unittest

from hub_support import HUB
from kvb_orchestrator import queue_order
from kvb_org_queue import support as fixtures
from test_hub_queue_priority import node

QUEUE_CLOCK = HUB / "templates" / "queueclock.js"
ARC_PROBE = r"""
const C = require(process.argv[1]);
const run = (ran, extra) => ({status: "active", granted: 1000, p85_s: 600, p95_s: 900, ...extra});
console.log(JSON.stringify([
  C.arc(run(), 1300), C.arc(run(), 1600), C.arc(run(), 1700), C.arc(run(), 2000),
  C.arc(run(0, {p85_s: undefined}), 1300), C.arc({...run(), status: "waiting"}, 1300), C.arc(undefined, 1300),
]));
"""


class TestArcModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(ARC_PROBE, str(QUEUE_CLOCK))

    def test_the_arc_grows_with_the_run_and_is_full_at_the_kinds_p85(self):
        self.assertEqual([shown["percent"] for shown in self.data[:4]], [50, 100, 100, 100])

    def test_the_arc_turns_amber_past_p85_and_red_past_p95(self):
        self.assertEqual([shown["tone"] for shown in self.data[:4]], ["ok", "ok", "amber", "red"])

    def test_a_job_without_p85_a_waiting_one_and_none_draw_no_arc(self):
        self.assertEqual(self.data[4:], [None, None, None])


class TestRunSpread(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = fixtures._load(fixtures.QUEUE)

    def test_an_active_entry_of_a_kind_with_five_runs_gets_its_p85_and_p95_in_seconds(self):
        found = {"kind": {"test": [10.0, 10.0, 10.0, 10.0, 20.0]}}
        spread = self.queue.run_spread(found, {"kind": "test", "status": "active"})
        self.assertEqual(set(spread), {"p85_s", "p95_s"})
        self.assertLessEqual(spread["p85_s"], spread["p95_s"])
        self.assertGreater(spread["p95_s"], 600)

    def test_a_waiting_entry_or_a_kind_with_fewer_runs_gets_none(self):
        found = {"kind": {"test": [10.0] * 4}}
        self.assertEqual(self.queue.run_spread(found, {"kind": "test", "status": "active"}), {})
        self.assertEqual(self.queue.run_spread({"kind": {"test": [10.0] * 5}}, {"kind": "test", "status": "waiting"}), {})

    def test_the_hub_keeps_the_spread_of_a_row_and_drops_a_malformed_one(self):
        kept = queue_order.queue_job({"id": "q-1", "p85_s": 600, "p95_s": 900})
        self.assertEqual((kept["p85_s"], kept["p95_s"]), (600.0, 900.0))
        dropped = queue_order.queue_job(json.loads('{"id": "q-1", "p85_s": "x", "p95_s": -1}'))
        self.assertNotIn("p85_s", dropped)
        self.assertNotIn("p95_s", dropped)


if __name__ == "__main__":
    unittest.main()
