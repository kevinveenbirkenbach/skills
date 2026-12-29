"""Requirement 477 in the browser: an old card opens and says that its page left."""

from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from _probe_files import filed
from hub_support import OPTIONS
from kvb_orchestrator.pagedays import DEFAULTS
from test_hub_card_pages import PICK, CardPagesCase

OUT = base.OUT / "477"
CHROMIUM = shutil.which("chromium")
SIZES = ((1280, 900), (390, 844))


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestCardPageGone(CardPagesCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.old, self.fresh, self.pick = self.review(), self.review(), self.decision(PICK)
        batch = [self.entry("review", item_id, "", "") for item_id in (self.old, self.fresh)]
        self.assertEqual(self.approve(batch, self.signed(batch, self.pin()))[0], 202)
        self.settle(lambda: not self.hub.reviews.pending())
        self.aged(self.hub.reviews, self.old, 31)
        self.swept()

    def test_chromium_an_old_card_says_its_page_left_and_a_fresh_one_opens_it(self):
        cards = {"fresh": f"review:{self.fresh}", "decision": f"decision:{self.pick}", "old": f"review:{self.old}"}
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?w={width}#stream/audit",
                  "probe": filed("opened_card", cards=cards), "shot": str(OUT / f"{width}.png")} for width, height in SIZES]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(SIZES, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                old, fresh, decision = (found["seen"][name] for name in ("old", "fresh", "decision"))
                self.assertEqual((old["question"], old["answer"], old["page"], len(old["gone"])), ("feat: 1", "approved", None, 1), old)
                self.assertIn("left the store", old["gone"][0])
                self.assertEqual((old["title"], decision["title"]), ("Commit card, answered", "Decision card, not answered"))
                self.assertEqual([label for label, value in old["facts"] if value in ("", "not yet", "-")], [], old)
                self.assertEqual((fresh["question"], fresh["page"], fresh["gone"]), ("feat: 2", 200, []), fresh)
                self.assertEqual((decision["options"], decision["gone"], dict(decision["facts"])["Answered"]), ([option["label"] for option in OPTIONS], [], "not yet"), decision)
                self.assertEqual((found["toasts"], found["wide"], [card["inside"] for card in found["seen"].values()]), ([], False, [True] * 3), found)

    def test_chromium_fewer_days_are_signed_and_saved_on_the_hub_rules(self):
        asked = (14, 13)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?days={width}#rules/rules/dialogs",
                  "probe": filed("page_days", days=days), "shot": str(OUT / f"days-{width}.png")} for days, (width, height) in zip(asked, SIZES, strict=True)]
        data = self.drive(steps, self.authenticator())
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for before, found in zip((DEFAULTS["days"], asked[0]), data["results"], strict=True):
            with self.subTest(before=before):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["before"], found["saved"], found["inside"], found["wide"]), (str(before), True, True, False), found)
                self.assertIn("signature stay for ever", found["words"])
        self.assertEqual(self.hub.settings.get()["pages"], {"days": asked[-1]})


if __name__ == "__main__":
    unittest.main()
