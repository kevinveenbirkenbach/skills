from __future__ import annotations

import unittest

from hub_case import HubCase
from hub_support import PAGE, TREE, key
from kvb_orchestrator.skill_scripts import RADIO

AGENT = "Quality"


class TestReviewApprovalTellsTheAgent(HubCase):
    def requested(self, title: str, agent: str) -> str:
        arguments = self.arguments(title, "", self.page("bundle.html", PAGE))
        result = self.tool("review_request", {**arguments, "agent": agent} if agent else arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def decided(self, review_id: str, action: str, body: bytes) -> list[list[str]]:
        scripts = self.httpd.hub.scripts
        before = len(scripts.calls)
        status, _, answer = self.call("POST", f"/reviews/{review_id}/{action}", body, self.guard(self.host))
        self.assertEqual(status, 200, answer)
        return [args for script, args in scripts.calls[before:] if script == RADIO]

    def test_an_approval_calls_its_agent_once_and_a_rejection_calls_nobody(self):
        approved = self.requested("feat: tell me", AGENT)
        calls = self.decided(approved, "approve", self.proven([self.entry("review", approved, "", "")], key(-7, "main")))
        self.assertEqual(len(calls), 1, calls)
        self.assertEqual(calls[0][:5], ["send", "call", "--to", AGENT, "--session"])
        self.assertRegex(calls[0][-1], rf"^Operator approved: review {approved} \(feat: tell me\), tree {TREE}, approval expires \d{{4}}-\d\d-\d\d \d\d:\d\d UTC$")
        rejected = self.requested("feat: reject me", AGENT)
        self.assertEqual(self.decided(rejected, "reject", b""), [])

    def test_an_approval_without_a_requesting_agent_calls_nobody(self):
        review_id = self.requested("feat: anonymous", "")
        self.httpd.hub.reviews.change(review_id, {"agent": ""})
        self.assertEqual(self.decided(review_id, "approve", self.proven([self.entry("review", review_id, "", "")], key(-7, "main"))), [])


if __name__ == "__main__":
    unittest.main()
