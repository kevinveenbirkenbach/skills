"""Requirement 420 in the browser: an expired card keeps its place and declines."""

from __future__ import annotations

import shutil
import sys
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from _handover_case import HandoverCase, spec
from _probe_files import filed
from kvb_orchestrator import batches
from kvb_orchestrator.skill_scripts import RADIO

OUT = base.OUT / "420"
CHROMIUM = shutil.which("chromium")
FEEDBACK = "rebase first, then ask again"
POLLS = 3
WATCHED = 7000


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchExpiredDecline(HandoverCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills session")
        self.radioed: list[str] = []
        run = self.scripts.run

        def recorded(script: str, args: list[str]) -> dict:
            if script != RADIO:
                return run(script, args)
            self.radioed.append(args[-1])
            return {"command": "radio.py", "code": 0, "stdout": "", "stderr": ""}

        self.scripts.run = recorded

    def handed(self, slug: str) -> str:
        """Returns:
            The id of a review whose approval handed the row operator/slug
            to the runner, which has not taken it yet.
        """
        review_id = self.requested({**spec(str(self.pages)), "slug": slug}, diff=base.SHIPPED)["structuredContent"]["id"]
        self.hand_over([self.entry("review", review_id, "", "")], self.pin())
        self.settle(lambda: f"review:{review_id}" in self.match_cards())
        return review_id

    def step(self, width: int, height: int, review_id: str, stage: str) -> dict:
        polls, watched = (POLLS, WATCHED) if stage == "sheet" else (0, 0)
        probe = filed("expired_decline", card=f"review:{review_id}", feedback=FEEDBACK, polls=polls, watched=watched, decline=stage != "sheet", release=stage == "released")
        return {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-{stage}#tasks/match", "probe": probe, "shot": str(OUT / f"chromium-{width}-{stage}.png")}

    def declined(self, width: int, height: int) -> None:
        """Args:
            width: the width of the screen.
            height: its height; the deck also holds a row the runner still
                has.
        """
        lapsed = self.handed("commit-x")
        self.handed("commit-y")
        self.settle(lambda: len(self.radioed) == 2)
        self.lapse(lapsed)
        self.radioed.clear()
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([self.step(width, height, lapsed, stage) for stage in ("sheet", "decided", "released")], self.authenticator())
            self.drained()
        sheet, decided, released = data["results"]
        self.assertNotIn("error", sheet, sheet)
        card = f"review:{lapsed}"
        self.assertEqual(len(sheet["orders"][0]), 2, sheet)
        self.assertIn(card, sheet["orders"][0])
        self.assertEqual({tuple(order) for order in sheet["orders"]}, {tuple(sheet["orders"][0])}, sheet)
        self.assertGreaterEqual(sheet["polled"], POLLS)
        for found in (sheet, decided, released):
            with self.subTest(width=width, found=len(found)):
                self.assertEqual(found["stamp"], ["approval_expired", "APPROVAL EXPIRED"], found)
                self.assertFalse(found["reject"][0], found)
                self.assertTrue(found["reject"][1].startswith("Decline: its approval expired"), found)
                self.assertEqual((found["sheet"], found["tabs"], found["wide"]), (True, [], False), found)
                self.assertEqual(found["named"], ["Decline", "Decline"], found)
        self.assertEqual((decided["row"], decided["releaseWide"]), (["reject", "false", "Decline (expired)", FEEDBACK], False), decided)
        self.assertTrue(released["gone"], released)
        self.assertEqual([text.split("] ", 1)[1].partition(", tree ")[0] for text in self.radioed], [f"declined: commit-x (review {lapsed}"])
        self.assertTrue(self.radioed[0].endswith(f"feedback: {FEEDBACK}"), self.radioed)

    def test_chromium_declines_an_expired_approval_at_desktop_width(self):
        self.declined(1366, 768)

    def test_chromium_declines_an_expired_approval_at_660(self):
        self.declined(660, 900)


if __name__ == "__main__":
    unittest.main()
