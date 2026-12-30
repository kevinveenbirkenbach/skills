from __future__ import annotations

import contextlib
import importlib.util
import os
import sys
import time
import types
import unittest
import unittest.mock
from pathlib import Path

from kvb_org_queue import support as fixtures
from queue_support import Polls


class TestElsewhere(unittest.TestCase):
    def test_a_system_without_the_calls_of_linux_skips_this_file(self) -> None:
        spec = importlib.util.spec_from_file_location("queue_turns_elsewhere", Path(__file__).with_name("test_queue_turns.py"))
        for lacks in ({"fcntl": None}, {"os": types.ModuleType("os")}):
            with self.subTest(lacks), unittest.mock.patch.dict(sys.modules, lacks), self.assertRaises(unittest.SkipTest):
                sys.modules.pop("_linux_only", None)
                spec.loader.exec_module(importlib.util.module_from_spec(spec))


class TestRaces(Polls, fixtures.Commands, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.start_turns()

    def left(self, status: str, at: float) -> None:
        """Args:
            status: of deploy-1, which stands before deploy-2.
            at: when a pass of another hold left a reason for deploy-2.
        """
        second = self.stored(2, "waiting", lock=self.tag, reason="waits", affinity=self.queue.cores.online())
        self.keep({"seq": 2, "entries": [self.stored(1, status, workdir="/w2"), second],
                   "evaluated": {"at": at, "turn": None, "since": at, "tried": [], "order": ["deploy-1", "deploy-2"]}})

    def test_a_turn_measures_anew_when_its_load_grew_old_or_a_grant_came_before_the_pass_has_the_lock(self) -> None:
        self.cfg["load_limits"]["sample_seconds"] = 20
        self.write_config()
        busy, waited, taught = {"cpu": 99.0, "mem": 99.0, "busy": {}}, self.queue.watch.disk, self.queue.learned

        def another_grant(cfg: dict) -> tuple:
            self.keep({**self.store(), "granted_at": time.time()})
            return waited(cfg)

        def another_lesson(*args: object) -> tuple:
            time.sleep(0.6)
            return taught(*args)

        cases = [("neither", taught, waited, 0, 0), ("old after the lesson", another_lesson, waited, 19.5, 1), ("a grant after the lesson", taught, another_grant, 0, 1)]
        for name, lesson, disk, age, measured in cases:
            with self.subTest(name), contextlib.ExitStack() as patched:
                patched.enter_context(fixtures.everywhere(self.queue, "learned", side_effect=lesson))
                patched.enter_context(unittest.mock.patch.object(self.queue.watch, "disk", side_effect=disk))
                self.left("active", time.time())
                self.queue.watch.load.reset_mock()
                self.queue.polled(self.queue.config(), "deploy-2", set(), {**busy, "at": time.time() - age})
                self.assertEqual(self.queue.watch.load.call_count, measured)
                self.assertEqual(self.store()["sample"]["cpu"], 1.0 if measured else 99.0)

    def test_of_two_holds_that_found_the_same_old_lease_one_evaluates_and_the_other_follows(self) -> None:
        self.enterContext(self.queue.belled(self.tag, -1))
        for end in ("stopped", "dead"):
            with self.subTest(end=end):
                places, first = self.taken_over(end == "dead")
                self.assertEqual((places, first.leads()), ([None, (2, "waits")], True))
                first.release()

    def test_a_hold_whose_new_lease_another_one_took_over_before_it_was_renewed_follows(self) -> None:
        long_ago, utime, places = time.time() - 3600, os.utime, []
        self.left("waiting", long_ago)
        self.enterContext(self.queue.belled(self.tag, -1))
        lease = self.root / "queue-evaluate.lock"
        lease.touch()
        utime(lease, (long_ago, long_ago))
        first, second = self.queue.Share("deploy-2"), self.queue.Share("deploy-2")
        for share in (first, second):
            self.addCleanup(share.release)
            share.new = False

        def late(*given: object, **named: object) -> None:
            if not places:
                places.append("second")
                places.append(second.followed(1))
            utime(*given, **named)

        with unittest.mock.patch.object(os, "utime", side_effect=late):
            places.append(first.followed(1))
        self.assertEqual(places, ["second", None, (2, "waits")])

    def taken_over(self, dead: bool) -> tuple[list, object]:
        """Args:
            dead: whether the evaluator before is gone and its lease free,
                not only stopped with the lease in its hand.

        Returns:
            (what followed() said to two holds that found its old lease at
            the same time, the first of them).
        """
        long_ago = time.time() - 3600
        self.left("waiting", long_ago)
        before, first, second = self.queue.Share("deploy-1"), self.queue.Share("deploy-2"), self.queue.Share("deploy-2")
        for share in (before, first, second):
            self.addCleanup(share.release)
            share.new = share is before
        before.followed(1)
        os.utime(self.root / "queue-evaluate.lock", (long_ago, long_ago))
        if dead:
            before.release()
            return [first.followed(1), second.followed(1)], first
        places, seize = [], second.seize

        def seized() -> bool:
            places.append(first.followed(1))
            return seize()

        with unittest.mock.patch.object(second, "seize", side_effect=seized):
            return [second.followed(1), *places][::-1], first


if __name__ == "__main__":
    unittest.main()
