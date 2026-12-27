from __future__ import annotations

import http.client
import json
import os
import re
import time
import unittest
from unittest import mock

import yaml
from hub_case import STATIC_TAG
from hub_support import HUB, b64
from kvb_orchestrator import agentkeys, principaldoor
from kvb_orchestrator.handler import HOOK_POSTS, STATUS_ROUTE
from test_hub_external_agents import ExternalCase

LOOPBACK = "127.0.0.1"
POSTED = "/principal/api/radio_post"
HELLO = {"class": "newsletter", "text": "hello crew"}
NOT_FOUND = b"not found\n"
PORT_LINE = re.compile(r"(?m)^KVB_ORCHESTRATOR_(?:PRINCIPAL_)?PORT=([0-9]+)$")
OUTSIDE = (
    "/principal/../api/asks",
    "/principal/%2e%2e/mcp",
    "/principal/./mcp",
    "/principal/api/radio%5Fpost",
    "/principal/mcp?x=1",
    "/principal/mcp/",
    "/principal/api/",
    "//principal/mcp",
    "/Principal/mcp",
    "http://127.0.0.1/principal/mcp",
)
METHODS = ("GET", "HEAD", "PUT", "DELETE", "PATCH", "OPTIONS", "BREW")
CHANGES = {
    "forged": (lambda headers: {**headers, agentkeys.SIGNATURE_HEADER: b64(bytes(64))}, 401),
    "unsigned": (lambda headers: {name: value for name, value in headers.items() if name not in agentkeys.SIGNED_HEADERS}, 401),
    "origin": (lambda headers: {**headers, "Origin": "http://evil.example"}, 403),
    "text": (lambda headers: {**headers, "Content-Type": "text/plain"}, 415),
}


def exposed(compose: dict) -> list[str]:
    """Returns:
        The hub service's port publishes that bind another host address than loopback.
    """
    return [entry for entry in compose["services"]["hub"]["ports"] if not entry.startswith(f"{LOOPBACK}:")]


class DoorCase(ExternalCase):
    def setUp(self):
        super().setUp()
        quiet = mock.patch.object(principaldoor.PrincipalDoor, "log_message")
        quiet.start()
        self.addCleanup(quiet.stop)
        self.door = principaldoor.opened(LOOPBACK, 0, self.httpd.hub)
        self.addCleanup(self.door.server_close)
        self.addCleanup(self.door.shutdown)
        self.door_port = self.door.server_address[1]
        self.auth = self.grant(self.agent, self.agent_key, (["newsletter"], ["newsletter"]), {}, False)

    def knock(self, port: int, method: str, target: str, body: bytes | None, headers: dict[str, str]) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection(LOOPBACK, port, timeout=30)
        try:
            connection.request(method, target, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def signed(self, target: str, payload: object) -> tuple[bytes, dict[str, str]]:
        """Returns:
            (body, headers): a request the principal signed for target with a fresh nonce.
        """
        body = json.dumps(payload).encode()
        return body, self.headers(target, body, self.auth, str(int(time.time())), b64(os.urandom(16)))

    def heard(self, count: int) -> list[list[str]]:
        return [["post", "--session", self.agent, "--principal", self.agent, "--", "hello crew"]] * count

    def routes(self) -> list[tuple[str, str]]:
        """Returns:
            (method, target) of the hub page, a static bundle, the hooks, MCP, runner and connections client routes.
        """
        bundle = STATIC_TAG.findall(self.index())[0]
        return [("GET", "/"), ("GET", f"/static/{bundle}"), ("POST", next(iter(HOOK_POSTS))), ("POST", "/mcp"), ("POST", "/api/runner/0123456789abcdef/claim"), ("POST", STATUS_ROUTE)]


class TestDoor(DoorCase):
    def test_a_signed_rest_and_mcp_call_get_the_same_answer_on_the_door_as_on_the_hub_port(self):
        for port in (self.door_port, self.port):
            body, headers = self.signed(POSTED, HELLO)
            self.assertEqual(self.knock(port, "POST", POSTED, body, headers)[0], 200)
        self.assertEqual(self.radio_calls(), self.heard(2))
        answers = []
        for port in (self.door_port, self.port):
            body, headers = self.signed("/principal/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
            status, answer = self.knock(port, "POST", "/principal/mcp", body, headers)
            self.assertEqual(status, 200, answer)
            answers.append(json.loads(answer))
        self.assertNotIn("error", answers[0])
        self.assertEqual(answers[0], answers[1])

    def test_a_forged_unsigned_browser_or_non_json_call_is_refused_alike_on_both_ports(self):
        for reason, (change, expected) in CHANGES.items():
            for port in (self.door_port, self.port):
                body, headers = self.signed(POSTED, HELLO)
                with self.subTest(reason=reason, port=port):
                    self.assertEqual(self.knock(port, "POST", POSTED, body, change(headers))[0], expected)
        self.assertEqual(self.radio_calls(), [])
        self.assertEqual([entry["reason"] for entry in self.refusals()], [agentkeys.FORGED, agentkeys.FORGED, agentkeys.UNSIGNED, agentkeys.UNSIGNED])

    def test_a_request_one_port_took_is_a_replay_on_the_other(self):
        for first, second in ((self.port, self.door_port), (self.door_port, self.port)):
            body, headers = self.signed(POSTED, HELLO)
            self.assertEqual(self.knock(first, "POST", POSTED, body, headers)[0], 200)
            self.assertEqual(self.knock(second, "POST", POSTED, body, headers)[0], 401)
        self.assertEqual(self.radio_calls(), self.heard(2))

    def test_the_door_takes_the_host_a_forward_names_where_the_hub_port_refuses_it(self):
        body, headers = self.signed(POSTED, HELLO)
        forwarded = {**headers, "Host": "localhost:9"}
        self.assertEqual(self.knock(self.port, "POST", POSTED, body, forwarded)[0], 403)
        self.assertEqual(self.knock(self.door_port, "POST", POSTED, body, forwarded)[0], 200)
        self.assertEqual(self.radio_calls(), self.heard(1))

    def test_every_other_route_target_or_method_answers_404_on_the_door_without_reaching_a_check(self):
        knocks = [*self.routes(), *(("POST", target) for target in OUTSIDE), *((method, "/principal/mcp") for method in METHODS)]
        for method, target in knocks:
            body, headers = self.signed(target, HELLO)
            with self.subTest(method=method, target=target):
                self.assertEqual(self.knock(self.door_port, method, target, body, headers), (404, b"" if method == "HEAD" else NOT_FOUND))
        self.assertEqual(self.radio_calls(), [])
        self.assertEqual(self.refusals(), [])

    def test_negative_control_the_same_routes_reach_their_handlers_on_the_hub_port(self):
        for method, target in self.routes():
            body, headers = self.signed(target, HELLO) if method == "POST" else (None, {"Host": self.host})
            with self.subTest(method=method, target=target):
                self.assertNotEqual(self.knock(self.port, method, target, body, headers)[0], 404)
        self.assertEqual(self.knock(self.port, "GET", "/", None, {"Host": self.host})[0], 200)


class TestPublish(unittest.TestCase):
    def test_compose_publishes_the_door_beside_the_hub_port_on_loopback_only(self):
        compose = yaml.safe_load((HUB / "compose.yml").read_text(encoding="utf-8"))
        hub = compose["services"]["hub"]
        command = hub["command"]
        self.assertEqual(exposed(compose), [])
        inside = {entry.rsplit(":", 1)[1] for entry in hub["ports"]}
        self.assertEqual(inside, {command[command.index("--listen-port") + 1], command[command.index("--principal-port") + 1]})
        self.assertEqual(len(inside), 2)
        ports = PORT_LINE.findall((HUB / ".env").read_text(encoding="utf-8"))
        self.assertEqual((len(ports), len(set(ports))), (2, 2))

    def test_negative_control_a_publish_on_every_host_address_is_found(self):
        compose = yaml.safe_load((HUB / "compose.yml").read_text(encoding="utf-8"))
        ports = compose["services"]["hub"]["ports"]
        compose["services"]["hub"]["ports"] = [ports[0], f"0.0.0.0:{ports[1].removeprefix(f'{LOOPBACK}:')}"]
        self.assertEqual(exposed(compose), [compose["services"]["hub"]["ports"][1]])


if __name__ == "__main__":
    unittest.main()
