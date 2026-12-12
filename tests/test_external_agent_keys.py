from __future__ import annotations

import base64
import hashlib
import os
import subprocess
import time
import unittest
from unittest import mock

from hub_support import b64, key
from kvb_orchestrator import agentkeys
from kvb_orchestrator.externalagents import AccessDesk
from kvb_orchestrator.hostpair import SENT, first_time

P = 2**255 - 19
D = -121665 * pow(121666, -1, P) % P
ROOT_OF_MINUS_ONE = pow(2, (P - 1) // 4, P)
SIGN_BIT = 1 << 255
PRINCIPAL = "0123456789abcdef"
TARGET = "/principal/api/radio_post"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def root(value: int) -> int | None:
    found = pow(value, (P + 3) // 8, P)
    if found * found % P != value % P:
        found = found * ROOT_OF_MINUS_ONE % P
    return found if found * found % P == value % P else None


def added(left: tuple[int, int], right: tuple[int, int]) -> tuple[int, int]:
    (x1, y1), (x2, y2) = left, right
    t = D * x1 * x2 * y1 * y2 % P
    return (x1 * y2 + x2 * y1) * pow(1 + t, -1, P) % P, (y1 * y2 + x1 * x2) * pow(1 - t, -1, P) % P


def torsion() -> set[tuple[int, int]]:
    """Returns:
        Every point P of edwards25519 with 8P the identity, from the curve
        -x^2 + y^2 = 1 + d x^2 y^2: x = 0 gives y^2 = 1, y = 0 gives
        x^2 = -1, and a point whose double has y = 0 has x^2 = -y^2 with
        d y^4 + 2 y^2 - 1 = 0; each is checked by doubling three times.
    """
    one = root(1)
    candidates = {(0, one), (0, P - one)}
    for x in filter(None, (root(P - 1),)):
        candidates |= {(x, 0), (P - x, 0)}
    shift = root((1 + D) % P)
    for squared in ((-1 + shift) * pow(D, -1, P) % P, (-1 - shift) * pow(D, -1, P) % P):
        y, x = root(squared), root(-squared % P)
        if y is not None and x is not None:
            candidates |= {(sx, sy) for sx in (x, P - x) for sy in (y, P - y)}
    found = set()
    for point in candidates:
        eight = point
        for _ in range(3):
            eight = added(eight, eight)
        if eight == (0, 1):
            found.add(point)
    return found


def encoded(point: tuple[int, int]) -> str:
    x, y = point
    return b64((y | (SIGN_BIT if x & 1 else 0)).to_bytes(32, "little"))


def flipped(text: str) -> str:
    raw = bytearray(base64.urlsafe_b64decode(text + "="))
    raw[31] ^= 0x80
    return b64(bytes(raw))


def signed_headers(signer: object, request: tuple[str, str, str, bytes], stamp: str, nonce: str) -> dict:
    method, target, principal, body = request
    signature = signer.sign(agentkeys.request_data(method, target, principal, stamp, nonce, body))
    return {agentkeys.TIME_HEADER: [stamp], agentkeys.NONCE_HEADER: [nonce], agentkeys.SIGNATURE_HEADER: [b64(signature)]}


class TestKeys(unittest.TestCase):
    def test_a_canonical_ed25519_key_is_taken_with_its_grouped_fingerprint(self):
        raw = key(-8, "keys-unit").spki[-32:]
        self.assertEqual(agentkeys.raw_key(b64(raw)), raw)
        shown = agentkeys.fingerprint(raw)
        self.assertEqual(shown.replace(" ", ""), hashlib.sha256(raw).hexdigest()[:32])
        self.assertEqual([len(group) for group in shown.split(" ")], [4] * 8)

    def test_every_point_of_small_order_is_refused_with_either_sign_bit(self):
        points = torsion()
        self.assertEqual(len(points), 8)
        for point in points:
            for text in (encoded(point), flipped(encoded(point))):
                with self.subTest(point=point, key=text):
                    self.assertIsNone(agentkeys.raw_key(text))

    def test_negative_control_a_real_key_is_no_small_order_point(self):
        raw = key(-8, "keys-unit").spki[-32:]
        y = int.from_bytes(raw, "little") & (SIGN_BIT - 1)
        self.assertNotIn(y, {point[1] for point in torsion()})
        self.assertEqual(agentkeys.raw_key(b64(raw)), raw)

    def test_out_of_field_encodings_are_refused(self):
        for y in (P, P + 1, SIGN_BIT - 1):
            with self.subTest(y=y):
                self.assertIsNone(agentkeys.raw_key(b64(y.to_bytes(32, "little"))))

    def test_anything_but_43_canonical_base64url_characters_is_refused(self):
        good = b64(key(-8, "keys-unit").spki[-32:])
        loose = good[:-1] + ALPHABET[ALPHABET.index(good[-1]) + 1]
        self.assertEqual(base64.urlsafe_b64decode(loose + "="), base64.urlsafe_b64decode(good + "="))
        for text in (None, 7, "", good + "=", good[:-1], good + "A", "+" + good[1:], loose):
            with self.subTest(key=text):
                self.assertIsNone(agentkeys.raw_key(text))


class TestSignatures(unittest.TestCase):
    def setUp(self):
        self.signer = key(-8, "keys-unit")
        self.raw = self.signer.spki[-32:]
        self.now = time.time()
        self.stamp = str(int(self.now))
        self.nonce = b64(os.urandom(16))
        self.request = ("POST", TARGET, PRINCIPAL, b'{"class":"newsletter","text":"hello"}')
        self.started = int(self.now) - agentkeys.WINDOW - 10

    def problem(self, headers: dict, request: tuple[str, str, str, bytes]) -> str | None:
        return agentkeys.signature_problem(headers, request, self.raw, self.now, self.started)[0]

    def test_the_signature_over_the_exact_request_verifies_and_hands_out_its_nonce(self):
        headers = signed_headers(self.signer, self.request, self.stamp, self.nonce)
        self.assertEqual(agentkeys.signature_problem(headers, self.request, self.raw, self.now, self.started), (None, self.nonce))

    def test_the_openssl_cli_the_image_verifies_with_takes_the_signed_request_and_refuses_a_changed_byte(self):
        headers = signed_headers(self.signer, self.request, self.stamp, self.nonce)
        method, target, principal, body = self.request
        with mock.patch.object(agentkeys.passkey, "serialization", None), mock.patch.object(subprocess, "run", wraps=subprocess.run) as ran:
            self.assertEqual(self.problem(headers, self.request), None)
            self.assertEqual(self.problem(headers, (method, target, principal, body + b" ")), agentkeys.FORGED)
        self.assertEqual([call.args[0][:2] for call in ran.call_args_list], [[agentkeys.passkey.OPENSSL, "pkeyutl"]] * 2)

    def test_negative_control_one_changed_byte_anywhere_breaks_the_signature(self):
        headers = signed_headers(self.signer, self.request, self.stamp, self.nonce)
        method, target, principal, body = self.request
        changed_body = bytes([body[0] ^ 0x01]) + body[1:]
        for changed in (("PUT", target, principal, body), (method, TARGET + "x", principal, body), (method, target, "fedcba9876543210", body), (method, target, principal, changed_body), (method, target, principal, body + b" ")):
            with self.subTest(request=changed):
                self.assertEqual(self.problem(headers, changed), agentkeys.FORGED)

    def test_another_key_or_a_flipped_signature_bit_is_refused(self):
        other = signed_headers(key(-8, "keys-other"), self.request, self.stamp, self.nonce)
        self.assertEqual(self.problem(other, self.request), agentkeys.FORGED)
        headers = signed_headers(self.signer, self.request, self.stamp, self.nonce)
        raw = base64.urlsafe_b64decode(headers[agentkeys.SIGNATURE_HEADER][0] + "==")
        headers[agentkeys.SIGNATURE_HEADER] = [b64(bytes([raw[0] ^ 0x80]) + raw[1:])]
        self.assertEqual(self.problem(headers, self.request), agentkeys.FORGED)

    def test_an_unsigned_doubled_stale_early_or_malformed_request_is_refused(self):
        good = signed_headers(self.signer, self.request, self.stamp, self.nonce)
        cases = {
            "unsigned": ({}, agentkeys.UNSIGNED),
            "doubled": ({**good, agentkeys.SIGNATURE_HEADER: good[agentkeys.SIGNATURE_HEADER] * 2}, agentkeys.UNSIGNED),
            "stale": (signed_headers(self.signer, self.request, str(int(self.now) - agentkeys.WINDOW - 5), self.nonce), agentkeys.STALE),
            "ahead": (signed_headers(self.signer, self.request, str(int(self.now) + agentkeys.WINDOW + 5), self.nonce), agentkeys.STALE),
            "early": (signed_headers(self.signer, self.request, str(self.started + agentkeys.WINDOW), self.nonce), agentkeys.BEFORE_START),
            "nonce": (signed_headers(self.signer, self.request, self.stamp, "short"), agentkeys.MALFORMED),
            "signature": ({**good, agentkeys.SIGNATURE_HEADER: ["A" * 20]}, agentkeys.MALFORMED),
        }
        for name, (headers, reason) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.problem(headers, self.request), reason)
        self.assertEqual(self.problem(good, ("POST", TARGET + "/\N{LATIN SMALL LETTER E WITH ACUTE}", PRINCIPAL, self.request[3])), agentkeys.MALFORMED)

    def test_a_future_stamped_request_an_earlier_hub_took_is_refused_after_a_restart(self):
        taken = int(self.now)
        ahead = str(taken + agentkeys.WINDOW - 10)
        headers = signed_headers(self.signer, self.request, ahead, self.nonce)
        self.assertIsNone(agentkeys.signature_problem(headers, self.request, self.raw, taken, self.started)[0])
        restarted = taken + 5
        self.assertEqual(agentkeys.signature_problem(headers, self.request, self.raw, restarted + 5, restarted)[0], agentkeys.BEFORE_START)

    def test_negative_control_a_stamp_past_the_start_plus_the_window_is_taken(self):
        restarted = int(self.now)
        stamp = restarted + agentkeys.WINDOW + 1
        headers = signed_headers(self.signer, self.request, str(stamp), self.nonce)
        self.assertIsNone(agentkeys.signature_problem(headers, self.request, self.raw, stamp, restarted)[0])
        self.assertEqual(agentkeys.signature_problem(headers, self.request, self.raw, stamp, restarted + 1)[0], agentkeys.BEFORE_START)


class TestNonces(unittest.TestCase):
    def test_a_principals_nonce_is_kept_for_twice_the_signature_window(self):
        desk = AccessDesk()
        self.assertIsNone(desk.fresh(PRINCIPAL, "n" * 22, 0.0))
        self.assertEqual(desk.fresh(PRINCIPAL, "n" * 22, 2 * agentkeys.WINDOW), SENT)
        self.assertIsNone(desk.fresh(PRINCIPAL, "n" * 22, 2 * agentkeys.WINDOW + 1))

    def test_the_cache_forgets_by_the_window_its_caller_names(self):
        for window in (agentkeys.WINDOW, 3 * agentkeys.WINDOW):
            with self.subTest(window=window):
                self.assertEqual(first_time({"n": 0.0}, "n", 2 * window, 8, window), SENT)
                self.assertIsNone(first_time({"n": 0.0}, "n", 2 * window + 1, 8, window))


class TestTokens(unittest.TestCase):
    def setUp(self):
        self.token = b64(os.urandom(32))
        self.digest = agentkeys.token_digest(self.token)

    def test_the_issued_token_matches_its_signed_digest(self):
        self.assertTrue(agentkeys.token_matches(self.token, self.digest))

    def test_another_token_no_token_and_no_digest_never_match(self):
        other = b64(os.urandom(32))
        for token, digest in ((other, self.digest), (None, self.digest), (self.token, ""), (self.token, "zz"), (None, ""), (None, agentkeys.NO_DIGEST)):
            with self.subTest(token=bool(token), digest=digest[:4]):
                self.assertFalse(agentkeys.token_matches(token, digest))

    def test_only_one_bearer_header_of_a_43_character_token_counts(self):
        bearer = f"{agentkeys.BEARER}{self.token}"
        self.assertEqual(agentkeys.bearer({agentkeys.TOKEN_HEADER: [bearer]}), self.token)
        for values in (None, [], [bearer, bearer], [f"bearer {self.token}"], [self.token], [f"{agentkeys.BEARER}{self.token}x"], [f"{agentkeys.BEARER}{self.token[:-1]}+"]):
            with self.subTest(values=values):
                self.assertIsNone(agentkeys.bearer({agentkeys.TOKEN_HEADER: values}))


if __name__ == "__main__":
    unittest.main()
