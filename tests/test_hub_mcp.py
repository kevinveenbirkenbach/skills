from __future__ import annotations

import http.client
import json
import time
import unittest

from hub_case import HubCase, mcp_proxy
from hub_support import PAGE, SCORE, TREE
from kvb_orchestrator import agentkeys, callers, handler, mcp
from kvb_orchestrator.hostpair import SENT
from kvb_orchestrator.leaks import LEAK_TOOLS
from kvb_orchestrator.principals import fingerprint as session_fingerprint
from kvb_orchestrator.requesting import AGENT_CAP
from kvb_orchestrator.rules import rule_matches, subject_of

TOOLS = {"board_steer", "caller_leave", "cloud_answer", "cloud_package", "review_request", "review_status", "review_wait", "review_list", "review_withdraw", "decision_request", "decision_wait", "decision_withdraw", "rule_request", "rule_request_wait", "operator_message",
         "match_visible", "cloud_message", "principal_bind", "principal_act", "principal_status", "principal_unbind", "caller_bind", "window_request", *LEAK_TOOLS}


class TestHubMcp(HubCase):
    def test_mcp_round_trip(self):
        init = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", init["result"]["capabilities"])
        self.assertEqual(init["result"]["serverInfo"]["name"], "kvb-orchestrator")
        self.assertEqual(self.rpc("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"], mcp.PROTOCOLS[0])
        status, _, body = self.post_mcp({"jsonrpc": "2.0", "method": "notifications/initialized"}, {})
        self.assertEqual((status, body), (202, b""))
        self.assertEqual(self.rpc("ping", {})["result"], {})
        tools = self.rpc("tools/list", {})["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, TOOLS)
        for entry in tools:
            with self.subTest(tool=entry["name"]):
                schema = entry["inputSchema"]
                self.assertEqual((schema["type"], schema["additionalProperties"]), ("object", False))
                optional = {"decision_request": ["agent", "documents", "pictures", "scores", "multi", "replaces", "also"], "decision_withdraw": ["agent"], "principal_act": ["number", "title", "text", "status"], "credential_leak_report": ["script"],
                            "credential_rotated": ["job", "decision"], "operator_message": ["to", "purpose"], "review_request": ["agent"], "review_withdraw": ["agent"],
                            "rule_request": ["agent"], "principal_bind": ["agent"], "cloud_message": ["answers"], "cloud_package": ["reason"], "board_steer": ["column", "limit", "task", "lane"]}.get(entry["name"], [])
                self.assertEqual(sorted(schema["required"]), sorted(name for name in schema["properties"] if name not in optional))
        review_id = self.request("feat: hub", "table")
        self.assertRegex(review_id, r"^[0-9a-f]{16}$")
        state = self.tool("review_status", {"id": review_id})
        self.assertEqual(json.loads(state["content"][0]["text"]), state["structuredContent"])
        shown = dict(state["structuredContent"])
        self.assertRegex(shown.pop("salt"), r"^[0-9a-f]{64}$")
        self.assertEqual(shown, {"id": review_id, "status": "pending", "tree": TREE, "decided": None, "diff_sha256": "", "message": "feat: hub", "parent": "", "proof": None})
        listed = self.tool("review_list", {})["structuredContent"]["reviews"]
        self.assertEqual([(r["id"], r["title"], r["tree"]) for r in listed], [(review_id, "feat: hub", TREE)])
        self.assertEqual(self.rpc("resources/list", {})["error"]["code"], -32601)
        self.assertEqual(self.rpc("tools/call", {"name": "review_approve", "arguments": {"id": review_id}})["error"]["code"], -32602)
        status, _, body = self.call("POST", "/mcp", b"{not json", {"Host": self.host, "Content-Type": "application/json"})
        self.assertEqual((status, json.loads(body)["error"]["code"]), (400, -32700))

    def test_tool_arguments_are_validated(self):
        good = self.arguments("feat: x", "", self.page("bundle.html", PAGE))
        for name, arguments in (
            ("review_request", {k: v for k, v in good.items() if k != "notes"}),
            ("review_request", {k: v for k, v in good.items() if k != "message"}),
            ("review_request", {**good, "message": " \n "}),
            ("review_request", {k: v for k, v in good.items() if k != "repo"}),
            ("review_request", {**good, "repo": "relative/.git"}),
            ("review_request", {**good, "extra": "1"}),
            ("review_request", {**good, "tree": "HEAD"}),
            ("review_request", {**good, "title": "   "}),
            ("review_request", {**good, "title": "two\nlines"}),
            ("review_request", {**good, "worktree": "relative/path"}),
            ("review_request", {**good, "branch": "has space"}),
            ("review_request", {**good, "notes": 5}),
            ("review_request", {k: v for k, v in good.items() if k != "gate"}),
            ("review_request", {k: v for k, v in good.items() if k != "score"}),
            ("review_request", {**good, "gate": "maybe"}),
            ("review_request", {**good, "score": 5}),
            ("review_request", {**good, "score": "x" * 501}),
            ("review_status", {"id": "../../etc"}),
            ("review_status", {"id": "0123456789abcdef"}),
            ("review_wait", {"id": "0123456789abcdef", "timeout_seconds": 1}),
            ("review_list", {"extra": 1}),
        ):
            with self.subTest(name=name, arguments=arguments):
                self.assertTrue(self.tool(name, arguments)["isError"])
        review_id = self.request("feat: x", "")
        for timeout in (-1, True, "5", None, float("nan"), float("inf")):
            with self.subTest(timeout=timeout):
                self.assertTrue(self.tool("review_wait", {"id": review_id, "timeout_seconds": timeout})["isError"])
        bad = self.rpc("tools/call", {"name": "review_status", "arguments": ["x"]})
        self.assertEqual(bad["error"]["code"], -32602)

    def test_mcp_rejects_foreign_origins_hosts_and_simple_requests(self):
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        self.assertEqual(self.post_mcp(ping, {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.post_mcp(ping, {"Host": "evil.example"})[0], 403)
        self.assertEqual(self.post_mcp(ping, {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.post_mcp(ping, {"Origin": f"http://{self.host}"})[0], 200)
        self.assertEqual(self.get("/mcp")[0], 405)

    def headers_only(self, path: str, headers: dict[str, str]) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            connection.putrequest("POST", path, skip_host=True)
            for name, value in {"Content-Length": "1024", **headers}.items():
                connection.putheader(name, value)
            connection.endheaders()
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_every_post_guard_answers_before_the_body_arrives(self):
        guard = self.guard(self.host)
        for path, headers, status, text in (
            ("/api/asks", {"Host": "evil.example", "X-Kvb-Orchestrator": "1"}, 403, "forbidden host"),
            ("/api/asks", {"Host": self.host}, 403, "forbidden: local POST with the X-Kvb-Orchestrator header and no foreign origin only"),
            ("/mcp", {"Host": self.host, "Origin": "http://evil.example", "Content-Type": "application/json"}, 403, "foreign origin"),
            ("/mcp", {"Host": self.host, "Content-Type": "text/plain"}, 415, "use application/json"),
            ("/api/runner/0123456789abcdef/report", guard, 403, "forbidden: the runner calls with the X-Kvb-Orchestrator header and no origin only"),
            ("/api/messages", self.client(), 403, "forbidden: same-origin POST with the X-Kvb-Orchestrator header only"),
            ("/api/stt", {**guard, "Content-Type": "text/plain"}, 415, "use audio/wav"),
            ("/api/state", guard, 404, "not found"),
            ("/api/uploads", {**guard, "Content-Length": str(handler.UPLOAD_LIMIT + 1)}, 413, "body too large"),
            ("/api/messages", {**guard, "Content-Length": "many"}, 411, "Content-Length required"),
        ):
            with self.subTest(path=path, headers=headers):
                self.assertEqual(self.headers_only(path, headers), (status, f"{text}\n".encode()))

    def test_mcp_requires_gate_score_and_recommended(self):
        tools = {entry["name"]: entry["inputSchema"] for entry in self.rpc("tools/list", {})["result"]["tools"]}
        self.assertEqual(tools["review_request"]["properties"]["gate"]["enum"], ["pass", "fail"])
        self.assertTrue({"gate", "score"} <= set(tools["review_request"]["required"]))
        self.assertNotIn("agent", tools["review_request"]["required"])
        self.assertIn("recommended", tools["decision_request"]["required"])
        review_id = self.request("feat: gated", "")
        decision_id = self.decision("Wait")
        inbox = {item["id"]: item for item in self.snapshot()["inbox"]}
        self.assertEqual((inbox[review_id]["gate"], inbox[review_id]["score"], inbox[review_id]["green"]), ("pass", SCORE, True))
        self.assertEqual((inbox[decision_id]["recommended"], inbox[decision_id]["green"]), ("Wait", True))
        plain = self.decision("")
        self.assertFalse(next(item for item in self.snapshot()["inbox"] if item["id"] == plain)["green"])


class TestCallerIdentity(HubCase):
    def message(self, method: str, params: dict) -> bytes:
        return json.dumps({"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params}).encode()

    def send(self, body: bytes, headers: dict[str, str]) -> tuple[dict, dict]:
        status, received, answer = self.call("POST", "/mcp", body, {"Host": self.host, "Content-Type": "application/json", **headers})
        self.assertEqual(status, 200, answer)
        return json.loads(answer), received

    def signed(self, signer: object, method: str, params: dict) -> dict:
        body = self.message(method, params)
        return self.send(body, mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time()))[0]

    def calls(self) -> list[dict]:
        return [row for row in self.httpd.hub.audit.rows() if row["kind"] == callers.CALL_AUDIT]

    def one_row(self, run: object) -> tuple[object, dict]:
        """Returns:
            (what run returned, the one CALL_AUDIT row it added); fails when
            it added none or several.
        """
        before = len(self.calls())
        result = run()
        rows = self.calls()[before:]
        self.assertEqual(len(rows), 1, rows)
        return result, {**rows[0], "payload": json.loads(rows[0]["payload"])}

    def test_unsigned_calls_get_the_handshake_only_and_each_writes_one_audit_row(self):
        for method in callers.HANDSHAKE:
            with self.subTest(method=method):
                answer, row = self.one_row(lambda method=method: self.send(self.message(method, {}), {})[0])
                self.assertIn("result", answer)
                self.assertEqual((row["actor"], row["payload"]["outcome"]), (callers.UNSIGNED, "answered"))
        asked, _ = self.one_row(lambda: self.send(self.message("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}}), {})[0])
        self.assertEqual((asked["result"]["isError"], asked["result"]["content"][0]["text"]), (True, callers.UNSIGNED_CALL))
        self.assertEqual(self.httpd.hub.callers_view()["pending"], [])
        for name in sorted(TOOLS - {callers.BIND_TOOL}):
            with self.subTest(tool=name):
                answer, row = self.one_row(lambda name=name: self.send(self.message("tools/call", {"name": name, "arguments": {}}), {})[0])
                self.assertEqual((answer["error"]["code"], answer["error"]["message"]), (callers.REFUSED, callers.UNSIGNED_CALL))
                self.assertEqual((row["payload"]["tool"], row["payload"]["outcome"]), (name, "refused"))
        self.assertEqual(self.httpd.hub.reviews.listed(), [])

    def test_negative_control_a_tampered_byte_an_old_nonce_an_old_stamp_and_a_foreign_key_are_refused_with_one_row_each(self):
        signer = self.mcp_signer("Main 2.0")
        body = self.message("tools/call", {"name": "review_list", "arguments": {}})
        headers = mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time())
        self.assertIn("result", self.send(body, headers)[0])
        tampered = body.replace(b"review_list", b"review_lisT")
        old = mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time() - agentkeys.WINDOW - 5)
        foreign = mcp_proxy.generated()
        for case, (sent, sent_headers, code, reason) in {
            "tampered byte": (tampered, mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time()), callers.REFUSED, agentkeys.FORGED),
            "old nonce": (body, headers, callers.REFUSED, SENT),
            "old stamp": (body, old, callers.REFUSED, agentkeys.STALE),
            "foreign key": (body, mcp_proxy.signed_headers(foreign, "POST", "/mcp", body, time.time()), callers.UNKNOWN_KEY, callers.NOT_ISSUED),
            "other target": (body, mcp_proxy.signed_headers(signer, "POST", "/principal/mcp", body, time.time()), callers.REFUSED, agentkeys.FORGED),
        }.items():
            with self.subTest(case=case):
                (answer, _), row = self.one_row(lambda sent=sent, sent_headers=sent_headers: self.send(sent, sent_headers))
                self.assertEqual((answer["error"]["code"], answer["error"]["message"]), (code, reason))
                self.assertEqual(row["payload"]["outcome"], "refused")
        dumped = json.dumps(self.httpd.hub.audit.rows())
        for key in (signer, foreign):
            self.assertNotIn(mcp_proxy.public_text(key), dumped)

    def test_an_unbound_key_gets_the_handshake_and_the_binding_request_only(self):
        self.httpd.hub.caller_desk.bind_wait = 0
        signer = mcp_proxy.generated()
        body = self.message("initialize", {"protocolVersion": "2025-06-18"})
        opened, received = self.send(body, mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time()))
        self.assertIn("result", opened)
        self.assertIn("mcp-session-id", received)
        for name, arguments in (("review_list", {}), ("decision_wait", {"id": "0" * 16, "timeout_seconds": 0}), ("credential_leak_list", {})):
            with self.subTest(tool=name):
                answer = self.signed(signer, "tools/call", {"name": name, "arguments": arguments})
                self.assertEqual((answer["error"]["code"], answer["error"]["message"]), (callers.REFUSED, callers.UNBOUND_CALL))
        asked = self.signed(signer, "tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}})["result"]
        self.assertFalse(asked["isError"], asked)
        self.assertEqual((asked["structuredContent"]["status"], asked["structuredContent"]["fingerprint"]), ("pending", callers.shown(mcp_proxy.public_text(signer))))
        self.assertEqual(self.signed(signer, "tools/call", {"name": "review_list", "arguments": {}})["error"]["code"], callers.REFUSED)
        for name in ("Main 2.0 session", "*", "Main *", "two\nlines", "", 5, "Main, Stage", "name:Main", "0f1b6a09-1775-4d4e-be05-4e2bb0659776"):
            with self.subTest(name=name):
                other = mcp_proxy.generated()
                self.assertIn("result", self.signed(other, "initialize", {}))
                refused = self.signed(other, "tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": name}})["result"]
                self.assertEqual((refused["isError"], refused["content"][0]["text"]), (True, callers.BAD_NAME))
        self.assertEqual([row["agent"] for row in self.httpd.hub.callers_view()["pending"]], ["Main 2.0"])

    def test_an_uninitialized_key_cannot_request_a_binding(self):
        answer = self.signed(mcp_proxy.generated(), "tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}})
        self.assertEqual(answer["error"]["code"], callers.UNKNOWN_KEY)
        self.assertEqual(self.httpd.hub.callers_view()["pending"], [])

    def test_a_decision_takes_the_bound_name_and_a_rule_for_another_name_does_not_accept_it(self):
        signer = self.pin()
        now = int(time.time())
        for pattern in ("Main 2.0", "Main*"):
            self.signed_rule(signer, {"kind": "decision", "tool": "", "pattern": pattern, "scope": "*", "expires": now + 3600})
        hub = self.httpd.hub
        question = {"question": "Ship it?", "options": [{"label": "Ship", "description": ""}, {"label": "Wait", "description": ""}], "recommended": "Ship"}

        def matching(decision_id: str) -> list[str]:
            record = hub.decisions.get(decision_id)
            subject = subject_of("decision", record, hub.deciders("decision", record))
            return sorted(rule["pattern"] for rule in hub.rules.listed() if rule_matches(rule, "decision", subject, time.time()))

        posing = self.tool("decision_request", {**question, "agent": "Main 2.0"}, "Stage 2.0")
        self.assertTrue(posing["isError"])
        self.assertEqual(hub.decisions.listed(), [])
        asked = self.tool("decision_request", question, "Stage 2.0")["structuredContent"]["id"]
        self.assertEqual((hub.decisions.get(asked)["agent"], matching(asked)), ("Stage 2.0", []))
        own = self.tool("decision_request", question, "Main 2.0")["structuredContent"]["id"]
        self.assertEqual((hub.decisions.get(own)["agent"], matching(own)), ("Main 2.0", ["Main 2.0", "Main*"]))

    def test_rule_requests_reviews_and_withdrawals_record_the_bound_name_and_the_cap_counts_per_bound_name(self):
        rule = {"kind": "ask", "tool": "Bash", "pattern": "make *", "scope": "/repo*", "expires": int(time.time()) + 3600, "why": "builds"}
        self.assertTrue(self.tool("rule_request", {**rule, "agent": "Main 2.0"}, "Stage 2.0")["isError"])
        for _ in range(AGENT_CAP):
            self.assertFalse(self.tool("rule_request", rule, "Stage 2.0")["isError"])
        self.assertTrue(self.tool("rule_request", rule, "Stage 2.0")["isError"])
        self.assertFalse(self.tool("rule_request", rule, "Main 2.0")["isError"])
        self.assertEqual(sorted(record["agent"] for record in self.httpd.hub.rule_requests.listed()), ["Main 2.0", *["Stage 2.0"] * AGENT_CAP])
        arguments = self.arguments("feat: bound", "", self.page("bundle.html", PAGE))
        self.assertTrue(self.tool("review_request", {**arguments, "agent": "Main 2.0"}, "Stage 2.0")["isError"])
        made = self.tool("review_request", arguments, "Stage 2.0")["structuredContent"]
        self.assertEqual(self.httpd.hub.reviews.get(made["id"])["agent"], "Stage 2.0")
        withdraw = {"id": made["id"], "token": made["withdraw_token"], "reason": "incomplete"}
        self.assertTrue(self.tool("review_withdraw", {**withdraw, "agent": "Main 2.0"}, "Stage 2.0")["isError"])
        self.assertEqual(self.status(made["id"]), "pending")
        self.assertFalse(self.tool("review_withdraw", withdraw, "Stage 2.0")["isError"])
        self.assertIn("Stage 2.0", self.httpd.hub.reviews.get(made["id"])["withdrawn_by"])

    def test_a_principal_session_answers_only_the_key_that_opened_it(self):
        status, received, body = self.post_mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, {}, "Main 2.0")
        self.assertEqual(status, 200, body)
        session = received["mcp-session-id"]
        self.assertEqual(self.httpd.hub.principal_desk.owner(session), mcp_proxy.public_text(self.mcp_signer("Main 2.0")))
        payload = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "principal_status", "arguments": {}}}
        own = json.loads(self.post_mcp(payload, {"Mcp-Session-Id": session}, "Main 2.0")[2])["result"]["structuredContent"]
        other = json.loads(self.post_mcp(payload, {"Mcp-Session-Id": session}, "Stage 2.0")[2])["result"]["structuredContent"]
        self.assertEqual((own["session"], other["session"]), (session_fingerprint(session), ""))


if __name__ == "__main__":
    unittest.main()
