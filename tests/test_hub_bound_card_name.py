"""Card, denial and operator_message of a renamed session go by the name the operator bound."""

from __future__ import annotations

import json
import re
import time
import unittest
import unittest.mock

from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import batches, skill_scripts
from kvb_orchestrator.presence import SNAPSHOT_STALE

CLAIMED = "infinito-nexus-core-35"
BOUND = "LIM"
QUESTION = {"question": "Go on?", "options": [{"label": "Yes", "description": ""}, {"label": "No", "description": ""}], "session": "s1", "timeout": 60, "multi": False}


class TestBoundCardName(HubCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", CLAIMED)

    def live(self, names: dict[str, str], running: bool, age: float) -> None:
        """Args:
            names: the live name per session id, as the host reports them.
            running: whether their processes run.
            age: how many seconds ago the host wrote the report.
        """
        now = time.time()
        sessions = {session: {"name": name, "status": "busy", "statusUpdatedAt": int(now * 1000), "running": running} for session, name in names.items()}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now - age, "sessions": sessions}), encoding="utf-8")

    def inbox_item(self, item_id: str) -> dict:
        return next(item for item in self.snapshot()["inbox"] if item["id"] == item_id)

    def named(self) -> tuple[str, str]:
        item = self.inbox_item(self.create_ask(ASK))
        return item["agent"], item["to"]

    def test_the_card_its_denial_and_operator_message_go_by_the_bound_name(self):
        self.live({"s1": BOUND}, True, 0)
        self.mcp_signer(BOUND)
        ask_id = self.create_ask(ASK)
        card = next(card for card in json.loads(self.get("/api/match")[2])["cards"] if card["ref"] == ask_id)
        self.assertEqual((card["agent"], card["to"]), (BOUND, BOUND))
        entry = {**self.entry("ask", ask_id, "", ""), "verb": "reject", "channel": "call", "reason": "run it on the host", "to": card["to"]}
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            status, _, body = self.approve([entry], self.signed([entry], self.pin()))
            self.assertEqual(status, 202, body)
            self.settle(lambda: any(script == skill_scripts.RADIO for script, _ in self.scripts.calls))
        sent = next(args for script, args in self.scripts.calls if script == skill_scripts.RADIO)
        self.assertEqual(sent[:4], ["send", "call", "--to", BOUND])
        message_id, told = re.match(r"\[kvb-orchestrator msg ([0-9a-f]{16})\] (.*)", sent[-1], re.DOTALL).groups()
        answer = self.tool("operator_message", {"id": message_id, "text": told, "to": BOUND})
        self.assertFalse(answer["isError"], answer)
        self.assertEqual((answer["structuredContent"]["match"], answer["structuredContent"]["to"]), (True, BOUND))

    def test_a_question_the_hook_mirrors_goes_by_the_bound_name(self):
        self.live({"s1": BOUND}, True, 0)
        self.mcp_signer(BOUND)
        status, _, body = self.post_json("/api/decisions", QUESTION, self.local())
        self.assertEqual(status, 201, body)
        decision_id = json.loads(body)["id"]
        self.assertEqual(self.inbox_item(decision_id)["agent"], BOUND)
        self.assertEqual(json.loads(self.get(f"/api/decisions/{decision_id}?wait=0")[2])["to"], BOUND)

    def test_negative_control_a_live_name_the_operator_did_not_bind_names_no_card(self):
        self.live({"s1": BOUND}, True, 0)
        self.assertEqual(self.named(), (CLAIMED, CLAIMED))
        self.mcp_signer("Docs")
        self.assertEqual(self.named(), (CLAIMED, CLAIMED))

    def test_negative_control_a_stopped_a_stale_or_a_shared_live_name_keeps_the_claimed_one(self):
        self.mcp_signer(BOUND)
        for why, names, running, age in (("stopped", {"s1": BOUND}, False, 0), ("stale", {"s1": BOUND}, True, SNAPSHOT_STALE + 60), ("shared", {"s1": BOUND, "s2": BOUND}, True, 0), ("other session", {"s2": BOUND}, True, 0)):
            with self.subTest(why=why):
                self.live(names, running, age)
                self.assertEqual(self.named(), (CLAIMED, CLAIMED))

    def test_negative_control_a_hub_blind_to_the_binding_answers_the_old_name(self):
        self.live({"s1": BOUND}, True, 0)
        self.mcp_signer(BOUND)
        with unittest.mock.patch.object(type(self.httpd.hub), "bound_sessions", lambda hub, now: {}):
            self.assertEqual(self.named(), (CLAIMED, CLAIMED))


if __name__ == "__main__":
    unittest.main()
