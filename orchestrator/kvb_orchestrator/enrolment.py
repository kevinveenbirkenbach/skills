from __future__ import annotations

import json
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

from . import issuer as issuing
from . import oidc
from .errors import ToolError, Unavailable, Unsigned
from .fields import decode, expect
from .keys import bearer as bearer_shaped
from .keys import key_from
from .records import read_json, write_atomic

ROUTE = re.compile(r"/api/agent-login/(?P<verb>start|announce|enrolled|list|sign|approve|deny|revoke)")
AGENT_VERBS = ("start", "announce", "enrolled")
AGENT_ONLY = "forbidden: an agent calls with the X-Kvb-Orchestrator header and no origin only"
PAGE_ONLY = "forbidden: same-origin POST with the X-Kvb-Orchestrator header only"
CONFIG_FILE = "agent-login.json"
RECORDS_FILE = "agent-enrolments.json"
CONFIG_KEYS = ("issuer", "client_id", "audiences", "revoke")
REVOKE_KEYS = ("client_id", "key_file", "sessions")
SERVICES = ("hub", "broker", "mcp", "litellm")
ANNOUNCE_KEYS = ("name", "user_code", "verification_uri", "verification_uri_complete", "expires_in")
AUDIENCES_LIMIT = 16
SERVICE = re.compile(r"[a-z][a-z0-9-]{0,31}")
AUDIENCE = re.compile(r"[A-Za-z0-9._~:/-]{1,200}")
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
ID = re.compile(r"[0-9a-f]{16}")
BEARER = re.compile(r"Bearer ([A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)")
ROLES = ("mcp-read", "mcp-write", "mcp-admin")
ROLE_PREFIX = "mcp-"
GROUP = "agents"
USER = "agent-{0}"
SCOPE = "openid offline_access"
ENROL_KIND = "agent-enrol"
PENDING_LIMIT = 8
RECORDS_LIMIT = 64
KEY_OWNER = "agent revoke client"
SETTLED = "this enrolment is unknown, expired or settled: let the agent enrol again"
AUDIT = {verb: f"agent.{verb}" for verb in ("announce", "approve", "deny", "enrolled", "refused", "revoke")}


def unconfigured(path: Path, what: str) -> Unavailable:
    return Unavailable(f"agent login is not configured: {path} {what}")


def login_setting(raw: object, path: Path) -> dict:
    """Args:
        raw: agent-login.json: {"issuer", "client_id", "audiences":
            {service: audience} naming at least SERVICES, "revoke":
            {"client_id", "key_file", "sessions"}}; no key has a default.
        path: where the file lies, named in every refusal.

    Returns:
        The checked setting.

    Raises:
        Unavailable naming the file and every missing key, or the first
        malformed one.
    """
    if not isinstance(raw, dict):
        raise unconfigured(path, f"is missing or no JSON object: write it with {', '.join(CONFIG_KEYS)}")
    for keys, held, prefix in ((CONFIG_KEYS, raw, ""), (REVOKE_KEYS, raw.get("revoke"), "revoke"), (SERVICES, raw.get("audiences"), "audiences")):
        if not isinstance(held, dict):
            raise unconfigured(path, f"names no {prefix} object")
        missing = [f"{prefix}.{key}" if prefix else key for key in keys if key not in held]
        if missing:
            raise unconfigured(path, f"names no {', '.join(missing)}")
    unknown = sorted(set(raw) - set(CONFIG_KEYS)) + sorted(f"revoke.{key}" for key in set(raw["revoke"]) - set(REVOKE_KEYS))
    if unknown:
        raise unconfigured(path, f"holds unknown keys {', '.join(map(str, unknown))}")
    revoke, audiences = raw["revoke"], raw["audiences"]
    try:
        issuing.https_url(raw["issuer"], "issuer")
        issuing.at_origin(revoke["sessions"], oidc.origin_of(raw["issuer"]), "revoke.sessions")
    except issuing.Refused as refusal:
        raise unconfigured(path, f"is malformed: {refusal}") from None
    for name, value in (("client_id", raw["client_id"]), ("revoke.client_id", revoke["client_id"])):
        if not isinstance(value, str) or not oidc.CLIENT_ID.fullmatch(value):
            raise unconfigured(path, f"{name} must be 1 to 200 letters, digits or ._~-")
    if not isinstance(revoke["key_file"], str) or not revoke["key_file"].startswith("/"):
        raise unconfigured(path, "revoke.key_file must be an absolute path")
    if len(audiences) > AUDIENCES_LIMIT or not all(isinstance(key, str) and SERVICE.fullmatch(key) and isinstance(value, str) and AUDIENCE.fullmatch(value) for key, value in audiences.items()):
        raise unconfigured(path, f"audiences must map at most {AUDIENCES_LIMIT} service names to audiences")
    return {"issuer": raw["issuer"], "client_id": raw["client_id"], "audiences": dict(audiences), "revoke": dict(revoke)}


def named(value: object) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ToolError("name must be 1 to 40 lower-case letters, digits or inner dashes")
    return value


def picked(value: object) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(role, str) and role in ROLES for role in value) or len(set(value)) != len(value):
        raise ToolError(f"roles must tick at least one of {', '.join(ROLES)}, each once")
    return sorted(value)


def enrol_item(entry: dict, roles: list[str]) -> dict:
    """Returns:
        What the operator's passkey signs to approve an enrolment: the
        agent's name and user code, the roles it may hold and the issuer and
        client it enrols at, as the account popup shows them.
    """
    return {"kind": ENROL_KIND, "id": entry["id"], "name": entry["name"], "user_code": entry["user_code"], "roles": roles, "issuer": entry["issuer"], "client_id": entry["client_id"]}


def identity_problem(claims: dict, entry: dict) -> str:
    """Returns:
        Why the token is not the service user the operator approved, "" when
        it is: preferred_username agent-<name>, member of GROUP, holding
        exactly the ticked mcp-* realm roles, naming its session, issued
        after the approval.
    """
    if claims.get("preferred_username") != USER.format(entry["name"]):
        return f"the token names {json.dumps(claims.get('preferred_username'))[:80]}, not the service user {USER.format(entry['name'])}"
    groups = claims.get("groups")
    if not isinstance(groups, list) or GROUP not in groups:
        return f"the service user is not in the group {GROUP}"
    access = claims.get("realm_access")
    held = access.get("roles") if isinstance(access, dict) else None
    if not isinstance(held, list):
        return "the token lists no realm roles"
    capability = sorted({role for role in held if isinstance(role, str) and role.startswith(ROLE_PREFIX)})
    if capability != entry["roles"]:
        return f"the token holds the roles {', '.join(capability) or 'none'}, the operator ticked {', '.join(entry['roles'])}"
    if not isinstance(claims.get("sid"), str) or not issuing.SESSION.fullmatch(claims["sid"]):
        return "the token names no session (sid)"
    if claims["iat"] < entry["approved"] - issuing.LEEWAY:
        return "the token was issued before the operator approved"
    return ""


def pending_view(entry: dict) -> dict:
    return {key: entry[key] for key in ("id", "name", "user_code", "verification", "expires", "state", "roles", "issuer", "client_id")}


def record_view(row: dict) -> dict:
    return {key: row.get(key) for key in ("id", "name", "roles", "state", "enrolled", "revoked", "issuer_ended", "reason")}


def bearer_of(handler: object) -> str:
    found = handler.headers.get_all("Authorization") or []
    match = BEARER.fullmatch(found[0]) if len(found) == 1 else None
    return match.group(1) if match else ""


def receiver(handler: object, host: str) -> Callable[[bytes], None] | None:
    """Args:
        handler: the request's Handler; the route is own-guarded, so this
            guards it: an agent verb takes a host-client call (GUARD header,
            no Origin), every other verb a same-origin page call and, while
            SSO binds browsers, the session (handler.operator()).
        host: the request's checked Host.

    Returns:
        What answers the body, None once a guard answered.
    """
    hub = handler.server.hub
    verb = ROUTE.fullmatch(urlsplit(handler.path).path).group("verb")
    if verb in AGENT_VERBS:
        if not handler.client():
            handler.send_text(HTTPStatus.FORBIDDEN, AGENT_ONLY)
            return None
        token = bearer_of(handler)
        run = (lambda body: hub.agent_login_enrolled(body, token)) if verb == "enrolled" else getattr(hub, f"agent_login_{verb}")
        return lambda body: handler.answer(lambda: run(body), HTTPStatus.OK)
    if not handler.guarded(host):
        handler.send_text(HTTPStatus.FORBIDDEN, PAGE_ONLY)
        return None
    method = getattr(hub, f"agent_login_{verb}")
    return lambda body: handler.answer(lambda: method(body, handler.operator()), HTTPStatus.OK)


@dataclass
class EnrolDesk:
    """Args:
        send: the issuer HTTP exchange; issuer.http_send outside tests.
        clock: the time in epoch seconds.
        lock: guards pending, issuers and the records file.
        pending: announced and approved enrolments by id, in memory only:
            id, name, user_code, verification, expires, issuer, client_id,
            state (pending or approved), roles, approved.
        issuers: the Issuer of the configured issuer and client, so its keys
            stay cached.
    """

    send: issuing.Send = issuing.http_send
    clock: Callable[[], float] = time.time
    lock: threading.RLock = field(default_factory=threading.RLock)
    pending: dict[str, dict] = field(default_factory=dict)
    issuers: dict[tuple[str, str], issuing.Issuer] = field(default_factory=dict)

    def issuer_for(self, url: str, client_id: str) -> issuing.Issuer:
        with self.lock:
            found = self.issuers.get((url, client_id))
            if found is None:
                found = issuing.Issuer(url=url, client_id=client_id, send=self.send, clock=self.clock)
                self.issuers = {(url, client_id): found}
            return found

    def live(self) -> dict[str, dict]:
        now = self.clock()
        with self.lock:
            self.pending = {key: entry for key, entry in self.pending.items() if entry["expires"] > now}
            return self.pending


class Enrolments:
    def enrol_config(self) -> dict:
        path = self.settings.file.with_name(CONFIG_FILE)
        return login_setting(read_json(path), path)

    def enrol_issuer(self, config: dict) -> issuing.Issuer:
        return self.enrol_desk.issuer_for(config["issuer"], config["client_id"])

    def enrol_file(self) -> Path:
        return self.settings.file.with_name(RECORDS_FILE)

    def enrol_records(self) -> list[dict]:
        stored = read_json(self.enrol_file())
        return [row for row in stored if isinstance(row, dict) and isinstance(row.get("id"), str) and ID.fullmatch(row["id"])] if isinstance(stored, list) else []

    def enrol_keep(self, rows: list[dict]) -> None:
        """Args:
            rows: every record; past RECORDS_LIMIT the oldest one no longer
                enrolled goes first, and a full file of enrolled agents
                refuses the new one.
        """
        while len(rows) > RECORDS_LIMIT:
            gone = next((row for row in rows if row.get("state") != "enrolled"), None)
            if gone is None:
                raise Unavailable(f"{RECORDS_LIMIT} agents are enrolled: revoke one in the account popup first")
            rows.remove(gone)
        write_atomic(self.enrol_file(), json.dumps(rows, sort_keys=True).encode("utf-8"))

    def enrol_end(self, config: dict, sid: object) -> tuple[bool, str]:
        """Returns:
            (ended, reason): whether the issuer ended the agent's offline
            session, through the revoke client's service token and the
            configured sessions endpoint, and why not.
        """
        revoke = config["revoke"]
        try:
            secret = key_from(Path(revoke["key_file"]), KEY_OWNER)
            if not secret or not bearer_shaped(secret):
                raise ToolError(f"the {KEY_OWNER} key file {revoke['key_file']} holds no key")
            issuer = self.enrol_issuer(config)
            issuer.end_session(revoke["sessions"], sid if isinstance(sid, str) else "", issuer.service_token(revoke["client_id"], secret))
        except (ToolError, issuing.Refused) as error:
            return False, str(error)
        return True, ""

    def agent_login_start(self, body: bytes) -> dict:
        """Returns:
            What an agent enrols with: issuer, client id, scope and the
            audiences per service, all from agent-login.json.
        """
        payload = decode(body)
        expect(payload, ("name",))
        named(payload["name"])
        config = self.enrol_config()
        return {"issuer": config["issuer"], "client_id": config["client_id"], "scope": SCOPE, "audiences": config["audiences"]}

    def agent_login_announce(self, body: bytes) -> dict:
        """Args:
            body: {"name", "user_code", "verification_uri",
                "verification_uri_complete", "expires_in"} of the agent's
                device authorization; never its device code.

        Returns:
            {"id", "expires"} of the pending enrolment the account popup
            lists, its verification URIs at the configured issuer's origin.
        """
        payload = decode(body)
        expect(payload, ANNOUNCE_KEYS)
        name = named(payload["name"])
        config = self.enrol_config()
        origin = oidc.origin_of(config["issuer"])
        try:
            if not isinstance(payload["user_code"], str) or not issuing.USER_CODE.fullmatch(payload["user_code"]):
                raise issuing.Refused("user_code must be 4 to 32 letters, digits or dashes")
            plain = issuing.at_origin(payload["verification_uri"], origin, "verification_uri")
            complete = payload["verification_uri_complete"]
            verification = issuing.at_origin(complete, origin, "verification_uri_complete") if complete else plain
            lasting = issuing.whole(payload, "expires_in", 1, issuing.DEVICE_SECONDS)
        except issuing.Refused as refusal:
            raise ToolError(f"announce: {refusal}") from None
        entry = {"id": secrets.token_hex(8), "name": name, "user_code": payload["user_code"], "verification": verification, "expires": self.enrol_desk.clock() + lasting,
                 "issuer": config["issuer"], "client_id": config["client_id"], "state": "pending", "roles": [], "approved": 0.0}
        desk = self.enrol_desk
        with desk.lock:
            pending = desk.live()
            if any(other["user_code"] == entry["user_code"] for other in pending.values()):
                raise ToolError("announce: this user code waits already")
            if len(pending) >= PENDING_LIMIT:
                raise Unavailable(f"{PENDING_LIMIT} enrolments wait already: approve or deny one in the account popup")
            pending[entry["id"]] = entry
        self.audit.append(AUDIT["announce"], USER.format(name), entry["id"], {"name": name})
        return {"id": entry["id"], "expires": entry["expires"]}

    def agent_login_list(self, body: bytes, _actor: str) -> dict:
        expect(decode(body), ())
        return {"pending": [pending_view(entry) for entry in self.enrol_desk.live().values()], "agents": [record_view(row) for row in self.enrol_records()], "roles": list(ROLES)}

    def enrol_pending(self, payload: dict) -> tuple[dict, list[str]]:
        entry = self.enrol_desk.live().get(payload["id"]) if isinstance(payload["id"], str) else None
        if entry is None or entry["state"] != "pending":
            raise ToolError(SETTLED)
        return entry, picked(payload["roles"])

    def agent_login_sign(self, body: bytes, _actor: str) -> dict:
        payload = decode(body)
        expect(payload, ("id", "roles"))
        entry, roles = self.enrol_pending(payload)
        item = enrol_item(entry, roles)
        return {**self.challenge_for([item]), "item": item}

    def agent_login_approve(self, body: bytes, actor: str) -> dict:
        """Args:
            body: {"id", "roles", "proof"}: the proof covers enrol_item() of
                the pending enrolment with exactly these roles.

        Returns:
            {"id", "state": "approved", "verification"}: the page opens the
            verification URI, where the issuer completes the device grant.
        """
        payload = decode(body)
        expect(payload, ("id", "roles", "proof"))
        entry, roles = self.enrol_pending(payload)
        self.operator_proven(payload["proof"], enrol_item(entry, roles))
        desk = self.enrol_desk
        with desk.lock:
            if desk.live().get(entry["id"]) is not entry or entry["state"] != "pending":
                raise ToolError(SETTLED)
            entry.update(state="approved", roles=roles, approved=desk.clock())
        self.audit.append(AUDIT["approve"], actor, entry["id"], {"name": entry["name"], "roles": roles})
        return {"id": entry["id"], "state": "approved", "verification": entry["verification"]}

    def agent_login_deny(self, body: bytes, actor: str) -> dict:
        payload = decode(body)
        expect(payload, ("id",))
        with self.enrol_desk.lock:
            entry = self.enrol_desk.live().pop(payload["id"], None) if isinstance(payload["id"], str) else None
        if entry is None:
            raise ToolError(SETTLED)
        self.audit.append(AUDIT["deny"], actor, entry["id"], {"name": entry["name"]})
        return {"id": entry["id"], "state": "denied"}

    def enrol_refused(self, ident: str, name: str, reason: str) -> Unsigned:
        self.audit.append(AUDIT["refused"], USER.format(name) if name else "agent", ident, {"reason": reason})
        return Unsigned(f"enrolment refused: {reason}")

    def agent_login_enrolled(self, body: bytes, token: str) -> dict:
        """Args:
            body: {"id"} of the approved enrolment.
            token: the agent's bearer for the hub's audience.

        Returns:
            {"id", "name", "roles", "state": "enrolled"} once the issuer
            signed the token for the hub's audience and client, under the
            issuer and client the operator signed, for the service user, group
            and roles the operator approved. A token of another identity ends
            its session at the issuer and is kept as failed; Unsigned names
            why.
        """
        payload = decode(body)
        expect(payload, ("id",))
        desk = self.enrol_desk
        entry = desk.live().get(payload["id"]) if isinstance(payload["id"], str) else None
        if entry is None or entry["state"] != "approved":
            raise self.enrol_refused(str(payload["id"])[:16], "", "no approved enrolment has this id")
        config = self.enrol_config()
        if (config["issuer"], config["client_id"]) != (entry["issuer"], entry["client_id"]):
            raise self.enrol_refused(entry["id"], entry["name"], "the issuer or client changed since the operator approved")
        if not token:
            raise self.enrol_refused(entry["id"], entry["name"], "the agent sent no Authorization: Bearer token")
        try:
            claims = self.enrol_issuer(config).claims_of(token, config["audiences"]["hub"], config["client_id"])
        except issuing.Refused as refusal:
            raise self.enrol_refused(entry["id"], entry["name"], str(refusal)) from None
        with desk.lock:
            desk.pending.pop(entry["id"], None)
        problem = identity_problem(claims, entry)
        row = {"id": entry["id"], "name": entry["name"], "sub": claims["sub"], "sid": claims.get("sid") if isinstance(claims.get("sid"), str) else "", "roles": entry["roles"],
               "issuer": entry["issuer"], "client_id": entry["client_id"], "state": "failed" if problem else "enrolled", "enrolled": desk.clock(), "revoked": None, "issuer_ended": None, "reason": problem}
        if problem:
            row["issuer_ended"], why = self.enrol_end(config, claims.get("sid"))
            row["reason"] = f"{problem}; issuer session {'ended' if row['issuer_ended'] else 'NOT ended: ' + why}"
        with desk.lock:
            self.enrol_keep([*self.enrol_records(), row])
        if problem:
            raise self.enrol_refused(entry["id"], entry["name"], row["reason"])
        self.audit.append(AUDIT["enrolled"], USER.format(entry["name"]), entry["id"], {"name": entry["name"], "roles": entry["roles"]})
        return {"id": entry["id"], "name": entry["name"], "roles": entry["roles"], "state": "enrolled"}

    def agent_login_revoke(self, body: bytes, actor: str) -> dict:
        """Returns:
            {"id", "state", "issuer_ended", "reason"}: the agent is revoked
            here at once, which agent_bearer() then refuses, and its offline
            session ends at the issuer; a failed issuer call is kept with its
            reason and a second revoke tries the issuer again.
        """
        payload = decode(body)
        expect(payload, ("id",))
        desk = self.enrol_desk
        with desk.lock:
            rows = self.enrol_records()
            row = next((row for row in rows if row["id"] == payload["id"] and row.get("issuer_ended") is not True), None)
            if row is None:
                raise ToolError("no enrolled agent with a live session has this id")
            row.update(state="revoked" if row.get("state") == "enrolled" else row.get("state"), revoked=row.get("revoked") or desk.clock())
            self.enrol_keep(rows)
        try:
            config = self.enrol_config()
            same = (config["issuer"], config["client_id"]) == (row.get("issuer"), row.get("client_id"))
            ended, reason = self.enrol_end(config, row.get("sid")) if same else (False, "the configured issuer or client is not the one the agent enrolled at")
        except Unavailable as error:
            ended, reason = False, str(error)
        with desk.lock:
            rows = self.enrol_records()
            for kept in rows:
                if kept["id"] == row["id"]:
                    kept.update(issuer_ended=ended, reason=reason)
            self.enrol_keep(rows)
        self.audit.append(AUDIT["revoke"], actor, row["id"], {"name": row.get("name"), "issuer_ended": ended})
        return {"id": row["id"], "state": row["state"], "issuer_ended": ended, "reason": reason}

    def agent_bearer(self, token: str, service: str) -> dict:
        """Args:
            token: a bearer an agent presents to a hub route.
            service: the service of agent-login.json whose audience the
                route stands for.

        Returns:
            {"id", "name", "roles"} of the enrolled agent whose session the
            token belongs to; Unsigned for a token the issuer did not sign
            for that audience and client, and for one of an agent never
            enrolled here, failed or revoked.
        """
        config = self.enrol_config()
        audience = config["audiences"].get(service)
        if audience is None:
            raise Unavailable(f"agent login names no audience for {service}")
        try:
            claims = self.enrol_issuer(config).claims_of(token, audience, config["client_id"])
        except issuing.Refused as refusal:
            raise Unsigned(f"agent token refused: {refusal}") from None
        rows = [row for row in self.enrol_records() if (row.get("sub"), row.get("sid"), row.get("issuer")) == (claims["sub"], claims.get("sid"), config["issuer"])]
        if not rows or rows[-1].get("state") != "enrolled":
            raise Unsigned("agent token refused: its session is not enrolled here, failed or was revoked")
        return {"id": rows[-1]["id"], "name": rows[-1]["name"], "roles": rows[-1]["roles"]}
