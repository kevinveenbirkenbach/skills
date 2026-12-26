from __future__ import annotations

import argparse
import contextlib
import copy
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue.support import _load, everywhere

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-queue" / "scripts"
HOST = list(range(20))
BUDGET = list(range(17))
CFG = {"load_limits": {}, "slot_need_gb": {"quality-high": 15, "test": 15}, "budget_percent": {"ram": 10, "cpu": 20}}
THREADED = "import threading, time\nthreading.Thread(target=time.sleep, args=(30,), daemon=True).start()\ntime.sleep(30)\n"


def active(entry_id: str, kind: str, cores: list[int]) -> dict:
    return {"id": entry_id, "kind": kind, "status": "active", "cores": cores, "aliases": [f"skills: {kind}"]}


def record(field: str, value: int, scope: str, job: str | None = None) -> dict:
    return {"id": f"o-{field}-{scope}-{job}", "scope": scope, "repository": None, "job": job, "field": field, "value": value, "expires": None}


class TestSpan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.span = staticmethod(_load(SCRIPTS / "corespan.py").span)

    def test_a_quality_gate_defaults_to_12_to_16_and_an_unknown_kind_to_1_to_4(self):
        self.assertEqual([self.span("quality-high", None, (None, None), 17), self.span("unknown", None, (None, None), 17)], [(12, 16), (1, 4)])

    def test_a_floor_above_the_budget_clamps_to_it_so_no_job_waits_forever(self):
        self.assertEqual([self.span("quality-high", None, (None, None), 8), self.span("test", None, (30, None), 17)], [(8, 8), (17, 17)])

    def test_a_declared_cpus_caps_the_span_and_the_overrides_beat_both(self):
        self.assertEqual([self.span("test", 6, (None, None), 17), self.span("test", 6, (3, 10), 17)], [(1, 6), (3, 10)])

    def test_a_max_override_under_the_min_rises_to_the_min(self):
        self.assertEqual(self.span("test", None, (6, 2), 17), (6, 6))


class TestWidened(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.widened = staticmethod(_load(SCRIPTS / "corespan.py").widened)

    def test_a_running_gate_widens_into_every_free_budget_core_up_to_its_max(self):
        self.assertEqual(self.widened(list(range(12)), {12, 13}, 16, BUDGET, 0), [*range(12), 14, 15, 16])

    def test_the_widening_stops_at_the_max(self):
        self.assertEqual(self.widened(list(range(12)), set(), 14, BUDGET, 0), list(range(14)))

    def test_a_waiting_floor_keeps_its_free_cores(self):
        self.assertEqual(self.widened(list(range(12)), {12, 13}, 16, BUDGET, 2), [*range(12), 16])

    def test_negative_control_a_job_at_its_max_keeps_its_pin(self):
        self.assertEqual(self.widened(list(range(16)), set(), 16, BUDGET, 0), list(range(16)))


class TestQueueSpan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(SCRIPTS / "queue.py")

    def widen(self, entries: list[dict], records: list[dict]) -> tuple[list[int], dict, mock.Mock, mock.Mock]:
        data = {"entries": entries, "overrides": records}
        with everywhere(self.queue, "store", return_value=contextlib.nullcontext(data)) as locked, \
                everywhere(self.queue, "read_store", side_effect=lambda: copy.deepcopy(data)), \
                mock.patch.object(self.queue.standstill, "table", return_value={}), \
                mock.patch.object(self.queue.corespan, "retarget") as retarget:
            return self.queue.widen(CFG, "g", 999_999, HOST, list(entries[0]["cores"])), data, retarget, locked

    def test_the_tick_widens_a_running_gate_stores_its_cores_and_pins_its_tree(self):
        given, data, retarget, locked = self.widen([active("g", "quality-high", list(range(12))), active("t", "test", [12, 13])], [])
        self.assertEqual([given, data["entries"][0]["cores"], retarget.call_args.args, locked.call_count],
                         [[*range(12), 14, 15, 16]] * 2 + [([999_999], list(range(12)), [*range(12), 14, 15, 16]), 1])

    def test_a_job_override_of_the_max_bounds_the_widening(self):
        given, _, _, _ = self.widen([active("g", "quality-high", list(range(12)))], [record("cores_max", 13, "quality-high", "g")])
        self.assertEqual(given, list(range(13)))

    def test_a_job_at_its_max_leaves_queue_json_unwritten_and_heals_its_threads_to_the_stored_pin(self):
        given, _, retarget, locked = self.widen([active("g", "quality-high", list(range(16)))], [])
        self.assertEqual([given, retarget.call_args.args, locked.called], [list(range(16)), ([999_999], list(range(16)), list(range(16))), False])

    def waiting(self, reason: str) -> dict:
        return {"id": "w", "kind": "quality-high", "status": "waiting", "aliases": [], "reason": reason}

    def test_negative_control_a_gate_waiting_on_its_core_floor_keeps_its_min_free(self):
        given, data, _, locked = self.widen([active("g", "quality-high", list(range(12))), active("t", "test", [12, 13]), self.waiting(self.queue.corespan.floor_reason(12, 3, 17))], [])
        self.assertEqual([given, data["entries"][0]["cores"], locked.called], [list(range(12)), list(range(12)), False])

    def test_a_gate_waiting_on_ram_reserves_no_core_so_the_running_gate_widens(self):
        given, data, _, _ = self.widen([active("g", "quality-high", list(range(12))), active("t", "test", [12, 13]), self.waiting("would reach 95 % RAM > target 90 %")], [])
        self.assertEqual([given, data["entries"][0]["cores"]], [[*range(12), 14, 15, 16]] * 2)

    def test_an_entry_holding_cores_none_neither_raises_nor_holds_a_core(self):
        entries = [active("g", "quality-high", list(range(12))), {**active("old", "test", []), "cores": None}]
        self.assertEqual(self.widen(entries, [])[0], list(range(16)))

    def test_the_most_specific_cores_override_applies_job_then_subkind_then_kind(self):
        entry = {"id": "q-1", "kind": "quality-high", "subkind": "quality-high/iam", "aliases": []}
        layers = [record("cores_min", 4, "quality-high", "q-1"), record("cores_min", 6, "quality-high/iam"), record("cores_min", 8, "quality-high")]
        self.assertEqual([self.queue.core_span(layers[n:], entry, 17)[0] for n in range(4)], [4, 6, 8, 12])

    def override_records(self, **values: object) -> list[dict]:
        fields = {"slots": None, "ram": None, "cpu": None, "disk": None, "cores_min": None, "cores_max": None, **values}
        args = argparse.Namespace(scope="quality-high", repo=None, job=None, hours=24, permanent=False, **fields)
        return self.queue.override_records(CFG, args, [], 1000.0, "Operator")

    def test_overrides_set_stores_a_core_span_like_every_other_value(self):
        self.assertEqual([(r["field"], r["value"], r["scope"]) for r in self.override_records(cores_min=12, cores_max=18)], [("cores_min", 12, "quality-high"), ("cores_max", 18, "quality-high")])

    def test_negative_control_a_core_floor_of_0_is_refused(self):
        with contextlib.redirect_stderr(None), self.assertRaises(SystemExit):
            self.override_records(cores_min=0)

    def test_list_serves_the_default_span_the_override_and_the_granted_of_online_cores(self):
        kinds = self.queue.steered({}, [record("cores_max", 18, "quality-high")], CFG["load_limits"])
        entry = {**active("q-2", "quality-high", list(range(14))), "need_gb": 1}
        with mock.patch.object(self.queue.cores, "online", return_value=HOST):
            learning = self.queue.learning_of(CFG, entry, {}, kinds)
        self.assertEqual([learning["values"]["cores_min"]["effective"], learning["values"]["cores_max"]["learned"], learning["values"]["cores_max"]["effective"],
                          learning["values"]["cores_max"]["override"]["value"], learning["cores"]], [12, 16, 17, 18, {"granted": 14, "online": 20}])


@unittest.skipIf(not {0, 1, 2} <= os.sched_getaffinity(0), "cores 0 to 2 are needed for a pin, a narrower one and a widened one")
class TestRetarget(unittest.TestCase):
    def threads(self, pins: list[list[int]]) -> tuple[object, list[int]]:
        corespan = _load(SCRIPTS / "corespan.py")
        child = subprocess.Popen([sys.executable, "-c", THREADED])
        self.addCleanup(child.wait, 10)
        self.addCleanup(child.kill)
        deadline = time.monotonic() + 10
        while len(corespan.tasks(child.pid)) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        tids = sorted(corespan.tasks(child.pid))
        for tid, pin in zip(tids, pins, strict=True):
            os.sched_setaffinity(tid, pin)
        return corespan, [child.pid, *tids]

    def test_every_thread_on_the_job_s_pin_takes_the_widened_one(self):
        corespan, (pid, *tids) = self.threads([[0, 1], [0, 1]])
        self.assertEqual(corespan.retarget([pid], [0, 1], [0, 1, 2]), 2)
        self.assertEqual({tid: sorted(os.sched_getaffinity(tid)) for tid in tids}, {tid: [0, 1, 2] for tid in tids})

    def test_a_thread_a_member_pinned_narrower_keeps_its_own_pin(self):
        corespan, (pid, main, narrow) = self.threads([[0, 1], [1]])
        self.assertEqual(corespan.retarget([pid], [0, 1], [0, 1, 2]), 1)
        self.assertEqual([sorted(os.sched_getaffinity(main)), sorted(os.sched_getaffinity(narrow))], [[0, 1, 2], [1]])

    def test_a_thread_a_widen_left_wide_after_a_shrink_stored_the_narrower_pin_heals_on_the_next_tick(self):
        corespan, (pid, wide, narrow) = self.threads([[0, 1, 2], [1]])
        self.assertEqual(corespan.retarget([pid], [0, 1], [0, 1]), 1)
        self.assertEqual([sorted(os.sched_getaffinity(wide)), sorted(os.sched_getaffinity(narrow))], [[0, 1], [1]])

    def test_a_job_that_gave_back_every_core_runs_on_where_it_was_and_later_takes_the_whole_new_pin(self):
        corespan, (pid, *tids) = self.threads([[0, 1], [0, 1]])
        for previous, given, moved, runs_on in (([0, 1], [], 0, [0, 1]), ([], [0, 1, 2], 2, [0, 1, 2])):
            self.assertEqual(corespan.retarget([pid], previous, given), moved)
            self.assertEqual([sorted(os.sched_getaffinity(tid)) for tid in tids], [runs_on, runs_on])


if __name__ == "__main__":
    unittest.main()
