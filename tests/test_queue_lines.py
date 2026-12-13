from __future__ import annotations

import time
import unittest

from kvb_org_queue import support as fixtures
from kvb_org_queue.support import NOW, Passes, job
from queue_support import STOPPED, Polls

GATES = {"light": {"test-nostack"}, "slot_limits": {"iteration": 3, "test-nostack": 4}}
SHARES = {"R": {"ram": 30, "cpu": 0}, "B": {"ram": 0, "cpu": 0}, "A": {"ram": 50, "cpu": 0}, "C": {"ram": 30, "cpu": 0}, "D": {"ram": 50, "cpu": 0}}


class TestLineBlockedHeads(Passes, unittest.TestCase):
    def test_a_head_waiting_in_line_behind_a_running_job_reserves_nothing_until_its_line_frees(self):
        other, owner = job(8, id="R", status="active", workdir="/r"), job(9, id="B", status="active", workdir="/h", enqueued=NOW - 6000)
        head, later = job(1, id="A", workdir="/h", enqueued=NOW - 5000), job(2, id="C", task="work/b", workdir="/c")
        load = "CPU 95 % busy reaches the limit 90 %"
        self.assertEqual(self.decide([other, owner, head, later], footprints=SHARES, drain="A"), {"A": "waits in line behind B", "C": None})
        self.assertEqual(self.decide([other, owner, head, later], footprints=SHARES, drain="A", loaded={"A": load}),
                         {"A": "waits in line behind B", "C": None})
        self.assertEqual(self.decide([other, head, later], footprints=SHARES, drain="A"), {"A": "would reach 80 % RAM > 75 %", "C": "drained for A"})
        self.assertEqual(self.decide([other, head, later], footprints=SHARES, drain="A", loaded={"A": load})["C"], "drained for A")
        verdicts, _, order = self.run_pass([head, later], footprints=SHARES, drain="A")
        self.assertEqual(([e["id"] for e in order], verdicts), (["A", "C"], {"A": None, "C": "would reach 80 % RAM > 75 %"}))

    def test_an_entry_jumped_or_moved_before_the_drained_head_stays_ahead_of_it_and_starts(self):
        other, head = job(8, id="R", status="active", workdir="/r"), job(1, id="A", workdir="/h", enqueued=NOW - 5000)
        later = job(2, id="C", task="work/b", workdir="/c")
        self.assertEqual(self.decide([other, head, later], footprints=SHARES, drain="A")["C"], "drained for A")
        for pin in ({"jump": {"ts": NOW, "at": 0}}, {"moved": {"before": "A", "ts": NOW}}):
            with self.subTest(pin=pin):
                verdicts, _, order = self.run_pass([other, head, {**later, **pin}], footprints=SHARES, drain="A")
                self.assertEqual(([e["id"] for e in order], verdicts["C"]), (["C", "A"], None))

    def test_while_the_drain_rests_in_line_the_next_plain_entry_that_could_start_reserves_in_its_place(self):
        other, owner = job(8, id="R", status="active", workdir="/r"), job(9, id="B", status="active", workdir="/h", enqueued=NOW - 6000)
        head, big, later = job(1, id="A", workdir="/h", enqueued=NOW - 5000), job(3, id="D", workdir="/d"), job(2, id="C", task="work/b", workdir="/c")
        self.assertEqual(self.decide([other, owner, head, big, later], footprints=SHARES, drain="A"),
                         {"A": "waits in line behind B", "D": "would reach 80 % RAM > 75 %", "C": "drained for D"})
        self.assertEqual(self.decide([other, head, big, later], footprints=SHARES, drain="A"),
                         {"A": "would reach 80 % RAM > 75 %", "D": "would reach 80 % RAM > 75 %", "C": "drained for A"})

    def test_while_the_drain_rests_behind_a_waiting_line_owner_that_owner_reserves_as_the_first_in_order(self):
        other, later = job(8, id="R", status="active", workdir="/r"), job(2, id="C", task="work/b", workdir="/c")
        owner, head = job(3, id="D", workdir="/h", enqueued=NOW - 6000), job(1, id="A", workdir="/h", enqueued=NOW - 5000)
        self.assertEqual(self.decide([other, owner, head, later], footprints=SHARES, drain="A"),
                         {"D": "would reach 80 % RAM > 75 %", "A": "waits in line behind D", "C": "drained for D"})
        self.assertEqual(self.decide([other, owner, head, later], footprints=SHARES)["C"], None)

    def test_no_pass_drains_or_relays_for_a_head_whose_grant_keeps_failing_and_a_later_job_starts(self):
        other, later = job(8, id="R", status="active", workdir="/r"), job(2, id="C", task="work/b", workdir="/c")
        head = job(1, id="A", workdir="/h", enqueued=NOW - 5000)
        marked = {**head, self.queue.failsafe.UNGRANTED: "queue evaluation failed: TypeError: grant"}
        resting, owner = job(4, id="B", workdir="/b", enqueued=NOW - 7000), job(9, id="O", status="active", workdir="/b", enqueued=NOW - 8000)
        self.assertEqual([self.decide([other, entry, later], footprints=SHARES, drain="A")["C"] for entry in (head, marked)], ["drained for A", None])
        self.assertEqual([self.decide([other, owner, resting, entry, later], footprints=SHARES, drain="B")["C"] for entry in (head, marked)],
                         ["drained for A", None])

    def test_a_flexible_head_waiting_in_line_reserves_nothing_and_the_next_one_that_could_start_reserves(self):
        rules = [{"agent": "Skills", "mode": "flexible"}]
        other, owner = job(8, id="R", status="active", workdir="/r"), job(9, id="B", status="active", workdir="/h", enqueued=NOW - 6000)
        head, later = job(1, id="A", workdir="/h", name="Skills", enqueued=NOW - 5000), job(2, id="C", task="work/b", workdir="/c")
        second = job(3, id="D", workdir="/d", name="Skills")
        self.assertEqual(self.decide([other, owner, head, later], footprints=SHARES, rules=rules), {"A": "waits in line behind B", "C": None})
        self.assertEqual(self.decide([other, head, later], footprints=SHARES, rules=rules), {"A": "would reach 80 % RAM > 75 %", "C": "reserved for A"})
        self.assertEqual(self.decide([other, owner, head, second, later], footprints=SHARES, rules=rules),
                         {"A": "waits in line behind B", "D": "would reach 80 % RAM > 75 %", "C": "reserved for D"})

    def test_a_hotfix_head_resting_in_line_holds_back_nothing_and_one_waiting_for_a_slot_holds_back_the_rest(self):
        hotfix, later = job(1, id="H", workdir="/h", hotfix="fix-1", enqueued=NOW - 5000), job(2, id="C", task="work/b", workdir="/c")
        self.assertEqual(self.decide([job(9, id="B", status="active", workdir="/h", enqueued=NOW - 6000), hotfix, later]),
                         {"H": "waits in line behind B", "C": None})
        self.assertEqual(self.decide([job(9, id="B", status="active", workdir="/b"), hotfix, later], slot_limits={"test": 1}),
                         {"H": "all 1 test slots taken", "C": "waits behind hotfix H"})

    def test_a_head_behind_a_light_run_that_did_not_pass_it_or_behind_a_heavy_job_reserves_nothing(self):
        busy = [job(7, id="Ib", kind="iteration", status="active", workdir="/b"), job(8, id="Ic", kind="iteration", status="active", workdir="/c")]
        head = job(1, id="H", kind="iteration", workdir="/h", enqueued=NOW - 5000)
        later = job(2, id="I2", kind="iteration", workdir="/v", enqueued=NOW - 4000)
        for owner in (job(9, id="L", kind="test-nostack", status="active", workdir="/h", enqueued=NOW - 6000),
                      job(9, id="L", kind="test", status="active", workdir="/h", enqueued=NOW - 100)):
            with self.subTest(kind=owner["kind"], enqueued=owner["enqueued"]):
                self.assertEqual(self.decide([*busy, owner, head, later], drain="H", **GATES), {"H": "waits in line behind L", "I2": None})


class TestDrainRest(Polls, unittest.TestCase):
    write_config = fixtures.Commands.write_config
    entries = fixtures.Commands.entries

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.start_polls()

    def test_the_drain_drops_its_backfill_clock_while_it_rests_in_line_and_starts_one_once_it_waits_for_its_slot(self):
        since = self.queue.FITS_SINCE
        self.keep({"seq": 3, self.queue.DRAIN: "deploy-1",
                   "entries": [self.stored(1, "waiting", **{since: 1.0}), self.stored(3, "active", workdir="/w1")]})
        self.assertEqual(self.polled("deploy-1", 1), STOPPED)
        [rested] = [e for e in self.entries() if e["id"] == "deploy-1"]
        self.assertEqual((rested["reason"], rested.get(since)), ("waits in line behind deploy-3", None))
        self.keep({**self.store(), "entries": [{**e, "workdir": "/w3"} if e["id"] == "deploy-3" else e for e in self.entries()]})
        before = time.time()
        self.assertEqual(self.polled("deploy-1", 1), STOPPED)
        [waiting] = [e for e in self.entries() if e["id"] == "deploy-1"]
        self.assertEqual(waiting["reason"], "all 1 deploy slots taken")
        self.assertGreaterEqual(waiting[since], before)


if __name__ == "__main__":
    unittest.main()
