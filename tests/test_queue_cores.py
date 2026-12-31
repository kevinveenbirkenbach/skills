from __future__ import annotations

import argparse
import contextlib
import importlib.util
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

from kvb_org_queue.support import everywhere
from stubs import free_memory

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-queue" / "scripts"
CORES = SCRIPTS / "cores.py"
QUEUE = SCRIPTS / "queue.py"
ONLINE = list(range(20))
BUDGET = 17
BUSY = "import time\nend = time.time() + 0.6\nwhile time.time() < end:\n    pass\n"
AFFINITY = "import os; print(sorted(os.sched_getaffinity(0)))"
SAMPLE = {"free_gb": 50.0, "mem": 20.0, "cpu": 10.0}
PROBE = (
    "import json, os; print(json.dumps([os.environ.get(name) for name in"
    " ('INFINITO_WORKER_CPU', 'PYTEST_XDIST_AUTO_NUM_WORKERS', 'KVB_QUEUE_JOB')] + [len(os.sched_getaffinity(0))]))"
)
OPEN_MEMORY = {"available": -1, "swap_free": -1, "psi_some": 1000, "psi_full": 1000, "swap_out_mb_min": 1e9, "container_swap_gb": 1e9}


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"{path.stem}_cores_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def active(entry_id: str, cores: list[int]) -> dict:
    return {"id": entry_id, "status": "active", "cores": cores}


class TestAllot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cores = _load(CORES)

    def test_a_grant_takes_the_lowest_budget_cores_no_active_job_holds(self):
        entries = [active("a", [0, 1, 2]), active("b", [3]), {"id": "me", "status": "waiting"}]
        self.assertEqual(self.cores.allot(entries, "me", self.cores.Ask(1, 4, False, 0), ONLINE, BUDGET), [4, 5, 6, 7])

    def test_the_budget_ends_at_85_percent_of_the_cores_so_the_last_cores_stay_free(self):
        entries = [active("gate", list(range(15)))]
        self.assertEqual(self.cores.allot(entries, "me", self.cores.Ask(1, 8, False, 0), ONLINE, BUDGET), [15, 16])

    def test_with_every_budget_core_held_a_job_waits_and_a_light_one_shares_its_min(self):
        entries = [active("gate", list(range(17)))]
        asks = (self.cores.Ask(2, 4, False, 0), self.cores.Ask(2, 4, True, 0))
        self.assertEqual([self.cores.allot(entries, "me", ask, ONLINE, BUDGET) for ask in asks], [[], [0, 1]])

    def test_negative_control_a_waiting_entry_holds_no_core(self):
        entries = [{"id": "w", "status": "waiting", "cores": [0, 1]}]
        self.assertEqual(self.cores.allot(entries, "me", self.cores.Ask(2, 2, False, 0), ONLINE, BUDGET), [0, 1])

    def test_the_budget_spans_the_ceiling_but_never_fewer_cores_than_the_floor(self):
        capped = self.cores.capped
        self.assertEqual([capped(20, 85, 2), capped(20, 50, 4), capped(2, 85, 2), capped(3, 100, 8)], [17, 10, 2, 3])


class TestBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cores = _load(CORES)

    def test_a_pinned_gate_counts_its_cores_as_measured_so_idle_widened_cores_leave_the_band_free(self):
        busy = {core: 20.0 for core in range(17)} | {17: 100.0, 18: 100.0, 19: 100.0}
        self.assertEqual(self.cores.committed([active("gate", list(range(17)))], busy, {"gate": None}), 32.0)

    def test_a_busy_gate_still_counts_its_cores_busy(self):
        self.assertEqual(self.cores.committed([active("gate", list(range(17)))], dict.fromkeys(range(20), 100.0), {"gate": None}), 100.0)

    def test_negative_control_without_a_pinned_job_nothing_is_committed(self):
        busy = dict.fromkeys(range(20), 100.0)
        self.assertEqual(
            [self.cores.committed([{"id": "w", "status": "waiting", "cores": [0]}], busy, {"w": None}), self.cores.committed([active("g", [0])], {}, {"g": None})],
            [0.0, 0.0],
        )

    def test_a_job_waits_once_the_shared_budget_would_pass_the_band_high(self):
        reason = self.cores.budget_reason
        self.assertEqual(
            [reason(85.0, 5.0, 90.0), reason(0.0, 99.0, 90.0), reason(85.0, 6.0, 90.0) is None],
            [None, None, False],
        )


class TestEnvironment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cores = _load(CORES)

    def test_worker_pools_size_to_the_given_count_even_when_the_caller_exported_more(self):
        with mock.patch.dict(os.environ, {"INFINITO_WORKER_CPU": "19", "KEEP": "me"}):
            seen = self.cores.environment(3, "test-9")
        self.assertEqual(
            [seen["INFINITO_WORKER_CPU"], seen["OMP_NUM_THREADS"], seen["OPENBLAS_NUM_THREADS"], seen["PYTEST_XDIST_AUTO_NUM_WORKERS"], seen["KEEP"]],
            ["3", "3", "3", "3", "me"],
        )

    def test_the_job_variable_names_the_granted_entry(self):
        with mock.patch.dict(os.environ, {self.cores.JOB: "stale-1"}):
            self.assertEqual(self.cores.environment(1, "test-9")[self.cores.JOB], "test-9")


class TestStartedWorkers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def started(self, sizing: dict, cpus: int | None, records: list[dict]) -> tuple[list[str], list[int]]:
        """Args:
            sizing: load_limits of the hold's config beside held_nice 0.
            cpus: the entry's --cpus, None without one.
            records: the overrides in the store.

        Returns:
            (the WORKER_VARIABLES values the command starts with, the cores
            the holder pins) of a test job run_job() starts on core 4 of
            ONLINE.
        """
        entry = {"id": "test-9", "kind": "test", "status": "active", "cpus": cpus, "cores": [4], self.queue.ALIASES: ["w: x"]}
        holder = self.queue.Holder(args=argparse.Namespace(command=["true"]), cfg={"load_limits": {"held_nice": 0, **sizing}}, here=".", names=(),
                                   gates=None, out=None, caught=[], running=[], cap=self.queue.memcap.Cap(None, None), bond=self.queue.Bond(None, self.queue.SESSION), logs=[])
        stubs = {"measure": SAMPLE, "channels_of": ([None, None], None, None), "supervise": (0, None), "update": None, "kept_row": None,
                 "read_store": {"entries": [entry], "overrides": records}}
        with contextlib.ExitStack() as stack:
            for name, value in stubs.items():
                stack.enter_context(everywhere(self.queue, name, return_value=value))
            stack.enter_context(everywhere(self.queue, "fresh", side_effect=lambda cfg: cfg))
            stack.enter_context(mock.patch.object(self.queue.cores, "online", return_value=ONLINE))
            pin = stack.enter_context(mock.patch.object(self.queue.cores, "pin"))
            popen = stack.enter_context(mock.patch.object(subprocess, "Popen"))
            popen.return_value.pid = os.getpid()
            self.queue.run_job(holder, entry, (0, False, None, [4]), -1)
        return [popen.call_args.kwargs["env"][name] for name in self.queue.cores.WORKER_VARIABLES], pin.call_args.args[0]

    def test_a_job_granted_1_core_of_its_1_to_8_span_sizes_its_workers_to_the_span_max_and_stays_pinned_to_that_core(self):
        override = {"id": "o-1", "scope": "test", "repository": None, "job": "test-9", "field": "cores_max", "value": 6, "expires": None}
        seen = [self.started({}, None, []), self.started({"core_ceiling": 25}, None, []), self.started({}, 3, []), self.started({}, 3, [override])]
        self.assertEqual(seen, [(["8"] * 4, [4]), (["5"] * 4, [4]), (["3"] * 4, [4]), (["6"] * 4, [4])])


class TestPin(unittest.TestCase):
    def affinity_seen_by_a_grandchild(self, pin: bool) -> list[int]:
        code = (
            f"import importlib.util, subprocess, sys\n"
            f"spec = importlib.util.spec_from_file_location('cores', {str(CORES)!r})\n"
            f"cores = importlib.util.module_from_spec(spec); spec.loader.exec_module(cores)\n"
            f"{'cores.pin([0])' if pin else 'pass'}\n"
            f"subprocess.run([sys.executable, '-c', {AFFINITY!r}], check=True)\n"
        )
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_a_pinned_holder_starts_its_job_on_the_pinned_cores_only(self):
        self.assertEqual(self.affinity_seen_by_a_grandchild(pin=True), [0])

    @unittest.skipIf(len(os.sched_getaffinity(0)) < 2, "one core: pinned and unpinned look alike")
    def test_negative_control_an_unpinned_holder_leaves_every_core(self):
        self.assertEqual(self.affinity_seen_by_a_grandchild(pin=False), sorted(os.sched_getaffinity(0)))


class TestQueueWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def waiting(self, **fields: object) -> dict:
        return {"id": "w", "status": "waiting", "kind": "unlearned", self.queue.ALIASES: ["w: x"], **fields}

    def test_a_declared_cpus_books_its_share_of_the_online_cores(self):
        share = self.queue.footprint(self.waiting(cpus=2), {}, {})
        self.assertAlmostEqual(share["cpu"], 200 / os.cpu_count())

    def test_negative_control_without_cpus_an_unlearned_kind_books_nothing(self):
        self.assertIsNone(self.queue.footprint(self.waiting(), {}, {}))

    def granted(self, kind: str, others: list[dict], sizing: dict | None = None) -> tuple[list[int], str | None, int]:
        cfg = {"load_limits": {"band_low": 80, "band_high": 90, **(sizing or {})}}
        mine = {"id": "me", "status": "waiting", "kind": kind, self.queue.ALIASES: ["w: x"]}
        with mock.patch.object(self.queue.cores, "online", return_value=ONLINE):
            return self.queue.granted_cores(cfg, [*others, mine], mine, {e["id"]: e.get("reason") for e in others}, self.queue.budget_of(cfg, {}, ONLINE))

    def gate(self) -> dict:
        return {"id": "g", "status": "waiting", "kind": "quality-high", self.queue.ALIASES: ["w: g"], "reason": "needs 12 free cores, 9 of the 17 budget cores are free"}

    def test_a_job_behind_a_gate_waiting_on_ram_takes_cores_and_lacks_those_it_may_reclaim(self):
        gate = {**self.gate(), "reason": "would reach 95 % RAM > target 90 %"}
        self.assertEqual([self.granted("test", [gate]), self.granted("quality-high", [gate, active("t", list(range(10)))])],
                         [(list(range(8)), None, 0), ([], "needs 12 free cores, 7 of the 17 budget cores are free", 5)])

    def test_a_job_behind_a_waiting_gate_leaves_the_gate_s_floor_free(self):
        self.assertEqual([self.granted("test", [self.gate(), active("t", list(range(10)))]), self.granted("test", [self.gate()])],
                         [([], "needs 1 free cores, 7 of the 17 budget cores are free, 12 kept for the floor of a job ahead", 0), ([12, 13, 14, 15, 16], None, 0)])

    def test_the_reserve_never_takes_more_than_the_budget_less_the_job_s_own_min(self):
        self.assertEqual(self.granted("quality-high", [self.gate()]), (list(range(5, 17)), None, 0))

    def test_a_quality_gate_alone_on_20_cores_gets_its_max_of_16(self):
        self.assertEqual(self.granted("quality-high", []), (list(range(16)), None, 0))

    def test_a_quality_gate_with_7_budget_cores_free_waits_for_its_floor_of_12_and_lacks_5(self):
        self.assertEqual(self.granted("quality-high", [active("t", list(range(10)))]), ([], "needs 12 free cores, 7 of the 17 budget cores are free", 5))

    def test_the_ceiling_of_the_settings_clamps_the_floor_to_the_budget_so_the_gate_never_waits_forever(self):
        self.assertEqual(self.granted("quality-high", [], {"core_ceiling": 50}), (list(range(10)), None, 0))

    def test_config_set_takes_a_core_ceiling_up_to_100_and_a_whole_core_floor_from_1(self):
        def problem(key: str, value: object) -> str | None:
            return self.queue.sizing_problem({"load_limits": {"band_low": 70, "band_high": 90, key: value}})

        good = [problem("core_ceiling", 100), problem("core_floor", 1)]
        bad = [problem(key, value) for key, value in (("core_ceiling", 0), ("core_ceiling", 101), ("core_floor", 0), ("core_floor", 2.5), ("core_floor", True))]
        self.assertEqual([good, [reason is None for reason in bad]], [[None, None], [False] * 5])

    def self_admit(self, gate: float, granted: float, learned: float | None) -> str | None:
        data = {"entries": [{**active("gate", list(range(17))), "kind": "quality-high", self.queue.ALIASES: ["w: g"], "granted": granted}]}
        busy = {core: gate for core in range(17)} | dict.fromkeys(range(17, 20), 100.0)
        cfg = {"load_limits": {"cpu_percent": 95, "mem_percent": 90}}
        band = {"low": {"cpu": 80.0, "ram": 70.0}, "high": {"cpu": 90.0, "ram": 90.0}}
        with everywhere(self.queue, "store", return_value=contextlib.nullcontext(data)), \
                everywhere(self.queue, "living", return_value=True), \
                everywhere(self.queue, "cap_problem", return_value=None), \
                everywhere(self.queue, "learned", return_value=({}, {})), \
                everywhere(self.queue, "ram_share", return_value=1.0), \
                everywhere(self.queue, "footprint", return_value=None if learned is None else {"cpu": learned, "ram": 1.0}), \
                everywhere(self.queue, "band", return_value=band):
            return self.queue.admit(cfg, "test-nostack", ["true"], (40.0, 10.0, busy), True)

    def test_a_self_admit_waits_while_the_busy_pinned_gate_and_the_busy_rest_fill_the_budget(self):
        self.assertIsNotNone(self.self_admit(100.0, 1.0, None))

    def test_negative_control_an_idle_widened_pin_of_an_old_grant_leaves_room_for_a_self_admit(self):
        self.assertIsNone(self.self_admit(0.0, 1.0, None))

    def test_a_young_gate_idling_in_its_setup_still_books_its_learned_cpu_against_a_self_admit(self):
        self.assertIsNotNone(self.self_admit(0.0, time.time(), 80.0))

    def test_negative_control_a_young_unlearned_job_books_one_core_not_its_whole_pin(self):
        self.assertIsNone(self.self_admit(0.0, time.time(), None))

    def test_each_core_reads_as_busy_as_its_own_jiffies_moved(self):
        watch = self.queue.watch
        before, after = {0: (100, 50), 1: (100, 90)}, {0: (200, 60), 1: (100, 90), 2: (10, 5)}
        self.assertEqual(watch.core_busy(before, after), {0: 90.0})
        self.assertGreaterEqual(set(watch.core_times()), os.sched_getaffinity(0))

    def supervised(self, pinned: list[int]) -> tuple[int, list[dict]]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        child = subprocess.Popen([sys.executable, "-c", BUSY], start_new_session=True)
        self.addCleanup(child.wait, 30)
        with everywhere(self.queue, "POLL_SECONDS", 0.2), everywhere(self.queue, "measure", return_value=SAMPLE), \
                contextlib.redirect_stderr(io.StringIO()):
            code, _ = self.queue.supervise({}, child, [], ("test-7", pinned, root, None))
        return code, [json.loads(text) for text in (root / "load-history.jsonl").read_text().splitlines()]

    def test_a_busy_one_thread_job_on_a_pin_of_two_reads_at_most_about_half_of_it(self):
        _, rows = self.supervised([0, 1])
        self.assertTrue(0 < max(row["job_cpu"] or 0 for row in rows) <= 60, rows)

    def test_every_poll_of_a_running_job_leaves_a_load_line_naming_it(self):
        code, rows = self.supervised([0])
        self.assertEqual(code, 0)
        self.assertEqual({(row["job"], row["cores"], row["cpu"], row["mem"]) for row in rows}, {("test-7", 1, 10.0, 20.0)})
        self.assertGreater(max(row["job_cpu"] or 0 for row in rows), 0)
        self.assertIsNone(rows[-1]["job_cpu"])


@unittest.skipIf(len(os.sched_getaffinity(0)) < 4, "under four cores the halved budget cannot differ from the default")
class TestGrantedJob(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        root, home, self.config = self.base / "council", self.base / "home", self.base / "config.json"
        root.mkdir()
        home.mkdir()
        (root / "rasci.json").write_text(json.dumps({"work/a": {"roles": {}, "status": "running"}}), encoding="utf-8")
        self.cfg = {
            "disk": str(self.base), "thresholds_gb": {"warn": 0, "stop": 0, "critical": 0}, "projection_minutes": 30,
            "slot_need_gb": {"test": 0.001}, "budget_percent": {"ram": 75, "cpu": 100},
            "load_limits": {"cpu_percent": 101, "mem_percent": 101, "sample_seconds": 0.1, "band_low": 0.5, "band_high": 1},
            "memory_limits": {stage: OPEN_MEMORY for stage in ("warn", "stop")},
            "heavy_commands": [], "never_block": [],
        }
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(home), "GIT_CEILING_DIRECTORIES": str(self.base.parent),
            "AGENTS_COUNCIL_ROOT": str(root), "AGENTS_COUNCIL_CONFIG": str(self.config), "CLAUDE_PROJECT_DIR": str(self.base / "project"),
            "KVB_QUEUE_SYS": str(self.base / "no-sys"), **free_memory(self.base),
        }

    def seen(self, sizing: dict) -> list:
        self.cfg["load_limits"] |= sizing
        self.config.write_text(json.dumps(self.cfg), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, str(QUEUE), "hold", "--kind", "test", "--task", "work/a", "--session", "s1",
             "--cpus", str(len(os.sched_getaffinity(0))), "--", sys.executable, "-c", PROBE],
            cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def budget(self, ceiling: float) -> int:
        count = len(os.sched_getaffinity(0))
        return min(count, max(1, 2, int(count * ceiling / 100)))

    def test_a_job_alone_declaring_every_core_runs_on_the_whole_budget_past_the_band_and_its_workers_match(self):
        workers, xdist, job, pinned = self.seen({})
        self.assertEqual([workers, xdist, pinned], [str(self.budget(85))] * 2 + [self.budget(85)])
        self.assertRegex(job, r"^test-[0-9]+$")

    def test_a_core_ceiling_of_50_halves_the_budget_the_job_runs_on(self):
        workers, _, _, pinned = self.seen({"core_ceiling": 50})
        self.assertEqual([workers, pinned], [str(self.budget(50)), self.budget(50)])


if __name__ == "__main__":
    unittest.main()
