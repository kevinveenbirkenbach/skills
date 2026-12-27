"""Args:
    Imported by client/hostkey.py on the host, and by the hub
    (kvb_orchestrator/hostpair.py) for the shapes only; the hub needs no
    cryptography library.

Returns:
    The host client's post-quantum sealing key (requirement 290): an
    ML-KEM-768 key of FIPS 203 beside an X25519 key, whose public form is the
    base64url of the ML-KEM-768 encapsulation key followed by the X25519
    public key, and the AES-256-GCM key of a v2 envelope the hub page seals
    to both: HKDF-SHA256 with an empty salt and info INFO over the ML-KEM
    shared secret, the X25519 one, the ML-KEM ciphertext, the page's
    ephemeral X25519 public key and the public form, in this order.
"""

from __future__ import annotations

import re
from typing import NamedTuple

import passkey
import signing

try:
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
except ImportError:
    mlkem = None

VERSION = 2
INFO = b"kvb-orchestrator-seal-v2"
SALT = b""
PARTS = ("mlkem", "x25519")
MLKEM_PUBLIC = 1184
MLKEM_CIPHERTEXT = 1088
X25519_BYTES = 32
KEY_BYTES = 32
POLY_BYTES = 1152
Q = 3329
PUBLIC_TEXT = -(-(MLKEM_PUBLIC + X25519_BYTES) * 4 // 3)
PUBLIC = re.compile(rf"[A-Za-z0-9_-]{{{PUBLIC_TEXT}}}")
NO_LIBRARY = "the host client needs python-cryptography with ML-KEM-768 (48 or newer) for its post-quantum sealing key; install it and run the client again"
NO_KEY = "this host client holds no ML-KEM-768 key: a v2 seal opens only on a host client paired with one"


class KemKey(NamedTuple):
    """Args:
        mlkem: the ML-KEM-768 private key.
        x25519: the X25519 private key.
    """

    mlkem: object
    x25519: object


def offered() -> bool:
    """Returns:
        Whether this python-cryptography makes ML-KEM-768 keys.
    """
    if mlkem is None:
        return False
    try:
        mlkem.MLKEM768PrivateKey.generate()
    except UnsupportedAlgorithm:
        return False
    return True


def need_library() -> None:
    if not offered():
        raise OSError(NO_LIBRARY)


def generated() -> KemKey:
    need_library()
    return KemKey(mlkem.MLKEM768PrivateKey.generate(), x25519.X25519PrivateKey.generate())


def public_bytes(key: KemKey) -> bytes:
    return key.mlkem.public_key().public_bytes_raw() + key.x25519.public_key().public_bytes_raw()


def public_of(key: KemKey) -> str:
    return signing.b64encode(public_bytes(key))


def exported(key: KemKey) -> dict:
    """Returns:
        {"mlkem": the 64-byte seed of the ML-KEM-768 key, "x25519": the 32
        private X25519 bytes}, each base64url: what the Secret Service entry
        holds beside the P-256 keys.
    """
    return {"mlkem": signing.b64encode(key.mlkem.private_bytes_raw()), "x25519": signing.b64encode(key.x25519.private_bytes_raw())}


def imported(raw: dict) -> KemKey | None:
    """Args:
        raw: the parsed Secret Service entry.

    Returns:
        The key exported() wrote into raw, None when raw holds neither part;
        OSError when it holds one this python-cryptography cannot load,
        ValueError when it holds a malformed one.
    """
    present = [name for name in PARTS if name in raw]
    if not present:
        return None
    need_library()
    if len(present) != len(PARTS):
        raise ValueError(f"a post-quantum host key holds {' and '.join(PARTS)}")
    try:
        seed, scalar = (passkey.b64decode(raw[name], name) for name in PARTS)
    except signing.Refused as error:
        raise ValueError(str(error)) from None
    return KemKey(mlkem.MLKEM768PrivateKey.from_seed_bytes(seed), x25519.X25519PrivateKey.from_private_bytes(scalar))


def below_q(encoded: bytes) -> bool:
    """Args:
        encoded: polynomials in the ByteEncode12 form of FIPS 203.

    Returns:
        Whether every 12-bit coefficient is below Q: the modulus check of an
        ML-KEM encapsulation key.
    """
    return all((encoded[at] | ((encoded[at + 1] & 0x0F) << 8)) < Q and ((encoded[at + 1] >> 4) | (encoded[at + 2] << 4)) < Q for at in range(0, len(encoded), 3))


def public_problem(text: object) -> str | None:
    """Returns:
        Why text is not the public form of a KemKey, None when it is: the
        canonical base64url of an ML-KEM-768 encapsulation key that passes the
        modulus check, followed by an X25519 public key.
    """
    if not isinstance(text, str) or not PUBLIC.fullmatch(text):
        return f"a post-quantum sealing key is {PUBLIC_TEXT} base64url characters"
    try:
        raw = passkey.b64decode(text, "seal")
    except signing.Refused as error:
        return str(error)
    if signing.b64encode(raw) != text:
        return "the post-quantum sealing key is not canonical base64url"
    return None if below_q(raw[:POLY_BYTES]) else "the ML-KEM-768 key fails the modulus check of FIPS 203"


def parts_problem(epk: bytes, kct: bytes) -> str | None:
    if len(epk) != X25519_BYTES or len(kct) != MLKEM_CIPHERTEXT:
        return f"sealed carries no {X25519_BYTES}-byte X25519 key or no {MLKEM_CIPHERTEXT}-byte ML-KEM-768 ciphertext"
    return None


def derived(key: KemKey | None, epk: bytes, kct: bytes) -> bytes:
    """Args:
        key: the host client's KemKey, None for a host client without one.
        epk: the page's ephemeral X25519 public key.
        kct: the ML-KEM-768 ciphertext.

    Returns:
        The AES-256-GCM key of a v2 envelope, from both shared secrets;
        signing.Refused when key is None or either half fails.
    """
    if key is None:
        raise signing.Refused(NO_KEY)
    need_library()
    try:
        quantum = key.mlkem.decapsulate(kct)
        classic = key.x25519.exchange(x25519.X25519PublicKey.from_public_bytes(epk))
    except ValueError:
        raise signing.Refused("the sealed secret carries no ML-KEM-768 ciphertext or X25519 key this host client takes") from None
    return HKDF(algorithm=hashes.SHA256(), length=KEY_BYTES, salt=SALT, info=INFO).derive(quantum + classic + kct + epk + public_bytes(key))
