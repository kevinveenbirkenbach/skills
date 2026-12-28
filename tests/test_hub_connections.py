from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import importlib
import io
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, hostkey, key, server
from kvb_orchestrator import connections as hub_connections

connections = importlib.import_module("connections")
client_signing = importlib.import_module("signing")
client_verifier = importlib.import_module("verifier")

BASE = "https://op.example"
TOKEN = "op-api-token-1234567890"
CLIENT_ID = "orchestrator-client"
NONCE = "n" * 43
BOUND = "d" * 64
CHALLENGE = hub_connections.pkce_challenge("v" * 64)
ATTACKER_CODE = "attacker-code-123"
MALLORY_ACCESS = "mallory-access-1234"
PENDING = ("service", "kvb-orchestrator-openproject-pending")
OAUTH_KEY = ("service", "kvb-orchestrator-openproject-oauth", "url", BASE)


class SecretService:
    """Args:
        items: what a stand-in secret-tool keeps, by its attributes.
    """

    def __init__(self) -> None:
        self.items: dict[tuple[str, ...], str] = {}
        self.stored: list[tuple[list[str], str]] = []

    def run(self, argv: list[str], **options) -> subprocess.CompletedProcess:
        if argv[1] == "store":
            self.items[tuple(argv[3:])] = options["input"]
            self.stored.append((argv, options["input"]))
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[1] == "clear":
            return subprocess.CompletedProcess(argv, 0 if self.items.pop(tuple(argv[2:]), None) is not None else 1, "", "")
        found = self.items.get(tuple(argv[2:]))
        out = found or ""
        return subprocess.CompletedProcess(argv, 0 if found else 1, out if options.get("text") else out.encode(), "")


class OpenProjectStub:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict, bytes | None]] = []

    def send(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        self.calls.append((method, url, headers, body))
        if url == f"{BASE}/oauth/token":
            attacker = urllib.parse.parse_qs(body.decode()).get("code") == [ATTACKER_CODE]
            return 200, json.dumps({"access_token": MALLORY_ACCESS if attacker else "access-1234567890", "refresh_token": "refresh-1234567890", "expires_in": 7200}).encode()
        if url == f"{BASE}/api/v3/users/me":
            mallory = headers.get("Authorization") == f"Bearer {MALLORY_ACCESS}"
            return 200, json.dumps({"login": "mallory", "name": "Mallory"} if mallory else {"login": "kevin", "name": "Kevin"}).encode()
        return 404, b"{}"


class TestShapes(unittest.TestCase):
    def test_a_connection_item_names_the_digest_or_the_client_id_never_the_token(self):
        digest = BOUND
        self.assertIsNone(hub_connections.connect_problem(hub_connections.connect_item("token", BASE, digest, nonce=NONCE)))
        self.assertIsNone(hub_connections.connect_problem(hub_connections.connect_item("oauth", BASE, CLIENT_ID, nonce=NONCE, challenge=CHALLENGE)))
        self.assertIsNotNone(hub_connections.connect_problem(hub_connections.connect_item("oauth", BASE, CLIENT_ID, challenge=CHALLENGE)))
        self.assertIsNotNone(hub_connections.connect_problem(hub_connections.connect_item("oauth", BASE, CLIENT_ID, nonce=NONCE)))
        self.assertIsNotNone(hub_connections.connect_problem(hub_connections.connect_item("token", BASE, TOKEN, nonce=NONCE)))
        self.assertIsNotNone(hub_connections.connect_problem(hub_connections.connect_item("token", BASE, digest)))
        self.assertIsNotNone(hub_connections.connect_problem(hub_connections.connect_item("token", "http://op.example", digest, nonce=NONCE)))
        self.assertIsNotNone(hub_connections.connect_problem(hub_connections.connect_item("password", BASE, digest, nonce=NONCE)))

    def test_the_authorize_url_carries_a_pkce_s256_challenge_and_the_local_redirect(self):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(b"verifier-1").digest()).rstrip(b"=").decode()
        self.assertEqual(hub_connections.pkce_challenge("verifier-1"), challenge)
        url = hub_connections.authorize_url(BASE, CLIENT_ID, hub_connections.redirect_uri(8765), "state-1", challenge)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertTrue(url.startswith(f"{BASE}/oauth/authorize?"))
        self.assertEqual({name: values[0] for name, values in query.items()}, {
            "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": "http://localhost:8765/api/connect/openproject/callback", "scope": "api_v3",
            "state": "state-1", "code_challenge": challenge, "code_challenge_method": "S256"})

    def test_a_report_keeps_only_the_shown_fields(self):
        row = hub_connections.reported({"connected": True, "account": "kevin", "expiry": 1800000000, "reason": "", "method": "oauth", "token": "secret"})
        self.assertEqual(row, {"connected": True, "account": "kevin", "expiry": 1800000000.0, "reason": "", "method": "oauth"})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSummary(unittest.TestCase):
    def test_the_popup_line_names_state_account_method_and_expiry(self):
        script = ("(C) => [C.summary({connected: true, account: 'kevin', method: 'oauth', expiry: 1000 + 600}, 1000), C.summary({connected: false, reason: 'no token'}, 0),"
                  " C.summary(null, 0), C.base(' https://op.example// ')]")
        done = subprocess.run(["node", "-e", f"const C = require(process.argv[1]); console.log(JSON.stringify(({script})(C)));", str(HUB / "templates" / "connections.js")], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), ["Connected as kevin with OAuth · expires in 10 min", "Not connected: no token", "Not connected", "https://op.example"])


class TestHostClient(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.secrets = SecretService()
        run = mock.patch("subprocess.run", side_effect=self.secrets.run)
        run.start()
        self.addCleanup(run.stop)

    def test_a_token_job_stores_the_token_on_stdin_under_the_key_the_sampler_reads(self):
        job = {"service": "openproject", "method": "token", "item": hub_connections.connect_item("token", BASE, BOUND, nonce=NONCE), "secret": TOKEN, "digest": BOUND}
        self.assertIsNone(connections.item_problem(job))
        connections.connect(job, Path("/usr/bin/secret-tool"), self.base / "openproject.json", OpenProjectStub().send, 1000.0)
        argv, given = self.secrets.stored[0]
        self.assertEqual((argv[3:], given), (["service", "kvb-orchestrator-openproject", "url", BASE], TOKEN))
        self.assertNotIn(TOKEN, " ".join(argv))
        self.assertEqual(json.loads((self.base / "openproject.json").read_text())["url"], BASE)

    def test_negative_control_a_sealed_token_other_than_the_signed_digest_is_refused(self):
        job = {"service": "openproject", "method": "token", "item": hub_connections.connect_item("token", BASE, "e" * 64, nonce=NONCE), "secret": TOKEN, "digest": BOUND}
        self.assertIn("not the one", connections.item_problem(job))
        plain = {**job, "item": hub_connections.connect_item("token", BASE, hashlib.sha256(TOKEN.encode()).hexdigest(), nonce=NONCE)}
        self.assertIn("not the one", connections.item_problem(plain))
        self.assertIn("not the one", connections.item_problem({key: value for key, value in job.items() if key != "digest"}))

    def test_an_oauth_code_is_exchanged_with_its_verifier_and_refreshed_before_it_expires(self):
        stub = OpenProjectStub()
        job = {"service": "openproject", "method": "oauth", "item": hub_connections.connect_item("oauth", BASE, CLIENT_ID, nonce=NONCE, challenge=CHALLENGE), "secret": "code-1234567890",
               "verifier": "v" * 64, "redirect": "http://localhost:1/api/connect/openproject/callback"}
        self.assertIsNone(connections.item_problem(job))
        self.assertIn("PKCE verifier", connections.item_problem({**job, "verifier": "w" * 64}))
        for redirect in ("http://localhost:1@evil.example/api/connect/openproject/callback", "http://localhost:1/x?/api/connect/openproject/callback", "http://localhost:1.evil.example/api/connect/openproject/callback"):
            with self.subTest(redirect=redirect):
                self.assertIn("malformed", connections.item_problem({**job, "redirect": redirect}))
        said =connections.connect(job, Path("/usr/bin/secret-tool"), self.base / "openproject.json", stub.send, 1000.0)
        self.assertIn("signed in as kevin", said)
        form = urllib.parse.parse_qs(stub.calls[0][3].decode())
        self.assertEqual((form["grant_type"], form["code_verifier"], form["client_id"]), (["authorization_code"], ["v" * 64], [CLIENT_ID]))
        self.assertNotIn(OAUTH_KEY, self.secrets.items)
        pending = json.loads(self.secrets.items[PENDING])
        self.assertEqual((pending["account"], pending["nonce"], pending["expires"]), ("kevin", NONCE, 1600))
        self.assertNotIn("Kevin", self.secrets.items[PENDING])
        confirm = {"service": "openproject", "method": "confirm", "item": {"kind": "connect-account", "service": "openproject", "url": BASE, "client_id": CLIENT_ID, "account": "kevin", "nonce": NONCE}}
        self.assertIsNone(connections.item_problem(confirm))
        connections.confirm_account(confirm, Path("/usr/bin/secret-tool"), self.base / "openproject.json", stub.send, 1100.0)
        self.assertNotIn(PENDING, self.secrets.items)
        tokens = json.loads(self.secrets.items[OAUTH_KEY])
        self.assertEqual((tokens["access_token"], tokens["expires"]), ("access-1234567890", 8200))
        state = connections.openproject_state(self.base / "openproject.json", Path("secret-tool"), stub.send, 8200 - 10)
        self.assertEqual(state, {"connected": True, "account": "kevin", "expiry": 8200 - 10 + 7200, "reason": "", "method": "oauth"})
        self.assertEqual(urllib.parse.parse_qs(stub.calls[3][3].decode())["grant_type"], ["refresh_token"])
        self.assertEqual(stub.calls[4][2]["Authorization"], "Bearer access-1234567890")

    def oauth_pending(self, stub: object, code: str) -> None:
        job = {"service": "openproject", "method": "oauth", "item": hub_connections.connect_item("oauth", BASE, CLIENT_ID, nonce=NONCE, challenge=CHALLENGE), "secret": code,
               "verifier": "v" * 64, "redirect": "http://localhost:1/api/connect/openproject/callback"}
        connections.connect(job, Path("/usr/bin/secret-tool"), self.base / "openproject.json", stub.send, 1000.0)

    def test_an_unconfirmed_sign_in_expires_after_ten_minutes_and_its_tokens_are_discarded(self):
        stub = OpenProjectStub()
        self.oauth_pending(stub, "code-1234567890")
        self.assertEqual(connections.settled_pending([], Path("/usr/bin/secret-tool"), 1000.0 + 599), [])
        self.assertIn(PENDING, self.secrets.items)
        self.assertEqual(connections.settled_pending([], Path("/usr/bin/secret-tool"), 1000.0 + 600), [importlib.import_module("signins").EXPIRED])
        self.assertNotIn(PENDING, self.secrets.items)
        self.assertNotIn(OAUTH_KEY, self.secrets.items)

    def test_negative_control_a_confirmation_after_the_expiry_activates_nothing(self):
        stub = OpenProjectStub()
        self.oauth_pending(stub, "code-1234567890")
        confirm = {"service": "openproject", "method": "confirm", "item": {"kind": "connect-account", "service": "openproject", "url": BASE, "client_id": CLIENT_ID, "account": "kevin", "nonce": NONCE}}
        with self.assertRaises(connections.Refused):
            connections.confirm_account(confirm, Path("/usr/bin/secret-tool"), self.base / "openproject.json", stub.send, 1000.0 + 600)
        self.assertEqual((PENDING in self.secrets.items, OAUTH_KEY in self.secrets.items), (False, False))

    def test_negative_control_a_confirmation_of_another_flow_activates_nothing_one_field_at_a_time(self):
        other = {"url": "https://other.example", "client_id": "another-client", "nonce": "o" * 43}
        for name, value in other.items():
            with self.subTest(field=name):
                stub = OpenProjectStub()
                self.oauth_pending(stub, "code-1234567890")
                item = {"kind": "connect-account", "service": "openproject", "url": BASE, "client_id": CLIENT_ID, "account": "kevin", "nonce": NONCE, name: value}
                with self.assertRaisesRegex(connections.Refused, "another OpenProject sign-in"):
                    connections.confirm_account({"service": "openproject", "method": "confirm", "item": item}, Path("/usr/bin/secret-tool"), self.base / "openproject.json", stub.send, 1100.0)
                self.assertEqual((PENDING in self.secrets.items, OAUTH_KEY in self.secrets.items), (False, False))

    def test_negative_control_only_the_login_names_the_account_never_the_display_name(self):
        def nameless(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
            if url == f"{BASE}/api/v3/users/me":
                return 200, json.dumps({"name": "kevin"}).encode()
            return OpenProjectStub().send(method, url, headers, body)

        with self.assertRaisesRegex(connections.Refused, "no login"):
            self.oauth_pending(argparse.Namespace(send=nameless), "code-1234567890")
        self.assertNotIn(PENDING, self.secrets.items)

    def test_an_expired_sign_in_is_discarded_even_while_the_host_client_is_not_paired(self):
        stub = OpenProjectStub()
        self.oauth_pending(stub, "code-1234567890")
        args = argparse.Namespace(secret_tool=Path("/usr/bin/secret-tool"), openproject=self.base / "openproject.json", matrix=self.base / "matrix.json")
        with mock.patch.object(connections.hostkey, "loaded", return_value=object()), mock.patch.object(connections, "paired", return_value=False):
            self.assertEqual(connections.cycle("http://127.0.0.1:1", args, None, stub.send, 1000.0 + 600), {})
        self.assertNotIn(PENDING, self.secrets.items)


class TestConnectionsHub(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.pair = self.pair_host(self.signer)
        self.secrets = SecretService()
        self.secrets.items[tuple(hostkey.KEYRING)] = hostkey.exported(self.pair)

    def signed(self, path: str, fields: dict, sent: dict, signer) -> tuple[int, bytes]:
        status, _, body = self.post_json(f"{path}/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(path, {**sent, "proof": proof}, self.guard(self.host))
        return status, body

    def jobs(self) -> list[dict]:
        status, _, body = self.host_call(self.pair, "GET", "/api/connect/jobs")
        self.assertEqual(status, 200, body)
        return json.loads(body)["jobs"]

    def nonce(self) -> str:
        return secrets.token_urlsafe(32)

    def token_fields(self, nonce: str, token: str = TOKEN) -> tuple[dict, dict]:
        """Returns:
            (fields, sealed): token sealed to the paired host client for
            the setup's nonce, and the sign fields naming its digest, as
            the page sends them.
        """
        sealed = self.sealed_for(self.pair, token, f"secret:{nonce}")
        return {"url": BASE, "nonce": nonce, "digest": hostkey.sealed_digest(sealed)}, sealed

    def cycle(self, stub: OpenProjectStub) -> dict:
        args = argparse.Namespace(secret_tool=Path("/usr/bin/secret-tool"), openproject=Path(self.state) / "host-openproject.json", matrix=Path(self.state) / "no-matrix.json")
        trust = client_verifier.Trust(approvers=self.approvers, replay=Path(self.state) / "client-replay.json", origin=client_signing.origin_of(self.port))
        with mock.patch("subprocess.run", side_effect=self.secrets.run):
            return connections.cycle(f"http://127.0.0.1:{self.port}", args, trust, stub.send, time.time())

    def test_a_pasted_token_waits_sealed_in_memory_for_the_paired_host_client_once(self):
        nonce = self.nonce()
        fields, sealed = self.token_fields(nonce)
        status, body = self.signed("/api/connect/openproject/token", fields, {**fields, "sealed": sealed}, self.signer)
        self.assertEqual((status, json.loads(body)["status"]), (200, "queued"), body)
        self.assertEqual(self.call("GET", "/api/connect/jobs", None, self.guard(self.host))[0], 403)
        self.assertEqual(self.call("GET", "/api/connect/jobs", None, self.client())[0], 403)
        [job] = self.jobs()
        self.assertEqual((job["method"], job["item"]["credential"], job["item"]["nonce"], set(job["sealed"])), ("token", fields["digest"], nonce, {"v", "epk", "iv", "ct"}))
        self.assertNotIn("secret", job)
        self.assertNotIn(TOKEN, json.dumps(job))
        self.assertEqual(hostkey.opened(self.pair, job["sealed"], f"secret:{nonce}"), TOKEN)
        self.assertEqual(self.jobs(), [])
        self.assertFalse(any(TOKEN.encode() in path.read_bytes() or nonce.encode() in path.read_bytes() for path in self.state.rglob("*") if path.is_file()))

    def test_negative_control_a_token_without_its_signature_or_its_seal_is_never_queued(self):
        nonce = self.nonce()
        fields, sealed = self.token_fields(nonce)
        status, _, body = self.post_json("/api/connect/openproject/token", {**fields, "sealed": sealed, "proof": None}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        nonce = self.nonce()
        fields, sealed = self.token_fields(nonce)
        other, _ = self.token_fields(nonce, "another-token-123")
        status, body = self.signed("/api/connect/openproject/token", other, {**other, "sealed": sealed}, self.signer)
        self.assertEqual(status, 400, body)
        self.assertIn(b"digest", body)
        nonce = self.nonce()
        fields, sealed = self.token_fields(nonce)
        status, body = self.signed("/api/connect/openproject/token", fields, {**fields, "sealed": sealed}, key(-8, "stranger"))
        self.assertEqual(status, 400, body)
        nonce = self.nonce()
        fields, sealed = self.token_fields(nonce)
        status, body = self.signed("/api/connect/openproject/token", fields, {**fields, "sealed": {**sealed, "v": 2}}, self.signer)
        self.assertEqual(status, 400, body)
        self.assertEqual(self.jobs(), [])

    def test_the_signed_digest_of_one_secret_differs_per_seal_so_the_hub_cannot_test_guesses(self):
        nonce = self.nonce()
        fields, sealed = self.token_fields(nonce, "password1")
        again, _ = self.token_fields(nonce, "password1")
        self.assertNotEqual(again["digest"], fields["digest"])
        status, body = self.signed("/api/connect/openproject/token", fields, {**fields, "sealed": sealed}, self.signer)
        self.assertEqual(status, 200, body)

    def test_an_oauth_flow_round_trip_seals_the_code_and_the_verifier_in_the_browser_for_the_host_client(self):
        verifier = "v" * 64
        challenge = hub_connections.pkce_challenge(verifier)
        nonce = self.nonce()
        fields = {"url": BASE, "client_id": CLIENT_ID, "nonce": nonce, "challenge": challenge}
        status, body = self.signed("/api/connect/openproject/oauth", fields, {**fields, "verifier": self.sealed_for(self.pair, verifier, f"oauth-verifier:{nonce}")}, self.signer)
        self.assertEqual(status, 200, body)
        started = json.loads(body)
        self.assertEqual(started["redirect"], f"http://localhost:{self.port}/api/connect/openproject/callback")
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(started["authorize"]).query)
        self.assertEqual((query["code_challenge"], query["state"]), ([challenge], [nonce]))
        self.assertEqual(self.get("/api/connect/openproject/callback?state=forged&code=code-1234567890")[0], 400)
        state = query["state"][0]
        status, headers, page = self.get(f"/api/connect/openproject/callback?state={state}&code=code-1234567890")
        self.assertEqual(status, 200, page)
        self.assertTrue(headers["content-security-policy"].startswith("default-src 'none'; script-src 'nonce-"))
        public = hostkey.public_of(self.pair)
        self.assertIn(f'data-seal="{public["seal"]}" data-fingerprint="{hostkey.fingerprint(public["sign"], public["seal"])}"'.encode(), page)
        self.assertNotIn(b"code-1234567890", page)
        logged = json.dumps([list(map(str, call.args)) for call in server.Handler.log_message.call_args_list])
        self.assertIn("/api/connect/openproject/callback", logged)
        self.assertNotIn("code-1234567890", logged)
        self.assertEqual(self.httpd.hub.connects.jobs, {})
        sent = {"state": state, "sealed": self.sealed_for(self.pair, "code-1234567890", f"oauth-code:{state}")}
        self.assertEqual(self.post_json("/api/connect/openproject/code", sent, {"Host": self.host, "X-Kvb-Orchestrator": "1"})[0], 403)
        self.assertEqual(self.post_json("/api/connect/openproject/code", sent, self.guard(f"localhost:{self.port}"))[0], 200)
        self.assertEqual(self.post_json("/api/connect/openproject/code", sent, self.guard(self.host))[0], 400)
        self.assertEqual(self.get(f"/api/connect/openproject/callback?state={state}&code=code-1234567890")[0], 400)
        held = json.dumps(list(self.httpd.hub.connects.jobs.values()))
        self.assertNotIn("code-1234567890", held)
        self.assertNotIn(verifier, held)
        stub = OpenProjectStub()
        services = self.cycle(stub)
        self.assertFalse(services["openproject"]["connected"], services)
        self.assertIn("signed in as kevin", services["openproject"]["reason"])
        form = urllib.parse.parse_qs(stub.calls[0][3].decode())
        self.assertEqual((form["code"], form["code_verifier"]), (["code-1234567890"], [verifier]))
        self.assertNotIn(OAUTH_KEY, self.secrets.items)
        status, _, body = self.get("/api/connections")
        view = json.loads(body)
        shown = {name: view["pending"][name] for name in ("url", "client_id", "account", "nonce")}
        self.assertEqual(shown, {"nonce": state, "url": BASE, "client_id": CLIENT_ID, "account": "kevin"})
        self.assertNotIn(b"access-1234567890", body)
        self.assertNotIn(b"refresh-1234567890", body)
        fields = {"service": "openproject", **shown}
        status, body = self.signed("/api/connect/openproject/account", fields, fields, self.signer)
        self.assertEqual(status, 200, body)
        self.assertIsNone(json.loads(self.get("/api/connections")[2])["pending"])
        services = self.cycle(stub)
        self.assertEqual((services["openproject"]["connected"], services["openproject"]["account"], services["openproject"]["method"]), (True, "kevin", "oauth"), services)
        self.assertNotIn(PENDING, self.secrets.items)
        status, _, body = self.get("/api/connections")
        view = json.loads(body)
        self.assertEqual((view["services"]["openproject"]["connected"], view["services"]["openproject"]["account"], view["services"]["matrix"]["connected"], view["pending"]), (True, "kevin", False, None))
        self.assertEqual(set(view["services"]), {"matrix", "openproject", "github"})
        self.assertNotIn(b"access-1234567890", body)
        self.assertNotIn(b"refresh-1234567890", body)

    def signed_in(self, code: str) -> tuple[str, OpenProjectStub]:
        """Args:
            code: the authorization code that reaches the host client sealed
                in the job, the one OpenProject sent or one the hub swapped in.

        Returns:
            (state, stub): the flow's state once the host client exchanged
            the code and holds its tokens pending, and the OpenProject stub.
        """
        nonce = self.nonce()
        fields = {"url": BASE, "client_id": CLIENT_ID, "nonce": nonce, "challenge": CHALLENGE}
        status, body = self.signed("/api/connect/openproject/oauth", fields, {**fields, "verifier": self.sealed_for(self.pair, "v" * 64, connections.VERIFIER_PURPOSE.format(nonce))}, self.signer)
        self.assertEqual(status, 200, body)
        sent = {"state": nonce, "sealed": self.sealed_for(self.pair, code, connections.CODE_PURPOSE.format(nonce))}
        self.assertEqual(self.post_json("/api/connect/openproject/code", sent, self.guard(self.host))[0], 200)
        stub = OpenProjectStub()
        self.cycle(stub)
        self.assertIn(PENDING, self.secrets.items)
        return nonce, stub

    def test_negative_control_a_hub_swapped_code_of_another_account_is_never_activated(self):
        state, stub = self.signed_in(ATTACKER_CODE)
        view = json.loads(self.get("/api/connections")[2])
        self.assertEqual(view["pending"]["account"], "mallory")
        stored = json.loads(self.httpd.hub.connections_file().read_text(encoding="utf-8"))
        stored["pending"]["account"] = "kevin"
        self.httpd.hub.connections_file().write_text(json.dumps(stored), encoding="utf-8")
        fields = self.shown(state, "kevin")
        status, body = self.signed("/api/connect/openproject/account", fields, fields, self.signer)
        self.assertEqual(status, 200, body)
        services = self.cycle(stub)
        self.assertIn("account mismatch", services["openproject"]["reason"])
        self.assertFalse(services["openproject"]["connected"], services)
        self.assertEqual((OAUTH_KEY in self.secrets.items, PENDING in self.secrets.items), (False, False))
        self.assertEqual([argv[3:] for argv, _ in self.secrets.stored], [list(PENDING)])

    def test_cancel_signs_nothing_and_the_host_client_discards_the_pending_tokens(self):
        state, stub = self.signed_in("code-1234567890")
        self.assertEqual(self.post_json("/api/connect/openproject/account/cancel", {"nonce": "x" * 43}, self.guard(self.host))[0], 400)
        status, _, body = self.post_json("/api/connect/openproject/account/cancel", {"nonce": state}, self.guard(self.host))
        self.assertEqual((status, json.loads(body)["status"]), (200, "cancelled"), body)
        self.assertIsNone(json.loads(self.get("/api/connections")[2])["pending"])
        services = self.cycle(stub)
        self.assertIn("cancelled", services["openproject"]["reason"])
        self.assertEqual((OAUTH_KEY in self.secrets.items, PENDING in self.secrets.items), (False, False))
        fields = self.shown(state, "kevin")
        status, body = self.signed("/api/connect/openproject/account", fields, fields, self.signer)
        self.assertEqual(status, 400, body)

    def shown(self, state: str, account: str) -> dict:
        return {"service": "openproject", "url": BASE, "client_id": CLIENT_ID, "account": account, "nonce": state}

    def test_negative_control_a_sign_in_swapped_after_the_page_showed_it_is_never_signed_or_activated(self):
        state, stub = self.signed_in("code-1234567890")
        fields = self.shown(state, json.loads(self.get("/api/connections")[2])["pending"]["account"])
        stored = json.loads(self.httpd.hub.connections_file().read_text(encoding="utf-8"))
        stored["pending"]["account"] = "mallory"
        self.httpd.hub.connections_file().write_text(json.dumps(stored), encoding="utf-8")
        status, _, body = self.post_json("/api/connect/openproject/account/sign", fields, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertIn(b"changed since the page showed it", body)
        proof = self.signer.proof(client_signing.approval_payload([client_signing.item_hash({"kind": "connect-account", **fields})], secrets.token_hex(16), int(time.time()) + 300), self.origin)
        self.assertEqual(self.post_json("/api/connect/openproject/account", {**fields, "proof": proof}, self.guard(self.host))[0], 400)
        self.assertEqual(self.httpd.hub.connects.jobs, {})
        self.cycle(stub)
        self.assertNotIn(OAUTH_KEY, self.secrets.items)

    def test_negative_control_an_oauth_start_without_a_challenge_or_a_sealed_verifier_is_refused(self):
        for broken in ("challenge", "verifier"):
            nonce = self.nonce()
            fields = {"url": BASE, "client_id": CLIENT_ID, "nonce": nonce, "challenge": "short" if broken == "challenge" else CHALLENGE}
            sealed = self.sealed_for(self.pair, "v" * 64, f"oauth-verifier:{nonce}")
            sent = {**fields, "verifier": sealed if broken == "challenge" else "v" * 64}
            with self.subTest(broken=broken):
                self.assertEqual(self.signed("/api/connect/openproject/oauth", fields, sent, self.signer)[0], 400)
        self.assertEqual(self.httpd.hub.connects.flows, {})

    def test_negative_control_a_code_and_verifier_of_the_hubs_own_flow_swapped_into_a_signed_flow_are_never_exchanged(self):
        nonce = self.nonce()
        fields = {"url": BASE, "client_id": CLIENT_ID, "nonce": nonce, "challenge": CHALLENGE}
        status, body = self.signed("/api/connect/openproject/oauth", fields, {**fields, "verifier": self.sealed_for(self.pair, "v" * 64, connections.VERIFIER_PURPOSE.format(nonce))}, self.signer)
        self.assertEqual(status, 200, body)
        sent = {"state": nonce, "sealed": self.sealed_for(self.pair, "code-1234567890", connections.CODE_PURPOSE.format(nonce))}
        self.assertEqual(self.post_json("/api/connect/openproject/code", sent, self.guard(self.host))[0], 200)
        [job] = self.httpd.hub.connects.jobs.values()
        job["verifier"] = self.sealed_for(self.pair, "w" * 64, connections.VERIFIER_PURPOSE.format(nonce))
        job["sealed"] = self.sealed_for(self.pair, "attacker-code-123", connections.CODE_PURPOSE.format(nonce))
        stub = OpenProjectStub()
        services = self.cycle(stub)
        self.assertEqual([call for call in stub.calls if call[1].endswith("/oauth/token")], [])
        self.assertIn("PKCE verifier", services["openproject"]["reason"])
        self.assertEqual(self.secrets.stored, [])

    def test_negative_control_a_code_or_verifier_sealed_for_another_flow_does_not_open_on_the_host(self):
        for swapped in ("code", "verifier"):
            sealed = {}
            for flow in ("a", "b"):
                nonce = self.nonce()
                sealed[flow] = {"verifier": self.sealed_for(self.pair, "v" * 64, connections.VERIFIER_PURPOSE.format(nonce)),
                                "code": self.sealed_for(self.pair, "code-1234567890", connections.CODE_PURPOSE.format(nonce))}
                fields = {"url": BASE, "client_id": CLIENT_ID, "nonce": nonce, "challenge": CHALLENGE}
                verifier = sealed["a"]["verifier"] if swapped == "verifier" else sealed[flow]["verifier"]
                status, body = self.signed("/api/connect/openproject/oauth", fields, {**fields, "verifier": verifier}, self.signer)
                self.assertEqual(status, 200, body)
            code = sealed["a"]["code"] if swapped == "code" else sealed["b"]["code"]
            self.assertEqual(self.post_json("/api/connect/openproject/code", {"state": nonce, "sealed": code}, self.guard(self.host))[0], 200)
            stub = OpenProjectStub()
            with self.subTest(swapped=swapped):
                services = self.cycle(stub)
                self.assertEqual([call for call in stub.calls if call[1].endswith("/oauth/token")], [])
                self.assertIn("refused", services["openproject"]["reason"])

    def test_a_forged_job_is_refused_by_the_host_client_before_anything_is_stored(self):
        sealed = self.sealed_for(self.pair, TOKEN, f"secret:{NONCE}")
        self.httpd.hub.connects.add({"service": "openproject", "method": "token", "item": hub_connections.connect_item("token", BASE, hostkey.sealed_digest(sealed), nonce=NONCE), "proof": None,
                                     "sealed": sealed}, time.time())
        services = self.cycle(OpenProjectStub())
        self.assertEqual(self.secrets.stored, [])
        self.assertIn("refused", services["openproject"]["reason"])

    def test_negative_control_an_unpaired_host_client_takes_nothing_and_offers_only_through_its_code_command(self):
        nonce = self.nonce()
        fields, sealed = self.token_fields(nonce)
        self.assertEqual(self.signed("/api/connect/openproject/token", fields, {**fields, "sealed": sealed}, self.signer)[0], 200)
        other = hostkey.generated()
        self.secrets.items[tuple(hostkey.KEYRING)] = hostkey.exported(other)
        self.assertEqual(self.cycle(OpenProjectStub()), {})
        self.assertEqual((len(self.httpd.hub.connects.jobs), self.httpd.hub.host_desk.offers), (1, {}))
        code = connections.offered_code(f"http://127.0.0.1:{self.port}", other, time.time())
        [offer] = self.httpd.hub.host_desk.offers.values()
        self.assertNotIn(code.replace("-", ""), json.dumps(offer))
        self.assertNotIn("offers", json.loads(self.get("/api/host")[2]))
        self.assertEqual(self.secrets.stored, [])

    def test_the_code_command_prints_the_code_and_the_key_fingerprint_and_the_printed_code_pairs(self):
        other = hostkey.generated()
        public = hostkey.public_of(other)
        argv = ["connections", "--port", str(self.port), "--approvers", str(self.approvers), "--replay", str(Path(self.state) / "client-replay.json"), "--matrix", str(Path(self.state) / "m.json"),
                "--secret-tool", "/usr/bin/secret-tool", "--code"]
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), mock.patch.object(connections.hostkey, "renewed", return_value=other), contextlib.redirect_stdout(out):
            self.assertEqual(connections.main(), 0)
        code_line, key_line = out.getvalue().splitlines()
        self.assertEqual(key_line, f"key fingerprint {hostkey.fingerprint(public['sign'], public['seal'])}")
        status, _, body = self.post_json("/api/host/pair/sign", {"code": code_line.removeprefix("pairing code ")}, self.guard(self.host))
        self.assertEqual((status, json.loads(body)["item"]["fingerprint"]), (200, hostkey.fingerprint(public["sign"], public["seal"])))


if __name__ == "__main__":
    unittest.main()
