from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

TIMING = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-queue-cleanup" / "scripts" / "timing.py"
spec = importlib.util.spec_from_file_location("kvb_queue_cleanup_timing", TIMING)
timing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(timing)
NOW = 1_800_000_000.0


class TestStatus(unittest.TestCase):
    def test_a_round_in_its_pan_pan_deletes_one_window_after_its_deadline_and_refuses_requests(self):
        state = {"phase": "need", "beat": NOW - 5, "deadline": NOW + 600, "window": 900}
        self.assertEqual(timing.status(state, NOW), {"phase": "need", "delete": NOW + 1500, "request": None})

    def test_a_round_in_its_security_deletes_at_its_deadline(self):
        state = {"phase": "warn", "beat": NOW - 5, "deadline": NOW + 300, "window": 900}
        self.assertEqual(timing.status(state, NOW), {"phase": "warn", "delete": NOW + 300, "request": None})

    def test_a_beat_three_minutes_old_still_runs_and_one_second_more_has_stalled(self):
        state = {"phase": "warn", "deadline": NOW + 300, "window": 900}
        self.assertEqual(timing.status({**state, "beat": NOW - 180}, NOW)["delete"], NOW + 300)
        self.assertEqual(timing.status({**state, "beat": NOW - 181}, NOW), {"phase": "warn", "delete": None, "request": NOW})

    def test_after_a_round_a_request_waits_half_an_hour_from_its_end(self):
        for phase in ("done", "stopped"):
            with self.subTest(phase=phase):
                self.assertEqual(timing.status({"phase": phase, "beat": NOW - 600, "end": NOW - 600}, NOW), {"phase": phase, "delete": None, "request": NOW + 1200})
                self.assertEqual(timing.status({"phase": phase, "beat": NOW - 4000, "end": NOW - 4000}, NOW)["request"], NOW)

    def test_without_any_round_nothing_is_deleted_and_a_request_is_accepted_now(self):
        self.assertEqual(timing.status({}, NOW), {"phase": None, "delete": None, "request": NOW})


if __name__ == "__main__":
    unittest.main()
