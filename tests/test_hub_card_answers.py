from __future__ import annotations

import functools
import json
import time
import unittest
from collections.abc import Callable

from _match_support import PICK, staged_repo
from hub_support import ASK, PRESENT
from kvb_orchestrator import requesting
from test_hub_card_diff import AGENT, CardDiffCase

REASON = "not like this"


class AnswerCase(CardDiffCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", AGENT)

    def answer(self, ref: tuple[str, str], verb: str, done: Callable[[], bool], **change: str) -> None:
        """Args:
            ref: the card's inbox kind and its id.
            verb: approve or reject.
            done: whether the hub carried the answer out.
            change: further fields of the entry, label or sha256.
        """
        kind, item_id = ref
        noted = {"channel": "call", "reason": REASON, "to": self.item(item_id)["to"]} if verb == "reject" else {}
        entry = {**self.entry(kind, item_id, "", ""), "verb": verb, **noted, **change}
        status, _, body = self.approve([entry], self.signed([entry], self.pin()))
        self.assertEqual(status, 202, body)
        self.assertNotIn(f"{kind}:{item_id}", {card["id"] for card in self.cards()})
        self.settle(done)

    def row(self, register: dict) -> str:
        self.write_council({"rasci.json": {"operator/ship": register}})
        return self.item("operator/ship")["sha256"]


class TestCommitCard(AnswerCase):
    def test_it_is_approved(self):
        review = self.add(staged_repo(self.work))
        self.answer(("review", review), "approve", lambda: self.status(review) == "approved")

    def test_it_is_refused(self):
        review = self.add(staged_repo(self.work))
        self.answer(("review", review), "reject", lambda: self.status(review) == "rejected")


class TestQuestionOfACall(AnswerCase):
    def ended(self, ask: str, status: str) -> bool:
        return self.ask_status(ask, "0") == status

    def test_a_commit_call_with_its_diff_is_approved_and_refused(self):
        repo = staged_repo(self.work)
        for verb, status in (("approve", "allowed"), ("reject", "denied")):
            with self.subTest(verb=verb):
                ask = self.commit_ask(repo)
                self.answer(("ask", ask), verb, functools.partial(self.ended, ask, status))

    def test_a_call_without_a_diff_is_approved_and_refused(self):
        for verb, status in (("approve", "allowed"), ("reject", "denied")):
            with self.subTest(verb=verb):
                ask = self.create_ask({**ASK, "command": f"make {verb}"})
                self.answer(("ask", ask), verb, functools.partial(self.ended, ask, status))


class TestDecisionCard(AnswerCase):
    def chosen(self, decision: str, label: str) -> bool:
        return self.choice(decision) == label

    def test_its_recommendation_is_taken(self):
        decision = self.decision("Merge now")
        self.answer(("decision", decision), "approve", lambda: self.choice(decision) == "Merge now", label="Merge now")

    def test_it_is_refused_by_the_other_option_or_by_words(self):
        for label in ("Wait", "Neither, close it"):
            with self.subTest(label=label):
                decision = self.decision("Merge now")
                self.answer(("decision", decision), "approve", functools.partial(self.chosen, decision, label), label=label)


class TestRowCards(AnswerCase):
    def command(self) -> str:
        return self.row({"title": "make ship", "workdir": str(self.work), "description": "ship it", "check": "done", "roles": {AGENT: "A", "Operator": "R"}})

    def test_a_command_is_approved(self):
        digest = self.command()
        entry = {**self.entry("operator", "operator/ship", "", digest), "payload": self.card("operator:operator/ship")["hash"]}
        status, _, body = self.approve([entry], self.signed([entry], self.pin()))
        self.assertEqual(status, 202, body)
        self.settle(lambda: [job["task"] for job in self.runner_jobs()] == ["operator/ship"])

    def test_a_command_is_refused(self):
        self.answer_row("reject", REASON, sha256=self.command())

    def answer_row(self, verb: str, told: str, **change: str) -> None:
        entry = {**self.entry("operator", "operator/ship", "", ""), "verb": verb, **({"channel": "call", "reason": REASON, "to": self.item("operator/ship")["to"]} if verb == "reject" else {}), **change}
        status, _, body = self.approve([entry], self.signed([entry], self.pin()))
        self.assertEqual(status, 202, body)
        self.settle(lambda: any(told in " ".join(args) for _, args in self.scripts.calls))

    def test_a_question_row_is_answered_and_refused(self):
        self.answer_row("approve", "Merge now", sha256=self.row(PICK), label="Merge now")
        self.answer_row("reject", REASON, sha256=self.row({**PICK, "title": "Merge it on Monday?"}))


class TestRuleCard(AnswerCase):
    def requested(self) -> str:
        arguments = {"kind": "ask", "tool": "Bash", "pattern": "make test*", "scope": "/repo*", "expires": int(time.time()) + 86400, "agent": AGENT, "why": "the gate runs it all day"}
        result = self.tool("rule_request", arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def told(self, request: str) -> str:
        return self.tool("rule_request_wait", {"id": request, "timeout_seconds": 0})["structuredContent"]["status"]

    def test_it_is_approved(self):
        request, signer = self.requested(), self.pin()
        status, _, body = self.post_json(f"/api/rule-requests/{request}/sign", {name: self.item(request)["rule"][name] for name in requesting.RULE_FIELDS}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        rule = json.loads(body)["payload"]
        status, _, body = self.post_json(f"/api/rule-requests/{request}/accept", {"rule": rule, "assertion": signer.assertion(rule, self.origin, "localhost", PRESENT, 0)}, self.guard(self.host))
        self.assertEqual((status, self.told(request)), (201, "accepted"), body)

    def test_it_is_refused(self):
        request = self.requested()
        self.answer(("rule", request), "reject", lambda: self.told(request) == "denied")


if __name__ == "__main__":
    unittest.main()
