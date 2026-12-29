"""Requirement 387 in the browser: the avatar pulses while the card's work runs."""

from __future__ import annotations

import shutil
import sys
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from _probe_files import filed
from test_hub_card_work import CARDS, OWN, CardWorkCase

OUT = base.OUT / "387"
CHROMIUM = shutil.which("chromium")
PULSE = ["lub-dub-glow"]
BEAT = 1300
RUNS = "its work runs"
FIRST_POLL = 30
WATCHED = 6


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchWorkingAvatar(CardWorkCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.queued(OWN, "active")

    def seen(self, width: int, height: int, ends: bool) -> dict:
        """Args:
            width: the viewport's width.
            height: the viewport's height.
            ends: whether the probe also waits for the end of the work.

        Returns:
            What the probe saw, the page without an error.
        """
        step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?w={width}#tasks/match",
                "probe": filed("working_avatar", busy=CARDS[0], idle=CARDS[1], beat=BEAT, ends=ends), "shot": str(OUT / f"{width}.png")}
        data = self.drive([step], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_the_strip_and_the_head_of_the_busy_card_pulse_inward_and_nothing_moves(self):
        for width, height in ((1280, 900), (390, 844)):
            with self.subTest(width=width):
                found = self.seen(width, height, False)
                self.assertEqual((found["busy"]["token"], found["busy"]["head"], found["busy"]["other"]), (PULSE, PULSE, []), found)
                self.assertEqual((found["idle"]["token"], found["idle"]["head"]), ([], []), found)
                self.assertEqual((RUNS in found["busy"]["label"], RUNS in found["idle"]["label"]), (True, False), found)
                self.assertGreater(len(found["shadows"]), 1, found)
                self.assertEqual([shadow for shadow in found["shadows"] if "inset" not in shadow], [], found)
                self.assertEqual((found["drift"], found["wide"]), ([], False), found)

    def test_chromium_the_pulse_stops_with_the_first_poll_after_the_work_ended(self):
        def end() -> None:
            self.settle(lambda: self.httpd.hub.match_watch.polled is not None)
            self.stopped.wait(WATCHED)
            self.queued(OWN, "done")

        self.stopped = threading.Event()
        ending = threading.Thread(target=end)
        ending.start()
        self.addCleanup(ending.join, FIRST_POLL)
        self.addCleanup(self.stopped.set)
        found = self.seen(1280, 900, True)
        self.assertEqual((found["stopped"], found["polls"] <= 1), (True, True), found)


if __name__ == "__main__":
    unittest.main()
