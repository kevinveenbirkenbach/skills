from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import test_hub_match as base
from hub_support import signing
from kvb_orchestrator import batches, handover, skill_scripts


def is_add(script: str, args: list[str]) -> bool:
    return script == skill_scripts.OPERATOR_SCRIPT and args[0] == "add" and "--dry-run" not in args


class TestHandedCard(base.MatchCase):
    def recording_adds(self) -> None:
        fake = self.scripts.run

        def added(script: str, args: list[str]) -> dict:
            if is_add(script, args):
                self.operator_row(f"operator/{args[1]}", args[args.index("--command") + 1], args[args.index("--dir") + 1])
            return fake(script, args)

        self.scripts.run = added

    def approved_card(self) -> tuple[str, Path, dict]:
        repo = base.staged_repo(self.work)
        review = self.add(repo)
        entry = [self.entry("review", review, "", "")]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entry, self.signed(entry, self.pin()))[0], 202)
            self.settle(lambda: self.status(review) == "approved")
            self.drained()
        return review, repo, {card["id"]: card for card in self.cards()}

    def test_an_added_card_once_approved_stays_on_the_deck_tells_its_agent_and_runs_its_bound_commit(self):
        self.recording_adds()
        review, repo, shown = self.approved_card()
        self.assertIn(f"review:{review}", shown, "approved, then vanished from the deck")
        self.assertEqual(shown[f"review:{review}"]["blocked_kind"], handover.HANDED)
        self.assertEqual([card_id for card_id in shown if card_id.startswith("operator:")], [])
        told = [args for script, args in self.scripts.calls if script == skill_scripts.RADIO]
        self.assertTrue(any(f"review {review}" in args[-1] for args in told), f"no radio callback: {told}")
        row = self.httpd.hub.reviews.get(review)["row"]
        self.assertEqual(row["dir"], str(repo))
        self.assertEqual(signing.verified_reviews(row["command"].replace("{review}", review)), [review])
        handed = [args for script, args in self.scripts.calls if is_add(script, args)]
        self.assertEqual(handed[-1][handed[-1].index("--handover") + 1], f"review:{review}")


if __name__ == "__main__":
    unittest.main()
