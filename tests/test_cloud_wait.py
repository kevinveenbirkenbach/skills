"""How soon a waiting cloud agent hears a message and how often it writes its status."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import time
import unittest
import unittest.mock
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

from test_cloud_agent import FIRST, ROOT
from test_cloud_takeover import LINE, TakeoverCase

sys.path.insert(0, str(ROOT / "cloud" / "agent"))
import holder
import lane
import memory
import words

MINUTE = 60


class Clock:
    """Args:
        due: a moment in seconds after the start, and what happens then.
    """

    def __init__(self, due: tuple[float, Callable[[], None]] | None) -> None:
        self.start = self.now = time.time()
        self.due = due

    def time(self) -> float:
        return self.now

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        if self.due and self.now - self.start >= self.due[0]:
            _, happens = self.due
            self.due = None
            happens()


class WaitTest(TakeoverCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(os.chdir, Path.cwd())
        notes = self.home / ".local" / "state" / "cloud-agent"
        self.enterContext(unittest.mock.patch.multiple(memory, SETTINGS=self.home / ".config/cloud-agent/config.json", FOLDER=notes, USE=self.home / ".claude.json"))
        self.enterContext(unittest.mock.patch.dict(os.environ, self.env()))

    def waits(self, clock: Clock, minutes: int, code: int) -> str:
        with unittest.mock.patch.object(words, "time", clock), unittest.mock.patch.object(lane, "time", clock), contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(words.wait(SimpleNamespace(minutes=minutes)), code)
        return said.getvalue()

    def test_a_wait_ends_within_a_minute_after_a_message_was_posted(self) -> None:
        clock = Clock((2.5 * MINUTE, lambda: self.message("say", "good morning", FIRST)))
        self.assertIn("good morning", self.waits(clock, 9, holder.DONE))
        self.assertLess(clock.now - clock.start, 3.5 * MINUTE)
        self.assertIn(FIRST, self.status()["read"])

    def test_waiting_an_hour_without_news_writes_the_status_at_most_once_in_ten_minutes(self) -> None:
        clock = Clock(None)
        while clock.now - clock.start < 60 * MINUTE:
            self.assertIn("no message within 9 minutes", self.waits(clock, 9, holder.DONE))
        written = [line for line in self.forge()["log"] if line.startswith("PATCH")]
        self.assertLessEqual(len(written), 1 + (clock.now - clock.start) // (10 * MINUTE))
        self.assertEqual(self.status()["state"], "waiting")
        self.notes(wrote=0)
        self.said(0, "skill", "kvb-code-clean", "clean")
        self.assertEqual(self.status()["state"], "working")

    def test_a_take_over_ends_the_wait_and_the_agent_never_says_again_that_it_works(self) -> None:
        clock = Clock((2.5 * MINUTE, lambda: self.takes(self.shown(), FIRST)))
        with contextlib.redirect_stderr(io.StringIO()) as told:
            self.waits(clock, 9, holder.TAKEN)
        self.assertLess(clock.now - clock.start, 3.5 * MINUTE)
        self.assertIn(f"{LINE} took this draft over", told.getvalue())
        self.notes(wrote=0)
        self.said(4, "answer", FIRST, "nothing is left on this machine")
        self.assertEqual((self.status()["taken"]["by"], self.status()["state"], self.status()["answered"]), (LINE, "waiting", [FIRST]))


if __name__ == "__main__":
    unittest.main()
