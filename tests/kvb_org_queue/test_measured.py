from __future__ import annotations

import os
import subprocess
import sys
import unittest

from kvb_org_queue.support import NOW, QUEUE, Commands, _load, history_row, stored

SAMPLE = {"available": 50.0, "swap_free": 50.0, "psi_some": 0.5, "psi_full": 0.1, "swap_out_mb_min": 0.0, "container_swap_gb": 0.0}
STOP = {"available": 10, "swap_free": 5, "psi_full": 5, "swap_out_mb_min": 100, "container_swap_gb": 10}
LOAD = {"ram": 10.0, "cpu": 10.0}


class Measured(Commands):
    def setUp(self):
        super().setUp()
        self.queue = _load(QUEUE)
        self.cfg["memory_limits"] = {"warn": self.cfg["memory_limits"]["warn"], "stop": dict(STOP)}
        self.cfg["slot_limits"]["test"] = 5
        self.write_config()
        self.me, self.mine = os.getpid(), self.queue.identity(os.getpid())

    def entry(self, seq: int, **fields: object) -> dict:
        """Args:
            seq: the entry's sequence number.
            fields: kind and status (test and waiting unless named) and any entry field.
        """
        named = {"kind": "test", "status": "waiting", **fields}
        kind, status = named["kind"], named["status"]
        child = (self.me, self.mine) if status == "active" else (None, None)
        extra = {"footprint": {"ram": 5.0, "cpu": 2.0}} if status == "active" else {}
        return {**stored(seq, status, (self.me, self.mine), child), "polled": NOW, "need_gb": 0,
                "aliases": ["review.py held-staged" if kind == "review" else f"w{seq}: make test"], "enqueued": NOW + seq, **extra, **named}

    def rows(self, count: int, **fields: object) -> list[dict]:
        return [history_row(n, kind="review", signature="review.py held-staged", end=NOW - 100 * n, tree_ram=10.0, tree_cpu=3.0, **fields)
                for n in range(count)]

    def verdicts(self, entries: list[dict], rows: list[dict], **sampled: object) -> dict:
        """Args:
            entries: the queue entries.
            rows: the history rows learned from.
            sampled: memory (SAMPLE), granted (None) and now (NOW) of the pass, unless named.
        """
        seen = {"memory": SAMPLE, "granted": None, "now": NOW, **sampled}
        signatures, kinds = self.queue.history.learn(rows, seen["now"], self.cfg)
        poll = self.queue.Poll(118.0, seen["now"], signatures, kinds, {}, LOAD, None, target=None, memory=seen["memory"], granted=seen["granted"], hot=None)
        verdicts, _, _ = self.queue.decide(self.cfg, entries, poll)
        return verdicts


class TestBooking(Measured, unittest.TestCase):
    def held(self, runs: int) -> tuple[list[dict], dict]:
        entries = [{"id": "g1", "status": "active", "kind": "test", "aliases": ["make test"], "cores": list(range(8))}]
        return entries, {("test", "make test"): {"runs": runs, "cpu_share": 8.0}}

    def shares(self, runs: int) -> dict:
        entries, signatures = self.held(runs)
        return self.queue.core_shares(entries, signatures, 20)

    def test_a_held_core_books_the_learned_share_per_core_not_the_whole_core(self):
        entries, _ = self.held(5)
        busy = dict.fromkeys(range(20), 15.0)
        self.assertEqual(self.shares(5), {"g1": 20.0})
        self.assertEqual(self.queue.cores.committed(entries, busy, self.shares(5)), 17.0)

    def test_negative_control_the_measurement_alone_reads_the_mean_busy_below_the_learned_booking(self):
        entries, _ = self.held(5)
        busy = dict.fromkeys(range(20), 15.0)
        self.assertEqual(self.queue.cores.committed(entries, busy, {"g1": None}), 15.0)
        self.assertLess(self.queue.cores.committed(entries, busy, {"g1": None}), self.queue.cores.committed(entries, busy, self.shares(5)))

    def test_a_job_busier_than_its_learned_share_books_what_it_measures(self):
        entries, _ = self.held(5)
        busy = {**dict.fromkeys(range(20), 5.0), **dict.fromkeys(range(8), 60.0)}
        self.assertEqual(self.queue.cores.committed(entries, busy, self.shares(5)), (8 * 60 + 12 * 5) / 20)

    def test_a_signature_with_fewer_than_min_runs_learns_no_share_and_books_the_measurement(self):
        entries, _ = self.held(self.queue.history.MIN_RUNS - 1)
        self.assertEqual(self.shares(self.queue.history.MIN_RUNS - 1), {"g1": None})
        self.assertEqual(self.queue.cores.committed(entries, dict.fromkeys(range(20), 15.0), self.shares(4)), 15.0)

    def test_the_learned_share_per_core_is_capped_at_one_core(self):
        entries, signatures = self.held(5)
        signatures[("test", "make test")]["cpu_share"] = 80.0
        self.assertEqual(self.queue.core_shares(entries, signatures, 20), {"g1": 100.0})


class TestGuards(Measured, unittest.TestCase):
    def test_each_memory_guard_holds_the_next_job_with_its_own_reason(self):
        job = self.entry(1)
        cases = {
            "available": ({**SAMPLE, "available": 5.0}, "memory stage stop: available 5.0 under the stop limit 10"),
            "psi": ({**SAMPLE, "psi_full": 6.0}, "memory stage stop: psi_full 6.0 reaches the stop limit 5"),
            "swap-out": ({**SAMPLE, "swap_out_mb_min": 150.0}, "memory stage stop: swap_out_mb_min 150.0 reaches the stop limit 100"),
        }
        for name, (sample, reason) in cases.items():
            with self.subTest(guard=name):
                self.assertEqual(self.verdicts([job], [], memory=sample), {"test-1": reason})

    def test_negative_control_a_calm_host_admits_the_job(self):
        self.assertEqual(self.verdicts([self.entry(1)], []), {"test-1": None})

    def test_two_entries_ready_in_one_settle_window_start_one_after_the_other_on_a_fresh_sample(self):
        self.cfg["load_limits"]["sample_seconds"] = 60
        running, second = self.entry(1, status="active"), self.entry(2, workdir="/w2")
        self.assertEqual(self.verdicts([running, second], [], granted=NOW), {"test-2": "settles: the last grant was 0 s ago, one grant per 60 s"})
        self.assertEqual(self.verdicts([running, second], [], granted=NOW, now=NOW + 59), {"test-2": "settles: the last grant was 59 s ago, one grant per 60 s"})
        self.assertEqual(self.verdicts([running, second], [], granted=NOW, now=NOW + 60), {"test-2": None})

    def test_negative_control_without_a_grant_in_the_window_both_start_in_one_pass(self):
        self.cfg["load_limits"]["sample_seconds"] = 60
        self.assertEqual(self.verdicts([self.entry(1, status="active"), self.entry(2, workdir="/w2")], []), {"test-2": None})


class TestThermalSteps(Measured, unittest.TestCase):
    def test_the_step_follows_the_temperature_and_a_reached_step_lasts_until_five_degrees_under_its_bound(self):
        full, small, none = self.queue.FULL, self.queue.SMALL, self.queue.NONE
        path = [(79, full, full), (80, full, small), (84, full, small), (91, small, none), (86, none, none), (85, none, small),
                (77, small, small), (75, small, full), (60, none, full)]
        for temp, prior, expected in path:
            with self.subTest(temp=temp, prior=prior):
                self.assertEqual(self.queue.thermal_step(temp, 90, 10, prior), expected)

    def test_the_steps_move_with_the_cap(self):
        self.assertEqual(self.queue.thermal_step(75, 80, 10, self.queue.FULL), self.queue.SMALL)
        self.assertEqual(self.queue.thermal_step(65, 80, 10, self.queue.FULL), self.queue.FULL)


class TestReviewDefaults(Measured, unittest.TestCase):
    def test_the_queue_defaults_the_review_need_without_an_operator_edit(self):
        bare = {"slot_need_gb": {"test": 1}}
        self.assertEqual(self.queue.defaulted(bare)["slot_need_gb"], {"review": 0, "test": 1})
        self.assertEqual(self.queue.defaulted({"slot_need_gb": {"review": 3}})["slot_need_gb"], {"review": 3})
        self.assertEqual(self.queue.ported(bare)["slot_need_gb"]["review"], 0)

    def test_negative_control_a_config_without_slot_need_gb_stays_untouched(self):
        self.assertEqual(self.queue.defaulted({}), {})

    def test_an_unlearned_review_books_its_seed_not_the_budget_ram(self):
        seeded = self.entry(1, kind="review", seed_ram=5.0)
        self.assertEqual(self.queue.need_of(self.cfg, seeded, {}, {}), {"ram": 5.0, "cpu": 100})

    def test_negative_control_without_a_seed_or_for_another_kind_the_budget_ram_is_booked(self):
        self.assertEqual(self.queue.need_of(self.cfg, self.entry(1, kind="review"), {}, {}), {"ram": 75, "cpu": 100})
        self.assertEqual(self.queue.need_of(self.cfg, self.entry(1, kind="test", seed_ram=5.0), {}, {}), {"ram": 75, "cpu": 100})


class TestReviewKind(Measured, unittest.TestCase):
    def test_a_third_review_waits_while_two_run_and_names_the_slots(self):
        active = [self.entry(1, kind="review", status="active", workdir="/a"), self.entry(2, kind="review", status="active", workdir="/b")]
        verdicts = self.verdicts([*active, self.entry(3, kind="review", workdir="/c")], self.rows(5))
        self.assertEqual(verdicts, {"test-3": "review slots 2/2"})

    def test_negative_control_with_one_review_running_the_next_starts(self):
        verdicts = self.verdicts([self.entry(1, kind="review", status="active", workdir="/a"), self.entry(3, kind="review", workdir="/c")], self.rows(5))
        self.assertEqual(verdicts, {"test-3": None})

    def test_a_review_that_would_leave_less_than_20_percent_ram_available_waits(self):
        job = self.entry(1, kind="review")
        low = self.verdicts([job], self.rows(5), memory={**SAMPLE, "available": 29.0})
        self.assertEqual(low, {"test-1": "review RAM floor 20 %: books 10 % of 29 % available"})
        self.assertEqual(self.verdicts([job], self.rows(5), memory={**SAMPLE, "available": 31.0}), {"test-1": None})

    def test_negative_control_the_floor_binds_no_other_kind(self):
        self.assertEqual(self.verdicts([self.entry(1, kind="test")], self.rows(5), memory={**SAMPLE, "available": 29.0}), {"test-1": None})

    def test_a_lens_hold_inside_a_granted_review_passes_through_at_once(self):
        self.cfg["slot_limits"]["review"] = 0
        self.write_config()
        self.write_store([{**self.entry(1, kind="review", status="active"), "id": "review-1"}])
        result = subprocess.run(
            [sys.executable, str(QUEUE), "hold", "--kind", "review/s", "--task", "work/a", "--session", "s1", "--", "true"],
            cwd=self.base, env={**self.env, "KVB_QUEUE_JOB": "review-1"}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, check=False,
        )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual([e["id"] for e in self.entries()], ["review-1"])

    def test_negative_control_without_the_pass_through_the_same_hold_waits_behind_its_parent(self):
        self.cfg["slot_limits"]["review"] = 0
        self.write_config()
        self.write_store([{**self.entry(1, kind="review", status="active"), "id": "review-1"}])
        err = self.base / "lens.err"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen(
                [sys.executable, str(QUEUE), "hold", "--kind", "review/s", "--task", "work/a", "--session", "s1", "--", "true"],
                cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle,
            )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.wait_for(lambda: "waits at position" in err.read_text(encoding="utf-8"))
        self.assertIn("review slots 1/0", err.read_text(encoding="utf-8"))
        self.assertIsNone(hold.poll())

    def test_only_a_granted_review_job_makes_a_hold_pass_through(self):
        os.environ["KVB_QUEUE_JOB"] = "review-1"
        self.addCleanup(os.environ.pop, "KVB_QUEUE_JOB")
        self.write_store([{**self.entry(1, kind="review", status="active"), "id": "review-1"}])
        self.assertTrue(self.queue.inside_review())
        self.write_store([{**self.entry(1, kind="test", status="active"), "id": "review-1"}])
        self.assertFalse(self.queue.inside_review())
        self.write_store([{**self.entry(1, kind="review", status="waiting"), "id": "review-1"}])
        self.assertFalse(self.queue.inside_review())


if __name__ == "__main__":
    unittest.main()
