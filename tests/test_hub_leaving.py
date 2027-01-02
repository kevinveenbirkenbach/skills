from __future__ import annotations

import json
import time
import unittest

from hub_case import callers
from kvb_orchestrator import rebinding
from kvb_orchestrator.leaving import LEAVE_TOOL, LEFT
from test_hub_callers import CallerCase

NAME = "Main 2.0"


class TestLeaving(CallerCase):
    def bound(self, name: str) -> object:
        proxy = self.asking(name)
        status, body = self.bind(self.pending(), self.signer)
        self.assertEqual(status, 200, body)
        return proxy

    def setUp(self):
        super().setUp()
        self.signer = self.pin()

    def names(self) -> list[str]:
        return [row["agent"] for row in self.httpd.hub.callers_view()["bound"]]

    def test_the_name_leaves_at_once_and_its_proxy_asks_for_none_again(self):
        leaver, other = self.bound(NAME), self.bound("Stage 2.0")
        before = leaver.public()
        self.assertEqual(self.tool_via(leaver, LEAVE_TOOL, {})["result"]["structuredContent"], {"left": NAME})
        self.assertEqual(self.names(), ["Stage 2.0"])
        for _ in range(2):
            refused = self.tool_via(leaver, "review_list", {})["error"]
            self.assertEqual((refused["code"], refused["message"]), (callers.NAME_HELD, LEFT.format(NAME)))
        self.assertEqual((leaver.public(), self.pending()), (before, []))
        self.assertIn("result", self.tool_via(other, "review_list", {}))

    def test_a_name_bound_long_after_its_key_was_issued_is_held_as_long_as_the_binding(self):
        leaver = self.bound(NAME)
        desk, key = self.httpd.hub.caller_desk, leaver.public()
        desk.keys[key]["issued"] -= rebinding.CALLER_SECONDS + 3600
        self.tool_via(leaver, LEAVE_TOOL, {})
        self.assertEqual(desk.holds.why(key, time.time()), LEFT.format(NAME))

    def test_another_session_may_take_the_name_with_the_operators_yes_only(self):
        self.tool_via(self.bound(NAME), LEAVE_TOOL, {})
        heir = self.asking(NAME)
        self.assertEqual(self.names(), [])
        self.assertIn("error", self.tool_via(heir, "review_list", {}))
        self.assertEqual(self.bind(self.pending(), self.signer)[0], 200)
        self.assertEqual(self.names(), [NAME])

    def test_only_the_session_itself_leaves_and_it_names_nobody(self):
        leaver, stranger = self.bound(NAME), self.asking("Stage 2.0")
        self.assertIn("error", self.tool_via(stranger, LEAVE_TOOL, {}))
        named = self.tool_via(leaver, LEAVE_TOOL, {"agent": "Stage 2.0"})
        self.assertTrue(named["result"]["isError"], named)
        unsigned = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": LEAVE_TOOL, "arguments": {}}}).encode()
        _, _, answer = self.call("POST", "/mcp", unsigned, {"Host": self.host, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        self.assertIn("error", json.loads(answer))
        self.assertEqual(self.names(), [NAME])

    def test_end_name_ends_every_key_of_the_name_and_says_how_many(self):
        self.bound(NAME)
        hub, now = self.httpd.hub, time.time()
        self.assertEqual(hub.keys_of(NAME, now - 60), [])
        self.assertEqual((hub.end_name("Stage 2.0", hub.keys_of(NAME, now)), self.names()), (0, [NAME]))
        self.assertEqual((hub.end_name(NAME, hub.keys_of("Stage 2.0", now)), self.names()), (0, [NAME]))
        self.assertEqual((hub.end_name("main 2.0", hub.keys_of("main 2.0", now)), self.names()), (1, []))
        self.assertEqual(self.httpd.hub.caller_desk.listed(time.time(), True), [])


if __name__ == "__main__":
    unittest.main()
