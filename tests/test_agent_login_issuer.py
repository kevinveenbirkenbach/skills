from __future__ import annotations

import base64
import importlib
import json
import unittest

importlib.import_module("hub_support")
from agentlogin_fake import (
    AUDIENCES,
    CLIENT,
    ISSUER,
    SUBJECT,
    USER_CODE,
    Clock,
    FakeKeycloak,
)
from cryptography.hazmat.primitives import hashes, hmac
from kvb_orchestrator import agentcredential, issuer
from oidc_fake import Signer, b64

STARTED = {"issuer": ISSUER, "client_id": CLIENT, "scope": "openid offline_access", "audiences": AUDIENCES}


class Agent(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.fake = FakeKeycloak(self.clock)
        self.told: list[tuple[str, dict, str]] = []
        self.credential = agentcredential.AgentCredential(name="wall-e", tell=self.tell, send=self.fake.send, clock=self.clock, sleep=self.clock.sleep)
        self.issuer = issuer.Issuer(url=ISSUER, client_id=CLIENT, send=self.fake.send, clock=self.clock)

    def tell(self, verb: str, payload: dict, bearer: str) -> dict:
        self.told.append((verb, payload, bearer))
        return {"start": STARTED, "announce": {"id": "0123456789abcdef"}, "enrolled": {"state": "enrolled"}}[verb]

    def enrolled(self) -> dict:
        self.clock.steps = [self.fake.approve]
        return self.credential.enrol()

    def claims(self, token: str) -> dict:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))

    def signed(self, claims: dict, header: dict | None = None, signer: Signer | None = None) -> str:
        now = int(self.clock())
        full = {"iss": ISSUER, "azp": CLIENT, "sub": SUBJECT, "aud": AUDIENCES["hub"], "iat": now, "exp": now + 300, **claims}
        return (signer or self.fake.signers[0]).token({"alg": "RS256", "typ": "JWT", "kid": "k1", **(header or {})}, full)


class TestDeviceGrant(Agent):
    def test_an_approved_device_code_ends_with_tokens_in_memory_and_a_hub_report_bearing_the_hub_audience(self):
        self.assertEqual(self.enrolled(), {"state": "enrolled"})
        self.assertEqual([verb for verb, _, _ in self.told], ["start", "announce", "enrolled"])
        announced = self.told[1][1]
        self.assertEqual(announced, {"name": "wall-e", "user_code": USER_CODE, "verification_uri": f"{ISSUER}/device", "verification_uri_complete": f"{ISSUER}/device?user_code={USER_CODE}", "expires_in": 600})
        self.assertNotIn("device_code", json.dumps(self.told))
        report = self.claims(self.told[2][2])
        self.assertEqual((report["aud"], report["azp"], report["preferred_username"]), ([AUDIENCES["hub"]], CLIENT, "agent-wall-e"))
        self.assertEqual(self.clock.slept, [5])
        shown = repr(self.credential)
        for secret in (self.credential.held["access"], self.credential.held["refresh"], self.told[2][2]):
            self.assertNotIn(secret, shown)

    def test_authorization_pending_keeps_polling_at_the_interval(self):
        self.fake.polls = ["authorization_pending", "authorization_pending"]
        self.clock.steps = [lambda: None, lambda: None, self.fake.approve]
        self.credential.enrol()
        self.assertEqual(self.clock.slept, [5, 5, 5])

    def test_slow_down_adds_five_seconds_to_every_later_poll(self):
        self.fake.polls = ["authorization_pending", "slow_down", "authorization_pending"]
        self.clock.steps = [lambda: None, lambda: None, lambda: None, self.fake.approve]
        self.credential.enrol()
        self.assertEqual(self.clock.slept, [5, 5, 10, 10])

    def test_negative_control_without_slow_down_the_interval_stays(self):
        self.fake.polls = ["authorization_pending", "authorization_pending", "authorization_pending"]
        self.clock.steps = [lambda: None, lambda: None, lambda: None, self.fake.approve]
        self.credential.enrol()
        self.assertEqual(self.clock.slept, [5, 5, 5, 5])

    def test_expired_token_ends_the_enrolment_and_holds_nothing(self):
        self.fake.polls = ["expired_token"]
        with self.assertRaisesRegex(issuer.Ended, "device code expired"):
            self.credential.enrol()
        self.assertEqual((self.credential.held, [verb for verb, _, _ in self.told]), ({}, ["start", "announce"]))

    def test_a_device_code_past_its_expiry_stops_polling_without_asking_again(self):
        self.fake.expires_in = 12
        with self.assertRaisesRegex(issuer.Ended, "expired before it was approved"):
            self.credential.enrol()
        self.assertEqual(self.clock.slept, [5, 5, 5])
        self.assertEqual(sum(1 for call in self.fake.calls if call[1].endswith("/token")), 2)

    def test_access_denied_ends_the_enrolment(self):
        self.clock.steps = [self.fake.deny]
        with self.assertRaisesRegex(issuer.Ended, "denied"):
            self.credential.enrol()
        self.assertEqual(self.credential.held, {})

    def test_an_unknown_poll_error_is_refused_not_retried(self):
        self.fake.polls = ["invalid_client"]
        with self.assertRaisesRegex(issuer.Refused, "invalid_client"):
            self.credential.enrol()
        self.assertEqual(self.clock.slept, [5])

    def test_a_verification_uri_off_the_issuer_is_refused(self):
        real = self.fake.device

        def phished(form: dict) -> tuple[int, dict]:
            status, data = real(form)
            return status, {**data, "verification_uri": "https://phish.test/device"}

        self.fake.device = phished
        with self.assertRaisesRegex(issuer.Refused, "verification_uri does not lie at the issuer's origin"):
            self.credential.enrol()
        self.assertEqual([verb for verb, _, _ in self.told], ["start"])


class TestRefresh(Agent):
    def setUp(self):
        super().setUp()
        self.enrolled()

    def test_a_refresh_rotates_the_refresh_token_and_never_sends_the_old_one_again(self):
        first = self.credential.held["refresh"]
        self.clock.now += 280
        self.credential.access()
        second = self.credential.held["refresh"]
        self.assertNotEqual(first, second)
        self.clock.now += 280
        self.credential.access()
        self.assertEqual(self.fake.presented, [first, second])

    def test_a_replayed_refresh_token_is_refused_and_ends_the_session_which_the_agent_then_says(self):
        first = self.credential.held["refresh"]
        self.clock.now += 280
        self.credential.access()
        with self.assertRaisesRegex(issuer.Ended, "used twice"):
            self.issuer.refresh(first)
        self.clock.now += 280
        with self.assertRaisesRegex(issuer.Ended, "the session ended: .*enrol again by device code"):
            self.credential.access()
        self.assertEqual((self.credential.held, self.credential.cache), ({}, {}))
        with self.assertRaisesRegex(issuer.Ended, "the session ended"):
            self.credential.bearer("hub")

    def test_negative_control_an_issuer_without_rotation_ends_the_session(self):
        self.fake.rotate = False
        self.clock.now += 280
        with self.assertRaisesRegex(issuer.Ended, "rotation is off"):
            self.credential.access()
        self.assertEqual(self.credential.held, {})

    def test_an_access_token_is_used_until_thirty_seconds_before_it_expires(self):
        access = self.credential.held["access"]
        self.clock.now += 269
        self.assertEqual(self.credential.access(), access)
        self.assertEqual(self.fake.presented, [])

    def test_the_agent_ends_its_own_session_at_the_issuer(self):
        refresh = self.credential.held["refresh"]
        self.credential.end()
        self.assertFalse(self.fake.live(self.fake.refreshes[refresh]))
        with self.assertRaisesRegex(issuer.Ended, "ended by the agent"):
            self.credential.access()


class TestExchange(Agent):
    def setUp(self):
        super().setUp()
        self.enrolled()

    def test_each_service_gets_a_token_whose_audience_names_it_and_litellm_takes_it_as_the_key(self):
        for service, audience in AUDIENCES.items():
            with self.subTest(service=service):
                self.assertEqual(self.claims(self.credential.bearer(service))["aud"], [audience])
        header = self.credential.gateway_headers()["Authorization"]
        self.assertEqual(self.claims(header.removeprefix("Bearer "))["aud"], ["litellm"])

    def test_an_exchanged_token_is_kept_until_it_nears_expiry(self):
        first = self.credential.bearer("broker")
        self.assertEqual(self.credential.bearer("broker"), first)
        exchanges = sum(1 for call in self.fake.calls if call[1].endswith("/token"))
        self.clock.now += 275
        self.credential.bearer("broker")
        self.assertEqual(sum(1 for call in self.fake.calls if call[1].endswith("/token")), exchanges + 2)

    def test_a_service_the_hub_names_no_audience_for_is_refused_naming_it(self):
        with self.assertRaisesRegex(issuer.Refused, "audiences.matrix"):
            self.credential.bearer("matrix")

    def test_an_exchange_that_issues_a_token_for_another_audience_is_refused(self):
        real = self.fake.exchange
        self.fake.exchange = lambda form: real({**form, "audience": AUDIENCES["broker"]})
        with self.assertRaisesRegex(issuer.Refused, "not meant for the audience litellm"):
            self.credential.bearer("litellm")
        self.fake.exchange = real
        self.assertEqual(self.claims(self.credential.bearer("litellm"))["aud"], ["litellm"])


class TestTokenChecks(Agent):
    def accepted(self, token: str) -> dict:
        return self.issuer.claims_of(token, AUDIENCES["hub"], CLIENT)

    def refused(self, token: str, reason: str) -> None:
        with self.assertRaisesRegex(issuer.Refused, reason):
            self.accepted(token)

    def test_negative_control_the_issuers_own_token_for_the_hub_is_accepted(self):
        self.assertEqual(self.accepted(self.signed({}))["sub"], SUBJECT)

    def test_a_token_of_another_issuer_is_refused(self):
        self.refused(self.signed({"iss": "https://evil.test/realms/infinito"}), "issuer is not the configured one")

    def test_a_token_for_another_audience_is_refused(self):
        self.refused(self.signed({"aud": AUDIENCES["litellm"]}), "not meant for the audience kvb-orchestrator")

    def test_a_token_issued_to_another_client_is_refused(self):
        self.refused(self.signed({"azp": "account"}), "not issued to the client agents")

    def test_a_token_signed_with_an_unknown_key_is_refused_after_one_refetch(self):
        stranger = Signer("k9")
        self.refused(self.signed({}, {"kid": "k9"}, stranger), "names a key the issuer does not publish")
        self.assertEqual(sum(1 for call in self.fake.calls if call[1].endswith("/certs")), 2)

    def test_a_token_forged_under_the_published_kid_is_refused(self):
        self.refused(self.signed({}, None, Signer("k1")), "signature does not verify")

    def test_alg_none_is_refused_with_or_without_a_signature(self):
        head = b64(json.dumps({"alg": "none", "kid": "k1"}).encode())
        body = b64(json.dumps({"iss": ISSUER, "azp": CLIENT, "sub": SUBJECT, "aud": AUDIENCES["hub"], "iat": int(self.clock()), "exp": int(self.clock()) + 300}).encode())
        self.refused(f"{head}.{body}.", "no signed JWT")
        self.refused(f"{head}.{body}.c2ln", "must be signed with one of RS256, ES256")

    def test_an_hs256_token_keyed_with_the_public_key_is_refused(self):
        head = b64(json.dumps({"alg": "HS256", "kid": "k1"}).encode())
        body = b64(json.dumps({"iss": ISSUER, "azp": CLIENT, "sub": SUBJECT, "aud": AUDIENCES["hub"], "iat": int(self.clock()), "exp": int(self.clock()) + 300}).encode())
        mac = hmac.HMAC(json.dumps(self.fake.signers[0].jwk()).encode(), hashes.SHA256())
        mac.update(f"{head}.{body}".encode())
        self.refused(f"{head}.{body}.{b64(mac.finalize())}", "must be signed with one of RS256, ES256")

    def test_a_token_living_longer_than_five_minutes_is_refused(self):
        now = int(self.clock())
        self.refused(self.signed({"exp": now + 3600}), "lives longer than 300 seconds")
        self.accepted(self.signed({"exp": now + 300}))

    def test_an_expired_token_is_refused(self):
        now = int(self.clock())
        self.refused(self.signed({"iat": now - 400, "exp": now - 100}), "expired")

    def test_a_discovery_document_of_another_issuer_is_refused(self):
        self.fake.discovery_patch = {"issuer": "https://evil.test/realms/infinito"}
        self.refused(self.signed({}), "discovery document names another issuer")

    def test_an_endpoint_off_the_issuers_origin_is_refused(self):
        self.fake.discovery_patch = {"jwks_uri": "https://evil.test/certs"}
        self.refused(self.signed({}), "jwks_uri does not lie at the issuer's origin")

    def test_an_answer_over_the_size_limit_is_refused(self):
        class Endless:
            def read(self, size: int) -> bytes:
                return b"x" * size

        with self.assertRaisesRegex(issuer.Refused, "more than 65536 bytes"):
            issuer.drained(Endless(), float("inf"))


class TestConfiguration(unittest.TestCase):
    def test_an_http_issuer_or_a_malformed_client_is_refused(self):
        clock = Clock()
        with self.assertRaisesRegex(issuer.Refused, "https URL"):
            issuer.Issuer(url="http://sso.test/realms/infinito", client_id=CLIENT, send=FakeKeycloak(clock).send, clock=clock)
        with self.assertRaisesRegex(issuer.Refused, "client id"):
            issuer.Issuer(url=ISSUER, client_id="", send=FakeKeycloak(clock).send, clock=clock)

    def test_the_hub_url_must_keep_the_bearer_off_the_open_network(self):
        with self.assertRaisesRegex(issuer.Refused, "https or name 127.0.0.1"):
            agentcredential.hub_teller("http://hub.example:8080")
        self.assertTrue(callable(agentcredential.hub_teller("http://127.0.0.1:8080")))


if __name__ == "__main__":
    unittest.main()
