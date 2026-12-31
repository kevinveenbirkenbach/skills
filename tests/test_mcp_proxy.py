from __future__ import annotations

import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar
from unittest import mock

from kvb_orchestrator import agentkeys, callers

mcp_proxy = importlib.import_module("mcp_proxy")
preparedcalls = importlib.import_module("preparedcalls")
hostkey = importlib.import_module("hostkey")
URL = "http://127.0.0.1:8484/mcp"


def reply(payload: dict, session: str = "") -> tuple[int, dict, bytes]:
    return 200, ({"mcp-session-id": session} if session else {}), json.dumps({"jsonrpc": "2.0", "id": 1, **payload}).encode()


def bound(text: str = "{}") -> tuple[int, dict, bytes]:
    return reply({"result": {"content": [{"type": "text", "text": text}], "isError": False}})


def refused(code: int) -> tuple[int, dict, bytes]:
    return reply({"error": {"code": code, "message": "refused"}})


class FakeHub:
    def __init__(self, answers: list[tuple[int, dict, bytes]]) -> None:
        self.answers = list(answers)
        self.sent: list[tuple[bytes, dict]] = []

    def __call__(self, url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
        self.sent.append((body, headers))
        return self.answers.pop(0)

    def methods(self) -> list[tuple[object, object]]:
        return [(json.loads(body).get("method"), json.loads(body).get("params", {}).get("name")) for body, _ in self.sent]

    def keys(self) -> list[str]:
        return [headers[mcp_proxy.CALLER_HEADER] for _, headers in self.sent]


def line(method: str, params: dict, number: int | None = 1) -> bytes:
    return json.dumps({"jsonrpc": "2.0", **({"id": number} if number is not None else {}), "method": method, "params": params}).encode()


class TestWire(unittest.TestCase):
    def test_the_proxy_signs_exactly_what_the_hub_checks(self):
        self.assertEqual((mcp_proxy.CALLER_HEADER, mcp_proxy.BIND_TOOL, mcp_proxy.UNKNOWN_KEY, mcp_proxy.STARTING, mcp_proxy.NAME_HELD),
                         (callers.CALLER_HEADER, callers.BIND_TOOL, callers.UNKNOWN_KEY, callers.STARTING, callers.NAME_HELD))
        self.assertEqual((mcp_proxy.TIME_HEADER, mcp_proxy.NONCE_HEADER, mcp_proxy.SIGNATURE_HEADER), agentkeys.SIGNED_HEADERS)
        self.assertEqual((mcp_proxy.WINDOW, mcp_proxy.BIND_WAIT), (hostkey.WINDOW, callers.BIND_WAIT))
        key = mcp_proxy.generated()
        body = line("ping", {})
        headers = mcp_proxy.signed_headers(key, "POST", "/mcp", body, 1_000_000.0)
        caller = headers[mcp_proxy.CALLER_HEADER]
        listed = {name: [headers[name]] for name in agentkeys.SIGNED_HEADERS}
        self.assertEqual(agentkeys.signature_problem(listed, ("POST", "/mcp", caller, body), agentkeys.raw_key(caller), 1_000_000.0, 0), (None, headers[mcp_proxy.NONCE_HEADER]))
        for changed in (("POST", "/mcp", caller, body + b" "), ("POST", "/principal/mcp", caller, body), ("GET", "/mcp", caller, body)):
            with self.subTest(changed=changed[:2]):
                self.assertEqual(agentkeys.signature_problem(listed, changed, agentkeys.raw_key(caller), 1_000_000.0, 0)[0], agentkeys.FORGED)
        other = mcp_proxy.public_text(mcp_proxy.generated())
        self.assertEqual(agentkeys.signature_problem(listed, ("POST", "/mcp", other, body), agentkeys.raw_key(other), 1_000_000.0, 0)[0], agentkeys.FORGED)

    def test_each_request_carries_a_fresh_nonce(self):
        key = mcp_proxy.generated()
        nonces = {mcp_proxy.signed_headers(key, "POST", "/mcp", b"{}", 1.0)[mcp_proxy.NONCE_HEADER] for _ in range(50)}
        self.assertEqual(len(nonces), 50)

    def test_only_the_local_hubs_mcp_url_is_taken(self):
        for url in (URL, "http://localhost:1/mcp", "http://[::1]:1/mcp"):
            with self.subTest(url=url):
                self.assertEqual(mcp_proxy.hub_url(url), url)
        for url in ("https://127.0.0.1:1/mcp", "http://example.org/mcp", "http://10.0.0.1:1/mcp", "http://127.0.0.1:1/principal/mcp", "http://127.0.0.1:1/mcp?x=1",
                    "http://user:pass@127.0.0.1:1/mcp", "http://127.0.0.1:1/mcp#f"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                mcp_proxy.Proxy(url, send=FakeHub([]))


class Redirecting(BaseHTTPRequestHandler):
    seen: ClassVar[list[str]] = []

    def do_POST(self):
        self.seen.append(self.path)
        self.send_response(302)
        self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST

    def log_message(self, *_):
        return


class TestPosted(unittest.TestCase):
    def test_a_redirect_is_answered_as_it_stands_and_never_followed(self):
        server = HTTPServer(("127.0.0.1", 0), Redirecting)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        status, _, _ = mcp_proxy.posted(f"http://127.0.0.1:{server.server_port}/mcp", b"{}", {})
        self.assertEqual((status, Redirecting.seen), (302, ["/mcp"]))


class TestRelay(unittest.TestCase):
    def test_a_message_is_relayed_byte_for_byte_with_the_session_id_the_hub_issued(self):
        hub = FakeHub([reply({"result": {}}, "s1"), reply({"result": {}})])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        opening = line("initialize", {"protocolVersion": "2025-06-18"})
        proxy.relay(opening)
        proxy.relay(line("ping", {}, 2))
        self.assertEqual(hub.sent[0][0], opening)
        self.assertEqual((mcp_proxy.SESSION_HEADER in hub.sent[0][1], hub.sent[1][1][mcp_proxy.SESSION_HEADER]), (False, "s1"))
        self.assertEqual(set(hub.keys()), {proxy.public()})

    def test_an_unknown_key_answer_rekeys_asks_again_for_the_name_and_sends_the_call_once_more_with_the_new_key(self):
        hub = FakeHub([reply({"result": {}}, "s1"), bound(), refused(callers.UNKNOWN_KEY), reply({"result": {}}, "s2"), bound(), bound('{"reviews": []}')])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        proxy.relay(line("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "claude-code"}}))
        proxy.relay(line("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}}, 2))
        old = proxy.public()
        call = line("tools/call", {"name": "review_list", "arguments": {}}, 3)
        answer = json.loads(proxy.relay(call))
        self.assertEqual(answer["result"]["content"][0]["text"], '{"reviews": []}')
        self.assertEqual(hub.methods(), [("initialize", None), ("tools/call", callers.BIND_TOOL), ("tools/call", "review_list"), ("initialize", None), ("tools/call", callers.BIND_TOOL), ("tools/call", "review_list")])
        self.assertEqual(json.loads(hub.sent[3][0])["params"]["clientInfo"], {"name": "claude-code"})
        self.assertEqual(json.loads(hub.sent[4][0])["params"]["arguments"], {"agent": "Main 2.0"})
        self.assertEqual((hub.sent[2][0], hub.sent[5][0]), (call, call))
        self.assertEqual(hub.keys()[:3], [old] * 3)
        self.assertEqual(hub.keys()[3:], [proxy.public()] * 3)
        self.assertNotEqual(proxy.public(), old)
        self.assertEqual(proxy.session, "s2")

    def test_a_prepared_call_refused_as_unknown_is_sent_once_more_after_the_new_binding_ask(self):
        hub = FakeHub([bound(), refused(callers.UNKNOWN_KEY), reply({"result": {}}), bound(), bound('{"id": "abc"}')])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        proxy.relay(line("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}}))
        answer = proxy.exchange(line("tools/call", {"name": "review_request", "arguments": {}}, 2))
        self.assertEqual(answer["result"]["content"][0]["text"], '{"id": "abc"}')
        self.assertEqual(hub.methods()[-3:], [("initialize", None), ("tools/call", callers.BIND_TOOL), ("tools/call", "review_request")])

    def test_a_name_held_answer_asks_for_no_name_and_only_the_sessions_own_binding_call_starts_over_with_a_new_key(self):
        hub = FakeHub([bound(), refused(callers.NAME_HELD), refused(callers.NAME_HELD), refused(callers.NAME_HELD), reply({"result": {}}), bound()])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        asking = line("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}})
        proxy.relay(asking)
        old = proxy.public()
        refusal = json.loads(proxy.relay(line("tools/call", {"name": "review_list", "arguments": {}}, 2)))
        self.assertEqual((refusal["error"]["code"], proxy.public(), proxy.asked), (callers.NAME_HELD, old, ""))
        self.assertEqual(proxy.exchange(line("tools/call", {"name": "review_request", "arguments": {}}, 3))["error"]["code"], callers.NAME_HELD)
        self.assertEqual((proxy.public(), proxy.asked), (old, ""))
        self.assertIn("result", json.loads(proxy.relay(asking)))
        self.assertEqual(hub.methods(), [("tools/call", callers.BIND_TOOL), ("tools/call", "review_list"), ("tools/call", "review_request"),
                                         ("tools/call", callers.BIND_TOOL), ("initialize", None), ("tools/call", callers.BIND_TOOL)])
        self.assertEqual(hub.keys()[:4], [old] * 4)
        self.assertEqual(hub.keys()[4:], [proxy.public()] * 2)
        self.assertNotEqual(proxy.public(), old)
        self.assertEqual((hub.sent[3][0], hub.sent[5][0], proxy.asked), (asking, asking, "Main 2.0"))

    def test_a_name_held_answer_to_ping_or_tools_list_asks_for_no_name_and_keeps_the_key(self):
        for method in ("ping", "tools/list"):
            hub = FakeHub([bound(), refused(callers.NAME_HELD)])
            proxy = mcp_proxy.Proxy(URL, send=hub)
            proxy.relay(line("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}}))
            old = proxy.public()
            answer = json.loads(proxy.relay(line(method, {}, 2)))
            self.assertEqual((method, answer["error"]["code"], proxy.public(), proxy.asked, len(hub.sent)), (method, callers.NAME_HELD, old, "", 2))

    def test_a_name_held_answer_to_the_doors_call_forgets_the_name_and_keeps_the_key(self):
        hub = FakeHub([bound(), refused(callers.NAME_HELD)])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        proxy.relay(line("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}}))
        old = proxy.public()
        answer = proxy.tool_call("review_list", {})
        self.assertEqual((answer["error"]["code"], proxy.public(), proxy.asked, len(hub.sent)), (callers.NAME_HELD, old, "", 2))

    def test_negative_control_a_refused_binding_request_is_never_asked_again(self):
        hub = FakeHub([reply({"result": {"content": [], "isError": True}}), refused(callers.UNKNOWN_KEY), reply({"result": {}})])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        proxy.relay(line("tools/call", {"name": callers.BIND_TOOL, "arguments": {"agent": "Main 2.0"}}))
        proxy.relay(line("tools/call", {"name": "review_list", "arguments": {}}, 2))
        self.assertEqual(hub.methods()[-1], ("initialize", None))
        self.assertEqual(proxy.asked, "")

    def test_a_key_another_thread_replaced_already_is_not_replaced_again(self):
        hub = FakeHub([reply({"result": {}})])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        stale = proxy.key
        proxy.rekey(stale)
        proxy.rekey(stale)
        self.assertEqual(hub.methods(), [("initialize", None)])

    def test_a_request_stamped_too_close_to_the_hubs_start_is_sent_once_more_after_the_window(self):
        waits: list[float] = []
        hub = FakeHub([refused(callers.STARTING), reply({"result": {}})])
        proxy = mcp_proxy.Proxy(URL, send=hub, sleep=waits.append)
        self.assertIn("result", json.loads(proxy.relay(line("ping", {}))))
        self.assertEqual(waits, [mcp_proxy.WINDOW + 1])
        self.assertNotEqual(hub.sent[0][1][mcp_proxy.NONCE_HEADER], hub.sent[1][1][mcp_proxy.NONCE_HEADER])

    def test_a_notification_answers_nothing_and_an_unreachable_hub_answers_an_error(self):
        hub = FakeHub([(202, {}, b"")])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        self.assertIsNone(proxy.relay(line("notifications/initialized", {}, None)))

        def down(url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
            raise OSError("connection refused")

        unreachable = mcp_proxy.Proxy(URL, send=down)
        answer = json.loads(unreachable.relay(line("ping", {}, 7)))
        self.assertEqual((answer["id"], answer["error"]["code"]), (7, mcp_proxy.UNREACHABLE))
        self.assertIsNone(unreachable.relay(line("notifications/initialized", {}, None)))

    def test_a_plain_text_refusal_becomes_a_json_rpc_error(self):
        proxy = mcp_proxy.Proxy(URL, send=FakeHub([(403, {}, b"foreign origin\n")]))
        answer = json.loads(proxy.relay(line("ping", {}, 3)))
        self.assertEqual((answer["id"], answer["error"]["message"]), (3, "foreign origin\n"))

    def test_serve_answers_each_request_on_its_own_line(self):
        def hub(url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
            message = json.loads(body)
            return (200, {}, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {}}).encode()) if "id" in message else (202, {}, b"")

        stdin = io.BytesIO(b"\n".join([line("initialize", {}), line("notifications/initialized", {}, None), line("ping", {}, 2)]) + b"\n")
        stdout = io.BytesIO()
        mcp_proxy.serve(mcp_proxy.Proxy(URL, send=hub), stdin, stdout)
        lines = stdout.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(all("result" in json.loads(answer) for answer in lines))

    def test_main_refuses_a_missing_or_foreign_url(self):
        for argv in ([], ["http://example.org/mcp"], [URL, URL]):
            with self.subTest(argv=argv):
                self.assertEqual(mcp_proxy.main(argv), 2)


def call_line(name: str, arguments: dict, number: int = 1) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": number, "method": "tools/call", "params": {"name": name, "arguments": arguments}}).encode()


class TestPrepared(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        patch = mock.patch.object(tempfile, "tempdir", str(self.folder))
        patch.start()
        self.addCleanup(patch.stop)

    def test_call_prepared_relays_the_exact_prepared_bytes_signed_and_answers_the_hubs_result(self):
        body = call_line("review_request", {"agent": "Main 2.0", "title": "feat: x"}, 1)
        descriptor = preparedcalls.prepared(body)
        self.assertEqual((Path(descriptor["path"]).parent, Path(descriptor["path"]).stat().st_mode & 0o777, descriptor["call"]), (self.folder, 0o600, preparedcalls.PREPARED_TOOL))
        hub = FakeHub([bound('{"id": "r1"}')])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        answer = json.loads(proxy.relay(call_line(preparedcalls.PREPARED_TOOL, {"path": descriptor["path"], "sha256": descriptor["sha256"]}, 9)))
        self.assertEqual((answer["id"], answer["result"]["content"][0]["text"]), (9, '{"id": "r1"}'))
        self.assertEqual(hub.sent[0][0], body)
        self.assertFalse(Path(descriptor["path"]).exists())
        self.assertEqual(hub.keys(), [proxy.public()])
        caller = hub.sent[0][1][mcp_proxy.CALLER_HEADER]
        listed = {name: [hub.sent[0][1][name]] for name in agentkeys.SIGNED_HEADERS}
        self.assertIsNone(agentkeys.signature_problem(listed, ("POST", "/mcp", caller, body), agentkeys.raw_key(caller), float(hub.sent[0][1][mcp_proxy.TIME_HEADER]), 0)[0])

    def test_call_prepared_refuses_a_tool_outside_its_scope_and_sends_nothing(self):
        for tool in ("decision_request", callers.BIND_TOOL, "principal_act", preparedcalls.PREPARED_TOOL, "review_list"):
            with self.subTest(tool=tool):
                descriptor = preparedcalls.prepared(call_line(tool, {}))
                hub = FakeHub([])
                answer = json.loads(mcp_proxy.Proxy(URL, send=hub).relay(call_line(preparedcalls.PREPARED_TOOL, {"path": descriptor["path"], "sha256": descriptor["sha256"]})))
                self.assertEqual((answer["result"]["isError"], answer["result"]["content"][0]["text"], hub.sent), (True, preparedcalls.OUT_OF_SCOPE, []))
        for body in (b'{"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "review_request"}}', b"[]", b"not json", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()):
            with self.subTest(body=body[:20]):
                descriptor = preparedcalls.prepared(body)
                hub = FakeHub([])
                answer = json.loads(mcp_proxy.Proxy(URL, send=hub).relay(call_line(preparedcalls.PREPARED_TOOL, {"path": descriptor["path"], "sha256": descriptor["sha256"]})))
                self.assertEqual((answer["result"]["content"][0]["text"], hub.sent), (preparedcalls.OUT_OF_SCOPE, []))

    def test_call_prepared_refuses_a_changed_file_a_wrong_digest_a_link_a_pipe_and_a_missing_file_alike(self):
        body = call_line("credential_leak_list", {})
        descriptor = preparedcalls.prepared(body)
        link = self.folder / "link.json"
        link.symlink_to(descriptor["path"])
        pipe = self.folder / "pipe.json"
        os.mkfifo(pipe)
        changed = preparedcalls.prepared(body)
        Path(changed["path"]).write_bytes(body.replace(b"list", b"lisT"))
        for case, arguments in (
            ("changed", {"path": changed["path"], "sha256": changed["sha256"]}),
            ("wrong digest", {"path": descriptor["path"], "sha256": "0" * 64}),
            ("link", {"path": str(link), "sha256": descriptor["sha256"]}),
            ("pipe", {"path": str(pipe), "sha256": descriptor["sha256"]}),
            ("missing", {"path": str(self.folder / "none.json"), "sha256": descriptor["sha256"]}),
            ("folder", {"path": str(self.folder), "sha256": descriptor["sha256"]}),
        ):
            with self.subTest(case):
                hub = FakeHub([])
                answer = json.loads(mcp_proxy.Proxy(URL, send=hub).relay(call_line(preparedcalls.PREPARED_TOOL, arguments)))
                self.assertEqual((answer["result"]["isError"], answer["result"]["content"][0]["text"], hub.sent), (True, preparedcalls.NOT_PREPARED, []))
        for arguments in ({"path": descriptor["path"]}, {"path": descriptor["path"], "sha256": descriptor["sha256"].upper()}, {**descriptor}, None):
            with self.subTest(arguments=arguments):
                answer = json.loads(mcp_proxy.Proxy(URL, send=FakeHub([])).relay(call_line(preparedcalls.PREPARED_TOOL, arguments)))
                self.assertTrue(answer["result"]["isError"])

    def test_a_hub_refusal_of_the_prepared_call_is_an_error_result_and_an_unknown_key_rekeys(self):
        descriptor = preparedcalls.prepared(call_line("operator_message", {"id": "m1", "text": "x", "purpose": "waive"}))
        arguments = {"path": descriptor["path"], "sha256": descriptor["sha256"]}
        hub = FakeHub([refused(callers.REFUSED), refused(callers.UNKNOWN_KEY), reply({"result": {}})])
        proxy = mcp_proxy.Proxy(URL, send=hub)
        first = json.loads(proxy.relay(call_line(preparedcalls.PREPARED_TOOL, arguments)))
        self.assertEqual((first["result"]["isError"], first["result"]["content"][0]["text"]), (True, "refused"))
        old = proxy.public()
        proxy.relay(call_line(preparedcalls.PREPARED_TOOL, arguments, 2))
        self.assertEqual(hub.methods()[-1], ("initialize", None))
        self.assertNotEqual(proxy.public(), old)

    def test_a_call_the_hub_refused_and_a_file_of_another_name_stay(self):
        body = call_line("credential_leak_list", {})
        kept, other = preparedcalls.prepared(body), self.folder / "mine.json"
        other.write_bytes(body)
        error = reply({"result": {"content": [{"type": "text", "text": "no"}], "isError": True}})
        for path, answer in ((kept["path"], error), (str(other), bound("{}"))):
            with self.subTest(path=path):
                mcp_proxy.Proxy(URL, send=FakeHub([answer])).relay(call_line(preparedcalls.PREPARED_TOOL, {"path": path, "sha256": kept["sha256"]}))
                self.assertTrue(Path(path).exists())

    def test_a_file_that_took_the_place_of_the_call_stays(self):
        sent = preparedcalls.prepared(call_line("credential_leak_list", {}))

        def hub(_url: str, _body: bytes, _headers: dict) -> tuple[int, dict, bytes]:
            Path(sent["path"]).write_text("another call", encoding="utf-8")
            return bound("{}")

        mcp_proxy.Proxy(URL, send=hub).relay(call_line(preparedcalls.PREPARED_TOOL, {"path": sent["path"], "sha256": sent["sha256"]}))
        self.assertEqual(Path(sent["path"]).read_text(encoding="utf-8"), "another call")

    def test_tools_list_gains_call_prepared_and_keeps_the_hubs_tools(self):
        hub = FakeHub([reply({"result": {"tools": [{"name": "review_list"}]}})])
        answer = json.loads(mcp_proxy.Proxy(URL, send=hub).relay(line("tools/list", {})))
        self.assertEqual([tool["name"] for tool in answer["result"]["tools"]], ["review_list", preparedcalls.PREPARED_TOOL])
        self.assertEqual(set(preparedcalls.PREPARED_SPEC["inputSchema"]["required"]), {"path", "sha256"})


class TestDoor(unittest.TestCase):
    def setUp(self):
        self.hub = FakeHub([bound('{"match": true}')])
        self.proxy = mcp_proxy.Proxy(URL, send=self.hub)
        self.reread = json.dumps({"tool": "operator_message", "arguments": {"id": "m1", "text": "x", "to": "Main 2.0", "purpose": "waived"}}).encode()

    def test_the_door_relays_the_waiver_reread_of_a_process_of_the_session_signed(self):
        for runtime in [pid for pid in (os.getpid(), os.getppid()) if pid > 1]:
            with self.subTest(runtime=runtime):
                self.hub.answers.append(bound('{"match": true}'))
                answer = mcp_proxy.door_reply(self.proxy, runtime, (os.getpid(), os.getuid()), self.reread)
                self.assertEqual(answer["result"]["content"][0]["text"], '{"match": true}')
        sent = json.loads(self.hub.sent[0][0])
        self.assertEqual((sent["method"], sent["params"]), ("tools/call", {"name": "operator_message", "arguments": json.loads(self.reread)["arguments"]}))
        self.assertEqual(set(self.hub.keys()), {self.proxy.public()})

    def test_the_door_relays_the_question_whom_an_order_was_signed_for(self):
        self.hub.answers.append(bound('{"match": true}'))
        order = json.dumps({"tool": "operator_message", "arguments": {"id": "m1", "text": "", "to": "Main 2.0", "purpose": "order"}}).encode()
        answer = mcp_proxy.door_reply(self.proxy, os.getpid(), (os.getpid(), os.getuid()), order)
        self.assertEqual(answer["result"]["content"][0]["text"], '{"match": true}')

    def test_negative_control_a_process_outside_the_session_or_of_another_account_is_refused(self):
        sibling = subprocess.Popen(["sleep", "30"])
        self.addCleanup(sibling.wait)
        self.addCleanup(sibling.kill)
        for runtime, peer in ((sibling.pid, (os.getpid(), os.getuid())), (os.getpid(), (os.getpid(), os.getuid() + 1)), (os.getpid(), (os.getppid(), os.getuid()))):
            with self.subTest(runtime=runtime, peer=peer):
                answer = mcp_proxy.door_reply(self.proxy, runtime, peer, self.reread)
                self.assertEqual((answer["error"]["code"], answer["error"]["message"]), (mcp_proxy.REFUSED, mcp_proxy.NOT_SESSION))
        self.assertEqual(self.hub.sent, [])

    def test_negative_control_the_door_relays_no_spend_and_no_other_tool(self):
        arguments = json.loads(self.reread)["arguments"]
        for request in ({"tool": "operator_message", "arguments": {**arguments, "purpose": "waive"}}, {"tool": "operator_message", "arguments": {key: value for key, value in arguments.items() if key != "purpose"}},
                        {"tool": "review_request", "arguments": {"purpose": "waived"}}, {"tool": "decision_request", "arguments": arguments}, {"arguments": arguments}, ["operator_message"]):
            with self.subTest(request=request):
                answer = mcp_proxy.door_reply(self.proxy, os.getpid(), (os.getpid(), os.getuid()), json.dumps(request).encode())
                self.assertEqual(answer["error"]["message"], mcp_proxy.OUT_OF_DOOR)
        self.assertEqual(self.hub.sent, [])

    def test_a_child_reaches_the_door_over_its_socket_and_the_socket_leaves_with_the_door(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / mcp_proxy.DOOR_FOLDER
        door = mcp_proxy.Door(self.proxy, os.getpid(), folder)
        thread = threading.Thread(target=door.serve, daemon=True)
        thread.start()
        self.assertEqual((folder.stat().st_mode & 0o777, door.path.stat().st_mode & 0o777, door.path.name), (0o700, 0o600, f"{os.getpid()}.sock"))
        client = "import socket, sys; s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); s.sendall(sys.argv[2].encode() + b'\\n'); print(s.makefile('rb').readline().decode())"
        done = subprocess.run([sys.executable, "-c", client, str(door.path), self.reread.decode()], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout)["result"]["content"][0]["text"], '{"match": true}')
        door.close()
        thread.join(10)
        self.assertFalse(door.path.exists())

    def test_a_door_never_takes_a_folder_others_may_enter(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / mcp_proxy.DOOR_FOLDER
        folder.mkdir(mode=0o755)
        folder.chmod(0o755)
        with self.assertRaises(OSError):
            mcp_proxy.Door(self.proxy, os.getpid(), folder)

    def test_ancestry_names_this_process_and_its_parents(self):
        chain = mcp_proxy.ancestry(os.getpid())
        self.assertEqual(chain[:2], [os.getpid(), os.getppid()])
        self.assertNotIn(1, chain)
        self.assertEqual(mcp_proxy.ancestry(1), [])
        self.assertEqual(mcp_proxy.parent_of(2**22 + 7), 0)


if __name__ == "__main__":
    unittest.main()
