"""The HandoverCase tests of an approved review that hands its operator row to the hub runner build on."""

from __future__ import annotations

import json
import time
from unittest import mock

from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches, handover
from kvb_orchestrator.skill_scripts import Scripts

COMMAND = "python3 approval.py commit --port 8737 --review {review} --gate pass"


def spec(directory: str = "/repo") -> dict:
    return {"slug": "commit-x", "command": COMMAND, "dir": directory, "reason": "commit x after the approval"}


class HandoverCase(HubCase):
    def setUp(self):
        super().setUp()
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run

    def requested(self, row: dict, **extra: object) -> dict:
        return self.tool("review_request", {**self.arguments("feat: handed", "", self.page("handed.html", "<!doctype html><title>p</title>")), "agent": "Skills", "row": row, **extra})

    def hand_over(self, entry: list[dict], signer: object) -> None:
        """Args:
            entry: the review entry the operator approves.
            signer: the pinned passkey that signs it.

        Returns:
            Nothing, once the approval was accepted, the runner holds the row
            operator/commit-x and the review's Match card shows it handed.
        """
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entry, self.signed(entry, signer))[0], 202)
            self.settle(lambda: any(job["task"] == "operator/commit-x" for job in self.runner_jobs()))
            self.settle(lambda: any(card.get("blocked_kind") == handover.HANDED for card in self.match_cards().values()))

    def match_cards(self) -> dict:
        return {card["id"]: card for card in json.loads(self.get("/api/match")[2])["cards"]}

    def match_card(self, card_id: str) -> dict:
        return self.match_cards()[card_id]

    def lapse(self, review_id: str) -> int:
        """Returns:
            The epoch second at which the passkey proof of the approved
            review now expired: one second ago.
        """
        proof = self.httpd.hub.reviews.get(review_id)["proof"]
        expired = int(time.time()) - 1
        self.httpd.hub.reviews.change(review_id, {"proof": {**proof, "payload": {**proof["payload"], "expires": expired}}})
        return expired
