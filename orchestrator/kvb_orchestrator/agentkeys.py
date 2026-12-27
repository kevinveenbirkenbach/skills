from __future__ import annotations

import base64
import hashlib
import hmac
import re

from .hostpair import BEFORE_START, before_start, hostkey
from .signed import passkey, signing

PRINCIPAL_HEADER = "X-Kvb-Principal"
TOKEN_HEADER = "Authorization"
TIME_HEADER = "X-Kvb-Principal-Time"
NONCE_HEADER = "X-Kvb-Principal-Nonce"
SIGNATURE_HEADER = "X-Kvb-Principal-Signature"
SIGNED_HEADERS = (TIME_HEADER, NONCE_HEADER, SIGNATURE_HEADER)
HEADERS = (PRINCIPAL_HEADER, TOKEN_HEADER, *SIGNED_HEADERS)
BEARER = "Bearer "
WINDOW = hostkey.WINDOW
ED25519 = {name: alg for alg, name in signing.ALGORITHMS.items()}["EdDSA"]
FIELD = 2**255 - 19
KEY = re.compile(r"[A-Za-z0-9_-]{43}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
DIGEST = re.compile(r"[0-9a-f]{64}")
STAMP = re.compile(r"[0-9]{1,12}")
NONCE = re.compile(r"[A-Za-z0-9_-]{22}")
SIGNATURE = re.compile(r"[A-Za-z0-9_-]{86}")
SMALL_ORDER = frozenset({
    0,
    1,
    FIELD - 1,
    int.from_bytes(bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"), "little"),
    int.from_bytes(bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"), "little"),
})
NO_DIGEST = "0" * 64
UNSIGNED = "the request carries no single time, nonce and signature header"
STALE = f"the request time lies more than {WINDOW} seconds from the hub's clock"
MALFORMED = "the request nonce, signature or path is malformed"
FORGED = "the request signature does not verify with the principal's key"


def raw_key(text: object) -> bytes | None:
    """Args:
        text: an Ed25519 public key as 43 base64url characters, the 32 raw
            bytes of RFC 8032 without padding.

    Returns:
        Those bytes, None for any other text: a non-canonical encoding, a
        y of the field's size or more, and a point of small order.
    """
    if not isinstance(text, str) or not KEY.fullmatch(text):
        return None
    try:
        raw = passkey.b64decode(text, "key")
    except signing.Refused:
        return None
    if len(raw) != 32 or base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != text:
        return None
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    return None if y >= FIELD or y in SMALL_ORDER else raw


def fingerprint(raw: bytes) -> str:
    """Returns:
        The first 128 bits of the sha256 of the raw key in groups of four
        hex digits, what the principal sheet shows beside the key.
    """
    digest = hashlib.sha256(raw).hexdigest()[:32]
    return " ".join(digest[index:index + 4] for index in range(0, len(digest), 4))


def request_data(method: str, target: str, principal: str, stamp: str, nonce: str, body: bytes) -> bytes:
    """Args:
        target: the request target as received, path and query.
        body: the exact bytes received.

    Returns:
        What the principal signs for one request: method, target,
        principal, time and nonce, one per line, then the body itself.
    """
    return f"{method}\n{target}\n{principal}\n{stamp}\n{nonce}\n".encode("ascii") + body


def single(headers: dict, name: str) -> str | None:
    """Args:
        headers: header lists by name, None for an absent header.

    Returns:
        The one value of name, None for none or several.
    """
    found = headers.get(name)
    return found[0] if isinstance(found, list) and len(found) == 1 and isinstance(found[0], str) else None


def signature_problem(headers: dict, request: tuple[str, str, str, bytes], key: bytes, now: float, started: int) -> tuple[str | None, str]:
    """Args:
        headers: SIGNED_HEADERS by name, each the list of values received.
        request: (method, target, principal, body) as received.
        key: the principal's raw_key().
        started: the whole second the hub started in.

    Returns:
        (why the request is not signed by key within WINDOW seconds of now,
        or BEFORE_START for one that is but hostpair.before_start(), or
        None; the nonce the caller takes once).
    """
    values = [single(headers, name) for name in SIGNED_HEADERS]
    if None in values:
        return UNSIGNED, ""
    stamp, nonce, signature = values
    if not STAMP.fullmatch(stamp) or abs(now - int(stamp)) > WINDOW:
        return STALE, ""
    method, target, principal, body = request
    if not NONCE.fullmatch(nonce) or not SIGNATURE.fullmatch(signature) or not target.isascii() or not method.isascii():
        return MALFORMED, ""
    try:
        good = passkey.verify_signature(ED25519, passkey.ED_PREFIX + key, request_data(method, target, principal, stamp, nonce, body), passkey.b64decode(signature, "signature"))
    except signing.Refused:
        good = False
    if not good:
        return FORGED, ""
    return (BEFORE_START, "") if before_start(int(stamp), started) else (None, nonce)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def bearer(headers: dict) -> str | None:
    """Returns:
        The token of the one Authorization header "Bearer <token>", None for
        any other.
    """
    value = single(headers, TOKEN_HEADER)
    token = value[len(BEARER):] if value and value.startswith(BEARER) else None
    return token if token and TOKEN.fullmatch(token) else None


def token_matches(token: str | None, digest: str) -> bool:
    """Args:
        token: bearer() of the request.
        digest: the token_digest() the operator signed, "" for none.

    Returns:
        Whether both name one token, compared in constant time whether or
        not either is present.
    """
    given = token_digest(token) if token else NO_DIGEST
    kept = digest if DIGEST.fullmatch(digest or "") else NO_DIGEST
    return hmac.compare_digest(given, kept) and token is not None and kept != NO_DIGEST
