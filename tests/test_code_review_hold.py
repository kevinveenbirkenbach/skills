from __future__ import annotations

import json
import os
import time
from pathlib import Path
from unittest import TestCase, mock

from kvb_org_queue.support import QUEUE, Commands, history_row
from review_support import queue_job_variable, script


class TestHoldUnderTheQueue(Commands, TestCase):
    def setUp(self):
        super().setUp()
        self.mod = script("review_lenses")
        (self.proc / "meminfo").write_text("MemTotal: 400000000 kB\nMemAvailable: 380000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n", encoding="utf-8")
        learned = [history_row(n, kind="review", signature="review.py held-staged", end=time.time() - n, tree_ram=1.0, tree_cpu=1.0) for n in range(5)]
        self.write_history(self.history_file, learned)

    def test_the_queue_grants_the_one_hold_a_review_takes_and_runs_its_command(self):
        for lenses, kind in ((["security"], "review/s"), (["security", "quality"], "review/s-quality")):
            with self.subTest(lenses=lenses):
                argv = self.mod.hold(["true"], "work/a", 1, lenses)
                self.assertEqual(Path(argv[2]).resolve(), QUEUE.resolve())
                self.assertEqual(argv[argv.index("--kind") + 1], kind)
                done = self.run_queue(argv[3], "--session", "s1", *argv[4:])
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_review_of_a_hotfix_goes_first_and_any_other_waits_in_line(self):
        for task, mark in (("hotfix/fix-1", "fix-1"), ("work/a", None)):
            with self.subTest(task=task):
                argv = self.mod.hold(["cat", str(self.root / "queue.json")], task, 1, ["security"])
                done = self.run_queue(argv[3], "--session", "s1", *argv[4:])
                self.assertEqual(done.returncode, 0, done.stderr)
                running = [entry for entry in json.loads(done.stdout)["entries"] if entry["status"] == "active"]
                self.assertEqual([(entry["task"], entry["hotfix"]) for entry in running], [(task, mark)])


class TestThreads(TestCase):
    def test_the_quality_lens_gets_the_cores_of_the_hold_it_runs_in_and_none_outside_one(self):
        lenses = script("review_lenses")
        job, workers = {queue_job_variable(): "review-1"}, {"INFINITO_WORKER_CPU": "4"}
        for held, threads in (({}, []), (workers, []), (job, []), ({**job, **workers}, ["--threads", "4"])):
            with self.subTest(held=held), mock.patch.dict(os.environ, held, clear=True):
                self.assertEqual(lenses.threads(), threads)
