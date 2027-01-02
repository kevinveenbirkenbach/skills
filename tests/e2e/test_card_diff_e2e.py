from __future__ import annotations

import sys
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from _answer_support import DESK, PHONE, AnswerKit, Press
from _match_support import staged_repo
from hub_e2e_browser import needs_chromium
from kvb_orchestrator import batches
from test_hub_card_diff import AGAIN, AGENT, CardDiffCase

ACCEPT = "#main .match-actions .match-accept"
REJECT = "#main .match-actions .match-reject"
CONFIRM = ".match-feedback-reject"
GRANT = '#main [data-ref="{}"] button[aria-label^="Grant"]'
DENY = '#main [data-ref="{}"] .deny-split .btn.danger:not([aria-haspopup])'
RELEASE = "#main .match-actions .match-release"
FILES = ["app.py", "notes.md"]
BLOCKED = {"match": "match", "operator": "list"}


@needs_chromium
class TestCardDiff(AnswerKit, CardDiffCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", AGENT)

    def undone(self, name: str) -> str:
        """Returns:
            The id of a review without a shipped diff whose release was taken
            back while its runner drew on.
        """
        place = self.work / name
        place.mkdir()
        review, _ = self.drawn_of(staged_repo(place), "feature/match")
        self.take_back(review, self.pin())
        return review

    def called(self, name: str) -> str:
        place = self.work / name
        place.mkdir()
        return self.commit_ask(staged_repo(place))

    def ended(self, review: str, ask: str) -> tuple[str, str]:
        return self.status(review), self.ask_status(ask, "0")

    def in_match(self, press: Press, accepted: str, refused: str, ends: tuple[str, str]) -> None:
        ids = {"review": self.undone("review"), "ask": self.called("ask")}
        path = [
            {"stage": "match", "id": f"{accepted}:{ids[accepted]}", "next": ACCEPT},
            {"stage": "match", "id": f"{refused}:{ids[refused]}", "next": REJECT},
            {"stage": "sheet", "next": CONFIRM},
            {"stage": "release", "next": RELEASE},
            {"stage": "gone", "id": f"{accepted}:{ids[accepted]}"},
        ]
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            found = self.answered("match", press, path, "553-match")
            self.assertTrue(found[-1].get("gone"), found)
            self.settle(lambda: self.ended(ids["review"], ids["ask"]) == ends)
        self.assertEqual([step["files"] for step in found[:2]], [FILES, FILES], found)
        self.assertEqual([step["loading"] for step in found[:2]], [False, False], found)

    def test_match_at_390_px_by_mouse_approves_the_commit_and_refuses_the_command(self):
        self.in_match(Press(PHONE, "mouse", 0), "review", "ask", ("approved", "denied"))

    def test_match_at_390_px_by_keyboard_approves_the_command_and_refuses_the_commit(self):
        self.in_match(Press(PHONE, "keyboard", 0), "ask", "review", ("rejected", "allowed"))

    def test_match_at_1920_px_by_mouse_approves_the_command_and_refuses_the_commit(self):
        self.in_match(Press(DESK, "mouse", 0), "ask", "review", ("rejected", "allowed"))

    def test_match_at_1920_px_by_keyboard_approves_the_commit_and_refuses_the_command(self):
        self.in_match(Press(DESK, "keyboard", 0), "review", "ask", ("approved", "denied"))

    def in_list(self, press: Press, accepted: str, refused: str, ends: tuple[str, str]) -> None:
        made = {"review": self.undone, "ask": self.called}
        ids = {}
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            for signed, (kind, button) in enumerate(((refused, DENY), (accepted, GRANT))):
                ids[kind] = made[kind](kind)
                row = f"{kind}:{ids[kind]}"
                found = self.answered("operator", press._replace(signed=signed), [{"stage": "list", "id": row, "next": button.format(row)}, {"stage": "gone", "id": row}], f"553-list-{kind}")
                self.assertEqual((found[0]["files"], found[1]["gone"]), (FILES, True), found)
            self.settle(lambda: self.ended(ids["review"], ids["ask"]) == ends)

    def test_the_list_at_390_px_by_mouse_approves_the_command_and_refuses_the_commit(self):
        self.in_list(Press(PHONE, "mouse", 0), "ask", "review", ("rejected", "allowed"))

    def test_the_list_at_390_px_by_keyboard_approves_the_commit_and_refuses_the_command(self):
        self.in_list(Press(PHONE, "keyboard", 0), "review", "ask", ("approved", "denied"))

    def test_the_list_at_1920_px_by_mouse_approves_the_commit_and_refuses_the_command(self):
        self.in_list(Press(DESK, "mouse", 0), "review", "ask", ("approved", "denied"))

    def test_the_list_at_1920_px_by_keyboard_approves_the_command_and_refuses_the_commit(self):
        self.in_list(Press(DESK, "keyboard", 0), "ask", "review", ("rejected", "allowed"))

    def blocked(self, view: str, press: Press, button: str) -> None:
        """Args:
            view: the task view.
            press: the window and the input that refuses the card.
            button: the selector of its refusal.
        """
        review = self.undone(f"{view}-{press.size[0]}")
        self.httpd.hub.merge_previews.remove(f"review:{review}")
        self.forge("review", review)
        row = f"review:{review}"
        path = [{"stage": BLOCKED[view], "id": row, "next": button.format(row)}, {"stage": "gone", "id": row}]
        if view == "match":
            path[1:1] = [{"stage": "sheet", "next": CONFIRM}, {"stage": "release", "next": RELEASE}]
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            found = self.answered(view, press, path, f"553-{view}-blocked")
            self.assertEqual((found[0]["files"], found[0]["loading"], found[0]["approve"]), ([], False, False), found)
            self.assertIn(AGAIN, found[0]["why"], found)
            self.assertTrue(found[-1].get("gone"), found)
            self.settle(lambda: self.status(review) == "rejected")

    def test_a_commit_card_whose_stored_diff_does_not_fit_offers_no_approval_says_what_is_missing_and_is_refused(self):
        for signed, (view, size, by, button) in enumerate((("match", PHONE, "keyboard", REJECT), ("match", DESK, "mouse", REJECT), ("operator", PHONE, "mouse", DENY), ("operator", DESK, "keyboard", DENY))):
            with self.subTest(view=view, size=size, by=by):
                self.blocked(view, Press(size, by, signed), button)


if __name__ == "__main__":
    unittest.main()
