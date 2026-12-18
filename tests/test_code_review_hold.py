from __future__ import annotations

import time
import unittest
from pathlib import Path

from kvb_org_queue.support import QUEUE, Commands, history_row
from review_support import script


class TestHoldUnderTheQueue(Commands, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.mod = script("review_lenses")
        (self.proc / "meminfo").write_text("MemTotal: 400000000 kB\nMemAvailable: 380000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n", encoding="utf-8")
        learned = [history_row(n, kind="review", signature="review.py held-staged", end=time.time() - n, tree_ram=1.0, tree_cpu=1.0) for n in range(5)]
        self.write_history(self.history_file, learned)

    def test_the_queue_grants_the_one_hold_a_review_takes_and_runs_its_command(self):
        argv = self.mod.hold(["true"], "work/a", 1)
        self.assertEqual(Path(argv[2]).resolve(), QUEUE.resolve())
        done = self.run_queue(argv[3], "--session", "s1", *argv[4:])
        self.assertEqual(done.returncode, 0, done.stderr)
