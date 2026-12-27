from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import urllib.parse

from .errors import ToolError
from .signed import passkey, signing

ALGORITHMS = {"RS256": -257, "ES256": -7}
DEFAULTS = {"issuer": "", "client_id": "", "scopes": ["openid"]}
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
ISSUER = re.compile(r"(?P<origin>https://[a-z0-9.-]{1,253}(?::[1-9][0-9]{0,4})?|http://(?:127\.0\.0\.1|localhost):[1-9][0-9]{0,4})(?P<path>(?:/[A-Za-z0-9._~%!$&'()*+,;=:@-]+){0,16})")
CLIENT_ID = re.compile(r"[A-Za-z0-9._~-]{1,200}")
SCOPE = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]{1,64}")
SCOPES_LIMIT = 10
SUBJECT = re.compile(r"[\x21-\x7e]{1,255}")
CODE = re.compile(r"[\x21-\x7e]{8,2048}")
KID = re.compile(r"[\x21-\x7e]{1,200}")
JWT = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
LEEWAY = 60
TOKEN_AGE = 600
KEYS_LIMIT = 32
ENDPOINTS = ("authorization_endpoint", "token_endpoint", "jwks_uri")


class Refused(Exception):
    """Args:
        reason: why the login stops, for the refusal page and the audit
            row; never a token, a code or a verifier.
    """


def sso_setting(raw: object) -> dict:
    """Args:
        raw: {"issuer", "client_id", "scopes"} of requirement 228: issuer the
            OIDC issuer URL (an https URL, or an http URL on 127.0.0.1 or
            localhost, which only a hub built with sso_loopback dials),
            client_id the public client's id, both "" while SSO is off and
            set together; scopes distinct scope names, openid among them.

    Returns:
        The checked section; it holds no secret, since the client is public
        and PKCE binds the code to this hub.
    """
    if not isinstance(raw, dict) or set(raw) != set(DEFAULTS):
        raise ToolError(f"sso must hold exactly {', '.join(DEFAULTS)}")
    issuer, client_id, scopes = raw["issuer"], raw["client_id"], raw["scopes"]
    if not isinstance(issuer, str) or (issuer and not ISSUER.fullmatch(issuer)):
        raise ToolError("sso.issuer must be an https URL without query, fragment or trailing slash, or empty")
    if not isinstance(client_id, str) or (client_id and not CLIENT_ID.fullmatch(client_id)):
        raise ToolError("sso.client_id must be 1 to 200 letters, digits or ._~-, or empty")
    if bool(issuer) != bool(client_id):
        raise ToolError("sso.issuer and sso.client_id are set together or both empty")
    if not isinstance(scopes, list) or not 0 < len(scopes) <= SCOPES_LIMIT or len(set(map(str, scopes))) != len(scopes) or not all(isinstance(scope, str) and SCOPE.fullmatch(scope) for scope in scopes) or "openid" not in scopes:
        raise ToolError(f"sso.scopes must list 1 to {SCOPES_LIMIT} distinct scope names, openid among them")
    return {"issuer": issuer, "client_id": client_id, "scopes": list(scopes)}


def identity_of(issuer: str, subject: str) -> str:
    """Returns:
        The value of an sso identity in people.db: the issuer and the
        subject joined by "|", so the same subject at another issuer is
        another identity; no issuer holds "|".
    """
    return f"{issuer}|{subject}"


def sso_identity(value: str) -> bool:
    issuer, joined, subject = value.partition("|")
    return bool(joined) and ISSUER.fullmatch(issuer) is not None and SUBJECT.fullmatch(subject) is not None


def loopback(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS


def origin_of(url: str) -> str:
    found = ISSUER.fullmatch(url)
    if found is None:
        raise Refused(f"{url[:200]} is no https URL of the issuer's shape")
    return found["origin"]


def discovered(raw: object, issuer: str) -> dict:
    """Args:
        raw: the issuer's /.well-known/openid-configuration document.
        issuer: the configured issuer.

    Returns:
        The authorization, token and JWKS endpoints; each must lie at the
        issuer's own origin, the document must name exactly the configured
        issuer and, when it lists PKCE methods, offer S256.
    """
    if not isinstance(raw, dict) or raw.get("issuer") != issuer:
        raise Refused("the discovery document names another issuer")
    origin = origin_of(issuer)
    found = {}
    for name in ENDPOINTS:
        value = raw.get(name)
        if not isinstance(value, str) or not ISSUER.fullmatch(value.split("?", 1)[0]) or origin_of(value.split("?", 1)[0]) != origin:
            raise Refused(f"the discovery document's {name} does not lie at the issuer's origin")
        found[name] = value
    methods = raw.get("code_challenge_methods_supported")
    if methods is not None and (not isinstance(methods, list) or "S256" not in methods):
        raise Refused("the issuer does not offer PKCE S256")
    return found


def b64(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except ValueError as error:
        raise Refused("the ID token holds no base64url part") from error


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def authorize_url(endpoint: str, client_id: str, redirect: str, scopes: list[str], state: str, nonce: str, verifier: str) -> str:
    query = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "scope": " ".join(scopes), "state": state, "nonce": nonce,
             "code_challenge": pkce_challenge(verifier), "code_challenge_method": "S256"}
    joiner = "&" if "?" in endpoint else "?"
    return f"{endpoint}{joiner}{urllib.parse.urlencode(query)}"


def token_form(code: str, redirect: str, client_id: str, verifier: str) -> bytes:
    return urllib.parse.urlencode({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect, "client_id": client_id, "code_verifier": verifier}).encode("ascii")


def jwk_key(jwk: object) -> tuple[str, int, bytes] | None:
    """Returns:
        (kid, COSE algorithm, DER public key) of one signing key of the
        issuer's JWKS: RS256 of at least passkey.RSA_MIN_BITS bits or ES256
        on P-256; None for any other key, an encryption key included.
    """
    if not isinstance(jwk, dict) or not isinstance(jwk.get("kid"), str) or not KID.fullmatch(jwk["kid"]) or jwk.get("use", "sig") != "sig":
        return None
    try:
        if jwk.get("kty") == "RSA" and jwk.get("alg", "RS256") == "RS256" and isinstance(jwk.get("n"), str) and isinstance(jwk.get("e"), str):
            public = passkey.der(0x30, passkey.der_integer(b64(jwk["n"])) + passkey.der_integer(b64(jwk["e"])))
            spki = passkey.der(0x30, passkey.RSA_IDENTIFIER + passkey.der(0x03, b"\x00" + public))
            return (jwk["kid"], ALGORITHMS["RS256"], spki) if passkey.rsa_bits(spki) >= passkey.RSA_MIN_BITS else None
        if jwk.get("kty") == "EC" and jwk.get("crv") == "P-256" and jwk.get("alg", "ES256") == "ES256" and isinstance(jwk.get("x"), str) and isinstance(jwk.get("y"), str):
            point = passkey.p256_point(b64(jwk["x"]), b64(jwk["y"]))
            return (jwk["kid"], ALGORITHMS["ES256"], passkey.EC_PREFIX + point) if point else None
    except (Refused, signing.Refused):
        return None
    return None


def keyset(raw: object) -> dict[str, tuple[int, bytes]]:
    keys = raw.get("keys") if isinstance(raw, dict) else None
    if not isinstance(keys, list):
        raise Refused("the issuer's JWKS holds no keys list")
    found = {}
    for entry in keys[:KEYS_LIMIT]:
        key = jwk_key(entry)
        if key is not None:
            found[key[0]] = (key[1], key[2])
    return found


def es256_der(raw: bytes) -> bytes:
    if len(raw) != 64:
        raise Refused("the ES256 signature is not 64 bytes")
    return passkey.der(0x30, passkey.der_integer(raw[:32]) + passkey.der_integer(raw[32:]))


def token_header(token: object) -> dict:
    if not isinstance(token, str) or not JWT.fullmatch(token):
        raise Refused("the ID token is no signed JWT")
    try:
        header = json.loads(b64(token.split(".", 1)[0]))
    except (ValueError, RecursionError) as error:
        raise Refused("the ID token's header is no JSON") from error
    if not isinstance(header, dict) or header.get("alg") not in ALGORITHMS or not isinstance(header.get("kid"), str) or "crit" in header:
        raise Refused(f"the ID token must be signed with one of {', '.join(ALGORITHMS)} and name its key")
    return header


def signed_claims(token: str, keys: dict[str, tuple[int, bytes]]) -> dict:
    """Args:
        token: the ID token; token_header() accepted it.
        keys: keyset() of the issuer.

    Returns:
        The claims once a key of the JWKS, of the algorithm the header
        names, signed the token; KeyError for a kid the keys do not hold,
        so the caller fetches the JWKS again once.
    """
    header = token_header(token)
    alg, spki = keys[header["kid"]]
    if ALGORITHMS[header["alg"]] != alg:
        raise Refused("the ID token's algorithm is not its key's")
    head, body, signature = token.split(".")
    raw = b64(signature)
    if not passkey.verify_signature(alg, spki, f"{head}.{body}".encode("ascii"), es256_der(raw) if alg == ALGORITHMS["ES256"] else raw):
        raise Refused("the ID token's signature does not verify")
    try:
        claims = json.loads(b64(body))
    except (ValueError, RecursionError) as error:
        raise Refused("the ID token's claims are no JSON") from error
    if not isinstance(claims, dict):
        raise Refused("the ID token's claims are no object")
    return claims


def number(claims: dict, name: str) -> float:
    value = claims.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise Refused(f"the ID token carries no {name}")
    return float(value)


def checked_claims(claims: dict, issuer: str, client_id: str, nonce: str, now: float) -> str:
    """Returns:
        The subject once iss is the issuer, aud names the client (azp too
        when aud names more), exp lies ahead, iat lies within TOKEN_AGE
        seconds before now, both with LEEWAY, and nonce is the login's.
    """
    if claims.get("iss") != issuer:
        raise Refused("the ID token's issuer is not the configured one")
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else audience if isinstance(audience, list) else []
    if client_id not in audiences or (len(audiences) > 1 and claims.get("azp") != client_id):
        raise Refused("the ID token is not meant for this hub's client")
    if number(claims, "exp") <= now - LEEWAY:
        raise Refused("the ID token expired")
    issued = number(claims, "iat")
    if issued > now + LEEWAY or issued < now - TOKEN_AGE - LEEWAY:
        raise Refused("the ID token was not issued just now")
    told = claims.get("nonce")
    if not isinstance(told, str) or not hmac.compare_digest(told.encode(), nonce.encode()):
        raise Refused("the ID token's nonce is not this login's")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not SUBJECT.fullmatch(subject):
        raise Refused("the ID token names no subject")
    return subject
