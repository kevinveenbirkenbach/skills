from __future__ import annotations

import base64
import contextlib
import importlib
import io
import json
import secrets
import unittest

from hostkem_support import KEM_PYTHON, NODE, host, page_public, sealed_by_page
from hub_case import HubCase
from hub_support import hostkey, seal

connections = importlib.import_module("connections")

BASE = "https://op.example"
TOKEN = "op-post-quantum-token-1234567890"
TOKEN_ROUTE = "/api/connect/openproject/token"


class PairingCase(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()

    def offered(self, seal_key: str, signing_key: object) -> tuple[str, int, bytes]:
        """Args:
            seal_key: the sealing key the offer names.
            signing_key: a hostkey.HostKey whose P-256 signing key signs the offer.

        Returns:
            (the pairing code, the offer's status, its body).
        """
        sign = hostkey.public_of(signing_key)["sign"]
        code, salt = hostkey.pair_code(), secrets.token_urlsafe(16)
        offer = {"sign": sign, "seal": seal_key, "salt": salt, "commit": hostkey.code_commitment(code, sign, salt)}
        status, _, body = self.host_call(signing_key, "POST", "/api/host/offer", offer)
        return code, status, body

    def pair_with(self, seal_key: str, signing_key: object) -> dict:
        """Returns:
            /api/host once the operator's passkey paired the offer of
            seal_key, signed by signing_key, by its code.
        """
        code, status, body = self.offered(seal_key, signing_key)
        self.assertEqual(status, 200, body)
        status, _, body = self.post_json("/api/host/pair/sign", {"code": code}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        status, _, body = self.post_json("/api/host/pair", {"code": code, "proof": self.signer.proof(json.loads(body)["payload"], self.origin)}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        return json.loads(self.get("/api/host")[2])

    def sent(self, sealed: dict, nonce: str, digest: str) -> tuple[int, bytes]:
        """Returns:
            (status, body) of a pasted OpenProject token the passkey signed by
            digest, sent with sealed as the page sends it.
        """
        fields = {"url": BASE, "nonce": nonce, "digest": digest}
        status, _, body = self.post_json(f"{TOKEN_ROUTE}/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        proof = self.signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(TOKEN_ROUTE, {**fields, "sealed": sealed, "proof": proof}, self.guard(self.host))
        return status, body

    def jobs(self, key: object) -> list[dict]:
        status, _, body = self.host_call(key, "GET", "/api/connect/jobs")
        self.assertEqual(status, 200, body)
        return json.loads(body)["jobs"]


@unittest.skipUnless(NODE, "no node")
class TestPairingV2(PairingCase):
    def test_a_host_client_pairs_its_post_quantum_key_under_the_passkey_and_the_hub_announces_it(self):
        sealing, signing_key = page_public(), hostkey.generated()
        view = self.pair_with(sealing, signing_key)
        sign = hostkey.public_of(signing_key)["sign"]
        self.assertEqual((view["paired"], view["seal"], view["fingerprint"]), (True, sealing, hostkey.fingerprint(sign, sealing)))

    def test_negative_control_an_offer_whose_ml_kem_key_fails_the_modulus_check_pairs_nothing(self):
        raw = bytearray(base64.urlsafe_b64decode(page_public() + "=="))
        raw[0], raw[1] = 0x01, (raw[1] & 0xF0) | 0x0D
        _, status, body = self.offered(base64.urlsafe_b64encode(bytes(raw)).rstrip(b"=").decode(), hostkey.generated())
        self.assertEqual(status, 400, body)
        self.assertIn(b"modulus", body)
        self.assertEqual(self.httpd.hub.host_desk.offers, {})

    def test_a_host_announcing_v2_receives_only_v2_envelopes(self):
        sealing, signing_key = page_public(), hostkey.generated()
        self.pair_with(sealing, signing_key)
        nonce = secrets.token_urlsafe(32)
        classic = seal(hostkey.public_of(signing_key)["seal"], TOKEN, f"secret:{nonce}")
        status, body = self.sent(classic, nonce, hostkey.sealed_digest(classic))
        self.assertEqual(status, 400, body)
        self.assertIn(b"takes v2 seals only", body)
        nonce = secrets.token_urlsafe(32)
        done = sealed_by_page(sealing, TOKEN, f"secret:{nonce}")
        status, body = self.sent(done["sealed"], nonce, done["digest"])
        self.assertEqual(status, 200, body)
        [job] = self.jobs(signing_key)
        self.assertEqual((job["sealed"], job["item"]["credential"]), (done["sealed"], done["digest"]))
        self.assertNotIn(TOKEN, json.dumps(job))

    def test_the_hub_refuses_a_v1_offer_of_a_host_client_paired_with_a_post_quantum_key_by_name(self):
        signing_key = hostkey.generated()
        self.pair_with(page_public(), signing_key)
        _, status, body = self.offered(hostkey.public_of(signing_key)["seal"], signing_key)
        self.assertEqual(status, 400, body)
        self.assertIn(hostkey.V1_AFTER_V2.encode(), body)
        self.assertEqual(self.httpd.hub.host_desk.offers, {})

    def test_negative_control_a_v1_offer_of_another_host_client_waits_for_its_code(self):
        self.pair_with(page_public(), hostkey.generated())
        other = hostkey.generated()
        _, status, body = self.offered(hostkey.public_of(other)["seal"], other)
        self.assertEqual(status, 200, body)
        self.assertEqual(list(self.httpd.hub.host_desk.offers), [hostkey.public_of(other)["sign"]])

    def test_negative_control_a_v1_paired_host_receives_no_v2_envelope(self):
        pair = self.pair_host(self.signer)
        nonce = secrets.token_urlsafe(32)
        done = sealed_by_page(page_public(), TOKEN, f"secret:{nonce}")
        status, body = self.sent(done["sealed"], nonce, done["digest"])
        self.assertEqual(status, 400, body)
        self.assertIn(b"takes v1 seals only", body)
        nonce = secrets.token_urlsafe(32)
        classic = self.sealed_for(pair, TOKEN, f"secret:{nonce}")
        self.assertEqual(self.sent(classic, nonce, hostkey.sealed_digest(classic))[0], 200)


@unittest.skipUnless(NODE and KEM_PYTHON, "needs node and a python-cryptography with ML-KEM-768")
class TestV2Delivery(PairingCase):
    def test_the_hub_hands_a_page_sealed_v2_token_to_the_paired_host_client_which_opens_it(self):
        made = host("keygen")
        signing_key = hostkey.imported(json.dumps({name: value for name, value in json.loads(made["key"]).items() if name in ("sign", "seal")}))
        view = self.pair_with(made["public"]["seal"], signing_key)
        self.assertEqual(view["fingerprint"], hostkey.fingerprint(made["public"]["sign"], made["public"]["seal"]))
        nonce = secrets.token_urlsafe(32)
        done = sealed_by_page(view["seal"], TOKEN, f"secret:{nonce}")
        self.assertEqual(self.sent(done["sealed"], nonce, done["digest"])[0], 200)
        [job] = self.jobs(signing_key)
        self.assertEqual(host("open", key=made["key"], sealed=job["sealed"], purpose=f"secret:{nonce}"), {"secret": TOKEN})
        self.assertEqual(hostkey.sealed_digest(job["sealed"]), job["item"]["credential"])


class TestLegacyPairing(PairingCase):
    def paired(self, key: object) -> tuple[bool, str]:
        """Returns:
            (connections.paired() of key against this hub, what it wrote to stderr).
        """
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            return connections.paired(f"http://127.0.0.1:{self.port}", key), said.getvalue()

    def test_a_v1_host_client_answers_to_its_v1_pairing_on_the_hub(self):
        pair = self.pair_host(self.signer)
        self.assertEqual(self.paired(pair), (True, ""))

    def test_negative_control_another_host_client_is_told_it_is_not_paired(self):
        self.pair_host(self.signer)
        self.assertEqual(self.paired(hostkey.generated()), (False, f"connections: {hostkey.UNPAIRED}\n"))


if __name__ == "__main__":
    unittest.main()
