from __future__ import annotations

import base64
import json
import secrets
import time
import urllib.parse

from oidc_fake import Signer

ISSUER = "https://sso.test/realms/infinito"
ORIGIN = "https://sso.test"
CLIENT = "agents"
REVOKER = "agents-revoker"
SECRET = "revoker-" + "x" * 18
SESSIONS = f"{ORIGIN}/admin/realms/infinito/sessions"
AUDIENCES = {"hub": "kvb-orchestrator", "broker": "agents-broker", "mcp": "mcp-adapters", "litellm": "litellm"}
USER_CODE = "WDJB-MJHT"
SUBJECT = "5d1c0f3e-agent-wall-e"
EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
ACCESS_TYPE = "urn:ietf:params:oauth:token-type:access_token"


def body_of(token: str) -> dict:
    """Returns:
        The claims of a JWT, unverified: the fake reads what it issued.
    """
    part = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


class Clock:
    """
    Args:
        now: the epoch seconds it starts at.
        steps: callables run one per sleep(), in order.
    """

    def __init__(self) -> None:
        self.now = float(int(time.time()))
        self.slept: list[float] = []
        self.steps: list = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        if self.steps:
            self.steps.pop(0)()
        self.now += seconds


class FakeKeycloak:
    """
    Args:
        user: the identity the next tokens carry: preferred_username, groups,
            realm roles.
        claims, header: replace issued claims or header fields in the next
            tokens, for the negative controls.
        forger: signs the next tokens under the published kid.
        polls: OAuth error codes the next device polls answer before the
            device's own state.
        lifetime: the access token lifetime in seconds.
        rotate: whether a refresh issues a new refresh token.
    """

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.signers = [Signer("k1")]
        self.user = {"preferred_username": "agent-wall-e", "groups": ["agents"], "roles": ["mcp-read", "mcp-write"]}
        self.claims: dict = {}
        self.header: dict = {}
        self.forger: Signer | None = None
        self.polls: list[str] = []
        self.lifetime = 300
        self.rotate = True
        self.interval = 5
        self.expires_in = 600
        self.discovery_patch: dict = {}
        self.devices: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.refreshes: dict[str, str] = {}
        self.services: set[str] = set()
        self.ended: list[str] = []
        self.presented: list[str] = []
        self.calls: list[tuple[str, str]] = []

    def approve(self, user_code: str = USER_CODE) -> None:
        for device in self.devices.values():
            if device["user_code"] == user_code:
                device["state"] = "approved"

    def deny(self, user_code: str = USER_CODE) -> None:
        for device in self.devices.values():
            if device["user_code"] == user_code:
                device["state"] = "denied"

    def live(self, sid: str) -> bool:
        return self.sessions.get(sid, {}).get("live", False)

    def token(self, claims: dict) -> str:
        now = int(self.clock())
        signer = self.signers[0]
        full = {"iss": ISSUER, "azp": CLIENT, "iat": now, "exp": now + self.lifetime, "typ": "Bearer", **claims, **self.claims}
        return (self.forger or signer).token({"alg": "RS256", "typ": "JWT", "kid": signer.kid, **self.header}, full)

    def access(self, sid: str, audience: object) -> str:
        user = self.sessions[sid]["user"]
        return self.token({"sub": SUBJECT, "sid": sid, "aud": audience, "preferred_username": user["preferred_username"], "groups": user["groups"], "realm_access": {"roles": [*user["roles"], "offline_access"]}})

    def issued(self, sid: str) -> dict:
        refresh = secrets.token_urlsafe(32)
        self.sessions[sid]["refresh"] = refresh
        self.refreshes[refresh] = sid
        return {"access_token": self.access(sid, "account"), "refresh_token": refresh, "token_type": "Bearer", "expires_in": self.lifetime}

    def discovery(self) -> dict:
        return {"issuer": ISSUER, "device_authorization_endpoint": f"{ISSUER}/protocol/openid-connect/auth/device", "token_endpoint": f"{ISSUER}/protocol/openid-connect/token",
                "jwks_uri": f"{ISSUER}/protocol/openid-connect/certs", "revocation_endpoint": f"{ISSUER}/protocol/openid-connect/revoke", **self.discovery_patch}

    def send(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> tuple[int, bytes]:
        parts = urllib.parse.urlsplit(url)
        form = dict(urllib.parse.parse_qsl(body.decode("ascii"))) if body else {}
        self.calls.append((method, parts.path))
        if method == "DELETE" and parts.path.startswith(urllib.parse.urlsplit(SESSIONS).path + "/"):
            return self.end(parts, headers)
        found = {
            ("GET", "/realms/infinito/.well-known/openid-configuration"): lambda: (200, self.discovery()),
            ("GET", "/realms/infinito/protocol/openid-connect/certs"): lambda: (200, {"keys": [signer.jwk() for signer in self.signers]}),
            ("POST", "/realms/infinito/protocol/openid-connect/auth/device"): lambda: self.device(form),
            ("POST", "/realms/infinito/protocol/openid-connect/token"): lambda: self.grant(form),
            ("POST", "/realms/infinito/protocol/openid-connect/revoke"): lambda: self.revoke(form),
        }.get((method, parts.path))
        status, payload = found() if found else (404, {"error": "not_found"})
        return status, json.dumps(payload).encode() if payload is not None else b""

    def device(self, form: dict) -> tuple[int, dict]:
        if form.get("client_id") != CLIENT or "offline_access" not in form.get("scope", "").split():
            return 400, {"error": "invalid_client"}
        code = secrets.token_urlsafe(32)
        self.devices[code] = {"user_code": USER_CODE, "state": "pending", "expires": self.clock() + self.expires_in}
        return 200, {"device_code": code, "user_code": USER_CODE, "verification_uri": f"{ISSUER}/device", "verification_uri_complete": f"{ISSUER}/device?user_code={USER_CODE}",
                     "expires_in": self.expires_in, "interval": self.interval}

    def grant(self, form: dict) -> tuple[int, dict]:
        kind = form.get("grant_type")
        if kind == "client_credentials":
            if (form.get("client_id"), form.get("client_secret")) != (REVOKER, SECRET):
                return 401, {"error": "invalid_client"}
            token = self.token({"sub": "service-account-agents-revoker", "azp": REVOKER, "aud": "realm-management"})
            self.services.add(token)
            return 200, {"access_token": token, "token_type": "Bearer", "expires_in": self.lifetime}
        if form.get("client_id") != CLIENT:
            return 401, {"error": "invalid_client"}
        if kind == DEVICE_GRANT:
            return self.poll(form.get("device_code", ""))
        if kind == "refresh_token":
            return self.refresh(form.get("refresh_token", ""))
        if kind == EXCHANGE_GRANT:
            return self.exchange(form)
        return 400, {"error": "unsupported_grant_type"}

    def poll(self, code: str) -> tuple[int, dict]:
        if self.polls:
            return 400, {"error": self.polls.pop(0)}
        device = self.devices.get(code)
        if device is None or device["expires"] <= self.clock():
            return 400, {"error": "expired_token"}
        if device["state"] != "approved":
            return 400, {"error": {"pending": "authorization_pending", "denied": "access_denied"}[device["state"]]}
        del self.devices[code]
        sid = secrets.token_hex(8)
        self.sessions[sid] = {"live": True, "user": dict(self.user), "refresh": ""}
        return 200, self.issued(sid)

    def refresh(self, token: str) -> tuple[int, dict]:
        self.presented.append(token)
        sid = self.refreshes.get(token)
        if sid is None or not self.live(sid):
            return 400, {"error": "invalid_grant"}
        if self.sessions[sid]["refresh"] != token:
            self.sessions[sid]["live"] = False
            return 400, {"error": "invalid_grant"}
        if not self.rotate:
            return 200, {"access_token": self.access(sid, "account"), "refresh_token": token, "token_type": "Bearer", "expires_in": self.lifetime}
        return 200, self.issued(sid)

    def exchange(self, form: dict) -> tuple[int, dict]:
        try:
            claims = body_of(form.get("subject_token", ""))
        except (ValueError, IndexError):
            return 400, {"error": "invalid_token"}
        sid = claims.get("sid", "")
        if not self.live(sid) or form.get("subject_token_type") != ACCESS_TYPE or form.get("audience") not in AUDIENCES.values():
            return 400, {"error": "invalid_request"}
        return 200, {"access_token": self.access(sid, [form["audience"]]), "issued_token_type": ACCESS_TYPE, "token_type": "Bearer", "expires_in": self.lifetime}

    def revoke(self, form: dict) -> tuple[int, dict | None]:
        sid = self.refreshes.get(form.get("token", ""))
        if sid is not None and form.get("client_id") == CLIENT:
            self.sessions[sid]["live"] = False
        return 200, None

    def end(self, parts: urllib.parse.SplitResult, headers: dict[str, str]) -> tuple[int, bytes]:
        bearer = headers.get("Authorization", "").removeprefix("Bearer ")
        if bearer not in self.services:
            return 401, b""
        sid = urllib.parse.unquote(parts.path.rsplit("/", 1)[1])
        if sid not in self.sessions or urllib.parse.parse_qs(parts.query).get("isOffline") != ["true"]:
            return 404, b""
        self.sessions[sid]["live"] = False
        self.ended.append(sid)
        return 204, b""
