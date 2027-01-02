from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

import hub_e2e_kit as base
import match_deck_kit as deck_kit

PROBES = Path(__file__).resolve().parent / "probes"
PHONE, DESK = (390, 844), (1920, 1080)
CARD = (PROBES / "front_card.js").read_text(encoding="utf-8")


class Press(NamedTuple):
    """Args:
        size: the window's width and height.
        by: mouse for a press and release at the button's middle, keyboard
            for Tab presses up to it and Enter.
        signed: how often the hub's passkey signed before.
    """

    size: tuple[int, int]
    by: str
    signed: int


class AnswerKit:
    """Answers cards with a real pointer and with real keys; a test class takes it beside HubCase."""

    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def probed(self, name: str, arguments: dict) -> str:
        """Args:
            name: the file below probes/ that holds the browser's steps.
            arguments: what the steps read beside the helpers.
        """
        steps = (PROBES / f"{name}.js").read_text(encoding="utf-8")
        helpers = "{all, sleep, text, until, screenShown, inboxShown, card, pick, seeFiles}"
        return f"(async () => {{{base.HELPERS}{CARD}{deck_kit.WALK}return ({steps.strip()})({helpers}, {json.dumps(arguments)});}})()"

    def answered(self, view: str, press: Press, path: list[dict], shot: str) -> list[dict]:
        """Args:
            view: the task view, match or operator.
            press: the window and the input.
            path: the probe's arguments per step; the button a step names as
                next is the one the input after it presses.
            shot: the name of the pictures, one per step.

        Returns:
            What each step found. A first walk without an input finds where
            the buttons stand, and it answers nothing: the last press of a
            path is the one that signs.
        """
        base.OUT.mkdir(parents=True, exist_ok=True)
        width, height = press.size
        url = f"http://localhost:{self.port}/#tasks/{view}"
        plain = [{"width": width, "height": height, "wait": 0, "probe": self.probed("card_answers", step)} for step in path]
        plain[0]["url"] = url
        if press.by == "mouse":
            dry = [{**step, "probe": self.probed("card_answers", {**taken, "press": "next" in after and "next" in taken})} for step, taken, after in zip(plain[:-1], path[:-1], path[1:], strict=True)]
            found = self.drive(dry, None)["results"]
            for step, seen in zip(plain[1:], found, strict=True):
                self.assertTrue(seen.get("free"), (shot, found))
                step["drag"] = [seen["at"], seen["at"]]
        else:
            for step, taken in zip(plain[1:], path[:-1], strict=True):
                step.update({"tabTo": taken["next"], "keys": ["Enter"]})
        for index, step in enumerate(plain):
            step["shot"] = str(base.OUT / f"chromium-{width}-{shot}-{press.by}-{index}.png")
        return self.drive(plain, {**self.authenticator(), "signCount": press.signed})["results"]
