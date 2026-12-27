from __future__ import annotations

import dataclasses
import http.client
import json
import re
import time
import unittest
import urllib.parse

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import oidc, sso
from kvb_orchestrator.errors import ToolError
from oidc_fake import CLIENT_ID, FakeIssuer, Signer, b64

SUBJECT = "0f3c1d2e-operator"
STORED_TOKEN = re.compile(r'sessionStorage\.setItem\("kvb-session", "([A-Za-z0-9_-]+)"\)')


@dataclasses.dataclass
class Tab:
    """Args:
        cookie: the browser cookie value.
        token: the token the signed-in page keeps in this tab's sessionStorage.
    """

    cookie: str
    token: str


def cookie_of(headers: dict, name: str) -> str:
    head = headers.get("set-cookie", "").split(";", 1)[0]
    key, _, value = head.partition("=")
    return value if key == name else ""


class SsoCase(HubCase):
    loopback = True

    def setUp(self):
        super().setUp()
        self.fake = FakeIssuer().start()
        self.addCleanup(self.fake.stop)
        self.httpd.hub = dataclasses.replace(self.httpd.hub, sso_loopback=self.loopback)
        self.hub = self.httpd.hub
        self.localhost = f"localhost:{self.port}"
        self.signer = self.pin()

    def configure(self, client_id: str = CLIENT_ID, issuer: str | None = None) -> None:
        saved = self.hub.settings.get()
        wanted = {**saved, "sso": {"issuer": issuer or self.fake.issuer, "client_id": client_id, "scopes": ["openid", "profile"]}, "base": saved}
        proof = self.signer.proof(self.hub.sign_settings(json.dumps(wanted).encode())["payload"], self.origin)
        self.hub.save_settings(json.dumps({**wanted, "proof": proof}).encode())

    def person(self, name: str, scope: str, roles: list[str]) -> str:
        return self.hub.humans.add({"name": name, "github": name.lower(), "openproject": "", "matrix": "", "proof": None, "created_ts": time.time(), "scope": scope, "roles": roles})["id"]

    def mapped(self, value: str, person: str) -> dict:
        """Returns:
            The operator's passkey proof over mapping the sso identity value
            to person, which the hub kept with the mapping.
        """
        fields = {"action": "assign", "identity": "sso", "value": value, "person": person}
        proof = self.signer.proof(self.hub.sign_identity(json.dumps(fields).encode())["payload"], self.origin)
        self.hub.confirm_identity(json.dumps({**fields, "proof": proof}).encode())
        return proof

    def principal(self, name: str, scope: str, roles: list[str], subject: str, issuer: str | None = None) -> str:
        person = self.person(name, scope, roles)
        self.mapped(oidc.identity_of(issuer or self.fake.issuer, subject), person)
        return person

    def browse(self, method: str, path: str, tab: Tab | None, extra: dict[str, str], body: bytes | None = None) -> tuple[int, dict, bytes]:
        auth = {} if tab is None else {**({"Cookie": f"{sso.SESSION_COOKIE}={tab.cookie}"} if tab.cookie else {}), **({sso.TOKEN_HEADER: tab.token} if tab.token else {})}
        return self.call(method, path, body, {"Host": self.localhost, **extra, **auth})

    def read(self, path: str, tab: Tab | None) -> int:
        return self.browse("GET", path, tab, {})[0]

    def start(self, tab: Tab | None = None, challenge: str | None = None) -> tuple[str, str]:
        """Args:
            challenge: a PKCE challenge to hand the issuer in place of the
                hub's, None to keep the hub's.

        Returns:
            (callback, flow): the callback URL the fake issuer redirects the
            browser to after it signed the subject in, and the flow cookie
            the hub set.
        """
        status, headers, body = self.browse("GET", sso.LOGIN_ROUTE, tab, {})
        self.assertEqual(status, 302, body)
        flow = cookie_of(headers, sso.FLOW_COOKIE)
        self.assertTrue(flow)
        authorize = urllib.parse.urlsplit(headers["location"])
        query = authorize.query if challenge is None else urllib.parse.urlencode({**dict(urllib.parse.parse_qsl(authorize.query)), "code_challenge": challenge})
        connection = http.client.HTTPConnection(authorize.hostname, authorize.port, timeout=10)
        try:
            connection.request("GET", f"{authorize.path}?{query}")
            answer = connection.getresponse()
            answer.read()
            return answer.getheader("Location"), flow
        finally:
            connection.close()

    def callback(self, callback: str, flow: str, tab: Tab | None = None) -> tuple[int, dict, bytes]:
        target = urllib.parse.urlsplit(callback)
        self.assertEqual(target.netloc, self.localhost)
        cookies = "; ".join(part for part in (f"{sso.FLOW_COOKIE}={flow}" if flow else "", f"{sso.SESSION_COOKIE}={tab.cookie}" if tab else "") if part)
        return self.call("GET", f"{target.path}?{target.query}", None, {"Host": self.localhost, **({"Cookie": cookies} if cookies else {})})

    def signed_in(self, status: int, headers: dict, body: bytes, browser: str) -> Tab:
        self.assertEqual(status, 200, body)
        token = STORED_TOKEN.search(body.decode())
        self.assertIsNotNone(token, body)
        return Tab(cookie_of(headers, sso.SESSION_COOKIE) or browser, token.group(1))

    def login(self, tab: Tab | None = None) -> Tab:
        return self.signed_in(*self.callback(*self.start(tab)), tab.cookie if tab else "")

    def refused(self, reason: bytes) -> None:
        status, headers, body = self.callback(*self.start())
        self.assertEqual(status, 403, body)
        self.assertIn(reason, body)
        self.assertNotIn(sso.SESSION_COOKIE, headers.get("set-cookie", ""))
        self.assertIsNone(STORED_TOKEN.search(body.decode()))
        self.assertTrue(any(row["kind"] == sso.REFUSED_KIND for row in self.hub.audit.rows()))

    def guarded(self) -> dict[str, str]:
        return {"Origin": f"http://{self.localhost}", "X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}


class TestLogin(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.operator = self.principal("Kevin", "internal", ["operator"], SUBJECT)

    def test_without_a_session_the_hub_redirects_to_the_sso_login_and_back_and_the_session_opens_every_browser_route(self):
        status, headers, _ = self.browse("GET", "/", None, {})
        self.assertEqual((status, headers["location"]), (302, sso.LOGIN_ROUTE))
        self.assertEqual(self.read("/api/state", None), 401)
        status, headers, body = self.callback(*self.start())
        tab = self.signed_in(status, headers, body, "")
        attributes = [part.strip() for part in headers["set-cookie"].split(";")]
        self.assertTrue({"Secure", "HttpOnly", "SameSite=Strict", "Path=/"} <= set(attributes), attributes)
        self.assertTrue(headers["set-cookie"].startswith("__Host-"))
        self.assertNotIn("Domain", headers["set-cookie"])
        self.assertIn("'nonce-", headers["content-security-policy"])
        self.assertEqual(self.read("/", Tab(tab.cookie, "")), 200)
        self.assertEqual(self.read("/api/state", tab), 200)
        view = json.loads(self.browse("GET", sso.SSO_ROUTE, tab, {})[2])
        self.assertEqual((view["enforced"], view["principal"], view["name"]), (True, self.operator, "Kevin"))
        self.assertTrue(any(row["kind"] == sso.LOGIN_KIND and row["item"] == self.operator for row in self.hub.audit.rows()))
        self.assertEqual(self.browse("POST", "/api/signing/sign", tab, self.guarded(), json.dumps({"passkey": "off"}).encode())[0], 200)
        status, headers, _ = self.browse("POST", sso.LOGOUT_ROUTE, tab, self.guarded(), b"{}")
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", headers["set-cookie"])
        self.assertEqual(self.read("/api/state", tab), 401)
        self.assertTrue(any(row["kind"] == sso.LOGOUT_KIND for row in self.hub.audit.rows()))

    def test_negative_control_the_cookie_alone_or_with_another_tabs_token_opens_no_api_route(self):
        tab = self.login()
        other = self.login()
        cookie_only = Tab(tab.cookie, "")
        self.assertEqual(self.browse("POST", "/api/signing/sign", cookie_only, self.guarded(), json.dumps({"passkey": "off"}).encode())[0], 401)
        self.assertEqual(self.read("/api/state", cookie_only), 401)
        self.assertEqual(self.read("/api/state", Tab(other.cookie, tab.token)), 401)
        self.assertEqual(self.read("/api/state", Tab("", tab.token)), 401)
        self.assertEqual(self.read("/api/state", tab), 200)

    def test_negative_control_a_browser_route_without_any_browser_header_is_gated_and_the_clients_keep_their_routes(self):
        self.login()
        self.assertEqual(self.get("/api/state")[0], 401)
        self.assertEqual(self.get("/")[0], 302)
        self.assertEqual(self.call("GET", "/api/audit", None, self.client())[0], 401)
        self.assertEqual(self.post_json("/api/signing/sign", {"passkey": "off"}, self.guard(self.host))[0], 401)
        self.assertEqual(self.call("GET", "/api/runner/jobs", None, self.client())[0], 200)
        self.assertEqual(self.call("GET", "/api/connect/jobs", None, self.client())[0], 403)
        self.assertEqual(self.call("GET", "/api/match", None, self.client())[0], 200)
        self.assertIn("result", self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}))
        ask = self.create_ask(ASK)
        self.assertEqual(self.get(f"/api/asks/{ask}?wait=0")[0], 200)
        self.assertNotIn(self.get("/vendor/mermaid.min.js")[0], (302, 401))

    def test_tabs_of_one_browser_sign_in_side_by_side_and_a_fresh_browser_gets_a_fresh_cookie(self):
        first = self.login()
        second = self.login(Tab(first.cookie, ""))
        self.assertEqual(second.cookie, first.cookie)
        self.assertNotEqual(second.token, first.token)
        self.assertEqual((self.read("/api/state", first), self.read("/api/state", second)), (200, 200))
        stranger = self.login()
        self.assertNotEqual(stranger.cookie, first.cookie)

    def test_negative_control_a_callback_with_a_junk_state_signs_nobody_out(self):
        tab = self.login()
        callback, flow = self.start(tab)
        target = urllib.parse.urlsplit(callback)
        junk = f"{target.scheme}://{target.netloc}{target.path}?{urllib.parse.urlencode({'state': 'x' * 43, 'code': 'c' * 20})}"
        self.assertEqual(self.callback(junk, flow, tab)[0], 403)
        self.assertEqual(self.read("/api/state", tab), 200)

    def test_a_principal_made_external_is_signed_out_at_its_next_request_and_the_gate_stays_shut(self):
        tab = self.login()
        self.hub.humans.keep_principal(self.operator, "external", ["guest"])
        self.assertEqual(self.read("/api/state", tab), 401)
        self.assertEqual(self.read("/api/state", None), 401)

    def test_a_change_of_issuer_or_client_ends_every_session(self):
        for change in ("client", "issuer"):
            with self.subTest(change=change):
                tab = self.login()
                if change == "client":
                    self.configure("other-client")
                else:
                    self.configure(CLIENT_ID, "https://auth.example/realms/other")
                self.assertEqual(self.read("/api/state", tab), 401)
                self.configure()

    def test_a_rotated_issuer_key_is_fetched_once_and_signs_in(self):
        self.login()
        fetched = self.fake.jwks_fetches
        self.fake.rotate("k2")
        self.login()
        self.assertEqual(self.fake.jwks_fetches, fetched + 1)

    def test_negative_control_the_same_subject_at_another_issuer_or_without_an_issuer_maps_to_nobody(self):
        self.principal("Eve", "internal", ["operator"], "shared-subject", "https://other.example/realms/x")
        self.fake.subject = "shared-subject"
        self.refused(b"maps to no principal")
        record = self.hub.humans.add({"name": "Old", "github": "old", "openproject": "", "matrix": "", "proof": None, "created_ts": time.time(), "scope": "internal", "roles": ["operator"]})
        with self.hub.humans.transaction() as db:
            db.execute("INSERT INTO identities (kind, value, folded, person) VALUES (?, ?, ?, ?)", ("sso", "legacy-subject", "legacy-subject", record["id"]))
        self.fake.subject = "legacy-subject"
        self.refused(b"maps to no principal")

    def test_negative_control_subjects_differing_only_in_case_map_to_different_principals_or_to_nobody(self):
        self.fake.subject = SUBJECT.upper()
        self.refused(b"maps to no principal")
        other = self.principal("Upper", "internal", ["agent"], SUBJECT.upper())
        self.assertEqual(self.hub.humans.holder("sso", oidc.identity_of(self.fake.issuer, SUBJECT)), self.operator)
        self.assertEqual(self.hub.humans.holder("sso", oidc.identity_of(self.fake.issuer, SUBJECT.upper())), other)
        tab = self.login()
        self.assertEqual(json.loads(self.browse("GET", sso.SSO_ROUTE, tab, {})[2])["principal"], other)

    def test_negative_control_an_external_principal_is_refused_with_a_clear_page(self):
        self.principal("Guest", "external", ["guest"], "outside-subject")
        self.fake.subject = "outside-subject"
        self.refused(b"is external")

    def test_negative_control_an_unknown_subject_is_refused_and_creates_no_principal(self):
        before = len(self.hub.humans.listed())
        self.fake.subject = "nobody-mapped"
        self.refused(b"maps to no principal")
        self.assertEqual(len(self.hub.humans.listed()), before)

    def test_negative_control_an_internal_guest_without_an_acting_role_is_refused(self):
        self.principal("Crew", "internal", ["guest"], "crew-subject")
        self.fake.subject = "crew-subject"
        self.refused(b"holds neither the operator nor the agent role")

    def test_negative_control_a_wrong_or_replayed_state_a_foreign_browser_and_an_altered_flow_cookie_are_refused(self):
        callback, flow = self.start()
        target = urllib.parse.urlsplit(callback)
        query = dict(urllib.parse.parse_qsl(target.query))
        wrong = f"{target.scheme}://{target.netloc}{target.path}?{urllib.parse.urlencode({**query, 'state': 'x' * 43})}"
        self.assertEqual(self.callback(wrong, flow)[0], 403)
        other_callback, other_flow = self.start()
        state, created, browser, seal = other_flow.split(".")
        for cookie in ("", flow, f"{state}.{int(created) + 1}.{browser}.{seal}", f"{state}.{created}.{'0' * 64}.{seal}", f"{state}.{created}.{browser}.{'0' * 64}"):
            with self.subTest(cookie=cookie[-8:]):
                self.assertEqual(self.callback(other_callback, cookie)[0], 403)
        self.assertEqual(self.callback(other_callback, other_flow)[0], 200)
        self.assertEqual(self.callback(other_callback, other_flow)[0], 403)

    def test_negative_control_a_wrong_nonce_issuer_audience_or_age_is_refused(self):
        for claims, reason in (({"nonce": "n" * 43}, b"nonce"), ({"iss": "https://evil.example/realms/test"}, b"issuer"), ({"aud": "other-client"}, b"not meant for"),
                               ({"aud": [CLIENT_ID, "other"], "azp": "other"}, b"not meant for"), ({"exp": int(time.time()) - 600}, b"expired"),
                               ({"iat": int(time.time()) - 7200}, b"not issued just now")):
            with self.subTest(claims=sorted(claims)):
                self.fake.claims = claims
                self.refused(reason)

    def test_negative_control_a_bad_signature_an_unknown_key_and_alg_none_are_refused(self):
        self.fake.forger = Signer("k1")
        self.refused(b"signature does not verify")
        self.fake.forger = None
        self.fake.header = {"kid": "unpublished"}
        self.refused(b"key the issuer does not publish")
        self.fake.header = {"alg": "none"}
        self.refused(b"must be signed with one of")

    def test_negative_control_a_pkce_verifier_other_than_the_challenged_one_gets_no_token(self):
        callback, flow = self.start(None, oidc.pkce_challenge("v" * 64))
        status, _, body = self.callback(callback, flow)
        self.assertEqual(status, 403, body)
        self.assertEqual(self.fake.pkce_refused, 1)
        self.assertIn(b"HTTP 400", body)

    def test_negative_control_a_flood_of_unauthenticated_login_starts_never_blocks_a_browsers_login(self):
        callback, flow = self.start()
        for _ in range(200):
            status, headers, _ = self.browse("GET", sso.LOGIN_ROUTE, None, {})
            self.assertEqual((status, bool(cookie_of(headers, sso.FLOW_COOKIE))), (302, True))
        self.assertEqual(self.hub.sso_desk.used, {})
        self.assertEqual(self.callback(callback, flow)[0], 200)


class TestGateBootstrap(SsoCase):
    def test_sso_binds_no_browser_until_set_up_and_an_identity_is_mapped(self):
        self.assertEqual(self.read("/api/state", None), 200)
        self.configure()
        self.assertEqual(self.read("/api/state", None), 200)
        self.fake.subject = "first-login"
        self.refused(f"{oidc.identity_of(self.fake.issuer, 'first-login')} maps to no principal".encode())
        self.principal("Kevin", "internal", ["operator"], "first-login")
        self.assertEqual(self.read("/api/state", None), 401)
        self.assertEqual(self.read("/api/state", self.login()), 200)

    def test_negative_control_settings_or_mappings_written_without_the_passkey_set_nothing_up(self):
        saved = self.hub.settings.get()
        self.hub.settings.put({**saved, "sso": {"issuer": self.fake.issuer, "client_id": CLIENT_ID, "scopes": ["openid"]}}, saved)
        self.assertIn(b"SSO is not set up", self.browse("GET", sso.LOGIN_ROUTE, None, {})[2])
        self.configure()
        operator = self.person("Kevin", "internal", ["operator"])
        attacker = oidc.identity_of(self.fake.issuer, "attacker")
        self.hub.humans.assign("sso", attacker, operator, None)
        self.assertEqual(self.read("/api/state", None), 200)
        proof = self.mapped(oidc.identity_of(self.fake.issuer, SUBJECT), operator)
        self.assertEqual(self.read("/api/state", None), 401)
        self.hub.humans.assign("sso", attacker, operator, proof)
        self.fake.subject = "attacker"
        self.refused(b"maps to no principal")
        saved = self.hub.settings.get()
        self.hub.settings.put({**saved, "sso": {**saved["sso"], "issuer": "https://evil.example/realms/x"}}, saved)
        self.assertIn(b"SSO is not set up", self.browse("GET", sso.LOGIN_ROUTE, None, {})[2])

    def test_changing_the_sso_settings_needs_the_passkey(self):
        saved = self.hub.settings.get()
        wanted = {**saved, "sso": {"issuer": self.fake.issuer, "client_id": CLIENT_ID, "scopes": ["openid"]}}
        self.assertEqual(self.post_json("/api/settings", {**wanted, "proof": None}, self.guard(self.host))[0], 400)
        self.assertEqual(self.hub.settings.get()["sso"]["issuer"], "")
        status, _, body = self.post_json("/api/settings/sign", wanted, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json("/api/settings", {**wanted, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.hub.settings.get()["sso"]["issuer"], self.fake.issuer)


class TestHandEditUnderSso(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)

    def test_a_hand_edit_of_the_review_table_and_the_sso_section_adopts_the_table_and_keeps_the_gate_shut(self):
        saved = self.hub.settings.get()
        review = {**saved["review"], "harnesses": {**saved["review"]["harnesses"], "codex": {"models": ["o4-mini"], "lenses": {"full": {"standards": "o4-mini"}}}}}
        self.hub.settings.file.write_text(json.dumps({**saved, "review": review, "sso": oidc.DEFAULTS}), encoding="utf-8")
        self.assertEqual(self.hub.settings.get()["review"], review)
        status, headers, _ = self.browse("GET", "/", None, {})
        self.assertEqual((status, headers["location"]), (302, sso.LOGIN_ROUTE))
        self.assertEqual(self.read("/api/state", None), 401)
        self.assertEqual(self.read("/api/state", self.login()), 200)


class TestTestModeOff(SsoCase):
    loopback = False

    def test_negative_control_a_hub_not_built_for_tests_never_dials_an_http_loopback_issuer(self):
        self.configure()
        status, headers, body = self.browse("GET", sso.LOGIN_ROUTE, None, {})
        self.assertEqual(status, 503, body)
        self.assertIn(b"only a hub built for tests", body)
        self.assertNotIn("set-cookie", headers)
        self.assertEqual(self.fake.jwks_fetches, 0)


class TestSigningSwitchBehindSso(SsoCase):
    def setUp(self):
        super().setUp()
        self.configure()
        self.principal("Kevin", "internal", ["operator"], SUBJECT)
        self.tab = self.login()

    def post(self, path: str, payload: dict, tab: Tab | None) -> tuple[int, bytes]:
        status, _, body = self.browse("POST", path, tab, self.guarded(), json.dumps(payload).encode())
        return status, body

    def off_proof(self) -> dict:
        status, body = self.post("/api/signing/sign", {"passkey": "off"}, self.tab)
        self.assertEqual(status, 200, body)
        return self.signer.proof(json.loads(body)["payload"], self.origin)

    def test_switching_off_needs_the_session_and_the_passkey_and_on_needs_neither_signature(self):
        status, body = self.post("/api/signing", {"passkey": "off", "proof": self.off_proof()}, self.tab)
        self.assertEqual((status, json.loads(body)["passkey"], json.loads(body)["effective"]), (200, "off", "off"), body)
        self.assertEqual(json.loads(self.browse("GET", "/api/state", self.tab, {})[2])["signing"]["passkey"], "off")
        self.assertFalse(self.hub.passkey_required({"kind": "popups", "popups": {}}))
        status, body = self.post("/api/signing", {"passkey": "on"}, self.tab)
        self.assertEqual((status, json.loads(body)["passkey"], json.loads(body)["warning"]), (200, "on", ""), body)
        self.assertTrue(any(row["kind"] == "passkey.on" for row in self.hub.audit.rows()))

    def test_negative_control_a_proof_without_a_session_or_a_session_without_a_proof_leaves_signing_on(self):
        proof = self.off_proof()
        self.assertEqual(self.post("/api/signing", {"passkey": "off", "proof": proof}, None)[0], 401)
        self.assertEqual(self.post("/api/signing", {"passkey": "off", "proof": proof}, Tab(self.tab.cookie, ""))[0], 401)
        self.assertEqual(self.post("/api/signing", {"passkey": "off", "proof": None}, self.tab)[0], 400)
        self.assertEqual(self.post("/api/signing", {"passkey": "off"}, self.tab)[0], 400)
        self.assertEqual(self.hub.signing_state()["passkey"], "on")

    def test_negative_control_switched_off_while_sso_binds_no_browser_signing_stays_in_effect(self):
        self.assertEqual(self.post("/api/signing", {"passkey": "off", "proof": self.off_proof()}, self.tab)[0], 200)
        self.hub.sso_proof_file().unlink()
        self.assertEqual((self.hub.signing_state()["passkey"], self.hub.signing_view()["effective"]), ("off", "on"))
        self.assertIn("takes no effect", self.hub.signing_view()["warning"])
        self.assertTrue(self.hub.passkey_required({"kind": "popups", "popups": {}}))


class TestUnits(unittest.TestCase):
    def test_the_sso_setting_takes_https_issuers_with_a_client_and_refuses_the_rest(self):
        self.assertEqual(oidc.sso_setting(oidc.DEFAULTS)["issuer"], "")
        self.assertEqual(oidc.sso_setting({"issuer": "https://auth.example/realms/a", "client_id": "hub", "scopes": ["openid", "email"]})["client_id"], "hub")
        for raw in ({"issuer": "http://auth.example/realms/a", "client_id": "hub", "scopes": ["openid"]}, {"issuer": "https://auth.example/realms/a", "client_id": "", "scopes": ["openid"]},
                    {"issuer": "https://auth.example/realms/a/", "client_id": "hub", "scopes": ["openid"]}, {"issuer": "https://auth.example/realms/a?x=1", "client_id": "hub", "scopes": ["openid"]},
                    {"issuer": "https://auth.example/realms/a", "client_id": "hub", "scopes": ["email"]}, {"issuer": "", "client_id": "", "scopes": ["openid"], "secret": "x"}):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                oidc.sso_setting(raw)

    def test_an_sso_identity_names_its_issuer_and_subject(self):
        self.assertTrue(oidc.sso_identity(oidc.identity_of("https://auth.example/realms/a", "0f3c-1d")))
        for value in ("0f3c-1d", "|0f3c-1d", "https://auth.example/realms/a|", "ftp://auth.example|s", "https://auth.example/realms/a|has space"):
            with self.subTest(value=value):
                self.assertFalse(oidc.sso_identity(value))

    def test_discovery_endpoints_must_lie_at_the_issuers_origin(self):
        issuer = "https://auth.example/realms/a"
        good = {"issuer": issuer, "authorization_endpoint": f"{issuer}/auth", "token_endpoint": f"{issuer}/token", "jwks_uri": f"{issuer}/certs"}
        self.assertEqual(oidc.discovered(good, issuer)["token_endpoint"], f"{issuer}/token")
        for bad in ({**good, "token_endpoint": "https://evil.example/token"}, {**good, "issuer": "https://other.example"}, {**good, "code_challenge_methods_supported": ["plain"]}):
            with self.subTest(bad=max(bad.items())), self.assertRaises(oidc.Refused):
                oidc.discovered(bad, issuer)

    def test_an_es256_token_verifies_by_its_p256_key_and_not_by_another(self):
        private = ec.generate_private_key(ec.SECP256R1())
        numbers = private.public_key().public_numbers()
        jwk = {"kty": "EC", "crv": "P-256", "kid": "e1", "x": b64(numbers.x.to_bytes(32, "big")), "y": b64(numbers.y.to_bytes(32, "big"))}
        signed = f"{b64(json.dumps({'alg': 'ES256', 'kid': 'e1'}).encode())}.{b64(json.dumps({'sub': 's'}).encode())}"
        r, s = utils.decode_dss_signature(private.sign(signed.encode("ascii"), ec.ECDSA(hashes.SHA256())))
        token = f"{signed}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
        self.assertEqual(oidc.signed_claims(token, oidc.keyset({"keys": [jwk]}))["sub"], "s")
        other = ec.generate_private_key(ec.SECP256R1()).public_key().public_numbers()
        stranger = {**jwk, "x": b64(other.x.to_bytes(32, "big")), "y": b64(other.y.to_bytes(32, "big"))}
        with self.assertRaises(oidc.Refused):
            oidc.signed_claims(token, oidc.keyset({"keys": [stranger]}))
        with self.assertRaises(oidc.Refused):
            oidc.signed_claims(token, {"e1": (oidc.ALGORITHMS["RS256"], oidc.keyset({"keys": [jwk]})["e1"][1])})

    def test_a_session_ends_after_its_idle_or_absolute_lifetime(self):
        desk = sso.SsoDesk()
        start = 1_000_000.0
        record = {"principal": "p", "name": "n", "issuer": "i", "client_id": "c", "browser": sso.digest("b")}
        token = desk.open(record, start)
        self.assertIsNotNone(desk.touch(token, start + sso.IDLE_SECONDS - 1))
        self.assertIsNone(desk.touch(token, start + 2 * sso.IDLE_SECONDS))
        busy = desk.open(record, start)
        moment = start
        while moment < start + sso.ABSOLUTE_SECONDS - sso.IDLE_SECONDS:
            moment += sso.IDLE_SECONDS / 2
            self.assertIsNotNone(desk.touch(busy, moment))
        self.assertIsNone(desk.touch(busy, start + sso.ABSOLUTE_SECONDS))

    def test_a_flow_cookie_finishes_its_own_login_once_within_its_lifetime_and_under_its_settings_only(self):
        desk = sso.SsoDesk()
        start = 1_000_000.0
        config = {"issuer": "https://auth.example/realms/a", "client_id": "hub"}
        cookie = desk.flow("s" * 43, "", config, start)
        self.assertIsNone(desk.finish("s" * 43, cookie, {**config, "client_id": "other"}, start + 1))
        self.assertIsNone(desk.finish("s" * 43, cookie, config, start + sso.FLOW_SECONDS))
        self.assertIsNone(sso.SsoDesk().finish("s" * 43, cookie, config, start + 1))
        self.assertEqual(desk.finish("s" * 43, cookie, config, start + 1), {"state": "s" * 43, "browser": ""})
        self.assertIsNone(desk.finish("s" * 43, cookie, config, start + 2))
        self.assertNotEqual(desk.derived("nonce", "s" * 43), desk.derived("verifier", "s" * 43))
        self.assertNotEqual(desk.derived("verifier", "s" * 43), sso.SsoDesk().derived("verifier", "s" * 43))


if __name__ == "__main__":
    unittest.main()
