from __future__ import annotations

import hmac
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

from . import oidc
from .signed import passkey

SECONDS = 10.0
LIMIT = 1 << 16
CHUNK = 1 << 13
LEEWAY = 60
ACCESS_SECONDS = 300
DEVICE_SECONDS = 1800
INTERVAL_LIMIT = 60
POLL_DEFAULT = 5
SLOW_DOWN = 5
PROVIDER_SECONDS = 3600
REFETCH_SECONDS = 60
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TYPE = "urn:ietf:params:oauth:token-type:access_token"
ENDPOINTS = ("device_authorization_endpoint", "token_endpoint", "jwks_uri", "revocation_endpoint")
POLL_STATES = {"authorization_pending": "pending", "slow_down": "slow_down", "expired_token": "expired", "access_denied": "denied"}
ENDED_STATUS = (200, 204, 404)
USER_CODE = re.compile(r"[A-Za-z0-9-]{4,32}")
OPAQUE = re.compile(r"[\x21-\x7e]{8,8192}")
ERROR_CODE = re.compile(r"[a-z_]{1,64}")
SESSION = re.compile(r"[A-Za-z0-9._:-]{1,128}")
Send = Callable[[str, str, bytes | None, dict[str, str]], tuple[int, bytes]]


class Refused(Exception):
    """Args:
        reason: why an answer of the issuer or a token was refused; names a
            field, a status or an OAuth error code, never a token or a code.
    """


class Ended(Refused):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)


def where(url: str) -> str:
    return url.split("?", 1)[0][:200]


def drained(response: object, deadline: float) -> bytes:
    chunks, size = [], 0
    while chunk := response.read(CHUNK):
        size += len(chunk)
        if size > LIMIT:
            raise Refused(f"the issuer answered more than {LIMIT} bytes")
        if time.monotonic() > deadline:
            raise Refused(f"the issuer took longer than {SECONDS:g} seconds")
        chunks.append(chunk)
    return b"".join(chunks)


def http_send(method: str, url: str, body: bytes | None, headers: dict[str, str]) -> tuple[int, bytes]:
    """Args:
        method: GET, POST or DELETE.
        url: an https URL at the issuer's origin; no proxy and no redirect.
        body: the form, None for none.
        headers: the request headers.

    Returns:
        (status, body) of the answer, at most LIMIT bytes within SECONDS.

    Raises:
        Refused naming the URL without its query and the failure's type only.
    """
    deadline = time.monotonic() + SECONDS
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with OPENER.open(request, timeout=SECONDS) as response:
            return response.status, drained(response, deadline)
    except urllib.error.HTTPError as error:
        if error.fp is None:
            return error.code, b""
        with error:
            return error.code, drained(error, deadline)
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise Refused(f"the issuer at {where(url)} could not be reached: {type(error).__name__}") from None


def https_url(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.startswith("https://") or oidc.ISSUER.fullmatch(value) is None:
        raise Refused(f"{name} must be an https URL without query, fragment or trailing slash")
    return value


def at_origin(value: object, origin: str, name: str) -> str:
    """Returns:
        value once it is an https URL, a query allowed, at origin.
    """
    base = value.split("?", 1)[0] if isinstance(value, str) else None
    if base is None or not base.startswith("https://") or oidc.ISSUER.fullmatch(base) is None or oidc.origin_of(base) != origin:
        raise Refused(f"the issuer's {name} does not lie at the issuer's origin")
    return value


def answer_of(status: int, raw: bytes, what: str) -> dict:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise Refused(f"the issuer's {what} answer is no JSON (HTTP {status})") from None
    if not isinstance(data, dict):
        raise Refused(f"the issuer's {what} answer is no object (HTTP {status})")
    return data


def error_of(data: dict) -> str:
    code = data.get("error")
    return code if isinstance(code, str) and ERROR_CODE.fullmatch(code) else "no error code"


def whole(data: dict, name: str, low: int, high: int) -> int:
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise Refused(f"the issuer's {name} is no whole number from {low} to {high}")
    return value


def audiences_of(claims: dict) -> list[str]:
    audience = claims.get("aud")
    return [audience] if isinstance(audience, str) else [entry for entry in audience if isinstance(entry, str)] if isinstance(audience, list) else []


def header_of(token: object) -> dict:
    if not isinstance(token, str) or not oidc.JWT.fullmatch(token):
        raise Refused("the token is no signed JWT")
    try:
        header = json.loads(oidc.b64(token.split(".", 1)[0]))
    except (ValueError, RecursionError, oidc.Refused):
        raise Refused("the token's header is no JSON") from None
    if not isinstance(header, dict) or header.get("alg") not in oidc.ALGORITHMS or not isinstance(header.get("kid"), str) or "crit" in header:
        raise Refused(f"the token must be signed with one of {', '.join(oidc.ALGORITHMS)} and name its key")
    return header


@dataclass
class Issuer:
    """Args:
        url: the issuer, an https URL.
        client_id: the public client the agents enrol under.
        send: one HTTP exchange, (method, url, body, headers) to (status,
            body); http_send outside tests.
        clock: the time in epoch seconds.
        lock: guards provider.
        provider: the endpoints, the keys and when they expire; refetched:
            when the keys were last fetched for an unknown kid.
    """

    url: str
    client_id: str
    send: Send
    clock: Callable[[], float]
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    provider: dict = field(default_factory=dict, repr=False)
    refetched: float = 0.0

    def __post_init__(self) -> None:
        https_url(self.url, "the issuer")
        if not isinstance(self.client_id, str) or not oidc.CLIENT_ID.fullmatch(self.client_id):
            raise Refused("the client id must be 1 to 200 letters, digits or ._~-")

    def call(self, method: str, url: str, form: dict | None, what: str) -> tuple[int, dict]:
        body = None if form is None else urllib.parse.urlencode(form).encode("ascii")
        sent = {"Accept": "application/json", **({"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {})}
        status, raw = self.send(method, url, body, sent)
        return status, answer_of(status, raw, what) if raw else {}

    def fetched(self, url: str, what: str) -> dict:
        status, data = self.call("GET", url, None, what)
        if status != 200:
            raise Refused(f"the issuer's {what} answered HTTP {status}")
        return data

    def endpoints(self) -> dict[str, str]:
        """Returns:
            The device authorization, token, JWKS and revocation endpoints of
            the discovery document, which must name exactly this issuer and
            put each endpoint at its origin; cached PROVIDER_SECONDS.
        """
        now = self.clock()
        with self.lock:
            if self.provider.get("expires", 0) > now:
                return self.provider["endpoints"]
        raw = self.fetched(f"{self.url}/.well-known/openid-configuration", "discovery")
        if raw.get("issuer") != self.url:
            raise Refused("the discovery document names another issuer")
        origin = oidc.origin_of(self.url)
        endpoints = {name: at_origin(raw.get(name), origin, name) for name in ENDPOINTS}
        with self.lock:
            self.provider = {"endpoints": endpoints, "keys": None, "expires": now + PROVIDER_SECONDS}
        return endpoints

    def keys(self, fresh: bool) -> dict[str, tuple[int, bytes]]:
        """Args:
            fresh: fetch the JWKS again for a kid the cached keys lack, at
                most once per REFETCH_SECONDS.
        """
        jwks = self.endpoints()["jwks_uri"]
        now = self.clock()
        with self.lock:
            cached = self.provider.get("keys")
            again = fresh and now - self.refetched >= REFETCH_SECONDS
            if again:
                self.refetched = now
        if cached is not None and not again:
            return cached
        try:
            keys = oidc.keyset(self.fetched(jwks, "JWKS"))
        except oidc.Refused as refusal:
            raise Refused(str(refusal)) from None
        with self.lock:
            self.provider["keys"] = keys
        return keys

    def claims_of(self, token: object, audience: str | None, party: str) -> dict:
        """Args:
            token: an access token the issuer signed.
            audience: the audience aud must name, None for the agent's own
                access token, which only the issuer takes back.
            party: the client azp must name.

        Returns:
            The claims once a key of the issuer's JWKS of the algorithm the
            header names signed the token (RS256 or ES256 only, the key's
            type deciding), iss is this issuer, azp is party, aud names
            audience, exp lies ahead, iat is no later than now, and the token
            lives at most ACCESS_SECONDS, each with LEEWAY.
        """
        header = header_of(token)
        keys = self.keys(False)
        if header["kid"] not in keys:
            keys = self.keys(True)
        if header["kid"] not in keys:
            raise Refused("the token names a key the issuer does not publish")
        alg, spki = keys[header["kid"]]
        if oidc.ALGORITHMS[header["alg"]] != alg:
            raise Refused("the token's algorithm is not its key's")
        head, body, signature = token.split(".")
        try:
            raw = oidc.b64(signature)
            sealed = oidc.es256_der(raw) if alg == oidc.ALGORITHMS["ES256"] else raw
        except oidc.Refused:
            raise Refused("the token's signature does not decode") from None
        if not passkey.verify_signature(alg, spki, f"{head}.{body}".encode("ascii"), sealed):
            raise Refused("the token's signature does not verify")
        try:
            claims = json.loads(oidc.b64(body))
        except (oidc.Refused, ValueError, RecursionError):
            raise Refused("the token's claims are no JSON") from None
        return self.checked(claims, audience, party)

    def checked(self, claims: object, audience: str | None, party: str) -> dict:
        now = self.clock()
        if not isinstance(claims, dict):
            raise Refused("the token's claims are no object")
        if claims.get("iss") != self.url:
            raise Refused("the token's issuer is not the configured one")
        if claims.get("azp") != party:
            raise Refused(f"the token was not issued to the client {party}")
        if audience is not None and audience not in audiences_of(claims):
            raise Refused(f"the token is not meant for the audience {audience}")
        try:
            expires, issued = (oidc.number(claims, name) for name in ("exp", "iat"))
        except oidc.Refused:
            raise Refused("the token carries no exp or iat") from None
        if expires <= now - LEEWAY:
            raise Refused("the token expired")
        if issued > now + LEEWAY:
            raise Refused("the token was issued in the future")
        if expires - issued > ACCESS_SECONDS:
            raise Refused(f"the token lives longer than {ACCESS_SECONDS} seconds")
        if not isinstance(claims.get("sub"), str) or not oidc.SUBJECT.fullmatch(claims["sub"]):
            raise Refused("the token names no subject")
        return claims

    def tokens(self, data: dict) -> dict:
        """Returns:
            {"access", "refresh", "expires", "claims"} of a token answer whose
            access token claims_of() accepts for this client; the refresh
            token stays opaque.
        """
        if not isinstance(data.get("token_type"), str) or data["token_type"].lower() != "bearer":
            raise Refused("the issuer's token answer is no bearer token")
        refresh = data.get("refresh_token")
        if not isinstance(refresh, str) or not OPAQUE.fullmatch(refresh):
            raise Refused("the issuer's token answer holds no refresh token")
        claims = self.claims_of(data.get("access_token"), None, self.client_id)
        return {"access": data["access_token"], "refresh": refresh, "expires": float(claims["exp"]), "claims": claims}

    def device_start(self, scope: str) -> dict:
        """Returns:
            {"device_code", "user_code", "verification_uri",
            "verification_uri_complete", "expires_in", "interval"} of RFC
            8628 section 3.2, each checked; both URIs at the issuer's origin,
            interval POLL_DEFAULT when the issuer names none.
        """
        status, data = self.call("POST", self.endpoints()["device_authorization_endpoint"], {"client_id": self.client_id, "scope": scope}, "device authorization")
        if status != 200:
            raise Refused(f"the issuer refused the device authorization: {error_of(data)} (HTTP {status})")
        origin = oidc.origin_of(self.url)
        if not isinstance(data.get("device_code"), str) or not OPAQUE.fullmatch(data["device_code"]):
            raise Refused("the issuer's device_code is no opaque code")
        if not isinstance(data.get("user_code"), str) or not USER_CODE.fullmatch(data["user_code"]):
            raise Refused("the issuer's user_code is not 4 to 32 letters, digits or dashes")
        complete = data.get("verification_uri_complete")
        return {"device_code": data["device_code"], "user_code": data["user_code"], "verification_uri": at_origin(data.get("verification_uri"), origin, "verification_uri"),
                "verification_uri_complete": "" if complete is None else at_origin(complete, origin, "verification_uri_complete"),
                "expires_in": whole(data, "expires_in", 1, DEVICE_SECONDS), "interval": whole(data, "interval", 1, INTERVAL_LIMIT) if "interval" in data else POLL_DEFAULT}

    def device_poll(self, device_code: str) -> tuple[str, dict | None]:
        """Returns:
            ("tokens", tokens()) once the device code was approved; else
            ("pending" | "slow_down" | "expired" | "denied", None) for the
            four answers of RFC 8628 section 3.5; Refused for any other.
        """
        form = {"grant_type": DEVICE_GRANT, "device_code": device_code, "client_id": self.client_id}
        status, data = self.call("POST", self.endpoints()["token_endpoint"], form, "device token")
        if status == 200:
            return "tokens", self.tokens(data)
        state = POLL_STATES.get(error_of(data)) if status == 400 else None
        if state is None:
            raise Refused(f"the issuer refused the device code: {error_of(data)} (HTTP {status})")
        return state, None

    def refresh(self, refresh_token: str) -> dict:
        """Returns:
            tokens() with a new refresh token; Ended for invalid_grant (revoked,
            reused or expired) and for an answer that does not rotate it.
        """
        form = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": self.client_id}
        status, data = self.call("POST", self.endpoints()["token_endpoint"], form, "refresh")
        if status == 400 and error_of(data) == "invalid_grant":
            raise Ended("the issuer refused the refresh token: the session was revoked, the token was used twice or it expired")
        if status != 200:
            raise Refused(f"the issuer refused the refresh: {error_of(data)} (HTTP {status})")
        tokens = self.tokens(data)
        if hmac.compare_digest(tokens["refresh"].encode(), refresh_token.encode()):
            raise Ended("the issuer answered the refresh with the same refresh token: rotation is off, so the session ends here")
        return tokens

    def exchanged(self, subject_token: str, audience: str) -> dict:
        """Returns:
            {"token", "expires"} of an RFC 8693 token exchange of the agent's
            access token for audience; the issued token must name audience in
            aud and pass claims_of().
        """
        form = {"grant_type": EXCHANGE_GRANT, "client_id": self.client_id, "subject_token": subject_token, "subject_token_type": ACCESS_TYPE, "requested_token_type": ACCESS_TYPE, "audience": audience}
        status, data = self.call("POST", self.endpoints()["token_endpoint"], form, "token exchange")
        if status != 200:
            raise Refused(f"the issuer refused the token exchange for {audience}: {error_of(data)} (HTTP {status})")
        if data.get("issued_token_type") != ACCESS_TYPE:
            raise Refused("the token exchange issued no access token")
        claims = self.claims_of(data.get("access_token"), audience, self.client_id)
        return {"token": data["access_token"], "expires": float(claims["exp"])}

    def revoke(self, refresh_token: str) -> None:
        form = {"token": refresh_token, "token_type_hint": "refresh_token", "client_id": self.client_id}
        status, _ = self.call("POST", self.endpoints()["revocation_endpoint"], form, "revocation")
        if status != 200:
            raise Refused(f"the issuer did not revoke the refresh token (HTTP {status})")

    def service_token(self, client_id: str, secret: str) -> str:
        """Returns:
            The access token of the client credentials grant of client_id, a
            confidential client whose service account may end agent sessions.
        """
        form = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret}
        status, data = self.call("POST", self.endpoints()["token_endpoint"], form, "client credentials")
        if status != 200:
            raise Refused(f"the issuer refused the client {client_id}: {error_of(data)} (HTTP {status})")
        self.claims_of(data.get("access_token"), None, client_id)
        return data["access_token"]

    def end_session(self, sessions: str, sid: str, bearer: str) -> None:
        """Args:
            sessions: the issuer's admin sessions endpoint, at its origin.
            sid: the session id the agent's tokens carry.
            bearer: service_token().

        Raises:
            Refused unless the issuer ended the offline session or knows it no
            more.
        """
        if not SESSION.fullmatch(sid):
            raise Refused("the session id is not 1 to 128 letters, digits or ._:-")
        url = f"{at_origin(sessions, oidc.origin_of(self.url), 'sessions endpoint')}/{urllib.parse.quote(sid, safe='')}?isOffline=true"
        status, _ = self.send("DELETE", url, None, {"Accept": "application/json", "Authorization": f"Bearer {bearer}"})
        if status not in ENDED_STATUS:
            raise Refused(f"the issuer did not end the session (HTTP {status})")
