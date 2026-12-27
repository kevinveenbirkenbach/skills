from __future__ import annotations

import sys
import time
import unittest
from collections.abc import Callable

from kvb_org_queue import support as fixtures
from queue_support import NO_DEFECT, RealHolds, stored_yet

STEP_MB = 5
STEPS = 10
GROWTH_KB = 64
WAIT_SECONDS = 120
STEADY = (
    "import os, sys, time\n"
    f"held = [b'\\1' * ({STEP_MB} << 20) for _ in range({STEPS})]\n"
    "while not os.path.exists(sys.argv[1]):\n"
    f"    held.append(b'\\1' * ({GROWTH_KB} << 10))\n"
    "    time.sleep(0.1)\n"
    "while not os.path.exists(sys.argv[2]):\n"
    "    time.sleep(0.05)\n"
)


class TestSettledHoldsStartBesideEachOther(RealHolds, unittest.TestCase):
    write_config = fixtures.Commands.write_config
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.cfg["slot_limits"] = {**self.cfg["slot_limits"], "test": 2}
        self.cfg["load_limits"] = {**self.cfg["load_limits"], "band_low": 60, "band_high": 65}
        self.write_config()
        done = self.run_queue("overrides", "set", "test", "--ram", "30", "--cpu", "1", "--permanent")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.steady, self.stop = self.base / "steady", self.base / "stop"

    def until(self, condition: Callable[[dict[str, dict]], bool]) -> dict[str, dict]:
        deadline = time.monotonic() + WAIT_SECONDS
        state: dict[str, dict] = {}

        def met() -> bool:
            state.clear()
            state.update({e["id"]: e for e in self.entries()})
            return condition(state)

        while not stored_yet(met):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        return state

    def test_the_second_hold_of_a_steady_50_mb_child_starts_within_two_polls_after_the_first_settles(self):
        child = (sys.executable, "-c", STEADY, str(self.steady), str(self.stop))
        first, _ = self.real_hold("first", NO_DEFECT, "test", *child)
        self.until(lambda state: state.get("test-1", {}).get("status") == "active")
        other = self.base / "other"
        other.mkdir()
        second, _ = self.real_hold("second", NO_DEFECT, "test", *child, cwd=other)
        polls: set[float] = set()

        def waited(state: dict[str, dict]) -> bool:
            polls.add(state.get("test-2", {}).get("polled"))
            return len(polls - {None}) > 2

        state = self.until(waited)
        self.assertEqual((state["test-1"]["status"], state["test-1"].get("settled"), state["test-2"]["status"]), ("active", None, "waiting"))
        self.steady.touch()
        before = self.until(lambda state: bool(state["test-1"].get("settled")))["test-2"]["polled"]
        after: set[float] = set()

        def granted(state: dict[str, dict]) -> bool:
            after.add(state["test-2"]["polled"])
            return state["test-2"]["status"] == "active"

        state = self.until(granted)
        self.assertLessEqual(len({polled for polled in after if polled > before}), 2)
        self.assertEqual(state["test-1"]["status"], "active")
        self.stop.touch()
        self.assertEqual((first.wait(timeout=WAIT_SECONDS), second.wait(timeout=WAIT_SECONDS)), (0, 0))


if __name__ == "__main__":
    unittest.main()
