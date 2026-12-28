"""The sampler names the programs that take the processor outside the queue."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

import hub_support
import outsiders
import resources as sampler
from kvb_orchestrator import machine
from test_resources_thermal import Panel

EVERY, JOB, SELF_PINNED = "0-19", "4,8-9", "0-16"
START = 1000


class OutsidersTest(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.base = Path(held.name)
        self.proc, self.state, self.council = self.base / "proc", self.base / "resources", self.base / "council"
        for folder in (self.proc, self.state, self.council):
            folder.mkdir()
        self.whole = 60 * os.sysconf("SC_CLK_TCK") * os.cpu_count()
        self.queue([4, 8, 9])
        self.put(1, "systemd", 0, EVERY)

    def queue(self, *jobs: list[int]) -> None:
        entries = [{"status": "active", "cores": cores} for cores in jobs]
        (self.council / "queue.json").write_text(json.dumps({"entries": [*entries, {"status": "waiting", "cores": list(range(20))}, {"status": "active"}]}), encoding="utf-8")

    def put(self, pid: int, name: str, ticks: int, cores: str) -> None:
        base = self.proc / str(pid)
        base.mkdir(exist_ok=True)
        rest = ["S", "1", *["0"] * 9, str(ticks), "0", "777", "0", *["0"] * 4, str(1000 + pid)]
        (base / "stat").write_text(f"{pid} ({name}) {' '.join(rest)}\n", encoding="utf-8")
        (base / "status").write_text(f"Name:\t{name}\nCpus_allowed:\tfffff\nCpus_allowed_list:\t{cores}\n", encoding="utf-8")

    def part(self, percent: float) -> int:
        return round(percent * self.whole / 100)

    def look(self, t: float) -> list[dict] | None:
        return outsiders.busiest((self.proc, self.state, self.council), lambda: t, (sampler.read_json, sampler.replace))["busiest"]

    def test_programs_outside_the_queue_are_named_and_the_pinned_job_is_not(self) -> None:
        self.put(10, "claude", 500, EVERY)
        self.assertIsNone(self.look(START))
        self.put(10, "claude", 500 + self.part(12), EVERY)
        self.put(20, "make", self.part(40), JOB)
        self.put(21, "pytest", self.part(40), "8")
        self.put(30, "a (b) c", self.part(5), EVERY)
        self.assertEqual(self.look(START + 60), [{"name": "claude", "cpu": 12.0}, {"name": "a (b) c", "cpu": 5.0}])

    def test_a_job_in_the_lane_is_the_queues_and_a_program_beside_it_is_not(self) -> None:
        (self.council / "queue.json").write_text(json.dumps({"entries": [{"status": "active", "cores": [], "lane": 7}]}), encoding="utf-8")
        self.look(START)
        self.put(20, "ruff", self.part(40), "7")
        self.put(30, "claude", self.part(5), "6")
        self.assertEqual(self.look(START + 60), [{"name": "claude", "cpu": 5.0}])

    def test_a_program_that_pins_itself_is_still_outside(self) -> None:
        self.look(START)
        self.put(20, "medusa", self.part(40), SELF_PINNED)
        self.assertEqual(self.look(START + 60), [{"name": "medusa", "cpu": 40.0}])

    def test_the_processes_of_one_program_count_together_and_five_are_named(self) -> None:
        self.look(START)
        for pid, name, percent in ((10, "node", 3), (11, "node", 3), *((20 + n, f"p{n}", 5 - n / 2) for n in range(6))):
            self.put(pid, name, self.part(percent), EVERY)
        self.assertEqual([one["name"] for one in self.look(START + 60)], ["node", "p0", "p1", "p2", "p3"])

    def test_without_a_queue_everything_is_outside(self) -> None:
        for text in ("[]", '{"entries": 3}', "no json"):
            with self.subTest(text=text):
                (self.council / "queue.json").write_text(text, encoding="utf-8")
                (self.state / outsiders.KEPT).unlink(missing_ok=True)
                self.put(20, "make", 0, JOB)
                self.look(START)
                self.put(20, "make", self.part(40), JOB)
                self.assertEqual(self.look(START + 60), [{"name": "make", "cpu": 40.0}])

    def test_a_damaged_queue_entry_costs_only_itself(self) -> None:
        self.queue([[1]], [4, 8, 9])
        self.look(START + 0.5)
        self.put(20, "make", self.part(40), JOB)
        self.put(10, "claude", self.part(12), EVERY)
        self.assertEqual(self.look(START + 60.5), [{"name": "claude", "cpu": 12.0}])

    def test_a_long_gap_a_restart_a_clock_set_back_or_a_broken_file_starts_anew(self) -> None:
        self.look(START)
        self.assertIsNone(self.look(START + outsiders.GAP + 1))
        self.assertIsNone(self.look(START))
        (self.proc / "stat").write_text(f"cpu 1 2 3\nbtime {START + 30}\n", encoding="utf-8")
        self.assertIsNone(self.look(START + 60))
        for text in ("[]", '{"t": 1060, "ticks": {"x": 1}}', '{"t": 1060, "ticks": {"1:1": 1e999}}', '{"t": 1060, "ticks": {"1:1": [1]}}', '{"t": "1060", "ticks": {}}', "no json"):
            with self.subTest(text=text):
                (self.state / outsiders.KEPT).write_text(text, encoding="utf-8")
                self.assertIsNone(self.look(START + 90))
                self.assertEqual(self.look(START + 120), [])

    def test_a_process_that_cannot_be_read_costs_only_itself(self) -> None:
        self.look(START)
        self.put(10, "claude", self.part(12), EVERY)
        (self.proc / "11").mkdir()
        self.assertEqual(self.look(START + 60), [{"name": "claude", "cpu": 12.0}])

    def test_the_page_gets_only_names_and_numbers_of_the_newest_sample(self) -> None:
        row = {"busiest": [{"name": "claude", "cpu": 12.0, "more": 1}, {"name": 3, "cpu": 1}, {"name": "x", "cpu": "2"}, "y"]}
        self.assertEqual(machine.busiest_view({"busiest": None}), [])
        sampler.record(self.state, {"t": int(time.time()), **row}, time.time())
        self.assertEqual(Panel(self.base).machine_view()["busiest"], [{"name": "claude", "cpu": 12.0}])


@unittest.skipUnless(shutil.which("node"), "no node")
class LineTest(unittest.TestCase):
    def test_without_programs_the_line_is_empty(self) -> None:
        told = "const M = require(process.argv[1]); console.log(JSON.stringify([{busiest: []}, {}].map((data) => M.outsiders(data))));"
        done = subprocess.run(["node", "-e", told, str(hub_support.HUB / "templates" / "machine.js")], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), ["", ""])


if __name__ == "__main__":
    unittest.main()
