from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from _channels_case import ALICE, CAROL, ROOMS
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import threads
from test_circles_channels_e2e import (
    HANDS,
    SIZES,
    WORDS,
    HandsCase,
    done,
    looked,
    turned,
)
from test_hub_matrix import reply

OUT = shots("hub-374-shots")
ROWS = [["Alice", "mail", "open", "open", "unknown", "seen"], ["Alice", "matrix", "seen", "seen", "seen", "seen"], ["Carol", "matrix", "seen", "seen", "open", "open"], ["Ada", "radio", "seen", "seen", "open", "open"], ["Bo", "radio", "seen", "seen", "open", "open"]]


@needs_chromium
class TestThreadTracking(HandsCase):
    def answered(self) -> str:
        """Returns:
            A thread whose message Alice read and answered on Matrix, and
            answered by mail although the mail server refused the message.
        """
        self.channel("all", ["team"], ["radio", "matrix", "mail"])
        self.box.refused = {"alice@example.org"}
        thread = threads.fresh_id()
        self.assertEqual(self.worded("all", thread, WORDS)[0], 200)
        self.matrix_runs()
        self.mail_runs()
        later = int(time.time() * 1000) + 2000
        event = next(f"$sent{at}" for at, (room, _) in enumerate(self.homeserver.posted(), 1) if room == ROOMS[ALICE])
        answer = reply("$r1", ALICE, later, "I am in")
        answer["content"]["m.relates_to"] = {"m.in_reply_to": {"event_id": event}}
        self.homeserver.events = {ROOMS[ALICE]: [answer], ROOMS[CAROL]: [reply("$r2", CAROL, later, "Something else")]}
        self.homeserver.receipts = {ROOMS[ALICE]: [{event: {"m.read": {ALICE: {"ts": later}}}}]}
        self.box.arrive("Alice <alice@example.org>", "Re: All", "By mail too", {"In-Reply-To": self.mail_id(thread, "Alice")})
        self.matrix_runs()
        self.mail_runs()
        return thread

    def opened(self, size: tuple[int, int]) -> None:
        OUT.mkdir(parents=True, exist_ok=True)
        thread = self.answered()
        for hand in HANDS:
            with self.subTest(width=size[0], hand=hand):
                self.threads_paged(size, hand, thread)

    def threads_paged(self, size: tuple[int, int], hand: str, thread: str) -> None:
        open_it = {**done(hand, f'[data-thread-open="{thread}"]'), "probe": looked("thread"), "shot": str(OUT / f"chromium-{size[0]}-thread-{hand}.png")}
        (found,) = self.walked(size, "rules/circles", [turned(hand, "Messages and answers"), open_it])
        self.assertEqual((found["rows"], found["problems"]), (ROWS, ["550 5.1.1 <the recipient>: user unknown"]))
        self.assertEqual(sorted(found["answers"]), [["Alice", "By mail too"], ["Alice", "I am in"]])

    def test_the_thread_shows_every_mark_and_answer_on_a_phone(self):
        self.opened(SIZES[0])

    def test_the_thread_shows_every_mark_and_answer_on_a_desktop(self):
        self.opened(SIZES[1])


if __name__ == "__main__":
    unittest.main()
