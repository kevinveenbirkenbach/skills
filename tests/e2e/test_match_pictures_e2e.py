"""Requirement 483 in the browser: pictures small, large, side by side and signed."""

from __future__ import annotations

import shutil
import sys
import threading
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _picture_files as files
import hub_e2e_kit as base
from _probe_files import filed
from hub_support import signing
from kvb_orchestrator import batches
from test_gamepad_e2e import PAD
from test_hub_pictures import BLUE, GREEN, QUESTION, RED, PicturesCase

OUT = base.OUT / "483"
CHROMIUM = shutil.which("chromium")
SIZES = ((1920, 1080), (1280, 900), (390, 844))
SKIES = (("Evening", RED, (640, 400)), ("Morning", BLUE, (300, 500)), ("Night", GREEN, (800, 200)))
TEXTS = ["The hub today", *(f"The hub with the {name.lower()} sky" for name, _, _ in SKIES)]
TYPED = "None of them"
A_BUTTON, D_DOWN = 0, 13


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchPictures(PicturesCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        shown = [{"path": self.picture("today.png", files.png(500, 300, (90, 90, 90), b"")), "text": TEXTS[0]}]
        options = [{"label": name, "description": f"The {name.lower()} sky over the harbour", "pictures": [{"path": self.picture(f"{name}.png", files.png(*size, colour, b"")), "text": text}]}
                   for (name, colour, size), text in zip(SKIES, TEXTS[1:], strict=True)]
        result = self.tool("decision_request", {"question": QUESTION, "options": options, "agent": "Skills", "recommended": SKIES[0][0], "pictures": shown})
        self.assertFalse(result["isError"], result)
        self.decision_id = result["structuredContent"]["id"]

    def themed(self, theme: str) -> None:
        settings = self.hub.settings
        settings.put({**settings.get(), "theme": theme}, settings.get())

    def step(self, name: str, width: int, height: int, probe: str) -> dict:
        return {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{name}#tasks/match", "until": ["the front card", "document.querySelector('#main .match-card.front')"], "probe": probe, "shot": str(OUT / f"{name}.png")}

    def seen(self, steps: list[dict], *more: object) -> list[dict]:
        data = self.drive(steps, *more)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        return data["results"]

    def check_small(self, small: dict) -> None:
        self.assertEqual([(row["option"], row["pictures"]) for row in small["rows"]], [(name, [[text, *size]]) for (name, _, size), text in zip(SKIES, TEXTS[1:], strict=True)])
        self.assertEqual((small["card"], small["within"], small["outside"], small["wide"]), (TEXTS[:1], True, 0, False), small)
        self.assertEqual(small["names"], [f"Show large: {text}" for text in TEXTS])

    def check_paired(self, paired: dict, beside: bool) -> None:
        """Args:
            paired: where the two large pictures lie.
            beside: whether the screen is wide enough to set them side by
                side; they lie below each other on a narrow one.
        """
        (left, top), (right, below) = paired["boxes"]
        self.assertEqual((right > left, below > top, paired["within"]), (beside, not beside, True), paired)

    def test_chromium_small_beside_the_option_large_by_key_and_click_and_the_answer_so_far_stays(self):
        keys = ["ArrowRight", "ArrowRight", "ArrowLeft", "s"]
        for theme in ("light", "dark"):
            self.themed(theme)
            steps = [self.step(f"{theme}-{width}", width, height, filed("picture_card", count=4, typed=TYPED, keys=keys, stays=False)) for width, height in SIZES]
            for (width, _), found in zip(SIZES, self.seen(steps, None), strict=True):
                with self.subTest(theme=theme, width=width):
                    self.check_small(found["small"])
                    self.check_paired(found["paired"], width > 640)
                    self.assertEqual(found["seen"], [TEXTS[:1], TEXTS[1:2], TEXTS[2:3], TEXTS[1:2], TEXTS[1:3]])
                    self.assertEqual((found["closed"], found["focus"], found["kept"], found["clicked"], found["decided"]), (True, f"/api/pictures/{self.decision_id}/1", TYPED, TEXTS[-1:], []), found)
            large = [self.step(f"{theme}-large-{width}", width, height, filed("picture_card", count=4, typed="", keys=["ArrowRight", "s"], stays=True)) for width, height in SIZES]
            self.seen(large, None)

    def test_chromium_a_gamepad_opens_and_turns_the_pictures_and_decides_nothing(self):
        found, = self.seen([self.step("pad", 1280, 900, filed("picture_pad", count=4, a=A_BUTTON, down=D_DOWN))], None, "cdp.mjs", CHROMIUM, PAD)
        self.assertEqual((found["first"], found["second"], found["pair"], found["decided"]), (TEXTS[:1], TEXTS[1:2], TEXTS[1:3], []), found)
        self.assertNotEqual(found["reached"], "")

    def picked(self, states: list[str], returns: bool, reloads: bool) -> list[dict]:
        """Args:
            states: what the frames of the card show when an option is
                picked.
            returns: whether the release sends the card back to the deck.
            reloads: whether the page loads anew between pick and release.

        Returns:
            What the pick and the release saw.
        """
        pick = self.step("pick", 1280, 900, filed("picture_pick", states=states, choice=SKIES[1][0]))
        release = self.step("release", 1280, 900, filed("picture_release", returns=returns))
        address = f"http://localhost:{self.port}/?keep-typed"
        steps = [{**pick, "url": f"{address}#tasks/match"}, {**release, "url": f"{address}{'=again' if reloads else ''}#tasks/match"}]
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            found = self.seen(steps, self.authenticator())
            self.drained()
        self.assertEqual((found[0]["ready"], found[1]["done"]), (True, True), found)
        return found

    def check_unsigned(self, states: list[str], reloads: bool) -> list[dict]:
        """Args:
            states: as picked() takes them.
            reloads: as picked() takes it.

        Returns:
            picked() of a card that came back to the deck with the name of
            the picture nobody saw, still open and without a message.
        """
        before = len(self.hub.messages.listed())
        found = self.picked(states, True, reloads)
        self.assertIn("This page has not shown a picture of the card: ", " ".join(found[1]["told"]))
        self.assertEqual((self.hub.decisions.get(self.decision_id)["status"], len(self.hub.messages.listed())), ("pending", before), found)
        return found

    def signed_pick(self) -> str:
        """Returns:
            The item a signature over the pick of picked() holds.
        """
        pictures = self.hub.decisions.get(self.decision_id)["pictures"]
        return signing.item_hash(signing.choice_item("Skills", self.decision_id, QUESTION, SKIES[1][0], signing.documents_digest(signing.pictures_shown(pictures))))

    def test_chromium_a_pick_signs_the_pictures_it_showed(self):
        found = self.picked(["shown"] * 4, False, False)
        self.assertEqual(self.choice(self.decision_id), SKIES[1][0], found)
        self.assertIn(self.signed_pick(), self.hub.messages.listed()[-1]["proof"]["payload"]["items"])
        step = {**self.step("audit", 1280, 900, filed("opened_card", cards={"answered": f"decision:{self.decision_id}"})),
                "url": f"http://localhost:{self.port}/#stream/audit", "until": ["the audit log", "document.querySelector('#main .audit-row')"]}
        opened = self.seen([step], None)[0]["seen"]["answered"]
        self.assertEqual((opened["answer"], opened["pictures"], opened["gone"]), (SKIES[1][0], TEXTS, []), opened)

    def test_chromium_a_yes_or_no_card_shows_its_pictures_and_loads_nothing_from_outside(self):
        self.hub.decisions.decide(self.decision_id, {"status": "decided", "choice": SKIES[0][0]})
        shown = [{"path": str(self.pages / "today.png"), "text": TEXTS[0]}]
        options = [{"label": "Yes", "description": "Ship it", "pictures": [{"path": str(self.pages / "Evening.png"), "text": TEXTS[1]}]}, {"label": "No", "description": "Leave it"}]
        result = self.tool("decision_request", {"question": "Ship this sky?", "options": options, "agent": "Skills", "recommended": "Yes", "pictures": shown})
        self.assertFalse(result["isError"], result)
        steps = [self.step(f"pair-{width}", width, height, filed("picture_pair", count=2)) for width, height in SIZES]
        for found in self.seen(steps, None):
            self.assertEqual((found["options"], found["alt"], found["inside"], found["foreign"]), (0, TEXTS[:2], True, []), found)
            self.assertEqual((found["named"], found["spoken"]), ([None, "Yes"], [f"Show large: {TEXTS[0]}", f"Show large: Yes: {TEXTS[1]}"]), found)

    def test_chromium_a_picture_that_is_not_the_one_sent_is_named_and_the_card_waits_for_the_operator(self):
        (self.store / f"{self.decision_id}.decision-picture-3").write_bytes(files.png(4, 4, RED, b""))
        found = self.check_unsigned(["shown", "shown", "failed", "shown"], False)
        self.assertEqual(found[0]["words"], [f"Picture not loaded, open it to try again: {TEXTS[2]}"])
        self.assertIn(TEXTS[2], found[1]["told"][0])

    def test_chromium_a_pick_while_a_picture_still_loads_is_never_signed(self):
        real, answers = type(self.hub).picture, threading.Event()
        self.addCleanup(answers.set)

        def slow(hub: object, decision_id: str, number: int) -> tuple[str, bytes]:
            if number == 3:
                answers.wait(60)
            return real(hub, decision_id, number)

        with unittest.mock.patch.object(type(self.hub), "picture", slow):
            self.check_unsigned(["shown", "shown", "loading", "shown"], False)

    def test_chromium_a_pick_with_a_failed_picture_is_not_signed_after_a_reload_either(self):
        file = self.store / f"{self.decision_id}.decision-picture-3"
        kept = file.read_bytes()
        file.write_bytes(b"")
        with unittest.mock.patch.object(type(self.hub), "picture", autospec=True, side_effect=self.healed(file, kept)):
            self.check_unsigned(["shown", "shown", "failed", "shown"], True)

    def test_chromium_a_picture_that_failed_loads_when_it_is_opened_and_the_pick_goes_out(self):
        file = self.store / f"{self.decision_id}.decision-picture-3"
        kept = file.read_bytes()
        file.write_bytes(b"")
        step = self.step("again", 1280, 900, filed("picture_again", count=4, choice=SKIES[1][0], wanted=TEXTS[2]))
        with unittest.mock.patch.object(batches, "UNDO", 0.3), unittest.mock.patch.object(type(self.hub), "picture", autospec=True, side_effect=self.healed(file, kept)):
            found, = self.seen([step], self.authenticator())
            self.drained()
        self.assertEqual((found["before"], found["large"], found["after"], found["gone"]), ("failed", "shown", "shown", True), found)
        self.assertEqual(self.choice(self.decision_id), SKIES[1][0], found)

    def healed(self, file: Path, kept: bytes) -> object:
        """Args:
            file: the broken copy of a picture.
            kept: its content before.

        Returns:
            Pictures.picture() that writes the copy back once it was asked
            for it.
        """
        real = type(self.hub).picture

        def asked(hub: object, decision_id: str, number: int) -> tuple[str, bytes]:
            try:
                return real(hub, decision_id, number)
            finally:
                if number == 3:
                    file.write_bytes(kept)

        return asked


if __name__ == "__main__":
    unittest.main()
