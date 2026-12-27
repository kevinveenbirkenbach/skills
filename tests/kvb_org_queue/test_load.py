from __future__ import annotations

import dataclasses
import itertools
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from queue_support import STOPPED, Polls

from kvb_org_queue.support import (
    HISTORY,
    NOW,
    Commands,
    Passes,
    _load,
    everywhere,
    history_row,
    job,
)


class TestRampPolicy(Polls, unittest.TestCase):
    write_config = Commands.write_config
    write_store = Commands.write_store

    def setUp(self):
        Commands.setUp(self)
        self.start_polls()
        self.cfg["load_limits"]["mem_percent"] = 90
        self.cfg["slot_limits"] = {}
        small = [history_row(n, end=time.time() - n, tree_ram=1.0, tree_cpu=1.0) for n in range(5)]
        self.enterContext(everywhere(self.queue, "learned", return_value=self.queue.history.learn(small, time.time(), self.cfg)))
        self.enterContext(mock.patch.object(self.queue.watch, "load", return_value=(0.0, 85.0)))

    def test_a_poll_counts_a_running_job_as_ramping_for_the_seconds_of_the_policy(self):
        for seconds, code in ((300, STOPPED), (30, None)):
            with self.subTest(seconds=seconds):
                self.cfg["policy"] = {"ramp_seconds": seconds}
                self.write_config()
                young = self.stored(2, "active", kind="test", granted=time.time() - 60, footprint={"ram": 40, "cpu": 1}, granted_mem=85.0)
                self.write_store([self.stored(1, "waiting", kind="test"), young])
                self.assertEqual(self.polled("deploy-1", 1), code)


class TestLoad(Passes, unittest.TestCase):
    def test_load_counts_the_ram_in_use_plus_what_is_still_to_come(self):
        limits = {"cpu_percent": 90, "mem_percent": 90}
        reason = self.queue.load_reason
        self.assertIsNone(reason(limits, 50, 60, 29))
        self.assertEqual(reason(limits, 50, 60, 30), "RAM 60 % used + 30 % still to come reach the limit 90 %")
        self.assertIsNone(reason(limits, 50, 89, 0))
        self.assertEqual(reason(limits, 90, 10, 0), "CPU 90 % busy reaches the limit 90 %")

    def test_pending_ram_adds_what_active_jobs_have_not_taken_yet_and_seeds_an_unlearned_kind(self):
        history = _load(HISTORY)
        rows = [history_row(n, kind=kind, signature=f"w: {kind}", mem_before=20, mem_max=20 + share)
                for n, (kind, share) in enumerate([("a", 30)] * 5 + [("b", 25)] * 5 + [("c", 10)] * 5)]
        signatures, kinds = history.learn(rows, NOW, {"load_limits": {"mem_percent": 90, "cpu_percent": 90}})
        self.assertEqual(history.seed_ram(kinds), 30)
        self.assertEqual(history.seed_ram({}), 0)
        cmd = {"workdir": "/w"}
        fresh = {**job(2, kind="b"), **cmd, "cmd": "b"}
        young = {**job(1, kind="a", status="active", granted=NOW - 60), **cmd, "cmd": "a"}
        overshooting = {**job(5, kind="c", status="active", granted=NOW - 120), **cmd, "cmd": "c"}
        old = {**job(4, kind="c", status="active", granted=NOW - self.queue.RAMP_SECONDS), **cmd, "cmd": "c"}
        pending = self.queue.pending_ram
        self.assertEqual(pending([young, overshooting, old, fresh], "j2", signatures, kinds, self.sample(0, 50, 0)), 30 + 10 + 25)
        undated = {k: v for k, v in old.items() if k != "granted"}
        self.assertEqual(pending([undated, fresh], "j2", signatures, kinds, self.sample(0, 50, 0)), 10 + 25)
        unknown = {**job(3, kind="new"), **cmd, "cmd": "new"}
        self.assertEqual(pending([unknown], "j3", signatures, kinds, self.sample(0, 50, 0)), 30)
        self.assertEqual(pending([fresh], "j2", signatures, kinds, self.sample(0, 50, 12)), 25 + 12)

    def test_a_running_job_holds_the_next_one_back_only_for_the_ramp_seconds_of_the_sample(self):
        running = {**job(1, status="active", granted=NOW - 60), "cmd": "a", "footprint": {"ram": 40, "cpu": 1}, "granted_mem": 70}
        waiting = {**job(2, task="work/b", workdir="/b"), "cmd": "b"}
        cfg = {"load_limits": {"cpu_percent": 90, "mem_percent": 90}}
        for seconds, held in ((300, ["j2"]), (30, [])):
            with self.subTest(seconds=seconds):
                live = dataclasses.replace(self.sample(10, 85, 0), ramp=seconds)
                self.assertEqual(list(self.queue.held_back(cfg, [running, waiting], {}, {}, live)), held)

    def test_a_young_job_counts_only_what_it_has_not_added_since_its_grant(self):
        history = _load(HISTORY)
        rows = [history_row(n, kind="b", signature="w: b", mem_before=20, mem_max=45) for n in range(5)]
        signatures, kinds = history.learn(rows, NOW, {"load_limits": {"mem_percent": 90, "cpu_percent": 90}})
        fresh = {**job(2, kind="b"), "workdir": "/w", "cmd": "b"}

        def gate(seq: int, ram: float, granted_mem: float) -> dict:
            return {**job(seq, kind="g", status="active", granted=NOW - 60), "workdir": "/w", "cmd": "g",
                    "footprint": {"ram": ram, "cpu": 1}, "granted_mem": granted_mem}

        pending = self.queue.pending_ram
        self.assertEqual(pending([gate(1, 40, 10), fresh], "j2", signatures, kinds, self.sample(0, 10, 0)), 25 + 40)
        self.assertEqual(pending([gate(1, 40, 10), fresh], "j2", signatures, kinds, self.sample(0, 45, 0)), 25 + 5)
        self.assertEqual(pending([gate(1, 40, 10), fresh], "j2", signatures, kinds, self.sample(0, 60, 0)), 25)
        self.assertEqual(pending([gate(1, 40, 10), gate(3, 20, 30), fresh], "j2", signatures, kinds, self.sample(0, 45, 0)), 25 + 25)
        undated = {k: v for k, v in gate(1, 40, 10).items() if k != "granted_mem"}
        self.assertEqual(pending([undated, fresh], "j2", signatures, kinds, self.sample(0, 60, 0)), 25 + 40)
        ramp = self.queue.ramping_ram
        for mem in (70, 40, 20):
            with self.subTest(mem=mem):
                self.assertEqual(ramp([gate(1, 40, 70)], NOW, signatures, kinds, mem), 40)
        self.assertEqual(ramp([gate(1, 40, 70), {**undated, "id": "j3"}], NOW, signatures, kinds, 20), 80)
        self.assertEqual(self.queue.admitted_ram({"admits": [{"ram": 7, "expires": NOW + 1}, {"ram": 9, "expires": NOW}]}, NOW), 7)
        self.assertEqual(self.queue.admitted_ram({"entries": []}, NOW), 0)

    def test_the_live_load_adds_the_young_jobs_ramp_on_ram_and_cpu_and_the_admits(self):
        gate = {**job(1, kind="g", status="active", granted=NOW - 60), "workdir": "/w", "cmd": "g",
                "footprint": {"ram": 40, "cpu": 30}, "granted_mem": 10, "granted_cpu": 20}
        ramped = {**gate, "id": "j2", "granted": NOW - self.queue.RAMP_SECONDS}
        self.assertEqual(self.queue.live_load([gate, ramped], {}, {}, self.sample(30.0, 20.0, 5.0)), {"ram": 20 + 5 + 30, "cpu": 30 + 20})
        undated = {k: v for k, v in gate.items() if k != "granted_cpu"}
        self.assertEqual(self.queue.live_load([undated], {}, {}, self.sample(30.0, 20.0, 0.0)), {"ram": 20 + 30, "cpu": 30 + 30})

    def test_a_settled_young_job_stops_reserving_its_ram_but_keeps_booking_its_cpu(self):
        gate = {**job(1, kind="g", status="active", granted=NOW - 60), "workdir": "/w", "cmd": "g",
                "footprint": {"ram": 40, "cpu": 30}, "granted_mem": 50, "granted_cpu": 20}
        settled = {**gate, "id": "j2", self.queue.SETTLED: True}
        self.assertEqual(self.queue.ramping_ram([gate], NOW, {}, {}, 50.0), 40)
        self.assertEqual(self.queue.ramping_ram([settled], NOW, {}, {}, 50.0), 0)
        self.assertEqual(self.queue.live_load([settled], {}, {}, self.sample(20.0, 50.0, 0.0)), {"ram": 50, "cpu": 50})

    def test_a_tree_settles_once_its_resident_peak_stood_for_the_settle_polls(self):
        settles, polls = self.queue.settles, self.queue.SETTLE_POLLS
        for peaks, away, expected in (
            ([5, 9] + [9] * polls, False, True),
            ([5, 9] + [8] * polls, False, True),
            ([5, 9] + [8] * (polls - 1) + [10], False, False),
            ([9] * polls, False, False),
            ([5, 9] + [9] * polls, True, False),
            ([0] * (polls + 2), False, False),
        ):
            with self.subTest(peaks=peaks, away=away):
                self.assertIs(settles(peaks, away), expected)

    def test_a_settled_tree_tells_a_peak_that_grew_and_none_once_a_daemon_holds_its_ram(self):
        queue, steady = self.queue, [5] * (self.queue.SETTLE_POLLS + 1)
        settled, away = {queue.SETTLED: True, queue.HELD_RAM: 2.5}, {queue.SETTLED: True, queue.HELD_RAM: None}
        with everywhere(queue, "host_ram", return_value=200):
            for peaks, handed, told, expected in (
                (steady[1:], False, {}, {}),
                (steady, True, {}, {}),
                (steady, False, {}, settled),
                ([*steady, 6], False, settled, settled),
                ([*steady, 20], False, settled, {**settled, queue.HELD_RAM: 10.0}),
                (steady, True, settled, away),
                ([*steady, 20], True, away, away),
            ):
                with self.subTest(peaks=peaks, handed=handed, told=told):
                    self.assertEqual(queue.holding_marks(peaks, handed, told), expected)

    def test_supervise_tells_what_a_steady_child_holds_and_what_it_holds_after_it_grew(self):
        marks = []
        child = subprocess.Popen(["sleep", "3"], start_new_session=True)
        with (everywhere(self.queue, "POLL_SECONDS", 0.2),
              everywhere(self.queue, "tree_memory", side_effect=itertools.chain([(5, False)] * 6, itertools.repeat((20, False)))),
              everywhere(self.queue, "host_ram", return_value=200),
              everywhere(self.queue, "measure", return_value={"free_gb": 1, "mem": 1, "cpu": 1}),
              mock.patch.object(self.queue.cores, "append"),
              everywhere(self.queue, "update", side_effect=lambda entry_id, **fields: marks.append((entry_id, fields)))):
            code, hung = self.queue.supervise({}, child, [], ("j1", [], Path("/nonexistent"), None))
        self.assertEqual((code, hung), (0, None))
        self.assertEqual(marks, [("j1", {self.queue.SETTLED: True, self.queue.HELD_RAM: held}) for held in (2.5, 10.0)])

    def test_two_holds_of_a_steady_50_mb_child_the_second_starts_within_two_polls_after_the_first_settles(self):
        queue = self.queue
        first = {**job(1, status="active", granted=time.time()), "cmd": "a", queue.GRANTED_MEM: 40.0, queue.GRANTED_CPU: 1.0}
        second = job(2, task="work/b")
        entries = [first, second]
        shares = {"j1": {"ram": 30, "cpu": 0}, "j2": {"ram": 30, "cpu": 0}}
        polls: list[tuple[bool, str | None]] = []

        def update(entry_id: str, **fields: object) -> None:
            for entry in entries:
                if entry["id"] == entry_id:
                    entry.update(fields)

        def measured(cfg: dict) -> dict:
            load = queue.live_load(entries, {}, {}, queue.Live(cpu=1.0, mem=40.0, admitted=0.0, now=time.time(), ramp=queue.RAMP_SECONDS))
            verdicts = self.decide([dict(entry) for entry in entries], footprints=shares, load=load)
            polls.append((bool(first.get(queue.SETTLED)), verdicts["j2"]))
            return {"free_gb": 100.0, "mem": 40.0, "cpu": 1.0}

        steady = "import time\nheld = bytearray(50 * 1024 * 1024)\nfor at in range(0, len(held), 4096):\n    held[at] = 1\ntime.sleep(4)\n"
        child = subprocess.Popen([sys.executable, "-c", steady], start_new_session=True)
        self.addCleanup(child.wait)
        with (everywhere(queue, "POLL_SECONDS", 0.2),
              everywhere(queue, "measure", side_effect=measured),
              everywhere(queue, "footprint", return_value={"ram": 30.0, "cpu": 0.0}),
              mock.patch.object(queue.cores, "append"),
              everywhere(queue, "update", side_effect=update)):
            code, _ = queue.supervise({}, child, [], ("j1", [], Path("/nonexistent"), None))
        self.assertEqual(code, 0)
        settled_at = next(index for index, (settled, _) in enumerate(polls) if settled)
        self.assertGreater(settled_at, queue.SETTLE_POLLS)
        self.assertTrue(all(verdict is not None and "RAM" in verdict for _, verdict in polls[:settled_at]), polls)
        started_at = next(index for index, (_, verdict) in enumerate(polls) if verdict is None)
        self.assertLessEqual(started_at - settled_at, 1, polls)

    def test_a_docker_member_keeps_the_ramp_share_reserved(self):
        polls = self.queue.SETTLE_POLLS
        self.assertTrue(self.queue.settles([5, 9] + [9] * polls, False))
        self.assertFalse(self.queue.settles([5, 9] + [9] * polls, True))

    def test_the_tree_usage_names_peak_rss_cpu_seconds_and_the_host_shares(self):
        tick = os.sysconf("SC_CLK_TCK")
        base = {"free_gb": 1.0, "mem": 1.0, "cpu": 1.0}
        polls = [base, {**base, "tree_rss": 100, "tree_ticks": 5 * tick, "tree_away": False}, {**base, "tree_rss": 50, "tree_ticks": 10 * tick, "tree_away": False}]
        self.assertEqual(self.queue.tree_usage(polls, 100.0, 1000, 10), {"tree_rss_max": 100, "tree_cpu_s": 10.0, "tree_ram": 10.0, "tree_cpu": 1.0})
        away = [*polls[:2], {**polls[2], "tree_away": True}]
        self.assertEqual(self.queue.tree_usage(away, 100.0, 1000, 10), {"tree_rss_max": 100, "tree_cpu_s": 10.0})
        self.assertEqual(self.queue.tree_usage([base], 100.0, 1000, 10), {})

    def backfill(self, since: float | None, minutes: float = 5.0) -> tuple[dict, dict]:
        running = job(0, status="active", granted=NOW - 60, minutes=30.0)
        head = job(1, need_gb=15, **({} if since is None else {self.queue.FITS_SINCE: since}))
        small = job(2, need_gb=2, minutes=minutes)
        footprints = {"j0": {"ram": 50, "cpu": 50}, "j1": {"ram": 5, "cpu": 60}, "j2": {"ram": 5, "cpu": 10}}
        verdicts, _, _ = self.run_pass([running, head, small], footprints=footprints, drain="j1", trace=(steps := {}))
        return verdicts, steps

    def test_a_short_job_backfills_past_a_head_short_of_cpu_within_its_bounded_wait(self):
        verdicts, steps = self.backfill(NOW - 60)
        self.assertEqual((verdicts["j1"] is None, verdicts["j2"]), (False, None))
        self.assertIn("backfills past j1: ends before it can fit", steps["j2"])

    def test_negative_control_a_job_that_only_leaves_the_head_s_ram_free_takes_no_cpu_the_head_lacks(self):
        self.assertEqual(self.backfill(NOW - 60, minutes=45.0)[0]["j2"], "drained for j1")

    def test_a_drain_head_short_only_of_cpu_starts_once_no_heavy_job_runs(self):
        lint, heavy, head = job(0, kind="test-nostack", status="active"), job(0, status="active"), job(1)
        rules = {"light": {"test-nostack"}, "slot_limits": {"test": 5, "test-nostack": 5}, "drain": "j1"}
        cpu = {"j0": {"ram": 5, "cpu": 50}, "j1": {"ram": 10, "cpu": 60}}
        ram = {"j0": {"ram": 50, "cpu": 0}, "j1": {"ram": 30, "cpu": 0}}
        self.assertIsNone(self.decide([lint, head], footprints=cpu, **rules)["j1"])
        for entries, footprints, drain in (([heavy, head], cpu, "j1"), ([lint, head], ram, "j1"), ([lint, head], cpu, None)):
            with self.subTest(heavy=entries[0]["kind"], footprints=footprints, drain=drain):
                self.assertIsNotNone(self.decide(entries, footprints=footprints, **{**rules, "drain": drain})["j1"])

    def test_once_the_head_waited_its_bound_or_without_a_first_fit_nothing_passes_it(self):
        for since in (NOW - self.queue.DRAIN_AFTER_SECONDS, None):
            with self.subTest(since=since):
                self.assertEqual(self.backfill(since)[0]["j2"], "drained for j1")

    def test_a_job_ending_before_the_running_one_backfills_past_a_head_short_of_ram(self):
        running = job(0, status="active", granted=NOW - 60, minutes=30.0)
        head = job(1, need_gb=15, **{self.queue.FITS_SINCE: NOW - 60})
        footprints = {"j0": {"ram": 50, "cpu": 0}, "j1": {"ram": 30, "cpu": 0}}
        for minutes, expected in ((5.0, None), (45.0, "drained for j1"), (None, "drained for j1")):
            with self.subTest(minutes=minutes):
                small = job(2, need_gb=2, minutes=minutes)
                verdicts, _, _ = self.run_pass([running, head, small], footprints={**footprints, "j2": {"ram": 10, "cpu": 0}}, drain="j1")
                self.assertEqual(verdicts["j2"], expected)
