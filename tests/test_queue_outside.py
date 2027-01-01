from __future__ import annotations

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

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator.queuelist.rows import queue_job
from kvb_org_queue.support import everywhere
from stubs import free_memory
from test_hub_queue_overlay import NEW_QUEUE, ROWS, board_council, fake_queue

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-queue" / "scripts"
QUEUE = SCRIPTS / "queue.py"
QUEUE_TAB = HUB / "templates" / "queuetab.js"
BUSY = "import time\nend = time.time() + 0.8\nwhile time.time() < end:\n    pass\n"
SAMPLE = {"free_gb": 50.0, "mem": 20.0, "cpu": 10.0}
OPEN_MEMORY = {"available": -1, "swap_free": -1, "psi_some": 1000, "psi_full": 1000, "swap_out_mb_min": 1e9, "container_swap_gb": 1e9}
TAB_PROBE = r"""
const Q = require(process.argv[1]);
console.log(JSON.stringify([Q.outside([{id: "a"}, {id: "b", outside_cpu: 79.6}]), Q.outside([{id: "a", outside_cpu: null}]), Q.outside(null)]));
"""


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"{path.stem}_outside_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def window_row(ts: float, job: str, cpu: float, window: float | None) -> dict:
    return {"ts": ts, "job": job, "cores": 2, "load1": 1.0, "cpu": cpu, "mem": 30.0, "job_cpu": 1.0, "job_window": window}


def active(entry_id: str) -> dict:
    return {"id": entry_id, "status": "active"}


class TestOutsideShare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def test_host_cpu_100_less_jobs_using_20_reads_80(self):
        self.assertEqual(self.queue.outside_cpu(100.0, [12.5, 7.5]), 80)

    def test_negative_control_without_subtracting_the_jobs_the_same_host_reads_100(self):
        self.assertEqual(self.queue.outside_cpu(100.0, []), 100)

    def test_jobs_above_the_host_read_0_and_an_unknown_host_or_job_reads_none(self):
        self.assertEqual(self.queue.outside_cpu(30.0, [40.0]), 0)
        self.assertIsNone(self.queue.outside_cpu(None, [10.0]))
        self.assertIsNone(self.queue.outside_cpu(90.0, [10.0, None]))

    def test_the_newest_host_reading_less_each_active_job_s_newest_window(self):
        rows = [window_row(1, "a", 50.0, 5.0), window_row(2, "a", 100.0, 12.5), window_row(3, "b", 100.0, 7.5),
                window_row(4, "gone", 10.0, 1.0), window_row(5, "a", 10.0, None)]
        entries = [active("a"), active("b"), {"id": "c", "status": "waiting"}]
        self.assertEqual(self.queue.outside_of(entries, None, rows), 80)
        self.assertEqual(self.queue.outside_of(entries, {"cpu": 90.0, "at": 9}, rows), 70)

    def test_a_queue_without_a_running_job_reads_the_waiting_poll_s_host_load_whole(self):
        self.assertEqual(self.queue.outside_of([{"id": "c", "status": "waiting"}], {"cpu": 42.4, "at": 1}, []), 42)
        self.assertIsNone(self.queue.outside_of([], None, []))
        self.assertIsNone(self.queue.outside_of([active("a")], {"cpu": 42.4, "at": 1}, []))


class TestWindowRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)
        cls.cores = cls.queue.cores

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_a_tree_s_ticks_read_as_a_share_of_the_host_s_jiffies(self):
        self.assertEqual((self.cores.share(20, 100), self.cores.share(-5, 100), self.cores.share(5, 0)), (20.0, 0.0, None))

    def test_recent_keeps_fresh_rows_skips_broken_ones_and_reads_only_the_tail(self):
        lines = [json.dumps(window_row(1, "a", 10.0, 1.0)), "{broken", "[1]", json.dumps(window_row(5, "b", 20.0, 2.0)), json.dumps({"job": "c"})]
        (self.root / self.cores.HISTORY).write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertEqual([row["job"] for row in self.cores.recent(self.root, 2)], ["b"])
        with mock.patch.object(self.cores, "TAIL_BYTES", len(lines[-2]) + len(lines[-1]) + 4):
            self.assertEqual([row["job"] for row in self.cores.recent(self.root, 0)], ["b"])
        self.assertEqual(self.cores.recent(self.root / "missing", 0), [])

    def test_every_poll_of_a_running_job_names_its_cpu_over_the_load_window(self):
        child = subprocess.Popen([sys.executable, "-c", BUSY], start_new_session=True)
        self.addCleanup(child.wait, 30)

        def measured(_cfg: dict) -> dict:
            time.sleep(0.3)
            return SAMPLE

        with everywhere(self.queue, "POLL_SECONDS", 0.1), everywhere(self.queue, "measure", side_effect=measured), \
                contextlib.redirect_stderr(io.StringIO()):
            code, _ = self.queue.supervise({}, child, [], ("test-7", [0], self.root, None))
        rows = [json.loads(text) for text in (self.root / self.cores.HISTORY).read_text().splitlines()]
        self.assertEqual(code, 0)
        self.assertGreater(max(row["job_window"] or 0 for row in rows[:-1]), 0)
        self.assertIsNone(rows[-1]["job_window"])


class TestListShowsOutside(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "council"
        self.root.mkdir()
        (self.base / "home").mkdir()
        config = self.base / "config.json"
        config.write_text(json.dumps({
            "disk": str(self.base), "thresholds_gb": {"warn": 0, "stop": 0, "critical": 0}, "projection_minutes": 30,
            "slot_need_gb": {"test": 0.001}, "slot_limits": {"test": 1}, "budget_percent": {"ram": 75, "cpu": 100},
            "load_limits": {"cpu_percent": 101, "mem_percent": 101, "sample_seconds": 5, "band_low": 99, "band_high": 100},
            "memory_limits": {stage: OPEN_MEMORY for stage in ("warn", "stop")}, "heavy_commands": [], "never_block": [],
        }), encoding="utf-8")
        (self.root / "rasci.json").write_text(json.dumps({"work/a": {"roles": {}, "status": "running"}}), encoding="utf-8")
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.base / "home"), "GIT_CEILING_DIRECTORIES": str(self.base.parent),
            "AGENTS_COUNCIL_ROOT": str(self.root), "AGENTS_COUNCIL_CONFIG": str(config), "CLAUDE_PROJECT_DIR": str(self.base / "project"),
            **free_memory(self.base),
        }
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        entry = {"id": "test-1", "seq": 1, "kind": "test", "task": "work/a", "need_gb": 0, "hotfix": None, "workdir": "/w1", "session": "s1",
                 "name": "s1", "pid": me, "pid_start": mine, "child": me, "child_start": mine, "status": "active",
                 "enqueued": time.time(), "granted": time.time(), "cmd": "true", "code": queue.CODE}
        (self.root / "queue.json").write_text(json.dumps({"seq": 1, "entries": [entry]}), encoding="utf-8")

    def listed(self, *args: str) -> str:
        done = subprocess.run([sys.executable, str(QUEUE), "list", *args], cwd=self.base, env=self.env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def write_rows(self, age: float) -> None:
        (self.root / "load-history.jsonl").write_text(json.dumps(window_row(time.time() - age, "test-1", 100.0, 20.0)) + "\n", encoding="utf-8")

    def test_host_100_with_the_job_at_20_lists_outside_80_in_the_head_line_and_the_json(self):
        self.write_rows(1)
        self.assertTrue(self.listed().splitlines()[0].endswith("; outside 80 %)"))
        self.assertEqual(json.loads(self.listed("--json"))[0]["outside_cpu"], 80)

    def test_a_reading_older_than_the_span_lists_outside_unknown(self):
        self.write_rows(600)
        self.assertTrue(self.listed().splitlines()[0].endswith("; outside -)"))
        self.assertIsNone(json.loads(self.listed("--json"))[0]["outside_cpu"])


class TestHubCarriesOutside(HubCase):
    def test_the_hub_s_queue_state_carries_outside_cpu_from_a_stubbed_list(self):
        self.write_council(board_council(time.time()))
        self.httpd.hub.queue_order.script = fake_queue(self.state.parent / "fake-skills", NEW_QUEUE, [{**row, "outside_cpu": 80} for row in ROWS])
        self.assertEqual({job["outside_cpu"] for job in self.snapshot()["queue_jobs"]}, {80.0})


class TestHeadStrip(unittest.TestCase):
    def test_a_row_without_a_valid_outside_cpu_carries_none(self):
        for value in (None, -1, True, "80", float("nan")):
            with self.subTest(value=repr(value)):
                self.assertNotIn("outside_cpu", queue_job({"id": "q", "status": "active", "outside_cpu": value}))

    def test_the_head_strip_line_names_the_first_row_s_outside_share(self):
        done = subprocess.run(["node", "-e", TAB_PROBE, str(QUEUE_TAB)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), ["Outside the queue: 80 % CPU", "", ""])


if __name__ == "__main__":
    unittest.main()
