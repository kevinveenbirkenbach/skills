from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots
from kvb_orchestrator import harbour_steer
from test_circles_channels_e2e import HANDS, SIZES
from test_harbour_steer_e2e import INIT, LENS, REPO, SteerCase

OUT = shots("hub-405-shots")
LOOK = (HERE / "replay_hands.js").read_text(encoding="utf-8")
PIER = f"repo:{REPO}"
SPOT = f'.harbour-spot[data-entity="{PIER}"]'
STAGE = ".harbour-stage"


def looked(what: str, **given: object) -> str:
    return LOOK.replace("PAGE_HELPERS;", base.HELPERS).replace("ASKED_HERE", json.dumps([what, given]))


def pressed(hand: str, label: str, key: str) -> dict:
    return {"click": f'.harbour-replay [aria-label="{label}"]'} if hand == "mouse" else {"tabTo": STAGE, "keys": [key]}


def moves(hand: str) -> tuple[dict, list[dict]]:
    """Returns:
        How that hand opens the menu of the harbour, and then starts a
        workbench from it.
    """
    if hand == "mouse":
        return {"menu": SPOT}, [{"click": "[data-e2e-pick]"}]
    return {"tabTo": SPOT, "keys": ["ContextMenu"]}, [{"keys": [*"workbench", "Enter"]}]


@needs_chromium
class TestHarbourReplay(SteerCase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def driven(self, size: tuple[int, int], hand: str) -> None:
        shot = {"shot": str(OUT / f"chromium-{size[0]}-replay-{hand}.png")}
        menu, run = moves(hand)
        steps = [
            {"url": f"{self.page_url}?405-{hand}-{size[0]}#harbour/bay", "probe": looked("ready", id=PIER)},
            {"probe": looked("clock", live=True)}, pressed(hand, "One minute back", ","), {**pressed(hand, "One minute back", ","), "probe": looked("clock", live=False), **shot},
            {**pressed(hand, "One minute on", "."), "probe": looked("clock", live=False)},
            {**menu, "probe": looked("menu", label="New workbench"), "shot": str(OUT / f"chromium-{size[0]}-held-{hand}.png")}, *run, {"probe": looked("told")},
            {**pressed(hand, "Live", "End"), "probe": looked("clock", live=True)}, {**menu, "probe": looked("menu", label="New workbench")},
        ]
        data = self.drive([{"width": size[0], "height": size[1], **step} for step in steps], self.authenticator(), init=INIT.replace("@LENS@", json.dumps(LENS)))
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.checked([value for value in data["results"] if value is not None])

    def checked(self, found: list[dict]) -> None:
        self.assertEqual([value for value in found if "error" in value or value["wide"]], [])
        ready, live, back, on, held, told, again, free = found
        self.assertTrue(ready["spot"])
        self.assertEqual((live["shown"], live["off"]), ("Live", [True, True]))
        self.assertEqual((back["shown"], back["off"]), (back["hour"], [False, False]))
        self.assertAlmostEqual(on["at"] - back["at"], 60, delta=0.01)
        self.assertGreater(back["now"] - back["at"], 119)
        self.assertIn("New workbench", [label for label, _, _ in held["rows"]])
        self.assertEqual([row for row in held["rows"] if row[1] != "true" or "replay" not in row[2]], [])
        self.assertIn("replay", told["toast"])
        self.assertLessEqual(set(told["sent"]), {harbour_steer.QUAY_ROUTE})
        self.assertEqual(again["shown"], "Live")
        self.assertEqual({off for _, off, _ in free["rows"]}, {None})

    def test_the_past_can_be_looked_at_but_not_steered_on_a_phone_by_mouse(self):
        self.driven(SIZES[0], HANDS[0])

    def test_the_past_can_be_looked_at_but_not_steered_on_a_phone_by_keyboard(self):
        self.driven(SIZES[0], HANDS[1])

    def test_the_past_can_be_looked_at_but_not_steered_on_a_desktop_by_mouse(self):
        self.driven(SIZES[1], HANDS[0])

    def test_the_past_can_be_looked_at_but_not_steered_on_a_desktop_by_keyboard(self):
        self.driven(SIZES[1], HANDS[1])


if __name__ == "__main__":
    base.unittest.main()
