from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue.support import everywhere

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
        self.assertEqual(self.cores.allot(entries, "me", 4, ONLINE, BUDGET), [4, 5, 6, 7])

    def test_the_budget_ends_at_85_percent_of_the_cores_so_the_last_cores_stay_free(self):
        entries = [active("gate", list(range(15)))]
        self.assertEqual(self.cores.allot(entries, "me", 8, ONLINE, BUDGET), [15, 16])

    def test_with_every_budget_core_held_the_job_still_runs_pinned_to_its_size(self):
        entries = [active("gate", list(range(17)))]
        self.assertEqual(self.cores.allot(entries, "me", 2, ONLINE, BUDGET), [0, 1])

    def test_negative_control_a_waiting_entry_holds_no_core(self):
        entries = [{"id": "w", "status": "waiting", "cores": [0, 1]}]
        self.assertEqual(self.cores.allot(entries, "me", 2, ONLINE, BUDGET), [0, 1])

    def test_the_budget_spans_the_ceiling_but_never_fewer_cores_than_the_floor(self):
        capped = self.cores.capped
        self.assertEqual([capped(20, 85, 2), capped(20, 50, 4), capped(2, 85, 2), capped(3, 100, 8)], [17, 10, 2, 3])

    def test_need_is_the_declared_count_else_the_booked_share_rounded_up(self):
        need = self.cores.need
        self.assertEqual(
            [need({"cpus": 6}, {"cpu": 9.0}, 20), need({}, {"cpu": 8.6}, 20), need({}, {"cpu": 71.2}, 20), need({}, None, 20)],
            [6, 2, 15, 1],
        )


class TestBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cores = _load(CORES)

    def test_a_pinned_gate_counts_its_cores_whole_and_the_rest_as_measured(self):
        busy = {core: 20.0 for core in range(17)} | {17: 100.0, 18: 100.0, 19: 100.0}
        self.assertEqual(self.cores.committed([active("gate", list(range(17)))], busy), 100.0)

    def test_negative_control_without_a_pinned_job_nothing_is_committed(self):
        busy = dict.fromkeys(range(20), 100.0)
        self.assertEqual(
            [self.cores.committed([{"id": "w", "status": "waiting", "cores": [0]}], busy), self.cores.committed([active("g", [0])], {})],
            [0.0, 0.0],
        )

    def test_a_job_waits_once_the_shared_budget_would_pass_the_band_high(self):
        reason = self.cores.budget_reason
        self.assertEqual(
            [reason(85.0, 5.0, 90.0), reason(0.0, 99.0, 90.0), reason(85.0, 6.0, 90.0) is None],
            [None, None, False],
        )


class TestSized(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cores = _load(CORES)

    def test_a_grant_on_20_cores_gets_the_band_headroom_between_the_floor_and_the_ceiling(self):
        sized = self.cores.sized
        self.assertEqual([sized(20, load, 90.0, 85, 2) for load in (0.0, 30.0, 85.0, 23.0)], [17, 12, 2, 13])

    def test_a_ceiling_of_50_and_a_floor_of_4_give_10_idle_and_4_busy(self):
        self.assertEqual([self.cores.sized(20, load, 90.0, 50, 4) for load in (0.0, 85.0)], [10, 4])

    def test_a_load_past_the_band_still_leaves_the_floor_and_no_count_passes_the_host(self):
        self.assertEqual([self.cores.sized(20, 99.0, 90.0, 85, 2), self.cores.sized(3, 0.0, 90.0, 100, 8)], [2, 3])


class TestEnvironment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cores = _load(CORES)

    def test_worker_pools_size_to_the_granted_cores_even_when_the_caller_exported_more(self):
        with mock.patch.dict(os.environ, {"INFINITO_WORKER_CPU": "19", "KEEP": "me"}):
            seen = self.cores.environment([4, 5, 6], "test-9")
        self.assertEqual(
            [seen["INFINITO_WORKER_CPU"], seen["OMP_NUM_THREADS"], seen["OPENBLAS_NUM_THREADS"], seen["PYTEST_XDIST_AUTO_NUM_WORKERS"], seen["KEEP"]],
            ["3", "3", "3", "3", "me"],
        )

    def test_the_job_variable_names_the_granted_entry(self):
        with mock.patch.dict(os.environ, {self.cores.JOB: "stale-1"}):
            self.assertEqual(self.cores.environment([0], "test-9")[self.cores.JOB], "test-9")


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
        self.assertAlmostEqual(share["cpu"], 200 / len(os.sched_getaffinity(0)))

    def test_negative_control_without_cpus_an_unlearned_kind_books_nothing(self):
        self.assertIsNone(self.queue.footprint(self.waiting(), {}, {}))

    def granted(self, load: float, sizing: dict | None = None, cpu: float = 98.0) -> list[int]:
        cfg = {"load_limits": {"band_low": 80, "band_high": 90, **(sizing or {})}}
        mine = {"id": "me", "status": "waiting"}
        with mock.patch.object(self.queue.cores, "online", return_value=ONLINE):
            return self.queue.granted_cores(cfg, [mine], mine, {"cpu": cpu}, load)

    def test_a_grant_gets_the_band_headroom_of_20_cores_at_0_30_and_85_percent_load(self):
        self.assertEqual([len(self.granted(load)) for load in (0.0, 30.0, 85.0)], [17, 12, 2])

    def test_a_job_alone_at_23_percent_gets_13_cores_and_not_its_98_percent_footprint(self):
        self.assertEqual(self.granted(23.0), list(range(13)))

    def test_negative_control_the_fixed_pin_gives_the_98_percent_job_17_cores_at_30_percent(self):
        cores = self.queue.cores
        self.assertEqual(len(cores.allot([], "me", cores.need({}, {"cpu": 98.0}, 20), ONLINE, cores.capped(20, cores.SHARE, cores.FLOOR))), 17)

    def test_the_ceiling_and_floor_of_the_settings_apply_at_the_grant(self):
        sizing = {"core_ceiling": 50, "core_floor": 4}
        self.assertEqual([len(self.granted(load, sizing)) for load in (0.0, 85.0)], [10, 4])

    def test_a_job_that_needs_fewer_cores_than_the_headroom_keeps_its_need(self):
        self.assertEqual(len(self.granted(0.0, cpu=8.6)), 2)

    def test_config_set_takes_a_core_ceiling_up_to_100_and_a_whole_core_floor_from_1(self):
        def problem(key: str, value: object) -> str | None:
            return self.queue.sizing_problem({"load_limits": {"band_low": 70, "band_high": 90, key: value}})

        good = [problem("core_ceiling", 100), problem("core_floor", 1)]
        bad = [problem(key, value) for key, value in (("core_ceiling", 0), ("core_ceiling", 101), ("core_floor", 0), ("core_floor", 2.5), ("core_floor", True))]
        self.assertEqual([good, [reason is None for reason in bad]], [[None, None], [False] * 5])

    def self_admit(self, rest: float) -> str | None:
        data = {"entries": [active("gate", list(range(17)))]}
        busy = {core: 30.0 for core in range(17)} | dict.fromkeys(range(17, 20), rest)
        cfg = {"load_limits": {"cpu_percent": 95, "mem_percent": 90}}
        band = {"low": {"cpu": 80.0, "ram": 70.0}, "high": {"cpu": 90.0, "ram": 90.0}}
        with everywhere(self.queue, "store", return_value=contextlib.nullcontext(data)), \
                everywhere(self.queue, "living", return_value=True), \
                everywhere(self.queue, "cap_problem", return_value=None), \
                everywhere(self.queue, "learned", return_value=({}, {})), \
                everywhere(self.queue, "ram_share", return_value=1.0), \
                everywhere(self.queue, "band", return_value=band):
            return self.queue.admit(cfg, "test-nostack", ["true"], (40.0, 10.0, busy), True)

    def test_a_self_admit_waits_while_the_pinned_gate_and_the_busy_rest_fill_the_budget(self):
        self.assertIsNotNone(self.self_admit(100.0))

    def test_negative_control_idle_rest_cores_leave_room_beside_the_pinned_gate(self):
        self.assertIsNone(self.self_admit(0.0))

    def test_each_core_reads_as_busy_as_its_own_jiffies_moved(self):
        watch = self.queue.watch
        before, after = {0: (100, 50), 1: (100, 90)}, {0: (200, 60), 1: (100, 90), 2: (10, 5)}
        self.assertEqual(watch.core_busy(before, after), {0: 90.0})
        self.assertGreaterEqual(set(watch.core_times()), os.sched_getaffinity(0))

    def test_every_poll_of_a_running_job_leaves_a_load_line_naming_it(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        child = subprocess.Popen([sys.executable, "-c", BUSY], start_new_session=True)
        self.addCleanup(child.wait, 30)
        with everywhere(self.queue, "POLL_SECONDS", 0.2), everywhere(self.queue, "measure", return_value=SAMPLE), \
                contextlib.redirect_stderr(io.StringIO()):
            code, _ = self.queue.supervise({}, child, [], ("test-7", [0], root))
        rows = [json.loads(text) for text in (root / "load-history.jsonl").read_text().splitlines()]
        self.assertEqual(code, 0)
        self.assertEqual({(row["job"], row["cores"], row["cpu"], row["mem"]) for row in rows}, {("test-7", 1, 10.0, 20.0)})
        self.assertGreater(max(row["job_cpu"] or 0 for row in rows), 0)
        self.assertIsNone(rows[-1]["job_cpu"])


@unittest.skipIf(len(os.sched_getaffinity(0)) < 2, "one core: the floor cannot differ from the default")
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

    def test_a_job_alone_past_the_band_runs_on_the_configured_floor_and_its_workers_match(self):
        workers, xdist, job, pinned = self.seen({"core_floor": 1})
        self.assertEqual([workers, xdist, pinned], ["1", "1", 1])
        self.assertRegex(job, r"^test-[0-9]+$")

    def test_negative_control_without_a_floor_setting_the_default_floor_applies(self):
        workers, _, _, pinned = self.seen({})
        self.assertEqual([workers, pinned], ["2", 2])


if __name__ == "__main__":
    unittest.main()
