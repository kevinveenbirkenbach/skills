from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue.support import HOUR, NOW, QUEUE, Passes, _load, idle, job


class TestTrace(Passes, unittest.TestCase):
    def traced(self, entries: list[dict], **overrides: object) -> tuple[dict, dict]:
        trace: dict[str, list[str]] = {}
        verdicts = self.run_pass(entries, trace=trace, **overrides)[0]
        again: dict[str, list[str]] = {}
        self.run_pass(entries, trace=again, **overrides)
        self.assertEqual(again, trace)
        return verdicts, trace

    def test_r5_the_trace_names_the_order_and_the_fit_of_a_granted_entry(self):
        fit = "RAM 0 % + 0 %, CPU 0 % + 0 %, 1 GB of 100 GB fits"
        cases = {
            "hotfix first": ([job(1, hotfix="main-red")], {}, ["hotfix first", "rank 0", "arrival 1", "fifo order", fit]),
            "rank, never the time waited": ([job(1, task="work/c", enqueued=NOW - 2 * HOUR)], {}, ["rank 2", "arrival 1", "fifo order", fit]),
            "unranked with agent order": ([job(1, task="work/z")], {"agents": {"s1": 0}}, ["unranked", "agent order 0", "arrival 1", "fifo order", fit]),
            "lifo rule": ([job(1)], {"order": "lifo"}, ["rank 0", "arrival 1", "lifo order", fit]),
            "backfill": ([job(1, need_gb=95), job(2, task="work/b")], {},
                         ["rank 1", "arrival 2", "fifo order", "RAM 0 % + 0 %, CPU 0 % + 0 %, 1 GB of 100 GB fits", "backfilled past j1"]),
        }
        for name, (entries, overrides, steps) in cases.items():
            with self.subTest(name):
                verdicts, trace = self.traced(entries, **overrides)
                self.assertEqual((verdicts[entries[-1]["id"]], trace[entries[-1]["id"]]), (None, steps))

    def test_r5_the_trace_ends_in_the_rule_that_blocked_the_entry(self):
        load = "CPU 95 % busy reaches the limit 90 %"
        running = job(9, status="active", workdir="/r")
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"quality-high": 1, "iteration": 2, "test-nostack": 2, "test": 5}}
        greedy = {"j9": {"ram": 30, "cpu": 30}, "j1": {"ram": 40, "cpu": 40}, "j2": {"ram": 40, "cpu": 70}, "j3": {"ram": 0, "cpu": 5}}
        machine = [job(9, kind="iteration", status="active", workdir="/r"), job(1, kind="quality-high"), job(2, kind="iteration", task="work/b")]
        cases = {
            "line": ([job(9, kind="deploy", status="active", workdir="/r"), job(1, kind="deploy", workdir="/core"), job(2, task="work/b", workdir="/core")],
                     {}, "j2", "line /core behind j1"),
            "hotfix ahead that could start": ([job(9, kind="deploy", status="active", workdir="/r"), job(1, kind="deploy", hotfix="main-red"),
                                               job(2, task="work/b")], {}, "j2", "hotfix j1 blocked ahead"),
            "hotfix pressed": ([running, job(1, hotfix="main-red"), job(2, kind="test-nostack", task="work/b")],
                               {"loaded": {"j1": load}, **gates}, "j2", "hotfix j1 blocked ahead: load holds it"),
            "exclusive head": (machine, gates, "j2", "drained for j1: quality-high is exclusive"),
            "load head": ([running, job(1), job(2, task="work/b")], {"loaded": {"j1": load}, "drain": "j1"}, "j2",
                          "drained for j1: load holds it"),
            "takes what the head lacks": ([*machine[:2], job(2, kind="test-nostack", task="work/b")], {"footprints": greedy, **gates}, "j2",
                                          "reserved for j1: takes RAM and CPU"),
            "disk stage": ([job(1)], {"stage": "stop"}, "j1", "disk stage stop"),
            "memory stage": ([job(1)], {"memory": "stop"}, "j1", "memory stage stop"),
            "slot": ([job(1, kind="deploy", status="active"), job(2, kind="deploy", task="work/b")], {}, "j2", "all 1 deploy slots taken"),
            "alone": (machine, gates, "j1", "quality-high runs only beside test-nostack, but iteration runs"),
            "band": ([running, job(1)], {"footprints": {"j9": {"ram": 50, "cpu": 0}, "j1": {"ram": 30, "cpu": 0}}}, "j1",
                     "would reach 80 % RAM > 75 %"),
            "floor": ([job(1, need_gb=95)], {}, "j1", "95 GB would cut into the 10 GB floor"),
            "load": ([job(1)], {"loaded": {"j1": load}}, "j1", load),
        }
        for name, (entries, overrides, target, step) in cases.items():
            with self.subTest(name):
                verdicts, trace = self.traced(entries, **overrides)
                self.assertIsNotNone(verdicts[target])
                self.assertEqual(trace[target][-1], step)

    def test_r5_the_trace_marks_the_drain_head_a_head_a_light_job_takes_nothing_from_and_a_silent_entry(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"quality-high": 1, "iteration": 2, "test-nostack": 2}}
        machine = [job(9, kind="iteration", status="active", workdir="/r"), job(1, kind="quality-high"), job(2, kind="test-nostack", task="work/b")]
        _, trace = self.traced(machine, drain="j1", **gates)
        self.assertEqual(trace["j1"][-2:], ["drain head", "quality-high runs only beside test-nostack, but iteration runs"])
        self.assertEqual(trace["j2"][-3:], ["takes nothing j1 lacks", "RAM 0 % + 0 %, CPU 0 % + 0 %, 1 GB of 99 GB fits", "backfilled past j1"])
        verdicts, trace = self.traced([job(1, polled=NOW - 600)])
        self.assertEqual(trace["j1"], [verdicts["j1"]])

    def test_r6_a_light_job_passes_an_older_job_of_its_worktree_only_while_that_one_waits_for_the_machine(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"quality-high": 1, "iteration": 2, "test-nostack": 2}}
        gate = job(9, kind="quality-high", status="active", workdir="/r")
        heavy, light = job(1, kind="iteration", workdir="/core"), job(2, kind="test-nostack", task="work/b", workdir="/core")
        verdicts, trace = self.traced([gate, heavy, light], **gates)
        self.assertEqual(verdicts, {"j1": "quality-high runs only beside test-nostack", "j2": None})
        self.assertIn("passes j1: it waits for the machine", trace["j2"])
        self.assertEqual(self.decide([{**light, "status": "active"}, heavy], **gates), {"j1": "waits in line behind j2"})
        stacked = [gate, job(8, kind="iteration", status="active", claims=["/x", "stack:core"]),
                   {**heavy, "claims": ["/core", "stack:core"]}, {**light, "claims": ["/core"]}]
        self.assertEqual(self.decide(stacked, **gates)["j2"], "waits in line behind j1")
        self.assertEqual(self.decide([gate, {**heavy, "hotfix": "main-red"}, light], **gates)["j2"], "waits in line behind j1")

    def test_r6_beside_a_head_waiting_for_an_exclusive_job_only_light_jobs_count(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"quality-high": 1, "gui-dind": 1, "test-nostack": 2}}
        gate, head = job(9, kind="quality-high", status="active", workdir="/r"), job(1, kind="gui-dind")
        light = job(2, kind="test-nostack", task="work/b")
        shares = {"j9": {"ram": 40.6, "cpu": 59.8}, "j1": {"ram": 20.7, "cpu": 63.6}, "j2": {"ram": 7.2, "cpu": 9.8}}
        verdicts, trace = self.traced([gate, head, light], footprints=shares, drain="j1", **gates)
        self.assertEqual(verdicts["j2"], None)
        self.assertIn("takes nothing j1 lacks", trace["j2"])
        greedy = shares | {"j2": {"ram": 7.2, "cpu": 40.0}}
        self.assertEqual(self.decide([gate, head, light], footprints=greedy, drain="j1", **gates)["j2"], "reserved for j1")

    def test_r7_a_hotfix_never_waits_in_line_behind_an_older_waiting_entry_that_is_no_hotfix(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"},
                 "slot_limits": {"quality-high": 1, "iteration": 3, "test-nostack": 1}}
        filled = job(9, id="A", kind="test-nostack", status="active", workdir="/a")
        older = job(1, id="L", kind="test-nostack", workdir="/main", enqueued=NOW - 20, name="Main")
        hotfix = job(2, id="H", kind="quality-high", workdir="/main", enqueued=NOW - 10, name="Main", hotfix="main-red")
        self.assertEqual(self.decide([filled, older, hotfix], **gates), {"H": None, "L": "waits in line behind H"})
        gate = job(8, id="Q", kind="quality-high", status="active", workdir="/other")
        main = {**older, "id": "X", "kind": "quality-high"}
        other = job(3, id="I", kind="iteration", task="work/b", workdir="/b", enqueued=NOW)
        verdicts, trace = self.traced([gate, main, hotfix, other], **gates)
        self.assertEqual(verdicts, {"H": "all 1 quality-high slots taken", "X": "waits behind hotfix H", "I": "waits behind hotfix H"})
        self.assertEqual(trace["H"][0], "hotfix first")
        self.assertEqual(self.decide([main, hotfix, other], **gates), {
            "H": None, "X": "waits in line behind H", "I": "quality-high runs only beside test-nostack",
        })

    def test_r7_a_drain_head_keeps_its_slot_and_its_line_delays_it_by_one_light_run_at_most(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"iteration": 3, "test-nostack": 4}}
        busy = [job(7, id="Ib", kind="iteration", status="active", workdir="/b"), job(8, id="Ic", kind="iteration", status="active", workdir="/c")]
        head = job(1, id="H", kind="iteration", workdir="/h", enqueued=NOW - 5000)
        rival = job(2, id="I2", kind="iteration", workdir="/v", enqueued=NOW - 4000)
        running = job(9, id="L1", kind="test-nostack", status="active", workdir="/h")
        verdicts, trace = self.traced([*busy, running, head, rival], drain="H", **gates)
        self.assertEqual(verdicts, {"H": "waits in line behind L1", "I2": "reserved for H"})
        self.assertEqual(trace["I2"][-1], "reserved for H: takes its iteration slot")
        later = job(3, id="L2", kind="test-nostack", workdir="/h", enqueued=NOW - 100)
        elsewhere = job(4, id="L3", kind="test-nostack", workdir="/z", enqueued=NOW - 50)
        verdicts, trace = self.traced([*busy, {**rival, "status": "active"}, head, later, elsewhere], drain="H", **gates)
        self.assertEqual(verdicts, {"H": "all 3 iteration slots taken", "L2": None, "L3": None})
        self.assertEqual(trace["L2"][-4:-2], ["passes H: it waits for the machine", "takes nothing H lacks"])
        self.assertIn("takes nothing H lacks", trace["L3"])
        next_one = job(5, id="L4", kind="test-nostack", workdir="/h", enqueued=NOW - 20)
        third = job(6, id="I3", kind="iteration", workdir="/w", enqueued=NOW - 10)
        freed = [busy[0], {**rival, "status": "active"}, {**later, "status": "active"}, head, next_one, third]
        self.assertEqual(self.decide(freed, drain="H", **gates), {"H": "waits in line behind L2", "L4": "waits in line behind L2", "I3": "reserved for H"})
        self.assertEqual(self.decide([busy[0], {**rival, "status": "active"}, head, next_one, third], drain="H", **gates),
                         {"H": None, "L4": "waits in line behind H", "I3": "all 3 iteration slots taken"})

    def test_a_drain_head_whose_line_holder_only_waits_reserves_nothing(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"iteration": 3, "test-nostack": 4}}
        busy = [job(7, id="Ib", kind="iteration", status="active", workdir="/b"), job(8, id="Ic", kind="iteration", status="active", workdir="/c")]
        lights = [job(10 + n, id=f"F{n}", kind="test-nostack", status="active", workdir=f"/f{n}") for n in range(4)]
        holder = job(1, id="W", kind="test-nostack", workdir="/h", enqueued=NOW - 6000)
        head = job(2, id="H", kind="iteration", workdir="/h", enqueued=NOW - 5000)
        rival = job(3, id="I2", kind="iteration", workdir="/v", enqueued=NOW - 4000)
        verdicts = self.decide([*busy, *lights, holder, head, rival], drain="H", **gates)
        self.assertEqual((verdicts["W"], verdicts["H"]), ("all 4 test-nostack slots taken", "waits in line behind W"))
        self.assertIsNone(verdicts["I2"])

    def test_r7_a_granted_entry_owns_its_line_for_the_rest_of_the_pass(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"quality-high": 1, "test-nostack": 4}}
        gate = job(9, id="Q", kind="quality-high", status="active", workdir="/other")
        waiting = job(1, id="M", kind="quality-high", workdir="/x", enqueued=NOW - 30)
        first, second = (job(n, id=f"L{n - 1}", kind="test-nostack", workdir="/x", enqueued=NOW - 30 + n) for n in (2, 3))
        verdicts, trace = self.traced([gate, waiting, first, second], **gates)
        self.assertEqual(verdicts, {"M": "all 1 quality-high slots taken", "L1": None, "L2": "waits in line behind L1"})
        self.assertEqual(trace["L2"][-1], "line /x behind L1")

    def test_r8_a_main_job_whose_line_runs_or_waits_for_the_machine_reserves_against_younger_lines(self):
        gates = {"exclusive": {"quality-high", "test"}, "light": {"test-nostack"},
                 "slot_limits": {"quality-high": 1, "test": 1, "iteration": 2, "test-nostack": 4}}
        filled = [job(10 + n, id=f"F{n}", kind="test-nostack", status="active", workdir=f"/f{n}") for n in range(4)]
        light = job(1, id="L", kind="test-nostack", workdir="/main", enqueued=NOW - 30, name="Main")
        gate = job(2, id="X", kind="quality-high", workdir="/main", enqueued=NOW - 20, name="Main")
        rival = job(3, id="T", kind="test", task="work/b", workdir="/t", enqueued=NOW - 10)
        verdicts, trace = self.traced([*filled, light, gate, rival], **gates)
        self.assertEqual(verdicts, {"L": "all 4 test-nostack slots taken", "X": "waits in line behind L", "T": "reserved for X"})
        self.assertEqual(trace["T"][-1], "reserved for X: quality-high is exclusive")
        self.assertEqual(self.decide([*filled[:3], {**light, "status": "active"}, gate, rival], **gates)["T"], "reserved for X")
        self.assertEqual(self.decide([*filled, light, {**gate, "name": "s1"}, rival], **gates)["T"], None)
        running = job(4, id="R", kind="iteration", status="active", workdir="/w")
        deploy, other = job(5, id="D", kind="iteration", workdir="/w", name="Main"), job(6, id="E", kind="iteration", task="work/b", workdir="/e")
        small = job(7, id="S", kind="test-nostack", task="work/c", workdir="/s")
        verdicts, trace = self.traced([running, deploy, other, small], **gates)
        self.assertEqual(verdicts, {"D": "waits in line behind R", "E": "reserved for D", "S": None})
        self.assertEqual(trace["E"][-1], "reserved for D: takes its iteration slot")
        chained = [job(4, id="Z", kind="iteration", status="active", claims=["/z"]), job(5, id="Y", kind="iteration", claims=["/z", "/main"], enqueued=NOW - 600),
                   {**gate, "claims": ["/main"]}, {**other, "id": "T"}]
        self.assertEqual(self.decide(chained, **gates), {"Y": "waits in line behind Z", "X": "waits in line behind Y", "T": None})

    def test_r10_a_job_passes_a_holder_of_its_line_that_can_never_start_and_takes_its_place(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"},
                 "slot_limits": {"quality-high": 1, "iteration": 2, "gui-dind": 1, "swarm": 0}}
        holder = job(1, id="O", kind="swarm", workdir="/main", enqueued=NOW - 30, name="Main")
        gate = job(2, id="X", kind="quality-high", workdir="/main", enqueued=NOW - 20, name="Main")
        others = [job(3, id="I", kind="iteration", task="work/b", workdir="/b"), job(4, id="G", kind="gui-dind", task="work/c", workdir="/c")]
        verdicts, trace = self.traced([holder, gate, *others], **gates)
        beside = "quality-high runs only beside test-nostack"
        self.assertEqual(verdicts, {"O": "all 0 swarm slots taken", "X": None, "I": beside, "G": beside})
        self.assertIn("passes O: O can never start, 0 swarm slots", trace["X"])
        running, later = job(9, id="Q", kind="quality-high", status="active", workdir="/q"), job(5, id="Y", kind="iteration", workdir="/main")
        self.assertEqual(self.decide([running, holder, gate, later], **gates),
                         {"O": "all 0 swarm slots taken", "X": "all 1 quality-high slots taken", "Y": "waits in line behind X"})
        huge = {**holder, "kind": "iteration", "need_gb": 200}
        verdicts, trace = self.traced([huge, gate], **gates)
        self.assertEqual(verdicts["X"], None)
        self.assertIn("passes O: O can never start, 200 GB would cut into the 10 GB floor", trace["X"])

    def test_r11_a_hotfix_that_can_never_start_holds_no_one_back_and_heads_nothing(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"},
                 "slot_limits": {"swarm": 0, "iteration": 2, "gui-dind": 1, "test-nostack": 2, "quality-high": 1}}
        doomed = job(1, id="H", kind="swarm", workdir="/main", hotfix="main-red", name="Main", enqueued=NOW - 30)
        others = [job(2, id="I", kind="iteration", task="work/b", workdir="/b"), job(3, id="G", kind="gui-dind", task="work/c", workdir="/c"),
                  job(4, id="L", kind="test-nostack", task="work/c", workdir="/d")]
        self.assertEqual(self.decide([doomed, *others], **gates), {"H": "all 0 swarm slots taken", "I": None, "G": None, "L": None})
        gate, able = job(9, id="Q", kind="quality-high", status="active", workdir="/q"), job(5, id="H2", kind="quality-high", workdir="/h2",
                                                                                              hotfix="main-red", enqueued=NOW - 20)
        self.assertEqual(self.decide([gate, doomed, able, others[0]], **gates),
                         {"H": "all 0 swarm slots taken", "H2": "all 1 quality-high slots taken", "I": "waits behind hotfix H2"})

    def test_r11_a_holder_that_could_not_start_regains_its_place_once_it_can(self):
        gates = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"quality-high": 1, "iteration": 2, "swarm": 0}}
        line = [job(1, id="O", kind="swarm", workdir="/main", enqueued=NOW - 30), job(2, id="X", kind="quality-high", workdir="/main", enqueued=NOW - 20),
                job(3, id="Y", kind="iteration", workdir="/main", enqueued=NOW - 10)]
        self.assertEqual(self.decide(line, **gates), {"O": "all 0 swarm slots taken", "X": None, "Y": "waits in line behind X"})
        back = {**gates, "slot_limits": {**gates["slot_limits"], "swarm": 1}}
        self.assertEqual(self.decide(line, **back), {"O": None, "X": "waits in line behind O", "Y": "waits in line behind O"})

    def test_r7_the_stack_comes_from_the_env_then_the_compose_name_then_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {
                "a/compose.yml": "name: security-check-inspect\nservices: {}\n",
                "b/compose.yaml": 'name: "security-check-inspect"  # shared\nservices:\n  web:\n    name: other\n',
                "c/compose.yml": "name: security-check-inspect\n", "c/.env": "COMPOSE_PROJECT_NAME=own\n",
                "d/docker-compose.yml": "services:\n  name: nested\n",
            }
            for name, text in files.items():
                Path(tmp, name).parent.mkdir(exist_ok=True)
                Path(tmp, name).write_text(text, encoding="utf-8")
            stacks = {name: self.queue.claims_of(str(Path(tmp, name)))[1:] for name in "abcd"}
        self.assertEqual(stacks, {"a": ["stack:security-check-inspect"], "b": ["stack:security-check-inspect"], "c": ["stack:own"], "d": ["stack:d"]})


class TestNiced(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def test_a_held_command_runs_behind_nice_and_idle_ionice_and_keeps_its_argv(self):
        with mock.patch.object(self.queue.shutil, "which", return_value="/usr/bin/ionice"):
            self.assertEqual(self.queue.niced(["make", "test"], 1), ["nice", "-n", "10", "ionice", "-c3", "make", "test"])
            self.assertEqual(self.queue.niced(["make", "test"], 0), ["make", "test"])
        with mock.patch.object(self.queue.shutil, "which", return_value=None):
            self.assertEqual(self.queue.niced(["make", "test"], 1), ["nice", "-n", "10", "make", "test"])


class TestEscalation(Passes, unittest.TestCase):
    def climb(self, stall: dict, grant: float, minutes: list[float], **flags: bool) -> tuple[dict, list]:
        steps = []
        for minute in minutes:
            stall, step = self.queue.escalate(json.loads(json.dumps(stall)), grant, grant, flags.get("hotfix", False),
                                              grant + minute * 60)
            steps.append(step)
        return stall, steps

    def test_each_step_fires_once_at_its_threshold_and_the_state_survives_a_restart(self):
        minutes = [29, 30, 31, 59, 60, 119, 120, 239, 240, 24 * 60 - 1, 24 * 60, 48 * 60]
        stall, steps = self.climb({}, NOW, minutes)
        self.assertEqual(steps, [None, "post", None, None, "call", None, "security", None, "pan-pan", None, "mayday", None])
        self.assertEqual(stall["fired"], ["post", "call", "security", "pan-pan", "mayday"])
        self.assertEqual([threshold for threshold, _, _ in self.queue.ESCALATION], [30, 60, 120, 240, 24 * 60])

    def test_a_new_grant_resets_the_stall_and_a_late_first_look_fires_only_the_highest_due_step(self):
        stall, _ = self.climb({}, NOW, [30])
        stall, steps = self.climb(stall, NOW + 3600, [29, 30])
        self.assertEqual((steps, stall["fired"]), ([None, "post"], ["post"]))
        stall, step = self.queue.escalate({}, NOW, NOW, False, NOW + 5 * HOUR)
        self.assertEqual((step, stall["fired"]), ("pan-pan", ["post", "call", "security", "pan-pan"]))
        self.assertIsNone(self.queue.escalate({}, NOW, NOW + HOUR, False, NOW + HOUR + 29 * 60)[1])

    def test_the_clock_stands_still_while_a_hotfix_runs_ahead_of_the_head(self):
        stall, steps = self.climb({}, NOW, [20, 50], hotfix=True)
        self.assertEqual(steps, [None, None])
        stall, steps = self.climb(stall, NOW, [79, 80])
        self.assertEqual(steps, [None, "post"])

    def test_r3_p3_a_restart_at_50_min_keeps_the_clock_and_an_idle_queue_restarts_it(self):
        data, fired = {"entries": [], "granted_at": NOW}, {}
        for minute in range(130):
            head = job(1 if minute < 50 else 2, kind="deploy", enqueued=NOW if minute < 50 else NOW + 50 * 60)
            data["entries"] = [head]
            sends, _, _ = self.queue.stalled(data, [head], {head["id"]: "all 1 deploy slots taken"}, self.queue.DiskState(15.0, 100.0, idle, NOW + minute * 60))
            fired.update((label, minute) for label, _ in sends)
        self.assertEqual(fired, {"escalated post": 30, "escalated call": 60, "escalated security": 120})
        late = job(3, kind="deploy", enqueued=NOW + 10 * HOUR)
        data["entries"] = [late]
        self.assertEqual(self.queue.stalled(data, [late], {"j3": "all 1 deploy slots taken"}, self.queue.DiskState(15.0, 100.0, idle, NOW + 10 * HOUR + 60))[0], [])

    def test_r4_a_head_that_never_fits_gets_one_cleanup_and_one_notice_whatever_starts_beside_it(self):
        head = job(1, kind="test", need_gb=60, enqueued=NOW - 600)
        data, now, cleanups, notices = {"entries": [head], "granted_at": NOW - 600}, NOW, 0, []
        for cycle in range(3):
            for _ in range(3):
                sends, clean, _ = self.queue.stalled(data, [head], {"j1": self.queue.Disk("60 GB would cut into the 15 GB floor")},
                                                     self.queue.DiskState(15.0, 40.0, idle, now))
                cleanups += clean
                notices += [label for label, _ in sends if label.startswith("noticed")]
                now += 20
            data["granted_at"] = now
            data.pop("stall", None)
            now += 20
        self.assertEqual((cleanups, notices), (1, ["noticed that the head cannot fit"]))
        other = job(2, kind="test", need_gb=60)
        self.assertTrue(self.queue.stalled(data, [other], {"j2": self.queue.Disk("60 GB would cut into the 15 GB floor")},
                                           self.queue.DiskState(15.0, 40.0, idle, now))[1])

    def test_a_head_that_waits_for_disk_running_jobs_booked_starts_no_cleanup_and_one_the_floor_holds_does(self):
        running = job(1, kind="deploy", status="active", need_gb=50, granted=NOW)
        for need, reason, clean in ((45, "45 GB fit once running jobs give back 50 GB of 100 GB free", False), (95, "95 GB would cut into the 10 GB floor", True)):
            with self.subTest(need=need):
                head = job(2, task="work/b", workdir="/b", need_gb=need)
                verdicts, _, _ = self.run_pass([running, head])
                self.assertEqual(verdicts, {"j2": reason})
                self.assertEqual(self.queue.stalled({"entries": [running, head], "granted_at": NOW}, [head], verdicts, self.queue.DiskState(10.0, 100.0, idle, NOW))[:2], ([], clean))

    def test_the_cleanup_runs_once_per_head_when_disk_alone_blocks_it(self):
        state, clean = self.queue.cleanup_due({}, "j1", True, NOW)
        again = self.queue.cleanup_due(state, "j1", True, NOW + 60)
        fresh = self.queue.cleanup_due(again[0], "j2", True, NOW + 180)
        self.assertEqual((clean, again[1], fresh[1], state["cleaned_at"]), (True, False, True, NOW))
        self.assertFalse(self.queue.cleanup_due({}, "j1", False, NOW)[1])

    def test_stalled_reads_the_store_names_the_head_and_skips_a_hotfix_ahead(self):
        head = job(1926, kind="gui-dind", need_gb=65, enqueued=NOW - 40 * 60)
        verdicts = {"j1926": self.queue.Disk("65 GB would cut into the 15 GB floor"), "j2": "all 1 test slots taken"}
        order = [head, job(2)]
        data = {"entries": [head, job(2)], "granted_at": NOW - 31 * 60}
        text = "kvb-org-queue: no grant for 30 min; head j1926 (gui-dind, work/a) waits: 65 GB would cut into the 15 GB floor"
        notice = ("noticed that the head cannot fit", ["post", (
            f"kvb-org-queue: head j1926 needs 65 GB, max reachable 32 GB after cleanup ({verdicts['j1926']}); operator cleanup needed"
        ), "--to", "Main"])
        self.assertEqual(self.queue.stalled(data, order, verdicts, self.queue.DiskState(15.0, 47.0, idle, NOW)),
                         ([("escalated post", ["post", text, "--to", "Main"])], True, None))
        self.assertEqual(self.queue.stalled(data, order, verdicts, self.queue.DiskState(15.0, 47.0, idle, NOW + 60)),
                         ([notice], False, "low-risk cleanup ended without a report"))
        self.assertEqual(self.queue.stalled(data, order, verdicts, self.queue.DiskState(15.0, 47.0, idle, NOW + 120)), ([], False, None))
        hotfix = {"entries": [head, job(3, status="active", hotfix="main-red", granted=NOW - 9 * HOUR)], "granted_at": NOW - 9 * HOUR}
        roomy = self.queue.DiskState(15.0, 100.0, idle, NOW)
        self.assertEqual(self.queue.stalled(hotfix, order, verdicts, roomy)[0], [])
        self.assertEqual(self.queue.stalled({"entries": []}, order, {**verdicts, "j2": None}, roomy), ([], True, None))
        self.assertEqual(self.queue.stalled({"entries": []}, order, {**verdicts, "j1926": None}, roomy), ([], False, None))

    def test_r2_a_head_that_cannot_fit_after_the_cleanup_gets_one_notice_per_head(self):
        head = job(1926, kind="gui-dind", need_gb=65, enqueued=NOW - 5 * 60)
        floored = self.queue.Disk("65 GB would cut into the 15 GB floor")
        order, data = [head], {"entries": [head], "granted_at": NOW - 60}
        report = "RESOURCE CLEANUP: freed 1.0 GB (0.0 GB caches), / now 47.0 GB free; 3 commands ok."
        notice = ("noticed that the head cannot fit", [
            "post", f"kvb-org-queue: head j1926 needs 65 GB, max reachable 32 GB after cleanup ({floored}); operator cleanup needed",
            "--to", "Main",
        ])

        def poll(at: float, cleaning: bool, reason: str = floored) -> tuple:
            return self.queue.stalled(
                data, order, {"j1926": reason}, self.queue.DiskState(15.0, 47.0, lambda: (cleaning, [(NOW - 600, "older"), (at - 10, report)]), at)
            )

        self.assertEqual(poll(NOW, False), ([], True, None))
        self.assertEqual(poll(NOW + 20, True), ([], False, None))
        self.assertEqual(poll(NOW + 40, False), ([notice], False, f"low-risk cleanup: {report}"))
        self.assertEqual(poll(NOW + 60, False), ([], False, None))
        data["granted_at"] = NOW + 100
        self.assertEqual([poll(NOW + 200, False), poll(NOW + 220, False)], [([], False, None)] * 2)
        data.pop("cleanup")
        self.assertEqual(poll(NOW + 400, False), ([], True, None))
        self.assertEqual(poll(NOW + 420, False, "all 1 gui-dind slots taken"), ([], False, f"low-risk cleanup: {report}"))

    def test_r2_a_cleanup_that_fails_in_the_sandbox_is_logged_once_and_the_queue_keeps_polling(self):
        failed = "RESOURCE CLEANUP: freed 0.0 GB (0.0 GB caches), / now 47.0 GB free; 0 commands ok, failed: exit 1: docker image prune"
        stall, clean = self.queue.cleanup_due({}, "j1", True, NOW)
        lines = []
        for _ in range(3):
            stall, log, _ = self.queue.settle(stall, lambda: (False, [(NOW + 5, failed)]), False)
            lines.append(log)
        self.assertEqual((clean, lines), (True, [f"low-risk cleanup: {failed}", None, None]))
        refused = mock.Mock(side_effect=PermissionError(13, "Permission denied"))
        stall, _ = self.queue.cleanup_due({}, "j1", True, NOW)
        with mock.patch.object(self.queue.watch, "spawn_cleanup", refused):
            stall, started = self.queue.cleaned(stall)
        self.assertEqual(started, "low-risk cleanup did not start: [Errno 13] Permission denied")
        stall, log, notice = self.queue.settle(stall, idle, True)
        self.assertEqual((log, notice, self.queue.settle(stall, idle, True)[1:]), (None, True, (None, False)))
        stamp = 1_800_000_005 * 10**9
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with mock.patch.object(self.queue.watch, "ROOT", root), mock.patch.object(self.queue.watch, "ALERTS", root / "alerts.jsonl"):
                self.assertEqual(self.queue.cleanup_outcome(NOW), (False, []))
                (root / "alerts.jsonl").write_text("\n".join([
                    json.dumps({"id": stamp, "stage": "cleanup", "text": failed}), "{broken",
                    json.dumps({"id": 7, "stage": "stop", "text": "RESOURCE STOP"}),
                ]) + "\n", encoding="utf-8")
                (root / "cleanup.lock").mkdir()
                now = time.time()
                self.assertEqual(self.queue.cleanup_outcome(now), (True, []))
                self.assertEqual(self.queue.cleanup_outcome(now + 3600), (False, [(stamp / 1e9, failed)]))

    def test_act_starts_the_cleanup_and_sends_each_step_with_the_radio_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = Path(tmp, "argv.json")
            fake = Path(tmp, "radio.py")
            fake.write_text(f"import json, sys\njson.dump(sys.argv[1:], open({str(seen)!r}, 'w'))\n", encoding="utf-8")
            spawn = mock.Mock()
            with mock.patch.object(self.queue.parts["escalation"], "RADIO", fake), mock.patch.object(self.queue.watch, "spawn_cleanup", spawn), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                stall, started = self.queue.cleaned({"settled": False})
                self.queue.act([("escalated call", self.queue.radio_words("call", "head waits"))], ["low-risk cleanup: x", started], "s1")
                self.queue.act([], [], "s1")
            self.assertEqual(json.loads(seen.read_text(encoding="utf-8")), ["send", "call", "head waits", "--to", "Main", "--session", "s1"])
            spawn.assert_called_once_with("--full")
            self.assertEqual(stall, {"settled": False})
            self.assertEqual(err.getvalue(), (
                "queue: low-risk cleanup: x\nqueue: disk alone blocks the head; low-risk cleanup started\nqueue: escalated call\n"
            ))

    def council_env(self, tmp: str) -> tuple[Path, dict[str, str]]:
        root = Path(tmp).resolve() / "council"
        return root, {"PATH": os.environ["PATH"], "HOME": tmp, "AGENTS_COUNCIL_ROOT": str(root),
                      "AGENTS_COUNCIL_CONFIG": str(Path(tmp, "none.json")), "KVB_QUEUE_SYS": str(Path(tmp, "no-sys"))}

    def test_every_step_is_a_command_the_installed_radio_accepts_and_its_mayday_sets_no_silence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, env = self.council_env(tmp)
            with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stderr(io.StringIO()) as err:
                for _, step, _ in self.queue.ESCALATION:
                    self.queue.act([(f"escalated {step}", self.queue.radio_words(step, f"kvb-org-queue: stall {step}"))], [], "s1")
            rows = [json.loads(line) for line in (root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
            silent = (root / "radio-silence.json").exists()
        self.assertEqual(err.getvalue().splitlines(), [f"queue: escalated {step}" for _, step, _ in self.queue.ESCALATION])
        self.assertEqual([(row["class"], row["to"], row["text"]) for row in rows], [
            ("post", ["Main"], "kvb-org-queue: stall post"), ("call", ["Main"], "kvb-org-queue: stall call"),
            ("security", [], "kvb-org-queue: stall security"), ("pan-pan", [], "kvb-org-queue: stall pan-pan"),
            ("mayday", [], "kvb-org-queue: stall mayday"),
        ])
        self.assertFalse(silent)

    def test_r3_p2_a_mayday_never_replaces_the_silence_of_another_sender_and_any_silence_stops_grants(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, env = self.council_env(tmp)
            root.mkdir()
            silence, now = root / "radio-silence.json", time.time()
            spoof = {"since": now, "until": now + HOUR, "by": "Operator", "text": "kvb-org-queue: no grant for 1440 min"}
            silence.write_text(json.dumps(spoof), encoding="utf-8")

            def send(*words: str) -> int:
                return subprocess.run(
                    [sys.executable, str(self.queue.RADIO), "send", *words, "--session", "s2"], env=env,
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False,
                ).returncode

            codes = [send("mayday", "disk full"), send("mayday", "disk full", "--no-silence"),
                     send("call", "x", "--to", "Main", "--no-silence")]
            kept = json.loads(silence.read_text(encoding="utf-8"))
            with mock.patch.object(self.queue.watch, "ROOT", root), mock.patch.object(self.queue.parts["decision"], "SILENCE", silence):
                stops = self.queue.silenced(now)
            silence.unlink()
            quiet = [send("mayday", "disk full", "--no-silence"), silence.exists()]
            send("mayday", "disk full")
            own = json.loads(silence.read_text(encoding="utf-8"))
        self.assertEqual((codes, kept, stops, quiet), ([0, 0, 2], spoof, True, [0, False]))
        self.assertEqual((own["text"], own["by"] != "Operator", own["until"] - own["since"]), ("disk full", True, 7200))
