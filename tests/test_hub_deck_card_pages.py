"""Requirement 477: a card on the deck keeps its page, diff and pictures."""

from __future__ import annotations

import time
import unittest

import _picture_files as files
from _handover_case import HandoverCase, spec
from kvb_orchestrator.handover import DONE_KEPT
from kvb_orchestrator.register import REGISTER
from kvb_orchestrator.skill_scripts import OPERATOR_SCRIPT
from test_hub_card_pages import CardPagesCase

OLD = 31


class TestDeckCardPages(HandoverCase, CardPagesCase):
    def approved_row(self) -> str:
        """Returns:
            The id of a review answered OLD days ago whose approval expired
            and whose operator row still waits.
        """
        review_id = self.requested(spec(str(self.pages)))["structuredContent"]["id"]
        self.hand_over([self.entry("review", review_id, "", "")], self.pin())
        self.lapse(review_id)
        self.aged(self.hub.reviews, review_id, OLD)
        return review_id

    def closed(self) -> None:
        done = self.scripts.run(OPERATOR_SCRIPT, ["done", "commit-x"])
        self.assertEqual(done["code"], 0, done)

    def test_an_expired_approval_keeps_page_and_diff_until_its_row_is_closed(self):
        review_id = self.approved_row()
        self.assertIn(f"review:{review_id}", self.hub.deck_sources(time.time()))
        self.assertEqual(self.swept()["files"], 0)
        card = self.match_cards()[f"review:{review_id}"]
        self.assertEqual((card["blocked_kind"], self.get(f"/reviews/{review_id}/page")[0]), ("approval_expired", 200))
        self.closed()
        self.assertGreater(self.swept()["files"], 0)
        self.assertEqual(self.get(f"/reviews/{review_id}/page")[0], 410)

    def test_a_card_that_just_ran_keeps_its_page_while_match_says_done(self):
        review_id = self.approved_row()
        job, = self.hub.jobs.listed()
        self.hub.jobs.change(job["id"], {"status": "done", "code": 0, "finished": time.time()})
        self.closed()
        self.assertEqual(self.match_cards()[f"review:{review_id}"]["blocked_kind"], "done")
        self.assertEqual((self.swept()["files"], self.get(f"/reviews/{review_id}/page")[0]), (0, 200))
        self.hub.jobs.change(job["id"], {"finished": time.time() - DONE_KEPT - 1})
        self.assertNotIn(f"review:{review_id}", self.match_cards())
        self.assertGreater(self.swept()["files"], 0)

    def test_a_register_nobody_can_read_keeps_every_answered_review_and_decision(self):
        review_id = self.approved_row()
        register = self.hub.council / REGISTER
        kept = register.read_bytes()
        register.write_bytes(kept[:-20])
        self.assertEqual((self.hub.deck_sources(time.time()), self.swept()["files"]), (None, 0))
        register.write_bytes(kept)
        self.assertEqual((self.swept()["files"], self.get(f"/reviews/{review_id}/page")[0]), (0, 200))

    def test_a_decided_card_whose_row_is_open_keeps_its_pictures(self):
        path = self.pages / "sky.png"
        path.write_bytes(files.png(4, 4, (1, 2, 3), b""))
        row = {**spec(str(self.pages)), "command": "make install"}
        options = [{"label": "Yes", "description": "Install", "row": row, "pictures": [{"path": str(path), "text": "The hub after it"}]}, {"label": "No", "description": "Leave it"}]
        result = self.tool("decision_request", {"question": "Install it?", "options": options, "agent": "Skills", "recommended": "Yes"})
        self.assertFalse(result["isError"], result)
        decision_id = result["structuredContent"]["id"]
        self.hand_over([self.entry("decision", decision_id, "Yes", "")], self.pin())
        self.aged(self.hub.decisions, decision_id, OLD)
        self.assertEqual(self.swept()["files"], 0)
        shown, = self.match_cards()[f"decision:{decision_id}"]["pictures"]
        self.assertEqual((shown["src"], self.get(shown["src"])[0]), (f"/api/pictures/{decision_id}/1", 200))
        self.closed()
        self.assertEqual((self.swept()["files"], self.get(shown["src"])[0]), (1, 404))

    def test_a_row_without_a_job_still_names_the_card_that_handed_it_over(self):
        review_id = self.requested({**spec(str(self.pages)), "command": "make install"})["structuredContent"]["id"]
        self.hand_over([self.entry("review", review_id, "", "")], self.pin())
        for job in self.hub.jobs.listed():
            self.hub.jobs.remove(job["id"])
        self.assertEqual(self.hub.deck_sources(time.time()), {f"review:{review_id}"})


if __name__ == "__main__":
    unittest.main()
