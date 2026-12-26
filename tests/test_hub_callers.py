from __future__ import annotations

import contextlib
import dataclasses
import datetime
import io
import itertools
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

from cryptography.hazmat.primitives import serialization
from hub_case import HubCase, mcp_proxy, preparedcalls
from hub_support import key, server
from kvb_orchestrator import callers, callerwait
from kvb_orchestrator.handler import Handler
from kvb_orchestrator.hostpair import BEFORE_START
from kvb_orchestrator.nameholds import NAME_HOLDS, NameHolds

QUESTION = {"question": "Ship it?", "options": [{"label": "Ship", "description": ""}, {"label": "Wait", "description": ""}], "recommended": "Ship"}
RADIO = "kvb-org-radio/scripts/radio.py"


def line(number: int, method: str, params: dict) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}).encode()


class CallerCase(HubCase):
    def setUp(self):
        super().setUp()
        self.numbers = itertools.count(100)
        self.answers: list[bytes] = []
        self.httpd.hub.caller_desk.bind_wait = 0

    def proxy(self) -> mcp_proxy.Proxy:
        """Returns:
            A stdio proxy as the runtime starts it, posting to this hub; every
            answer it receives is kept in self.answers.
        """

        def send(url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
            status, received, answer = self.call("POST", "/mcp", body, {"Host": self.host, **headers})
            self.answers.append(answer)
            return status, received, answer

        return mcp_proxy.Proxy(f"http://127.0.0.1:{self.port}/mcp", send=send)

    def relay(self, proxy: mcp_proxy.Proxy, method: str, params: dict) -> dict:
        return json.loads(proxy.relay(line(next(self.numbers), method, params)))

    def tool_via(self, proxy: mcp_proxy.Proxy, name: str, arguments: dict) -> dict:
        return self.relay(proxy, "tools/call", {"name": name, "arguments": arguments})

    def asking(self, name: str) -> mcp_proxy.Proxy:
        proxy = self.proxy()
        self.assertIn("result", self.relay(proxy, "initialize", {"protocolVersion": "2025-06-18"}))
        asked = self.tool_via(proxy, callers.BIND_TOOL, {"agent": name})["result"]
        self.assertFalse(asked["isError"], asked)
        return proxy

    def pending(self) -> list[dict]:
        return [{name: row[name] for name in ("agent", "fingerprint", "replaces") if name in row} for row in self.httpd.hub.callers_view()["pending"]]

    def radio_calls(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == RADIO]

    def bind(self, rows: list[dict], signer: object, signed_rows: list[dict] | None = None) -> tuple[int, bytes]:
        """Args:
            signed_rows: the bindings the passkey signs, rows when None.
        """
        status, _, body = self.post_json(callers.BIND_SIGN, {"bindings": rows if signed_rows is None else signed_rows}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(callers.BIND_ROUTE, {"bindings": rows, "proof": proof}, self.guard(self.host))
        return status, body

    def fingerprint(self, proxy: mcp_proxy.Proxy) -> str:
        return callers.shown(proxy.public())

    def security(self) -> list[dict]:
        rows = [json.loads(row["payload"]) for row in self.httpd.hub.audit.rows() if row["kind"] == "approval"]
        return [row for row in rows if row.get("title", "").startswith("Security:")]

    def restarted(self, bind_wait: float) -> None:
        self.httpd.hub = dataclasses.replace(self.httpd.hub, caller_desk=callers.CallerDesk(started=int(time.time()) - mcp_proxy.WINDOW - 1, bind_wait=bind_wait, holds=NameHolds(self.state / NAME_HOLDS)))

    def unbound(self, proxy: mcp_proxy.Proxy, name: str) -> str:
        return callerwait.unbound_waited(self.fingerprint(proxy), name)


class TestBinding(CallerCase):
    def test_no_name_is_bound_before_the_passkey_and_one_assertion_binds_every_pending_one(self):
        signer = self.pin()
        main, stage = self.asking("Main 2.0"), self.asking("Stage 2.0")
        rows = self.pending()
        self.assertEqual(rows, [{"agent": "Main 2.0", "fingerprint": self.fingerprint(main)}, {"agent": "Stage 2.0", "fingerprint": self.fingerprint(stage)}])
        status, _, body = self.post_json(callers.BIND_ROUTE, {"bindings": rows, "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual(self.bind(rows, key(-7, "stranger"))[0], 400)
        self.assertEqual(self.bind(rows, signer, rows[:1])[0], 400)
        self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": [{**rows[0], "agent": "Stage 2.0"}]}, self.guard(self.host))[0], 400)
        self.assertEqual(self.tool_via(main, "review_list", {})["error"]["message"], self.unbound(main, "Main 2.0"))
        self.assertEqual(self.httpd.hub.callers_view()["bound"], [])
        status, body = self.bind(rows, signer)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["bound"], rows)
        self.assertEqual(self.pending(), [])
        self.assertIn("result", self.tool_via(main, "review_list", {}))
        made = self.tool_via(stage, "decision_request", QUESTION)["result"]["structuredContent"]["id"]
        self.assertEqual(self.httpd.hub.decisions.get(made)["agent"], "Stage 2.0")

    def test_two_pending_bindings_of_one_name_never_both_bind(self):
        signer = self.pin()
        self.asking("Main 2.0")
        self.asking("main 2.0")
        rows = self.pending()
        self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": rows}, self.guard(self.host))[0], 400)
        self.assertEqual(self.httpd.hub.callers_view()["bound"], [])
        self.assertEqual(self.bind(rows[:1], signer)[0], 200)
        self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": rows[1:]}, self.guard(self.host))[0], 400)
        self.assertEqual(self.pending(), [{**rows[1], "replaces": rows[0]["fingerprint"]}])
        self.assertEqual([row["agent"] for row in self.httpd.hub.callers_view()["bound"]], ["Main 2.0"])

    def test_a_second_session_asking_for_a_held_name_asks_to_replace_that_key_and_the_operator_is_told_once(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        second = self.proxy()
        self.relay(second, "initialize", {})
        for name in ("Main 2.0", "Main 2.0", "MAIN 2.0"):
            with self.subTest(name=name):
                asked = self.tool_via(second, callers.BIND_TOOL, {"agent": name})["result"]
                self.assertFalse(asked["isError"], asked)
                self.assertEqual(asked["structuredContent"]["replaces"], self.fingerprint(main))
        told = self.security()
        self.assertEqual(len(told), 1, told)
        self.assertIn(self.fingerprint(main), told[0]["text"])
        self.assertIn(self.fingerprint(second), told[0]["text"])
        self.assertEqual(self.pending(), [{"agent": "MAIN 2.0", "fingerprint": self.fingerprint(second), "replaces": self.fingerprint(main)}])
        self.assertIn("result", self.tool_via(main, "review_list", {}))

    def test_a_bound_session_binds_once(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        again = self.tool_via(main, callers.BIND_TOOL, {"agent": "Stage 2.0"})["result"]
        self.assertEqual((again["isError"], again["content"][0]["text"]), (True, callers.BOUND_ONCE.format("Main 2.0")))

    def test_the_operator_unbinds_a_key_for_good(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        old = main.public()
        status, _, body = self.post_json(callers.UNBIND_ROUTE, {"fingerprint": self.fingerprint(main)}, self.guard(self.host))
        self.assertEqual((status, json.loads(body)), (200, {"unbound": ["Main 2.0"]}))
        refused = self.tool_via(main, "review_list", {})
        self.assertEqual((refused["error"]["code"], refused["error"]["message"]), (callers.REFUSED, self.unbound(main, "Main 2.0")))
        self.assertNotEqual(main.public(), old)
        self.assertEqual(self.pending(), [{"agent": "Main 2.0", "fingerprint": self.fingerprint(main)}])
        self.assertEqual(self.httpd.hub.caller_desk.issue(old, time.time()), callers.RETIRED)


class TestLifetime(CallerCase):
    def test_a_binding_older_than_a_day_is_refused_and_the_proxy_asks_again_with_a_new_key(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        old = main.public()
        self.httpd.hub.caller_desk.keys[old]["since"] = time.time() - callers.CALLER_SECONDS - 1
        refused = self.tool_via(main, "review_list", {})
        self.assertEqual((refused["error"]["code"], refused["error"]["message"]), (callers.REFUSED, self.unbound(main, "Main 2.0")))
        self.assertNotEqual(main.public(), old)
        self.assertEqual(self.pending(), [{"agent": "Main 2.0", "fingerprint": self.fingerprint(main)}])
        self.assertEqual(self.tool_via(main, "review_list", {})["error"]["message"], self.unbound(main, "Main 2.0"))
        self.assertEqual(self.httpd.hub.caller_desk.issue(old, time.time()), callers.RETIRED)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        self.assertIn("result", self.tool_via(main, "review_list", {}))

    def test_a_binding_lasts_a_day_from_the_signature_whenever_the_key_was_issued(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.httpd.hub.caller_desk.keys[main.public()]["issued"] = time.time() - callers.CALLER_SECONDS + 60
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        self.httpd.hub.caller_desk.keys[main.public()]["issued"] = time.time() - callers.CALLER_SECONDS - 1
        self.assertIn("result", self.tool_via(main, "review_list", {}))
        stage = self.asking("Stage 2.0")
        self.httpd.hub.caller_desk.keys[stage.public()]["issued"] = time.time() - callers.CALLER_SECONDS - 1
        self.assertEqual(self.pending(), [])

    def test_after_a_hub_restart_every_old_key_is_refused_and_one_card_binds_all_again(self):
        signer = self.pin()
        main, stage = self.asking("Main 2.0"), self.asking("Stage 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        before = {main.public(), stage.public()}
        self.restarted(bind_wait=0)
        for proxy in (main, stage):
            with self.subTest(agent=proxy.asked):
                self.assertEqual(self.tool_via(proxy, "review_list", {})["error"]["message"], self.unbound(proxy, proxy.asked))
        self.assertTrue(before.isdisjoint({main.public(), stage.public()}))
        rows = self.pending()
        self.assertEqual(sorted(row["agent"] for row in rows), ["Main 2.0", "Stage 2.0"])
        self.assertEqual(self.bind(rows, signer)[0], 200)
        self.assertIn("result", self.tool_via(main, "review_list", {}))

    def test_a_request_stamped_before_the_restart_window_is_refused_as_starting(self):
        self.httpd.hub = dataclasses.replace(self.httpd.hub, caller_desk=callers.CallerDesk())
        signer = mcp_proxy.generated()
        body = line(1, "initialize", {})
        status, _, answer = self.call("POST", "/mcp", body, {"Host": self.host, "Content-Type": "application/json", **mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time())})
        self.assertEqual((status, json.loads(answer)["error"]["code"], json.loads(answer)["error"]["message"]), (200, callers.STARTING, BEFORE_START))
        self.assertEqual(self.httpd.hub.caller_desk.keys, {})


class TestRestartWait(CallerCase):
    def test_a_decision_request_sent_before_the_rebind_returns_its_card_once_the_operator_signs(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        old = main.public()
        self.restarted(bind_wait=20)
        answered: list[dict] = []
        sending = threading.Thread(target=lambda: answered.append(self.tool_via(main, "decision_request", QUESTION)), daemon=True)
        sending.start()
        self.settle(lambda: main.public() != old and self.pending() == [{"agent": "Main 2.0", "fingerprint": self.fingerprint(main)}])
        self.assertEqual((answered, self.httpd.hub.decisions.listed()), ([], []))
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        sending.join(20)
        made = answered[0]["result"]["structuredContent"]["id"]
        self.assertEqual(self.httpd.hub.decisions.get(made)["agent"], "Main 2.0")
        self.assertTrue(self.httpd.hub.match_visible({"id": made})["listed"])

    def test_a_call_its_runtime_cancels_during_the_wait_never_runs_and_leaves_no_card(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        old = main.public()
        self.restarted(bind_wait=20)
        answered: list[dict] = []
        sent = line(7, "tools/call", {"name": "decision_request", "arguments": QUESTION})
        sending = threading.Thread(target=lambda: answered.append(json.loads(main.relay(sent))), daemon=True)
        sending.start()
        self.settle(lambda: main.public() != old and len(self.httpd.hub.caller_desk.waiters) == 1)

        def cancel(request: int) -> None:
            self.assertIsNone(main.relay(json.dumps({"jsonrpc": "2.0", "method": callers.CANCELLED, "params": {"requestId": request}}).encode()))

        cancel(8)
        self.assertEqual((len(self.httpd.hub.caller_desk.waiters), answered), (1, []))
        cancel(7)
        sending.join(20)
        self.assertEqual(answered[0]["error"]["message"], callerwait.LEFT)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        self.assertEqual(self.httpd.hub.decisions.listed(), [])

    def test_the_handler_sees_a_client_that_hung_up(self):
        held, client = socket.socketpair()
        self.addCleanup(held.close)
        handler = type("Held", (), {"connection": held})()
        self.assertTrue(Handler.connected(handler))
        client.close()
        self.assertFalse(Handler.connected(handler))


class TestSecretAndSubagents(CallerCase):
    def test_the_private_key_reaches_no_file_environment_audit_row_hub_answer_hook_payload_or_hub_stderr(self):
        signer = self.pin()
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        calls = self.state.parent / "calls"
        calls.mkdir()
        with mock.patch.object(tempfile, "tempdir", str(calls)):
            descriptor = preparedcalls.prepared(line(1, "tools/call", {"name": "credential_leak_list", "arguments": {}}))
        sent = [line(next(self.numbers), "tools/call", {"name": "decision_request", "arguments": QUESTION}), line(next(self.numbers), "tools/call", {"name": "review_list", "arguments": {}}),
                line(next(self.numbers), "tools/call", {"name": preparedcalls.PREPARED_TOOL, "arguments": {"path": descriptor["path"], "sha256": descriptor["sha256"]}}), line(next(self.numbers), "tools/list", {})]
        answered, stderr = io.BytesIO(), io.StringIO()
        with contextlib.redirect_stderr(stderr):
            mcp_proxy.serve(main, io.BytesIO(b"\n".join(sent) + b"\n"), answered)
        self.assertEqual(len(answered.getvalue().splitlines()), len(sent))
        self.assertFalse(any("isError\": true" in answer.decode() for answer in answered.getvalue().splitlines()), answered.getvalue()[:500])
        hooks = [json.dumps({"tool_input": json.loads(request)["params"], "tool_response": json.loads(answer)}).encode() for request, answer in zip(sent, answered.getvalue().splitlines(), strict=True)]
        logged = (stderr.getvalue() + repr(server.Handler.log_message.call_args_list)).encode()
        raw = main.key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        forms = [raw, mcp_proxy.b64(raw).encode(), raw.hex().encode()]
        files = [path.read_bytes() for folder in (self.state, calls) for path in folder.rglob("*") if path.is_file()]
        rows = json.dumps(self.httpd.hub.audit.rows()).encode()
        for form in forms:
            with self.subTest(form=form[:4]):
                self.assertFalse(any(form in data for data in files))
                self.assertNotIn(form, rows)
                self.assertFalse(any(form in answer for answer in self.answers))
                self.assertFalse(any(form in payload for payload in hooks))
                self.assertNotIn(form, logged)
                self.assertFalse(any(form.decode("latin-1") in value for value in os.environ.values()))

    def test_a_subagents_call_through_its_parents_proxy_is_recorded_under_the_parents_name(self):
        signer = self.pin()
        parent = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        made = [self.relay(parent, "tools/call", {"name": "decision_request", "arguments": QUESTION, **meta})["result"]["structuredContent"]["id"]
                for meta in ({}, {"_meta": {"agent": "Explore", "subagent": "lane-1"}})]
        self.assertEqual([self.httpd.hub.decisions.get(made_id)["agent"] for made_id in made], ["Main 2.0", "Main 2.0"])
        rows = [json.loads(row["payload"]) | {"actor": row["actor"]} for row in self.httpd.hub.audit.rows() if row["kind"] == callers.CALL_AUDIT and json.loads(row["payload"])["tool"] == "decision_request"]
        self.assertEqual([(row["actor"], row["fingerprint"]) for row in rows], [("Main 2.0", self.fingerprint(parent))] * 2)
        posing = self.relay(parent, "tools/call", {"name": "decision_request", "arguments": {**QUESTION, "agent": "Explore"}})
        self.assertEqual(posing["error"]["code"], callers.REFUSED)


class TestBoundCall(CallerCase):
    def test_a_signed_binding_sends_its_agent_one_call_with_the_key_and_its_expiry(self):
        signer = self.pin()
        self.claim("main", "Main 2.0")
        main = self.asking("Main 2.0")
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        sent = self.radio_calls()
        self.assertEqual(len(sent), 1, sent)
        self.assertEqual(sent[0][:4], ["send", "call", "--to", "Main 2.0"])
        issued = self.httpd.hub.caller_desk.keys[main.public()]["issued"]
        until = datetime.datetime.fromtimestamp(issued + callers.CALLER_SECONDS, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")
        self.assertEqual(sent[0][-1], f"bound: session key {self.fingerprint(main)} acts as Main 2.0 until {until}; hub tools answer now")

    def test_a_name_the_claims_do_not_know_is_bound_and_called_by_that_name(self):
        signer = self.pin()
        stage = self.asking("Stage 2.0")
        status, body = self.bind(self.pending(), signer)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.httpd.hub.callers_view()["bound"][0]["agent"], "Stage 2.0")
        self.assertEqual([call[:4] for call in self.radio_calls()], [["send", "call", "--to", "Stage 2.0"]])
        self.assertIn("result", self.tool_via(stage, "review_list", {}))

    def test_a_failed_radio_run_still_binds_and_the_binding_is_returned(self):
        signer = self.pin()
        self.claim("main", "Main 2.0")
        main = self.asking("Main 2.0")
        self.scripts.code = 1
        status, body = self.bind(self.pending(), signer)
        self.assertEqual((status, json.loads(body)), (200, {"bound": [{"agent": "Main 2.0", "fingerprint": self.fingerprint(main)}]}))
        self.assertEqual(len(self.radio_calls()), 1)
        self.assertIn("result", self.tool_via(main, "review_list", {}))


class TestDesk(unittest.TestCase):
    def keys(self, count: int) -> list[str]:
        return [mcp_proxy.public_text(mcp_proxy.generated()) for _ in range(count)]

    def test_a_full_desk_drops_its_oldest_unbound_key_and_never_a_bound_one(self):
        desk = callers.CallerDesk()
        first, *rest = self.keys(callers.KEYS_LIMIT + 1)
        self.assertEqual(desk.issue(first, 1.0), "")
        self.assertEqual((desk.ask(first, "Main 2.0", 1.0), desk.bind([(first, "Main 2.0", "")], 1.0)), (("", ""), ""))
        for held in rest[:-1]:
            self.assertEqual(desk.issue(held, 1.0), "")
        self.assertEqual(desk.issue(rest[-1], 1.0), "")
        self.assertIn(first, desk.keys)
        self.assertNotIn(rest[0], desk.keys)

    def test_a_desk_of_bound_keys_refuses_a_new_one(self):
        desk = callers.CallerDesk()
        held = self.keys(callers.KEYS_LIMIT + 1)
        for number, held_key in enumerate(held[:-1]):
            desk.issue(held_key, 1.0)
            desk.ask(held_key, f"Agent {number}", 1.0)
            self.assertEqual(desk.bind([(held_key, f"Agent {number}", "")], 1.0), "")
        self.assertEqual(desk.issue(held[-1], 1.0), callers.FULL)

    def test_the_name_check_folds_case_and_the_session_note(self):
        desk = callers.CallerDesk()
        main, other = self.keys(2)
        for held in (main, other):
            desk.issue(held, 1.0)
        desk.ask(main, "Main 2.0", 1.0)
        self.assertEqual(desk.bind([(main, "Main 2.0", "")], 1.0), "")
        for name in ("main 2.0", "Main 2.0 session"):
            with self.subTest(name=name):
                self.assertEqual(desk.ask(other, name, 1.0), ("", main))

    def test_the_mismatch_check_refuses_every_self_naming_argument_but_the_bound_name(self):
        for tool, name_field in callers.SELF_NAMING.items():
            with self.subTest(tool=tool):
                self.assertEqual(callers.named(tool, {}, "Main 2.0"), {name_field: "Main 2.0"})
                self.assertEqual(callers.named(tool, {name_field: "Main 2.0"}, "Main 2.0"), {name_field: "Main 2.0"})
                for given in ("Stage 2.0", "main 2.0", "Main 2.0 session", 5, None):
                    with self.assertRaises(callers.RpcError):
                        callers.named(tool, {name_field: given}, "Main 2.0")
                with self.assertRaises(callers.RpcError):
                    callers.named(tool, {}, "")
        self.assertEqual(callers.named("review_list", {"agent": "x"}, "Main 2.0"), {"agent": "x"})


if __name__ == "__main__":
    unittest.main()
