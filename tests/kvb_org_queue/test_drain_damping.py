from __future__ import annotations

import unittest

from kvb_org_queue.support import NOW, Passes, job

PLAIN = "RAM 60 % used + 30 % still to come reach the limit 90 %"
FOOTPRINTS = {"j0": {"ram": 40, "cpu": 10}, "j1": {"ram": 30, "cpu": 10}, "j2": {"ram": 5, "cpu": 5}}


class TestDrainDamping(Passes, unittest.TestCase):
    def outside(self) -> object:
        return self.queue.Outside(f"{PLAIN}; {self.queue.NEVER_FITS}")

    def flipped(self, head: dict, at: float) -> dict[str, str]:
        self.queue.damped({"j1": self.outside()}, [head], NOW)
        return self.queue.damped({"j1": PLAIN}, [head], at)

    def drained_pass(self, loaded: dict[str, str]) -> tuple[dict, str | None, list[dict]]:
        running = job(0, status="active", granted=NOW - 600)
        return self.run_pass([running, job(1), job(2)], footprints=FOOTPRINTS, loaded=loaded, drain="j1")

    def test_an_outside_reason_marks_the_waiting_entry(self):
        head, active = job(1), job(3, status="active")
        self.queue.damped({"j1": self.outside(), "j3": self.outside()}, [head, active], NOW)
        self.assertEqual(head[self.queue.NEVER_FITS_AT], NOW)
        self.assertNotIn(self.queue.NEVER_FITS_AT, active)

    def test_a_plain_reason_soon_after_an_outside_one_stays_outside(self):
        kept = self.flipped(job(1), NOW + 30)["j1"]
        self.assertIsInstance(kept, self.queue.Outside)
        self.assertEqual(kept, f"{PLAIN}; {self.queue.NEVER_FITS} 30 s ago")

    def test_a_flipping_head_is_not_drained_for_and_the_job_behind_it_starts(self):
        verdicts, drain, _ = self.drained_pass(self.flipped(job(1), NOW + 30))
        self.assertIsNone(drain)
        self.assertIsNone(verdicts["j2"])
        self.assertIsNotNone(verdicts["j1"])

    def test_negative_control_a_head_held_by_queue_load_alone_is_still_drained_for(self):
        verdicts, drain, _ = self.drained_pass(self.queue.damped({"j1": PLAIN}, [job(1)], NOW))
        self.assertEqual(drain, "j1")
        self.assertEqual(verdicts["j2"], "drained for j1")

    def test_after_the_damping_window_the_head_is_drained_for_again(self):
        verdicts, drain, _ = self.drained_pass(self.flipped(job(1), NOW + self.queue.DAMP_SECONDS))
        self.assertEqual(drain, "j1")
        self.assertEqual(verdicts["j2"], "drained for j1")

    def test_an_entry_the_load_no_longer_holds_is_left_alone(self):
        head = job(1)
        self.queue.damped({"j1": self.outside()}, [head], NOW)
        self.assertEqual(self.queue.damped({}, [head], NOW + 30), {})


if __name__ == "__main__":
    unittest.main()
