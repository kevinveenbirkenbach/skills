from __future__ import annotations

import json
import re
from unittest import mock

from hub_case import HubCase
from hub_support import PAGE, signing
from kvb_orchestrator import batches, skill_scripts
from kvb_orchestrator.following import follow_text

NOTES = ["orchestrator/x.py:12: rename the helper", "orchestrator/y.py:3-5: add a test for the empty case"]
WAITING = 30


class TestHubFollowUps(HubCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.signer = self.pin()

    def review(self, title: str) -> str:
        result = self.tool("review_request", {**self.arguments(title, "", self.page("bundle.html", PAGE)), "agent": "Skills"})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def shown_to(self, review_id: str) -> str:
        return next(item["to"] for item in self.snapshot()["inbox"] if item["id"] == review_id)

    def follow(self, review_id: str, to: str, notes: list[str]) -> tuple[int, dict, bytes]:
        fields = {"kind": "review", "id": review_id, "to": to, "followups": notes}
        status, _, body = self.post_json("/api/followups/sign", fields, self.guard(self.host))
        if status != 200:
            return status, {}, body
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        return self.post_json("/api/followups", {**fields, "proof": proof}, self.guard(self.host))

    def tasks_made(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == skill_scripts.RASCI and args[1].startswith("follow/")]

    def radio(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == skill_scripts.RADIO]

    def test_a_grant_with_two_follow_ups_writes_two_register_tasks_and_one_call(self):
        review_id = self.review("feat: follow me")
        to = self.shown_to(review_id)
        entry = self.entry("review", review_id, "", "")
        with mock.patch.object(batches, "UNDO", WAITING):
            self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
            fields = {"kind": "review", "id": review_id, "to": to, "followups": NOTES}
            status, _, body = self.post_json("/api/followups/sign", fields, self.guard(self.host))
            self.assertEqual(status, 200, body)
            item = signing.message_item(to, "call", follow_text("review", review_id, NOTES), "", "", "")
            self.assertEqual(json.loads(body)["payload"]["items"], [signing.item_hash(item)])
            proof = self.signer.proof(json.loads(body)["payload"], self.origin)
            status, _, body = self.post_json("/api/followups", {**fields, "proof": proof}, self.guard(self.host))
            self.assertEqual(status, 200, body)
            self.assertIn("already used", self.post_json("/api/followups", {**fields, "proof": proof}, self.guard(self.host))[2].decode())
        answer = json.loads(body)
        tasks = [f"follow/{review_id}-1", f"follow/{review_id}-2"]
        self.assertEqual((answer["tasks"], answer["ok"]), (tasks, True))
        self.assertEqual(self.tasks_made(), [
            ["set", tasks[0], f"--title={NOTES[0]}", f"--worker={to}", "--status=queued", f"--ref=review:{review_id}"],
            ["set", tasks[1], f"--title={NOTES[1]}", f"--worker={to}", "--status=queued", f"--ref=review:{review_id}"],
        ])
        calls = self.radio()
        self.assertEqual(len(calls), 1, calls)
        self.assertEqual(calls[0][:5], ["send", "call", "--to", "Skills session", "--session"])
        told = calls[0][-1].split("] ", 1)[1]
        self.assertTrue(all(f"{task} {note}" in told for task, note in zip(tasks, NOTES, strict=True)), told)
        message_id = re.match(r"\[kvb-orchestrator msg ([0-9a-f]{16})\] ", calls[0][-1]).group(1)
        verified = self.tool("operator_message", {"id": message_id, "text": told, "to": "Skills session"})["structuredContent"]
        self.assertEqual((verified["class"], verified["to"]), ("call", to))

    def test_a_denied_card_writes_no_task_and_no_call(self):
        review_id = self.review("feat: deny me")
        to = self.shown_to(review_id)
        denial = {**self.entry("review", review_id, "", ""), "verb": "reject", "channel": "post", "reason": "", "to": to}
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([denial], self.signed([denial], self.signer))[0], 202)
            self.settle(lambda: self.status(review_id) == "rejected")
        told = len(self.radio())
        status, _, body = self.follow(review_id, to, NOTES)
        self.assertEqual(status, 409, body)
        self.assertEqual(json.loads(body)["status"], "rejected")
        self.assertEqual((self.tasks_made(), len(self.radio())), ([], told))

    def test_negative_control_a_pending_card_a_changed_recipient_or_a_taken_task_gets_none(self):
        review_id = self.review("feat: not yet")
        to = self.shown_to(review_id)
        self.assertEqual(self.follow(review_id, to, NOTES)[0], 409)
        entry = self.entry("review", review_id, "", "")
        with mock.patch.object(batches, "UNDO", WAITING):
            self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
            status, _, body = self.follow(review_id, "Docs", NOTES)
            self.assertEqual((status, json.loads(body)["to"]), (409, to))
            for bad in ([], [" padded"], ["two\nlines"], ["x" * 2001], [7]):
                with self.subTest(bad=bad):
                    self.assertEqual(self.follow(review_id, to, bad)[0], 400)
            self.write_council({"rasci.json": {f"follow/{review_id}-1": {"title": "earlier", "status": "queued", "roles": {}}}})
            status, _, body = self.follow(review_id, to, NOTES)
            self.assertEqual((status, json.loads(body)["tasks"]), (409, [f"follow/{review_id}-1"]))
        self.assertEqual((self.tasks_made(), [args for args in self.radio() if args[:2] == ["send", "call"]]), ([], []))
