"""Args:
    Imported by client/connections.py and client/principals.py on the host,
    and by the hub (kvb_orchestrator/hostpair.py) for the shapes and the
    request check only; the hub needs no cryptography library.

Returns:
    The host client's own key pair (requirements 191, 223, 227): a P-256
    signing key whose signature over request_data() the hub checks on every
    route that hands out or takes a credential job, a P-256 sealing key the
    hub page encrypts each v1 secret to (ECDH, HKDF-SHA256, AES-256-GCM), and
    the post-quantum sealing key of hostkem.py each v2 secret is sealed to, so
    the hub only ever holds ciphertext. The private keys live in the Secret
    Service under KEYRING, stored on stdin; the hub knows the public keys once
    the operator's passkey signed pair_item().
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import subprocess
import urllib.request
from typing import NamedTuple

import hostkem
import passkey
import signing

try:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
except ImportError:
    serialization = None

PAIR_KIND = "host-pair"
PAIR_KEYS = ("kind", "sign", "seal", "fingerprint")
KEYRING = ["service", "kvb-orchestrator-host", "key", "host"]
KEYRING_LABEL = "Orchestrator host client key"
GUARD = "X-Kvb-Orchestrator"
TIME_HEADER = "X-Kvb-Host-Time"
NONCE_HEADER = "X-Kvb-Host-Nonce"
SIGNATURE_HEADER = "X-Kvb-Host-Signature"
HEADERS = (TIME_HEADER, NONCE_HEADER, SIGNATURE_HEADER)
WINDOW = 60
SEAL_INFO = b"kvb-orchestrator-seal-v1"
SEALS = {1: ("epk", "iv", "ct"), hostkem.VERSION: ("epk", "kct", "iv", "ct")}
SECRET_LIMIT = 4096
TAG_BYTES = 16
IV_BYTES = 12
POINT_BYTES = 65
SPKI = re.compile(r"[A-Za-z0-9_-]{122}")
REQUEST_NONCE = re.compile(r"[A-Za-z0-9_-]{22}")
STAMP = re.compile(r"[0-9]{1,12}")
SIGNATURE = re.compile(r"[A-Za-z0-9_-]{8,200}")
CODE_LENGTH = 12
CODE = re.compile(r"[A-Z2-7]{12}")
COMMIT = re.compile(r"[0-9a-f]{64}")
OFFER_SECONDS = 600
SECRET_SECONDS = 15
NO_LIBRARY = "the host client needs python-cryptography for its key pair; install it and run the client again"
UNPAIRED = "this computer is not linked to the hub; click your picture in the hub and press Link this computer"
V1_AFTER_V2 = "a host client that holds a post-quantum key opens v2 seals only and takes no v1 pairing; click your picture in the hub and press Link this computer again"


def point_of(spki: object) -> bytes | None:
    """Returns:
        The SPKI DER of the P-256 public key spki names as base64url, None
        for any other text.
    """
    if not isinstance(spki, str) or not SPKI.fullmatch(spki):
        return None
    try:
        der = passkey.b64decode(spki, "key")
    except signing.Refused:
        return None
    point = der[len(passkey.EC_PREFIX):]
    if not der.startswith(passkey.EC_PREFIX) or len(point) != POINT_BYTES or point[0] != 4 or passkey.p256_point(point[1:33], point[33:]) is None:
        return None
    return der


def fingerprint(sign: str, seal: str) -> str:
    """Returns:
        The first 128 bits of the sha256 of both public keys in groups of
        four hex digits: what the pairing card shows of the paired host
        client and its signed approval names.
    """
    digest = hashlib.sha256(f"{sign}.{seal}".encode("ascii")).hexdigest()[:32]
    return " ".join(digest[index:index + 4] for index in range(0, len(digest), 4))


def pair_code() -> str:
    """Returns:
        A fresh random pairing code for one offer: CODE_LENGTH base32
        characters, 5 bits each, 60 in all; nothing public derives it.
    """
    return base64.b32encode(secrets.token_bytes(CODE_LENGTH)).decode("ascii")[:CODE_LENGTH]


def shown_code(code: str) -> str:
    return "-".join(code[index:index + 4] for index in range(0, len(code), 4))


def typed_code(text: object) -> str | None:
    """Returns:
        text as pair_code() draws it, whatever the case, blanks and dashes
        the operator typed; None for anything that cannot be one.
    """
    if not isinstance(text, str):
        return None
    plain = re.sub(r"[\s-]", "", text).upper()
    return plain if CODE.fullmatch(plain) else None


def code_commitment(code: str, sign: str, salt: str) -> str:
    """Args:
        code: the pair_code() the host client prints.
        sign: the offered signing key.
        salt: the offer's own random nonce.

    Returns:
        The sha256 the offer carries instead of the code, so the hub only
        recognizes the code once the operator types it.
    """
    return hashlib.sha256(f"{code}\n{sign}\n{salt}".encode("ascii")).hexdigest()


def pair_item(sign: str, seal: str) -> dict:
    """Args:
        sign: the host client's request signing key, base64url SPKI DER.
        seal: the host client's sealing key: the public form of its
            hostkem.KemKey, or base64url SPKI DER of a P-256 key for a host
            client without one.

    Returns:
        The item the operator's passkey signs to pair this host client with
        the hub: from then on the hub hands credential jobs out to requests
        signed by sign only, and the page seals each secret to seal, in the
        envelope version seal_version() names.
    """
    return {"kind": PAIR_KIND, "sign": sign, "seal": seal, "fingerprint": fingerprint(sign, seal)}


def seal_version(seal: str) -> int:
    """Returns:
        The envelope version a sealing key takes: hostkem.VERSION for the
        public form of a hostkem.KemKey, 1 for anything else.
    """
    return hostkem.VERSION if hostkem.PUBLIC.fullmatch(seal) else 1


def seal_problem(seal: str) -> str | None:
    if seal_version(seal) == hostkem.VERSION:
        return hostkem.public_problem(seal)
    return None if point_of(seal) is not None else "seal must be a post-quantum sealing key or a P-256 public key as base64url SPKI DER"


def pair_problem(item: object) -> str | None:
    if not isinstance(item, dict) or set(item) != set(PAIR_KEYS) or item.get("kind") != PAIR_KIND or not all(isinstance(item[key], str) for key in PAIR_KEYS):
        return f"a pairing holds exactly {', '.join(PAIR_KEYS)} as text with kind {PAIR_KIND}"
    if point_of(item["sign"]) is None or item["sign"] == item["seal"]:
        return "sign must be a P-256 public key as base64url SPKI DER, other than seal"
    problem = seal_problem(item["seal"])
    if problem:
        return problem
    return None if item["fingerprint"] == fingerprint(item["sign"], item["seal"]) else "the fingerprint is not the one of the keys"


def request_data(method: str, path: str, stamp: str, nonce: str, body: bytes) -> bytes:
    """Returns:
        What the host client signs for one request: method, path with query,
        time, nonce and the sha256 of the body, one per line.
    """
    return "\n".join((method, path, stamp, nonce, hashlib.sha256(body).hexdigest())).encode("utf-8")


def request_problem(headers: dict, method: str, path: str, body: bytes, sign: str, now: float) -> tuple[str | None, str]:
    """Args:
        headers: HEADERS by name, each the list of values the request
            carried, None when absent.
        sign: the base64url SPKI DER the signature must verify with.

    Returns:
        (why the request is not signed by sign within WINDOW seconds of now,
        or None; the request nonce the caller must see only once).
    """
    values = [headers.get(name) for name in HEADERS]
    if not all(isinstance(value, list) and len(value) == 1 and isinstance(value[0], str) for value in values):
        return f"the request carries no single {', '.join(HEADERS)}", ""
    stamp, nonce, signature = (value[0] for value in values)
    if not STAMP.fullmatch(stamp) or abs(now - int(stamp)) > WINDOW:
        return f"the request time lies more than {WINDOW} seconds from the hub's clock", ""
    if not REQUEST_NONCE.fullmatch(nonce) or not SIGNATURE.fullmatch(signature):
        return "the request nonce or signature is malformed", ""
    spki = point_of(sign)
    if spki is None or not passkey.verify_signature(-7, spki, request_data(method, path, stamp, nonce, body), passkey.b64decode(signature, "signature")):
        return "the request signature does not verify with the paired host key", ""
    return None, nonce


def sealed_parts(sealed: object) -> tuple[int, tuple[bytes, ...], bytes, bytes]:
    """Returns:
        (v, the key parts, iv, ct) of a secret the page sealed: {"v": 1,
        "epk", "iv", "ct"} with an uncompressed P-256 point as epk, or
        {"v": 2, "epk", "kct", "iv", "ct"} with an X25519 key as epk and an
        ML-KEM-768 ciphertext as kct; a 12-byte iv and AES-GCM ciphertext
        with its tag, each base64url; signing.Refused otherwise.
    """
    version = sealed.get("v") if isinstance(sealed, dict) else None
    if type(version) is not int or version not in SEALS or set(sealed) != {"v", *SEALS[version]}:
        shapes = " or ".join(f"{{v: {number}, {', '.join(names)}}}" for number, names in SEALS.items())
        raise signing.Refused(f"sealed must be {shapes}: a secret the page sealed to the paired host key")
    *kem, iv, ct = (passkey.b64decode(sealed[name], name) for name in SEALS[version])
    if version == 1 and (len(kem[0]) != POINT_BYTES or kem[0][0] != 4 or passkey.p256_point(kem[0][1:33], kem[0][33:]) is None):
        raise signing.Refused("sealed carries no P-256 point")
    problem = hostkem.parts_problem(*kem) if version == hostkem.VERSION else None
    if problem:
        raise signing.Refused(problem)
    if len(iv) != IV_BYTES or not TAG_BYTES < len(ct) <= SECRET_LIMIT + TAG_BYTES:
        raise signing.Refused("sealed carries no 12-byte iv or no ciphertext of a secret")
    return version, tuple(kem), iv, ct


def sealed_fields(sealed: dict) -> dict:
    """Returns:
        The fields of a secret sealed_parts() takes, and no other.
    """
    return {name: sealed[name] for name in ("v", *SEALS[sealed["v"]])}


def sealed_digest(sealed: dict) -> str:
    """Returns:
        The sha256 of its SEALS fields joined by dots ("epk.iv.ct" for v1,
        "epk.kct.iv.ct" for v2) of a sealed secret as lower case hex: what
        the passkey signs for a sealed token or password, so the signature
        binds the ciphertext and the hub learns nothing it could test a
        guessed secret against.
    """
    return hashlib.sha256(".".join(sealed[name] for name in SEALS[sealed["v"]]).encode("ascii")).hexdigest()


def sealed_problem(sealed: object) -> str | None:
    try:
        sealed_parts(sealed)
    except signing.Refused as error:
        return str(error)
    return None


class HostKey(NamedTuple):
    """Args:
        sign: the private P-256 key the host client signs requests with.
        seal: the private P-256 key v1 sealed secrets open with.
        kem: the hostkem.KemKey v2 sealed secrets open with, None for a host
            client without one.
    """

    sign: object
    seal: object
    kem: object


def need_library() -> None:
    if serialization is None:
        raise OSError(NO_LIBRARY)


def spki_of(private: object) -> str:
    return signing.b64encode(private.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))


def public_of(key: HostKey) -> dict:
    """Returns:
        {"sign", "seal"}: the public signing key and the sealing key this
        host client offers, the public form of its KemKey when it holds one.
    """
    return {"sign": spki_of(key.sign), "seal": hostkem.public_of(key.kem) if key.kem is not None else spki_of(key.seal)}


def pairing_problem(key: HostKey, host: object) -> str | None:
    """Args:
        host: the hub's /api/host view, {"paired", "fingerprint", ...}.

    Returns:
        None when the hub holds the pairing of public_of(key); V1_AFTER_V2
        when it holds the v1 pairing of a key that holds a KemKey now;
        UNPAIRED otherwise.
    """
    named = host.get("fingerprint") if isinstance(host, dict) and host.get("paired") is True else None
    public = public_of(key)
    if named == fingerprint(public["sign"], public["seal"]):
        return None
    return V1_AFTER_V2 if key.kem is not None and named == fingerprint(public["sign"], spki_of(key.seal)) else UNPAIRED


def generated() -> HostKey:
    """Returns:
        Fresh P-256 keys without a KemKey; with_kem() adds one.
    """
    need_library()
    return HostKey(ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1()), None)


def with_kem(key: HostKey) -> HostKey:
    """Returns:
        key with a fresh KemKey beside its P-256 keys; OSError when this
        python-cryptography makes no ML-KEM-768 key.
    """
    return key._replace(kem=hostkem.generated())


def exported(key: HostKey) -> str:
    def pem(private: object) -> str:
        return private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode("ascii")

    return json.dumps({"sign": pem(key.sign), "seal": pem(key.seal), **(hostkem.exported(key.kem) if key.kem is not None else {})})


def paired(raw: object) -> HostKey | None:
    """Args:
        raw: the parsed Secret Service entry.

    Returns:
        Its P-256 keys without its KemKey, None for a malformed one.
    """
    try:
        keys = [serialization.load_pem_private_key(raw[name].encode("ascii"), None) for name in ("sign", "seal")]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return HostKey(*keys, None) if all(isinstance(key, ec.EllipticCurvePrivateKey) and isinstance(key.curve, ec.SECP256R1) for key in keys) else None


def imported(text: str) -> HostKey | None:
    """Returns:
        The key pair exported() wrote, None for a malformed one; OSError for
        one whose KemKey this python-cryptography cannot load.
    """
    try:
        raw = json.loads(text)
        key = paired(raw)
        return None if key is None else key._replace(kem=hostkem.imported(raw))
    except (ValueError, TypeError, AttributeError):
        return None


def entry(secret_tool: str) -> str:
    """Returns:
        The text the Secret Service holds for the host client, "" for none.
    """
    need_library()
    done = subprocess.run([secret_tool, "lookup", *KEYRING], capture_output=True, text=True, timeout=SECRET_SECONDS, check=False)
    return done.stdout.strip() if done.returncode == 0 else ""


def looked_up(secret_tool: str) -> HostKey | None:
    """Returns:
        The host client's key pair from the Secret Service, None when none
        is stored; nothing is made here.
    """
    text = entry(secret_tool)
    return imported(text) if text else None


def signer(secret_tool: str) -> HostKey | None:
    """Returns:
        looked_up() without its KemKey, for a program that only signs its
        calls: it works with a python-cryptography without ML-KEM-768 too.
    """
    try:
        return paired(json.loads(entry(secret_tool)))
    except ValueError:
        return None


def kept(secret_tool: str, key: HostKey) -> HostKey:
    """Returns:
        key, once stored in the Secret Service on stdin; the private keys
        reach no file, argv, log line or request.
    """
    stored = subprocess.run([secret_tool, "store", f"--label={KEYRING_LABEL}", *KEYRING], input=exported(key), capture_output=True, text=True, timeout=SECRET_SECONDS, check=False)
    if stored.returncode != 0:
        raise OSError(f"secret-tool store failed with {stored.returncode}")
    return key


def loaded(secret_tool: str) -> HostKey:
    """Returns:
        The host client's key pair from the Secret Service as stored, so a
        v1 key keeps its v1 pairing; when none is stored, fresh P-256 keys
        with a KemKey, kept(); OSError when this python-cryptography makes
        no ML-KEM-768 key for it.
    """
    found = looked_up(secret_tool)
    return found if found is not None else kept(secret_tool, with_kem(generated()))


def renewed(secret_tool: str) -> HostKey:
    """Returns:
        loaded(), with a fresh KemKey kept() beside a key that holds none
        when this python-cryptography makes ML-KEM-768 keys: the key a new
        pairing offers, after which the host client takes v2 only.
    """
    key = loaded(secret_tool)
    return kept(secret_tool, with_kem(key)) if key.kem is None and hostkem.offered() else key


def signed_headers(key: HostKey, method: str, path: str, body: bytes, now: float) -> dict:
    stamp, nonce = str(int(now)), secrets.token_urlsafe(16)
    signature = key.sign.sign(request_data(method, path, stamp, nonce, body), ec.ECDSA(hashes.SHA256()))
    return {GUARD: "1", TIME_HEADER: stamp, NONCE_HEADER: nonce, SIGNATURE_HEADER: signing.b64encode(signature)}


def pair_offer(key: HostKey) -> tuple[str, dict]:
    """Returns:
        (a fresh pair_code() to print, the offer body: the public keys, a
        random salt and the code_commitment(), never the code itself).
    """
    code, salt, public = pair_code(), secrets.token_urlsafe(16), public_of(key)
    return code, {**public, "salt": salt, "commit": code_commitment(code, public["sign"], salt)}


def signed_request(base: str, key: HostKey, method: str, path: str, payload: object, now: float) -> urllib.request.Request:
    """Args:
        payload: the JSON body, None for a GET.

    Returns:
        The request with the guard header and this key's signature over
        request_data(); the hub refuses it after WINDOW seconds or a second
        time.
    """
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    headers = {**signed_headers(key, method, path, body, now), **({} if payload is None else {"Content-Type": "application/json"})}
    return urllib.request.Request(f"{base}{path}", data=None if payload is None else body, headers=headers, method=method)


def opened(key: HostKey, sealed: object, purpose: str) -> str:
    """Args:
        sealed: what the page sealed to this host client's sealing key.
        purpose: the additional data the page bound the secret to; a secret
            sealed for another purpose does not open.

    Returns:
        The secret; signing.Refused when it is malformed, sealed to another
        key or for another purpose, a v2 seal reaches a host client without
        a KemKey, or a v1 seal one with a KemKey (V1_AFTER_V2).
    """
    need_library()
    version, kem, iv, ct = sealed_parts(sealed)
    if version == 1 and key.kem is not None:
        raise signing.Refused(V1_AFTER_V2)
    if version == hostkem.VERSION:
        secret = hostkem.derived(key.kem, *kem)
    else:
        shared = key.seal.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), kem[0]))
        secret = HKDF(algorithm=hashes.SHA256(), length=32, salt=kem[0], info=SEAL_INFO).derive(shared)
    try:
        return AESGCM(secret).decrypt(iv, ct, purpose.encode("utf-8")).decode("utf-8")
    except (InvalidTag, UnicodeDecodeError):
        raise signing.Refused("the sealed secret does not open with this host client's key for this purpose") from None
