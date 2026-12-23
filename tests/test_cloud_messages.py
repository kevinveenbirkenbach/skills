"""Exercise what an agent on this laptop may say to a cloud agent without a signature."""

from __future__ import annotations

import json
import threading
import unittest
import unittest.mock
from concurrent.futures import ThreadPoolExecutor

from cloud_order_case import LOGIN, OWNER, SECRET, OrderCase
from hub_support import runner, signing
from kvb_orchestrator import cloudordering

cloudorders = runner.cloudorders
TEXT = "Port 443, as you took."


class MessageCase(OrderCase):
    def setUp(self):
        super().setUp()
        self.ending = threading.Event()
        poll = threading.Thread(target=self.poll, daemon=True)
        poll.start()
        self.addCleanup(poll.join, 10)
        self.addCleanup(self.ending.set)

    def poll(self) -> None:
        while not self.ending.wait(0.05):
            self.lane.once()

    def say(self, caller: str, **changes: object) -> dict:
        """Returns:
            What the tool answers caller, a refused call as {"error": why}.
        """
        result = self.tool("cloud_message", {"repo": "o/r", "number": 7, "text": TEXT, "kind": "say", **changes}, caller)
        return {"error": result["content"][0]["text"]} if result["isError"] else {key: result["structuredContent"][key] for key in ("status", "reason")}


class TestMessage(MessageCase):
    def test_a_bound_agent_speaks_under_its_bound_name_and_nobody_signs(self):
        self.assertEqual(self.say("Skills"), {"status": "sent", "reason": ""})
        self.assertEqual(self.say("Store 2.0", kind="answer", answers="q1"), {"status": "sent", "reason": ""})
        self.assertEqual(self.sender.sent, [("o/r#7", "say", "Skills", TEXT), ("o/r#7", "answer", "Store 2.0", TEXT)])
        self.assertEqual(self.view()["orders"], [])

    def test_no_call_speaks_as_the_operator_or_as_another_agent(self):
        for name, changes in {"from": {"from": "Operator"}, "sender": {"sender": "Operator"}, "agent": {"agent": "EOC"}}.items():
            with self.subTest(name):
                self.assertIn(f"unknown argument {name}", self.say("Skills", **changes)["error"])
        for kind in ("stop", "go", "handover", "Operator"):
            with self.subTest(kind):
                self.assertIn("kind must be", self.say("Skills", kind=kind)["error"])
        for caller in ("Operator", "operator (typed)", "\uff2f\uff50\uff45\uff52\uff41\uff54\uff4f\uff52", "\u041eperat\u043er", "Hub"):
            with self.subTest(caller):
                self.assertIn("never Operator", self.say(caller)["error"])
                claimed = {"kind": "cloud-message", "message": {"sender": caller, "repo": "o/r", "number": 7, "topic": "walle-tv", "kind": "say", "text": TEXT, "answers": None}}
                self.assertIn("never Operator", self.lane_refuses(claimed))
        self.assertEqual(self.sender.tried, [])

    def test_no_name_passes_for_the_operator_or_the_hub_by_accents_digits_or_signs(self):
        for name in ("Op\u00e9rator", "Opera\u0301tor", "Operat0r", "0perator", "Ope-rator", "O.p.e.r.a.t.o.r", "Op1erator", "Operator 2", "Operat\u00f8r", "Hub.", "Hub 2", "H-u-b", "H\u00fcb", "Main.", "Main 2\uff0e"):
            with self.subTest(name):
                self.assertIsNotNone(signing.cloud_sender_problem(name))
        for name in ("Main 2.0", "Walle Support", "\u00dcbersetzer", "Hubert", "GitHub", "EOC", "Lane 10"):
            with self.subTest(name):
                self.assertIsNone(signing.cloud_sender_problem(name))

    def lane_refuses(self, claimed: dict) -> str:
        return cloudorders.refusal(claimed, self.trust, self.lane.desk.standing) or ""

    def test_an_unbound_or_unsigned_session_says_nothing(self):
        hub = self.httpd.hub
        arguments = {"repo": "o/r", "number": 7, "text": TEXT, "kind": "say"}
        for caller in (None, {"state": "unsigned", "agent": "Skills"}, {"state": "signed", "agent": ""}):
            with self.subTest(caller=caller), self.assertRaisesRegex(cloudordering.ToolError, "bound"):
                hub.cloud_message(arguments, caller)
        self.assertEqual(hub.jobs.listed(), [])

    def test_only_an_open_pull_request_of_the_cloud_user_gets_a_message(self):
        self.assertIn("in the hub's list", self.say("Skills", number=4711)["error"])
        for name, pull, words in (("another author", {"state": "open", "user": {"login": "somebody"}}, "not one of a cloud agent"), ("closed", {"state": "closed", "user": {"login": LOGIN}}, "closed"), ("no author", {"state": "open", "user": None}, "not one of a cloud agent"),
                                  ("the operator's own work", self.of(OWNER, "feature/cloud/x"), "not one of a cloud agent"), ("somebody's cloud branch", self.of("somebody", "cloud/x"), "not one of a cloud agent"), ("no branch", {"state": "open", "user": {"login": OWNER}}, "not one of a cloud agent")):
            with self.subTest(name):
                self.pulls[7] = pull
                found = self.say("Skills")
                self.assertEqual(found["status"], "refused")
                self.assertIn(words, found["reason"])
        self.assertEqual(self.sender.tried, [])

    def test_a_repository_without_cloud_agents_gets_no_message(self):
        listed = self.rules.parent / "cloud-repositories.json"
        listed.write_text(json.dumps({**json.loads(listed.read_text(encoding="utf-8")), "repositories": [{"name": "o/other"}]}), encoding="utf-8")
        found = self.say("Skills")
        self.assertEqual((found["status"], self.sender.tried), ("refused", []))
        self.assertIn("repository", found["reason"])

    def of(self, author: str, branch: str) -> dict:
        return {"state": "open", "user": {"login": author}, "head": {"ref": branch}}

    def test_a_cloud_agent_under_the_operators_name_is_known_by_its_branch_and_the_cloud_user_needs_none(self):
        for author, branch in ((OWNER, "cloud/walle-tv"), (OWNER.upper(), "claude/walle-tv"), (LOGIN, "feature/x")):
            with self.subTest(author=author, branch=branch):
                self.pulls[7] = self.of(author, branch)
                self.assertEqual(self.say("Skills")["status"], "sent")

    def test_the_refusal_of_a_secret_names_the_place_and_the_hub_keeps_no_copy(self):
        found = self.say("Skills", text=f"{SECRET} is the login")
        self.assertEqual(found["status"], "refused")
        self.assertIn("characters 1 to 15", found["reason"])
        kept = "".join(path.read_text(encoding="utf-8", errors="replace") for path in self.state.rglob("*.json*") if path.is_file())
        self.assertIn(found["reason"], kept)
        self.assertNotIn(SECRET, kept)

    def test_the_thirty_first_message_of_an_hour_is_refused_also_when_five_come_at_once(self):
        self.sender.sent = [("o/r#7", "say", "Skills", TEXT)] * 28
        with ThreadPoolExecutor(5) as pool:
            found = sorted(row["status"] for row in pool.map(lambda _: self.say("Skills"), range(5)))
        self.assertEqual(found, ["refused"] * 3 + ["sent"] * 2)
        self.assertEqual(self.say("Stage")["status"], "sent")

    def test_a_slow_github_answers_waiting_and_the_message_goes_out_once(self):
        self.sender.silent = {"o/r#7"}
        with unittest.mock.patch.object(cloudordering, "MESSAGE_SECONDS", 0.2), unittest.mock.patch.object(cloudorders, "PAUSE", 1.0):
            self.assertEqual(self.say("Skills")["status"], "waiting")
            self.sender.silent.clear()
            self.settle(lambda: self.httpd.hub.jobs.listed()[0]["status"] == "done")
        self.assertEqual(len(self.sender.sent), 1)

    def test_a_job_named_as_an_order_but_without_a_signature_stops_nobody(self):
        message = {"sender": "Skills", "repo": "o/r", "number": 7, "topic": "walle-tv", "kind": "stop", "text": TEXT, "answers": None}
        self.assertIn("kind must be", self.lane_refuses({"kind": "cloud-message", "message": message}))
        item = signing.cloud_item("stop", [], "", "ab" * 8)
        self.assertIn("no valid operator signature", self.lane_refuses({"kind": "cloud-order", "item": item, "message": message, "proof": None}))


class TestTool(OrderCase):
    def test_the_tool_offers_no_field_for_a_sender(self):
        found = next(tool for tool in self.rpc("tools/list", {})["result"]["tools"] if tool["name"] == "cloud_message")
        self.assertEqual(set(found["inputSchema"]["properties"]), {"repo", "number", "text", "kind", "answers"})
        self.assertNotIn("Operator", json.dumps(found["inputSchema"]))


if __name__ == "__main__":
    unittest.main()
