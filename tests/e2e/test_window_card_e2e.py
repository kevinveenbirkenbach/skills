from __future__ import annotations

import sys
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from _answer_support import DESK, PHONE, AnswerKit, Press
from _signoff_case import LEAVER
from _window_case import WindowCase
from hub_e2e_browser import needs_chromium
from kvb_orchestrator import batches

OPTION = "#main .match-card.front .option[role=radio]:nth-of-type({0})"
AT = {"Closed": 1, "It stays open": 2}
RELEASE = "#main .match-actions .match-release"


@needs_chromium
class TestWindowCard(AnswerKit, WindowCase):
    def pressed(self, press: Press, label: str) -> None:
        """Args:
            press: the window and the input.
            label: the answer the operator gives.
        """
        self.ordered()
        self.looked()
        card = self.card()
        path = [
            {"stage": "match", "id": f"decision:{card}", "next": OPTION.format(AT[label])},
            {"stage": "release", "next": RELEASE},
            {"stage": "gone", "id": f"decision:{card}"},
        ]
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            found = self.answered_by(press, path)
            self.settle(lambda: self.httpd.hub.decisions.get(card)["choice"] == label)
        self.assertEqual(([step.get("wide") for step in found[:1]], found[1].get("release"), found[-1].get("gone")), ([False], True, True), found)
        self.assertEqual(LEAVER in self.bound(), label != "Closed")

    def answered_by(self, press: Press, path: list[dict]) -> list[dict]:
        return AnswerKit.answered(self, "match", press, path, "552-window")

    def test_at_390_px_by_mouse_the_window_is_closed(self):
        self.pressed(Press(PHONE, "mouse", 0), "Closed")

    def test_at_390_px_by_keyboard_the_window_stays_open(self):
        self.pressed(Press(PHONE, "keyboard", 0), "It stays open")

    def test_at_1920_px_by_mouse_the_window_stays_open(self):
        self.pressed(Press(DESK, "mouse", 0), "It stays open")

    def test_at_1920_px_by_keyboard_the_window_is_closed(self):
        self.pressed(Press(DESK, "keyboard", 0), "Closed")


if __name__ == "__main__":
    unittest.main()
