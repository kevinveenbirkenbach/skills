from __future__ import annotations

import time
import types
import unittest
from unittest import mock

from queue_support import Polls

from kvb_org_queue import support as fixtures
from kvb_org_queue.support import NOW, Passes, history_row, job

SIGNATURE = "w: review.py"
LIMITS = {"load_limits": {"mem_percent": 90, "cpu_percent": 90}}
AFTER = 3600.0
P95 = 30.0
CPU = 30.0 * 1.2


def overshooting(seq: int, kind: str) -> dict:
    return history_row(seq, kind=kind, signature=SIGNATURE, end=NOW - 1000 + seq, mem_before=20, mem_max=20 + P95,
                       predicted={"ram": 10, "cpu": 50})


def reviews(signature: str) -> list[dict]:
    return [history_row(100 + n, kind="review", signature=signature, end=NOW - 2000 + n, mem_before=20, mem_max=20 + P95) for n in range(5)]


def stuck_rows() -> list[dict]:
    return [overshooting(n, "test") for n in range(5)]


class TestMarginLivelock(Passes, unittest.TestCase):
    def learned(self, rows: list[dict]) -> tuple[dict, dict]:
        return self.queue.history.learn(rows, NOW, LIMITS)

    def test_runs_of_another_kind_no_longer_raise_the_margin(self):
        signatures, kinds = self.learned(reviews("w: other") + stuck_rows())
        self.assertEqual(signatures[(self.queue.history.ANY_KIND, SIGNATURE)]["margin"], 2.0)
        self.assertEqual(self.queue.history.footprint("review", (SIGNATURE,), signatures, kinds)["ram"], P95)

    def test_runs_of_the_same_kind_still_raise_the_margin(self):
        signatures, kinds = self.learned(reviews("w: other") + stuck_rows() + [overshooting(n, "review") for n in (10, 11)])
        self.assertEqual(self.queue.history.footprint("review", (SIGNATURE,), signatures, kinds)["ram"], P95 * 2)

    def test_booked_before_takes_the_margin_of_the_jobs_own_kind(self):
        signatures, kinds = self.learned(reviews(SIGNATURE) + stuck_rows())
        self.assertEqual(self.queue.history.footprint("review", (SIGNATURE,), signatures, kinds)["ram"], P95)

    def test_the_ceiling_of_an_older_grant_keeps_the_pooled_margin_it_was_booked_with(self):
        signatures, kinds = self.learned(reviews("w: other") + stuck_rows())
        self.assertEqual(self.queue.history.ceiling("review", (SIGNATURE,), signatures, kinds)["ram"], P95 * 2)
        older = {**job(1, kind="review", status="active", granted=NOW - 600), "aliases": [SIGNATURE]}
        self.assertEqual(self.queue.footprint(older, signatures, kinds)["ram"], P95 * 2)

    def stuck(self) -> tuple[dict, tuple[dict, dict]]:
        return {**job(1, kind="test"), "aliases": [SIGNATURE]}, self.learned(stuck_rows())

    def eased(self, entries: list[dict], learned: tuple[dict, dict], mem: float, at: float) -> None:
        self.queue.ease_margins(LIMITS, entries, learned, self.queue.Live(cpu=0, mem=mem, admitted=0, now=at), AFTER)

    def share(self, entry: dict, learned: tuple[dict, dict]) -> dict:
        return self.queue.footprint(entry, *learned)

    def test_the_ram_margin_steps_down_while_the_entry_never_fits_with_the_queue_empty(self):
        entry, learned = self.stuck()
        self.assertEqual(self.share(entry, learned), {"ram": P95 * 2, "cpu": CPU})
        for at, left in ((NOW, 1.0), (NOW + AFTER / 2, 0.5), (NOW + AFTER, 0.0)):
            with self.subTest(at=at):
                self.eased([entry], learned, 40, at)
                self.assertEqual(entry[self.queue.OUTSIDE_SINCE], NOW)
                self.assertEqual(entry[self.queue.MARGIN_LEFT], left)
                self.assertEqual(self.share(entry, learned)["ram"], P95 * (1 + left))
                self.assertEqual(entry[self.queue.FULL_RAM], P95 * 2)

    def test_the_cpu_margin_is_never_eased(self):
        entry, learned = self.stuck()
        self.assertEqual(self.share({**entry, self.queue.MARGIN_LEFT: 0.0}, learned)["cpu"], CPU)

    def test_the_eased_margin_never_books_less_than_the_p95(self):
        entry, learned = self.stuck()
        self.eased([entry], learned, 40, NOW)
        self.eased([entry], learned, 40, NOW + 10 * AFTER)
        self.assertEqual(entry[self.queue.MARGIN_LEFT], 0.0)
        self.assertEqual(self.share(entry, learned)["ram"], P95)
        self.assertEqual(self.share({**entry, self.queue.MARGIN_LEFT: -5.0}, learned)["ram"], P95)

    def test_the_marks_reset_once_the_full_margin_fits_or_the_entry_is_granted(self):
        entry, learned = self.stuck()
        self.eased([entry], learned, 40, NOW)
        self.eased([entry], learned, 40, NOW + AFTER / 2)
        self.eased([entry], learned, 20, NOW + AFTER / 2 + 5)
        self.assertNotIn(self.queue.OUTSIDE_SINCE, entry)
        self.assertNotIn(self.queue.MARGIN_LEFT, entry)
        self.assertEqual(self.share(entry, learned)["ram"], P95 * 2)
        self.eased([entry], learned, 40, NOW + AFTER)
        self.assertEqual(entry[self.queue.OUTSIDE_SINCE], NOW + AFTER)
        granted = {**entry, "status": "active", "granted": NOW + AFTER}
        self.eased([granted], learned, 40, NOW + AFTER + 5)
        for mark in self.queue.EASED_MARKS:
            self.assertNotIn(mark, granted)

    def test_an_entry_the_queue_load_holds_does_not_ease(self):
        entry, learned = self.stuck()
        settled = {**job(2, kind="test", status="active", granted=NOW - 600), "aliases": [SIGNATURE], "footprint": {"ram": P95, "cpu": 1}}
        live = self.queue.Live(cpu=0, mem=50, admitted=0, now=NOW)
        held = self.queue.held_back(LIMITS, [settled, entry], *learned, live)[entry["id"]]
        self.assertNotIsInstance(held, self.queue.Outside)
        self.eased([settled, entry], learned, 50, NOW)
        self.assertNotIn(self.queue.OUTSIDE_SINCE, entry)
        self.assertNotIn(self.queue.MARGIN_LEFT, entry)

    def test_a_job_still_ramping_counts_as_queue_load_and_never_eases_the_entry(self):
        entry, learned = self.stuck()
        young = {**job(2, kind="test", status="active", granted=NOW - 60), "aliases": [SIGNATURE]}
        self.eased([young, entry], learned, 50, NOW)
        for mark in self.queue.EASED_MARKS:
            self.assertNotIn(mark, entry)

    def test_a_job_past_its_booking_counts_as_queue_load_and_never_eases_the_entry(self):
        entry, learned = self.stuck()
        settled = {**job(2, kind="test", status="active", granted=NOW - 600, pid=1), "aliases": [SIGNATURE],
                   self.queue.FROZEN: {"ram": 10, "cpu": 1}}
        total = self.queue.watch.meminfo_kb(self.queue.watch.MEMINFO.read_text(encoding="utf-8"))["MemTotal"] * 1024
        with fixtures.everywhere(self.queue, "tree_memory", return_value=(int(total * 0.4), False)):
            self.eased([settled, entry], learned, 50, NOW)
        for mark in self.queue.EASED_MARKS:
            self.assertNotIn(mark, entry)

    def test_the_review_floor_books_the_full_margin_of_an_eased_entry(self):
        view = types.SimpleNamespace(available=40.0, hot=None, step=None, light=set())
        review = {**job(1, kind="review"), self.queue.FULL_RAM: 30.0}
        self.assertEqual(self.queue.machine_reason(view, review, 15.0), "review RAM floor 20 %")
        self.assertIsNone(self.queue.machine_reason(view, {**job(1, kind="review")}, 15.0))

    def test_the_swap_line_costs_an_eased_entry_at_its_full_margin(self):
        entry, learned = self.stuck()
        self.eased([entry], learned, 40, NOW)
        self.eased([entry], learned, 40, NOW + AFTER)
        self.assertEqual(self.share(entry, learned)["ram"], P95)
        self.assertEqual(self.queue.unease(entry, *learned), P95 * 2)

    def test_a_silent_entry_that_rejoins_loses_its_marks(self):
        entry, learned = self.stuck()
        self.eased([entry], learned, 40, NOW)
        polling = {**entry, "polled": NOW}
        self.queue.rejoin({"seq": 1}, polling, NOW + 1)
        self.assertIn(self.queue.MARGIN_LEFT, polling)
        silent = {**entry, "polled": NOW - 10 * self.queue.CLAIM_SECONDS}
        self.queue.rejoin({"seq": 1}, silent, NOW)
        self.assertNotIn(self.queue.OUTSIDE_SINCE, silent)
        self.assertNotIn(self.queue.MARGIN_LEFT, silent)

    def test_an_eased_entry_fits_the_live_guard_it_never_fit_at_full_margin(self):
        entry, learned = self.stuck()
        live = self.queue.Live(cpu=0, mem=40, admitted=0, now=NOW)
        self.assertIn(entry["id"], self.queue.held_back(LIMITS, [entry], *learned, live))
        self.eased([entry], learned, 40, NOW)
        self.eased([entry], learned, 40, NOW + AFTER)
        self.assertNotIn(entry["id"], self.queue.held_back(LIMITS, [entry], *learned, live))

    def test_an_outside_reason_says_it_never_fits_even_with_the_queue_empty(self):
        entry, learned = self.stuck()
        live = self.queue.Live(cpu=0, mem=40, admitted=0, now=NOW)
        alone = self.queue.held_back(LIMITS, [entry], *learned, live)[entry["id"]]
        self.assertIsInstance(alone, self.queue.Outside)
        self.assertEqual(alone, "RAM 40 % used + 60 % still to come reach the limit 90 %; never fits even with the queue empty")
        young = {**job(2, kind="test", status="active", granted=NOW - 60), "aliases": [SIGNATURE], "footprint": {"ram": P95, "cpu": 1}}
        crowded = self.queue.held_back(LIMITS, [young, entry], *learned, self.queue.Live(cpu=0, mem=20, admitted=0, now=NOW))
        self.assertNotIsInstance(crowded[entry["id"]], self.queue.Outside)
        self.assertNotIn(self.queue.NEVER_FITS, crowded[entry["id"]])


class TestEasedGrant(Polls, unittest.TestCase):
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.start_polls()
        self.cfg["load_limits"]["mem_percent"] = 90
        self.write_config()
        rows = [{**row, "end": time.time() - 1000 + n} for n, row in enumerate(stuck_rows())]
        self.enterContext(fixtures.everywhere(self.queue, "learned", return_value=self.queue.history.learn(rows, time.time(), LIMITS)))
        self.enterContext(mock.patch.object(self.queue.watch, "load", return_value=(0.0, 40.0)))

    def test_a_grant_on_the_eased_margin_books_the_full_learned_margin(self):
        self.write_store([self.stored(1, "waiting", kind="test", aliases=[SIGNATURE], outside_since=time.time() - 2 * AFTER)])
        self.assertIsNone(self.polled("deploy-1", 1))
        [granted] = self.entries()
        self.assertEqual(granted["status"], "active")
        self.assertEqual(granted[self.queue.FROZEN], {"ram": P95 * 2, "cpu": CPU})
        self.assertNotIn(self.queue.MARGIN_LEFT, granted)
        self.assertNotIn(self.queue.OUTSIDE_SINCE, granted)

    def test_negative_control_without_easing_the_full_margin_never_starts(self):
        self.write_store([self.stored(1, "waiting", kind="test", aliases=[SIGNATURE])])
        self.assertIsNotNone(self.polled("deploy-1", 1))
        self.assertEqual(self.entries()[0]["status"], "waiting")


if __name__ == "__main__":
    unittest.main()
