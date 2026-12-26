from __future__ import annotations

import collections
import hashlib
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ToolError
from .fields import LINE, decode, expect, visible
from .openproject import sources
from .people import AGENT_ROLE, EXTERNAL, OPERATOR_ROLE, CredentialState
from .records import read_json, write_atomic
from .signed import client_module, signing

items = client_module("principal_items", {"signing": signing, "openproject_sources": sources})

PRINCIPALS_ROUTE = "/api/principals"
GRANT_SIGN = "/api/principals/grant/sign"
GRANT_ROUTE = "/api/principals/grant"
CREDENTIAL_SIGN = "/api/principals/credential/sign"
CREDENTIAL_ROUTE = "/api/principals/credential"
REVOKE_SIGN = "/api/principals/credential/revoke/sign"
REVOKE_ROUTE = "/api/principals/credential/revoke"
BIND_SIGN = "/api/principals/bind/sign"
BIND_ROUTE = "/api/principals/bind"
UNBIND_ROUTE = "/api/principals/unbind"
PRINCIPAL_JOBS = "/api/principals/jobs"
PRINCIPAL_REPORT = "/api/principals/report"
PRINCIPAL_ACTIONS = {
    GRANT_SIGN: "sign_grant", GRANT_ROUTE: "confirm_grant", CREDENTIAL_SIGN: "sign_credential", CREDENTIAL_ROUTE: "confirm_credential",
    REVOKE_SIGN: "sign_revoke", REVOKE_ROUTE: "confirm_revoke", BIND_SIGN: "sign_bind", BIND_ROUTE: "confirm_bind", UNBIND_ROUTE: "unbind_session",
}
GRANT_FIELDS = ("action", "principal", "service", "target")
GRANT_SLACK = 3600
CREDENTIAL_FIELDS = ("principal", "service", "url", "nonce", "digest")
ACT_REQUIRED = ("principal", "service", "action", "target")
ACT_OPTIONAL = ("number", "title", "text", "status")
BIND_KIND = "bind"
ACTING_ROLES = (OPERATOR_ROLE, AGENT_ROLE)
LABELS = {"matrix": "Matrix", "openproject": "OpenProject", "github": "GitHub", "gitea": "Gitea"}
SESSIONS_LIMIT = 256
BINDS_LIMIT = 16
BIND_SECONDS = 600
BOUND_SECONDS = 12 * 3600
ACT_LIMIT = 20
ACT_WINDOW = 600
ACTS_LIMIT = 64
INFLIGHT_LIMIT = 64
INFLIGHT_SECONDS = 900
RESULTS_LIMIT = 200
OUTCOMES = ("done", "failed", "refused")
SETTLED = ("done", "refused")
PENDING_FILE = "principal-pending.json"
PENDING_KINDS = ("clears", "revocations")
REVOKING = "revoking"
REVOKED = "revoked"
DETAIL_LIMIT = 300
FINGERPRINT = re.compile(r"[0-9a-f]{12}")
AGENT = re.compile(LINE.format(200))
NOT_BOUND = "this session is bound to no principal: call principal_bind and let the operator sign it in the hub"
NOT_ISSUED = "this MCP connection holds no session the hub issued: reconnect the MCP server so initialize issues one"
NEVER_REPORTED = "the host client took the action but never reported it"


def fingerprint(session: str) -> str:
    """Returns:
        The first 12 hex digits of the session's sha256: what the operator
        compares on the bind card; the session id itself never leaves the
        MCP connection that holds it.
    """
    return hashlib.sha256(session.encode("ascii")).hexdigest()[:12]


def bind_item(bind: dict) -> dict:
    """Returns:
        The item the operator's passkey signs to let one MCP session act as
        one internal principal: the bind request's id, the principal, the
        agent name the session gave and the session's fingerprint.
    """
    return {"kind": BIND_KIND, "id": bind["id"], "principal": bind["principal"], "agent": bind["agent"], "session": fingerprint(bind["session"])}


def matches(job: dict, principal: str, service: str, target: str | None) -> bool:
    act = job["act"]
    return act["principal"] == principal and act["service"] == service and (target is None or act["target"] == target)


@dataclass
class PrincipalDesk:
    """Args:
        sessions: the MCP session ids the hub issued, oldest first, at most
            SESSIONS_LIMIT, each with its time and the caller session key
            that opened it; in memory only.
        binds: the pending bind requests by id, oldest first, each for
            BIND_SECONDS, one per session, at most BINDS_LIMIT: a new one
            drops the oldest, so a flood never refuses an agent's request;
            the operator signs only the one whose agent and fingerprint
            match.
        bound: the principal and agent name each bound session acts as, for
            BOUND_SECONDS; a restart of the hub drops every binding.
        acts: the actions waiting for the host client, without any secret.
        inflight: the actions the host client took, until it reports them or
            INFLIGHT_SECONDS pass; at most INFLIGHT_LIMIT.
        results: the reported outcomes, newest last, at most RESULTS_LIMIT.
        calls: the call times per (principal, service) of the rate limit.
    """

    lock: threading.Lock = field(default_factory=threading.Lock)
    sessions: collections.OrderedDict = field(default_factory=collections.OrderedDict)
    binds: dict[str, dict] = field(default_factory=dict)
    bound: dict[str, dict] = field(default_factory=dict)
    acts: dict[str, dict] = field(default_factory=dict)
    inflight: dict[str, dict] = field(default_factory=dict)
    results: collections.OrderedDict = field(default_factory=collections.OrderedDict)
    calls: dict[tuple[str, str], collections.deque] = field(default_factory=dict)

    def open_session(self, now: float, owner: str) -> str:
        """Args:
            owner: the caller session key (325) whose signed initialize
                opens it; only that key's calls may use the session.
        """
        session = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[session] = {"ts": now, "owner": owner}
            while len(self.sessions) > SESSIONS_LIMIT:
                self.sessions.popitem(last=False)
        return session

    def issued(self, session: str) -> bool:
        with self.lock:
            return session in self.sessions

    def owner(self, session: str) -> str:
        with self.lock:
            record = self.sessions.get(session)
        return record["owner"] if record else ""

    def ask(self, session: str, agent: str, principal: str, now: float) -> dict:
        with self.lock:
            self.binds = {key: bind for key, bind in self.binds.items() if now - bind["created"] < BIND_SECONDS and bind["session"] != session}
            while len(self.binds) >= BINDS_LIMIT:
                del self.binds[next(iter(self.binds))]
            bind = {"id": secrets.token_hex(8), "session": session, "agent": agent, "principal": principal, "created": now}
            self.binds[bind["id"]] = bind
            return dict(bind)

    def pending(self, bind_id: object, now: float) -> dict | None:
        with self.lock:
            bind = self.binds.get(bind_id) if isinstance(bind_id, str) else None
        return dict(bind) if bind is not None and now - bind["created"] < BIND_SECONDS else None

    def pending_list(self, now: float) -> list[dict]:
        with self.lock:
            return [dict(bind) for bind in self.binds.values() if now - bind["created"] < BIND_SECONDS]

    def bind(self, bind_id: str, now: float) -> dict | None:
        with self.lock:
            bind = self.binds.pop(bind_id, None)
            if bind is None or now - bind["created"] >= BIND_SECONDS:
                return None
            self.bound[bind["session"]] = {"principal": bind["principal"], "agent": bind["agent"], "since": now}
            return dict(bind)

    def unbind(self, wanted: str, by_fingerprint: bool) -> list[dict]:
        """Args:
            wanted: a session id, or a session fingerprint when
                by_fingerprint.

        Returns:
            The bindings ended, each {principal, agent, session}; the
            queued actions of those sessions are dropped with them.
        """
        with self.lock:
            ended = [session for session in self.bound if (fingerprint(session) if by_fingerprint else session) == wanted]
            gone = [{**self.bound.pop(session), "session": session} for session in ended]
            self.acts = {key: job for key, job in self.acts.items() if job["session"] not in ended}
        return gone

    def bound_to(self, session: str, now: float) -> dict | None:
        with self.lock:
            record = self.bound.get(session)
        return dict(record) if record is not None and now - record["since"] < BOUND_SECONDS else None

    def bound_list(self, now: float) -> list[dict]:
        with self.lock:
            return [{**record, "session": session} for session, record in self.bound.items() if now - record["since"] < BOUND_SECONDS]

    def admit(self, principal: str, service: str, now: float) -> bool:
        with self.lock:
            calls = self.calls.setdefault((principal, service), collections.deque())
            while calls and now - calls[0] >= ACT_WINDOW:
                calls.popleft()
            if len(calls) >= ACT_LIMIT:
                return False
            calls.append(now)
            return True

    def add_act(self, job: dict, session: str) -> None:
        with self.lock:
            if len(self.acts) >= ACTS_LIMIT:
                raise ToolError(f"at most {ACTS_LIMIT} actions wait for the host client; try again once it caught up")
            self.acts[job["id"]] = {**job, "session": session}

    def drop(self, principal: str, service: str, target: str | None) -> list[dict]:
        """Returns:
            The queued and taken actions of principal on service (on target
            only, when named) that were dropped: a revoked grant or
            credential lets none of them run.
        """
        with self.lock:
            dropped = [job for job in (*self.acts.values(), *self.inflight.values()) if matches(job, principal, service, target)]
            self.acts = {key: job for key, job in self.acts.items() if not matches(job, principal, service, target)}
            self.inflight = {key: job for key, job in self.inflight.items() if not matches(job, principal, service, target)}
        return dropped

    def take(self, now: float) -> tuple[list[dict], list[dict]]:
        """Returns:
            (acts, lapsed): the waiting actions the inflight cap admits, and
            the taken actions INFLIGHT_SECONDS passed without a report,
            which the caller records as failed.
        """
        with self.lock:
            lapsed = [job for job in self.inflight.values() if now - job["taken"] >= INFLIGHT_SECONDS]
            self.inflight = {key: job for key, job in self.inflight.items() if now - job["taken"] < INFLIGHT_SECONDS}
            room = max(INFLIGHT_LIMIT - len(self.inflight), 0)
            acts = list(self.acts.values())[:room]
            self.inflight.update({job["id"]: {**job, "taken": now} for job in acts})
            self.acts = {key: job for key, job in self.acts.items() if key not in self.inflight}
        return [{key: job[key] for key in ("id", "act", "url", "grant")} for job in acts], lapsed

    def record(self, job: dict, outcome: str, detail: str, now: float) -> None:
        with self.lock:
            self.results[job["id"]] = {"id": job["id"], "session": job["session"], "service": job["act"]["service"], "action": job["act"]["action"], "target": job["act"]["target"],
                                       "outcome": outcome, "detail": detail, "ts": now}
            while len(self.results) > RESULTS_LIMIT:
                self.results.popitem(last=False)

    def finish(self, job_id: object, outcome: str, detail: str, now: float) -> dict | None:
        with self.lock:
            job = self.inflight.pop(job_id, None) if isinstance(job_id, str) else None
        if job is not None:
            self.record(job, outcome, detail, now)
        return job

    def results_of(self, session: str) -> list[dict]:
        with self.lock:
            return [{key: value for key, value in row.items() if key != "session"} for row in self.results.values() if row["session"] == session]


class Principals:
    def pending_file(self) -> Path:
        return self.humans.file.with_name(PENDING_FILE)

    def pending_work(self) -> dict[str, dict[str, dict]]:
        """Returns:
            {clears, revocations}: the signed credential clears and grant
            revocations by id that the host client has not reported done or
            refused yet, empty while the file does not exist; ToolError when
            it exists but is unreadable or not {clears: {}, revocations: {}},
            so nothing overwrites what it still holds.
        """
        path = self.pending_file()
        if not path.exists() and not path.is_symlink():
            return {kind: {} for kind in PENDING_KINDS}
        raw = read_json(path)
        if not isinstance(raw, dict) or not all(isinstance(raw.get(kind), dict) for kind in PENDING_KINDS):
            raise ToolError(f"{PENDING_FILE} is unreadable or malformed: move it aside after checking it, the host client never got what it holds")
        return {kind: dict(raw[kind]) for kind in PENDING_KINDS}

    def change_pending(self, kind: str, added: dict | None, rows: list[dict]) -> list[tuple[dict, dict]]:
        """Args:
            kind: clears or revocations.
            added: a new {item, proof} to keep until the host client
                reports it, or None.
            rows: the host client's report rows {id, outcome, detail}; a
                done or refused one leaves the file, a failed one stays.

        Returns:
            [(job, row)]: the jobs the rows settled. The file is written
            mode 0600 in the hub's state directory.
        """
        with self.principal_desk.lock:
            work = self.pending_work()
            settled = [(work[kind].pop(row["id"]), row) for row in rows if isinstance(row, dict) and row.get("outcome") in SETTLED and row.get("id") in work[kind]]
            if added is not None:
                job_id = secrets.token_hex(8)
                work[kind][job_id] = {**added, "id": job_id}
            if added is not None or settled:
                write_atomic(self.pending_file(), json.dumps(work).encode("utf-8"))
        return settled

    def acting_principal(self, principal: object) -> dict:
        """Returns:
            The person record of an internal principal holding the operator
            or the agent role; ToolError naming why for any other, an
            external one first of all.
        """
        record = self.humans.get(principal) if isinstance(principal, str) and items.PRINCIPAL.fullmatch(principal) else None
        if record is None:
            raise ToolError("principal must name a confirmed principal")
        if record["scope"] == EXTERNAL:
            raise ToolError(f"{record['name']} is external: an external principal holds no credential, grant or session")
        if not set(record["roles"]) & set(ACTING_ROLES):
            raise ToolError(f"{record['name']} holds neither the operator nor the agent role")
        return record

    def principals_view(self) -> dict:
        """Returns:
            {principals, binds, sessions, services, actions, targets, limit,
            grant_days, signing, host, callers}: per principal its credentials
            (service, url, state, reason, ts) and grants (service, target,
            expires, ts), the pending bind requests and the bound sessions
            by fingerprint, the paired host client the page seals each
            token to, and the caller session keys (325) pending and bound
            by name and fingerprint; never a credential, a proof, a session
            id or a key.
        """
        now = time.time()
        records = self.person_records()
        names = {record["id"]: record["name"] for record in records}
        credentials, grants = self.humans.credentials(), self.humans.grants()
        rows = [{
            "id": record["id"], "name": record["name"], "scope": record["scope"], "roles": record["roles"],
            "credentials": [{key: row[key] for key in ("service", "url", "state", "reason", "ts")} for row in credentials if row["principal"] == record["id"]],
            "grants": [{"service": row["service"], "target": row["target"], "expires": row["item"].get("expires"), "ts": row["ts"]} for row in grants if row["principal"] == record["id"]],
        } for record in records]
        binds = [{"id": bind["id"], "agent": bind["agent"], "principal": bind["principal"], "name": names.get(bind["principal"], ""), "session": fingerprint(bind["session"]), "created": bind["created"]}
                 for bind in self.principal_desk.pending_list(now)]
        sessions = [{"agent": row["agent"], "principal": row["principal"], "name": names.get(row["principal"], ""), "session": fingerprint(row["session"]), "since": row["since"]}
                    for row in self.principal_desk.bound_list(now)]
        return {"principals": rows, "binds": binds, "sessions": sessions, "services": list(items.SERVICES), "actions": {key: list(value) for key, value in items.SERVICE_ACTIONS.items()},
                "targets": items.TARGET_WORDS, "limit": {"calls": ACT_LIMIT, "seconds": ACT_WINDOW}, "grant_days": items.GRANT_SECONDS // 86400, "signing": self.signing_view(),
                "host": self.host_view(), "callers": self.callers_view()}

    def grant_change(self, payload: dict) -> dict:
        """Returns:
            The grant item of the payload: a grant names its own expires,
            which must lie within GRANT_SECONDS; a revocation names the
            stored grant's expires, so it revokes exactly that grant.
        """
        names = [payload.get(key) if isinstance(payload.get(key), str) else "" for key in GRANT_FIELDS]
        if names[0] == "grant":
            expires, now = payload.get("expires"), time.time()
            if not items.whole(expires) or not now < expires <= now + items.GRANT_SECONDS + GRANT_SLACK:
                raise ToolError(f"grant: expires must lie within the next {items.GRANT_SECONDS // 86400} days")
        else:
            stored = self.humans.grant(*names[1:])
            if stored is None:
                raise ToolError("grant: no such grant to revoke")
            expires = stored["item"].get("expires")
        item = items.grant_item(*names, expires)
        problem = items.grant_problem(item)
        if problem:
            raise ToolError(f"grant: {problem}")
        if item["action"] == "grant":
            self.acting_principal(item["principal"])
        return item

    def grant_fields(self, payload: dict) -> tuple[str, ...]:
        return (*GRANT_FIELDS, *(("expires",) if payload.get("action") == "grant" else ()))

    def sign_grant(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, self.grant_fields(payload))
        return self.challenge_for([self.grant_change(payload)])

    def dropped(self, jobs: list[dict], reason: str) -> None:
        now = time.time()
        for job in jobs:
            self.principal_desk.record(job, "refused", reason, now)
            self.audit.append("principal.act", "hub", f"act:{job['id']}", {**{key: job["act"][key] for key in ACT_REQUIRED}, "outcome": "refused", "reason": reason})

    def confirm_grant(self, body: bytes) -> dict:
        """Args:
            body: {"action", "principal", "service", "target", "proof"} and
                for a grant its "expires": the proof covers grant_item(); a
                grant needs an internal principal, a revocation any stored
                grant.

        Returns:
            {action, principal, service, target, expires, changed}: a
            revocation drops the principal's queued and taken actions on
            that target and queues the signed revocation for the host
            client's own list.
        """
        payload = decode(body)
        expect(payload, (*self.grant_fields(payload), "proof"))
        item = self.grant_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        changed = self.humans.keep_grant(item, proof, time.time())
        if item["action"] == "revoke":
            self.dropped(self.principal_desk.drop(item["principal"], item["service"], item["target"]), "refused: the grant was revoked before the host client ran it")
            self.change_pending("revocations", {"item": item, "proof": proof}, [])
        name = self.humans.get(item["principal"])["name"]
        title = f"{'Grant' if item['action'] == 'grant' else 'Grant revoked'}: {name} · {LABELS[item['service']]} {item['target']}"
        self.log.add({"kind": "approval", "title": title, "text": "", "ref": {"principal": item["principal"], "service": item["service"], "target": item["target"], "grant": item["action"]}})
        return {**{key: item[key] for key in (*GRANT_FIELDS, "expires")}, "changed": changed}

    def credential_items(self, payload: dict, nonce: str) -> tuple[dict, dict | None]:
        """Returns:
            (item, clear): the credential item of the payload and, when the
            principal's credential of that service lies at another url, the
            revocation that clears the old Secret Service item; one passkey
            signature covers both.
        """
        record = self.acting_principal(payload["principal"])
        item = items.credential_item(record["id"], *(payload[key] if isinstance(payload[key], str) else "" for key in ("service", "url", "digest")), nonce)
        problem = items.credential_problem(item)
        if problem:
            raise ToolError(f"credential: {problem}")
        stored = self.humans.credential(item["principal"], item["service"])
        replaced = stored is not None and stored["state"] != REVOKED and stored["url"] != item["url"]
        return item, items.revoke_item(item["principal"], item["service"], stored["url"]) if replaced else None

    def sign_credential(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, CREDENTIAL_FIELDS)
        nonce = payload["nonce"] if isinstance(payload["nonce"], str) else ""
        item, clear = self.credential_items(payload, nonce)
        self.fresh_nonce(item["nonce"])
        return self.challenge_for([item, *([clear] if clear else [])])

    def confirm_credential(self, body: bytes) -> dict:
        """Args:
            body: {"principal", "service", "url", "nonce", "digest",
                "sealed", "proof"}: the proof covers credential_item() with
                the digest of the sealed token (hostkey.sealed_digest()),
                and the clear of the old url when the url changes; sealed
                holds the token, sealed to the paired host client. The
                nonce is spent once the proof holds.

        Returns:
            {principal, service, status: queued}: the sealed token waits in
            the hub's memory until the host client takes it once, opens it,
            checks its digest and the signature and stores it in the Secret
            Service; a replaced url's old item is cleared under the same
            signature.
        """
        payload = decode(body)
        expect(payload, (*CREDENTIAL_FIELDS, "sealed", "proof"))
        nonce = payload["nonce"] if isinstance(payload["nonce"], str) else ""
        now = time.time()
        item, clear = self.credential_items(payload, nonce)
        self.fresh_nonce(item["nonce"])
        sealed = self.sealed_secret(payload["sealed"], item["credential"])
        proof = self.operator_proven(payload["proof"], item)
        self.spend_nonce(item["nonce"], proof)
        if clear is not None:
            self.operator_proven(proof, clear)
            self.dropped(self.principal_desk.drop(item["principal"], item["service"], None), "refused: the credential was replaced before the host client ran it")
            self.change_pending("clears", {"item": clear, "proof": proof}, [])
        self.connects.add({"service": item["service"], "method": "token", "item": item, "proof": proof, "sealed": sealed}, now)
        self.humans.keep_credential(CredentialState(principal=item["principal"], service=item["service"], url=item["url"], state="queued", reason="", ts=now))
        name = self.humans.get(item["principal"])["name"]
        self.log.add({"kind": "approval", "title": f"Credential signed: {name} · {LABELS[item['service']]}", "text": item["url"], "ref": {"principal": item["principal"], "service": item["service"]}})
        return {"principal": item["principal"], "service": item["service"], "status": "queued"}

    def revoke_change(self, payload: dict) -> dict:
        principal, service = payload["principal"], payload["service"]
        stored = self.humans.credential(principal, service) if isinstance(principal, str) and isinstance(service, str) else None
        if stored is None or stored["state"] == REVOKED:
            raise ToolError("credential: no credential of this principal and service to revoke")
        item = items.revoke_item(principal, service, stored["url"])
        problem = items.revoke_problem(item)
        if problem:
            raise ToolError(f"credential: {problem}")
        return item

    def sign_revoke(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("principal", "service"))
        return self.challenge_for([self.revoke_change(payload)])

    def confirm_revoke(self, body: bytes) -> dict:
        """Returns:
            {principal, service, state: revoking}: the principal's queued
            and taken actions on that service are dropped and its next call
            is refused at once; the signed clear waits in PENDING_FILE until
            the host client reports it, and the state turns revoked only
            once the host client cleared the Secret Service item.
        """
        payload = decode(body)
        expect(payload, ("principal", "service", "proof"))
        item = self.revoke_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        self.change_pending("clears", {"item": item, "proof": proof}, [])
        self.humans.keep_credential(CredentialState(principal=item["principal"], service=item["service"], url=item["url"], state=REVOKING, reason="revoked by the operator; the host client clears it within a minute", ts=time.time()))
        self.dropped(self.principal_desk.drop(item["principal"], item["service"], None), "refused: the credential was revoked before the host client ran it")
        name = self.humans.get(item["principal"])["name"]
        self.log.add({"kind": "approval", "title": f"Credential revoked: {name} · {LABELS[item['service']]}", "text": item["url"], "ref": {"principal": item["principal"], "service": item["service"]}})
        return {"principal": item["principal"], "service": item["service"], "state": REVOKING}

    def bind_change(self, payload: dict) -> tuple[dict, dict]:
        bind = self.principal_desk.pending(payload["id"], time.time())
        if bind is None:
            raise ToolError("bind: the request is unknown or expired; the agent asks again with principal_bind")
        self.acting_principal(bind["principal"])
        return bind, bind_item(bind)

    def sign_bind(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("id",))
        return self.challenge_for([self.bind_change(payload)[1]])

    def confirm_bind(self, body: bytes) -> dict:
        """Returns:
            {id, principal, agent, session}: the MCP session of the request
            acts as the principal from now on, once a pinned key signed
            bind_item(); the session is named by its fingerprint only.
        """
        payload = decode(body)
        expect(payload, ("id", "proof"))
        bind, item = self.bind_change(payload)
        self.operator_proven(payload["proof"], item)
        if self.principal_desk.bind(bind["id"], time.time()) is None:
            raise ToolError("bind: the request expired while it was signed; the agent asks again")
        name = self.humans.get(bind["principal"])["name"]
        self.log.add({"kind": "approval", "title": f"Session bound: {bind['agent']} acts as {name}", "text": f"session {item['session']}", "ref": {"principal": bind["principal"], "session": item["session"]}})
        return {"id": bind["id"], "principal": bind["principal"], "agent": bind["agent"], "session": item["session"]}

    def unbound_record(self, gone: list[dict], actor: str) -> list[str]:
        for row in gone:
            shown = fingerprint(row["session"])
            self.audit.append("principal.bind", actor, f"session:{shown}", {"principal": row["principal"], "session": shown, "outcome": "unbound"})
            self.log.add({"kind": "approval", "title": f"Session unbound: {row['agent']}", "text": f"session {shown}", "ref": {"principal": row["principal"], "session": shown}})
        return [fingerprint(row["session"]) for row in gone]

    def unbind_session(self, body: bytes) -> dict:
        """Args:
            body: {"session"}: the fingerprint of a bound session.

        Returns:
            {"unbound": [fingerprint]}: the session acts as nobody from now
            on and its queued actions are dropped; no signature is needed,
            since unbinding only takes rights away.
        """
        payload = decode(body)
        expect(payload, ("session",))
        wanted = payload["session"]
        if not isinstance(wanted, str) or not FINGERPRINT.fullmatch(wanted):
            raise ToolError("session must be the 12-hex fingerprint of a bound session")
        return {"unbound": self.unbound_record(self.principal_desk.unbind(wanted, True), "operator")}

    def principal_unbind(self, arguments: dict, session: str) -> dict:
        """Returns:
            {"unbound": [fingerprint]}: this MCP session's binding ends at
            once, without any signature.
        """
        expect(arguments, ())
        gone = self.principal_desk.unbind(session, False) if session else []
        return {"unbound": self.unbound_record(gone, gone[0]["agent"] if gone else "unbound session")}

    def principal_bind(self, arguments: dict, session: str) -> dict:
        """Args:
            arguments: {"agent", "principal"}: the agent's radio name and the
                principal it asks to act as.
            session: the Mcp-Session-Id of the calling connection.

        Returns:
            {id, status: pending, session, principal, name, url}: the
            operator signs the request in the hub; until then and after a
            hub restart the session acts as nobody.
        """
        expect(arguments, ("agent", "principal"))
        if not session or not self.principal_desk.issued(session):
            raise ToolError(NOT_ISSUED)
        agent = arguments["agent"]
        if not isinstance(agent, str) or not AGENT.fullmatch(agent):
            raise ToolError("agent must be your agent name, one line of 1 to 200 characters")
        visible({"agent": agent})
        record = self.acting_principal(arguments["principal"])
        bind = self.principal_desk.ask(session, agent, record["id"], time.time())
        self.audit.append("principal.bind", agent, f"bind:{bind['id']}", {"principal": record["id"], "session": fingerprint(session), "outcome": "pending"})
        return {"id": bind["id"], "status": "pending", "session": fingerprint(session), "principal": record["id"], "name": record["name"], "url": self.url()}

    def act_refused(self, actor: str, arguments: dict, reason: str) -> ToolError:
        shown = {key: str(arguments.get(key, ""))[:200] for key in ACT_REQUIRED}
        self.audit.append("principal.act", actor, "act:refused", {**shown, "outcome": "refused", "reason": reason})
        return ToolError(f"refused: {reason}")

    def principal_act(self, arguments: dict, session: str) -> dict:
        """Args:
            arguments: {"principal", "service", "action", "target"} and the
                number, title, text and status the action takes.
            session: the Mcp-Session-Id of the calling connection.

        Returns:
            {id, status: queued}: once the session is bound to exactly the
            named principal, that principal is internal with the operator or
            agent role, holds an unexpired grant for the service and target
            and a stored credential, and the rate limit admits the call;
            otherwise ToolError with the reason, before anything leaves the
            host. Every outcome lands in the audit log.
        """
        unknown = sorted(key for key in arguments if key not in (*ACT_REQUIRED, *ACT_OPTIONAL))
        missing = [key for key in ACT_REQUIRED if key not in arguments]
        if unknown or missing:
            raise ToolError("; ".join([*(f"missing argument {key}" for key in missing), *(f"unknown argument {key}" for key in unknown)]))
        now = time.time()
        bound = self.principal_desk.bound_to(session, now) if session else None
        if bound is None:
            raise self.act_refused("unbound session", arguments, NOT_BOUND)
        actor = bound["agent"]
        if arguments["principal"] != bound["principal"]:
            raise self.act_refused(actor, arguments, "this session acts only as the principal the operator bound it to; a call naming another principal is refused")
        try:
            record = self.acting_principal(bound["principal"])
        except ToolError as error:
            raise self.act_refused(actor, arguments, str(error)) from None
        item = items.act_item(record["id"], arguments["service"], arguments["action"], arguments["target"], {key: arguments[key] for key in ACT_OPTIONAL if key in arguments})
        problem = items.act_problem(item)
        if problem:
            raise self.act_refused(actor, arguments, problem)
        grant = self.humans.grant(record["id"], item["service"], item["target"])
        if grant is None:
            raise self.act_refused(actor, arguments, f"{record['name']} holds no grant for {LABELS[item['service']]} {item['target']}")
        if not items.whole(grant["item"].get("expires")) or grant["item"]["expires"] <= now:
            raise self.act_refused(actor, arguments, f"the grant of {record['name']} for {LABELS[item['service']]} {item['target']} expired; the operator renews it with the passkey")
        credential = self.humans.credential(record["id"], item["service"])
        if credential is None or credential["state"] != "stored":
            state = credential["state"] if credential else "none"
            raise self.act_refused(actor, arguments, f"{record['name']} has no stored {LABELS[item['service']]} credential (state {state})")
        if not self.principal_desk.admit(record["id"], item["service"], now):
            raise self.act_refused(actor, arguments, f"rate limit: at most {ACT_LIMIT} {LABELS[item['service']]} calls of {record['name']} in {ACT_WINDOW // 60} minutes")
        job = {"id": secrets.token_hex(8), "act": item, "url": credential["url"], "grant": {"item": grant["item"], "proof": grant["proof"]}}
        self.principal_desk.add_act(job, session)
        self.audit.append("principal.act", actor, f"act:{job['id']}", {**{key: item[key] for key in ACT_REQUIRED}, "outcome": "queued", "reason": ""})
        return {"id": job["id"], "status": "queued"}

    def principal_status(self, arguments: dict, session: str) -> dict:
        """Returns:
            {bound, session, results}: the principal this session acts as or
            None, its fingerprint, and the reported outcomes of its actions.
        """
        expect(arguments, ())
        now = time.time()
        bound = self.principal_desk.bound_to(session, now) if session else None
        record = self.humans.get(bound["principal"]) if bound else None
        shown = {"principal": bound["principal"], "name": record["name"] if record else "", "agent": bound["agent"], "since": bound["since"]} if bound else None
        return {"bound": shown, "session": fingerprint(session) if session else "", "results": self.principal_desk.results_of(session) if session else []}

    def principal_jobs(self) -> dict:
        """Returns:
            {clears, revocations, acts}: every signed credential clear and
            grant revocation the host client has not reported done or
            refused, each with its id, handed out again on every take until
            it is, and the waiting actions with the grant item and proof it
            checks again, each handed out once; the paired host client's
            signed request takes them, and no answer holds a credential.
        """
        now = time.time()
        work = self.pending_work()
        acts, lapsed = self.principal_desk.take(now)
        for job in lapsed:
            self.principal_desk.record(job, "failed", NEVER_REPORTED, now)
            self.audit.append("principal.act", "hub", f"act:{job['id']}", {**{key: job["act"][key] for key in ACT_REQUIRED}, "outcome": "failed", "reason": NEVER_REPORTED})
        return {"clears": list(work["clears"].values()), "revocations": list(work["revocations"].values()), "acts": acts}

    def settle_clears(self, rows: list, now: float) -> int:
        """Returns:
            How many reported clears left PENDING_FILE: a revoking
            credential of the cleared url turns revoked once the host client
            cleared it, and names why while the host client refused.
        """
        settled = self.change_pending("clears", None, rows)
        for job, row in settled:
            item, detail = job["item"], str(row.get("detail") or "")[:DETAIL_LIMIT]
            current = self.humans.credential(item["principal"], item["service"])
            if current is not None and current["state"] == REVOKING and current["url"] == item["url"]:
                cleared = row["outcome"] == "done"
                self.humans.keep_credential(CredentialState(principal=item["principal"], service=item["service"], url=item["url"], state=REVOKED if cleared else REVOKING,
                                                            reason="cleared from the Secret Service by the host client" if cleared else f"the host client did not clear it: {detail}", ts=now))
            self.audit.append("principal.credential", "host client", f"credential:{item['principal']}:{item['service']}", {"cleared": row["outcome"] == "done", "reason": detail})
        return len(settled)

    def principal_report(self, body: bytes) -> dict:
        """Args:
            body: {"acts": [{id, outcome, detail}], "credentials":
                [{principal, service, url, stored, reason}], "clears" and
                "revocations": [{id, outcome, detail}]} from the host
                client's signed request.

        Returns:
            {acts, credentials, clears, revocations}: how many each changed;
            every act outcome lands in the audit log, a credential turns
            stored or failed only from queued and only for the url that was
            queued, and a clear or revocation leaves PENDING_FILE once
            reported done or refused, never on failed.
        """
        payload = decode(body)
        expect(payload, ("acts", "credentials", "clears", "revocations"))
        acts, credentials = payload["acts"], payload["credentials"]
        if not all(isinstance(payload[key], list) for key in ("acts", "credentials", "clears", "revocations")) or len(acts) > ACTS_LIMIT * 2 or len(credentials) > ACTS_LIMIT:
            raise ToolError("acts, credentials, clears and revocations must be lists")
        now, done, kept = time.time(), 0, 0
        cleared = self.settle_clears(payload["clears"], now)
        revoked = len(self.change_pending("revocations", None, payload["revocations"]))
        for row in acts:
            if not isinstance(row, dict) or row.get("outcome") not in OUTCOMES or not isinstance(row.get("detail"), str):
                continue
            detail = row["detail"][:DETAIL_LIMIT]
            job = self.principal_desk.finish(row.get("id"), row["outcome"], detail, now)
            if job is None:
                continue
            record = self.humans.get(job["act"]["principal"])
            self.audit.append("principal.act", record["name"] if record else job["act"]["principal"], f"act:{row['id']}",
                              {**{key: job["act"][key] for key in ACT_REQUIRED}, "outcome": row["outcome"], "reason": detail})
            done += 1
        for row in credentials:
            if not isinstance(row, dict) or not isinstance(row.get("stored"), bool) or not isinstance(row.get("reason"), str):
                continue
            current = self.humans.credential(row.get("principal"), row.get("service")) if isinstance(row.get("principal"), str) and isinstance(row.get("service"), str) else None
            if current is None or current["state"] != "queued" or current["url"] != row.get("url"):
                continue
            self.humans.keep_credential(CredentialState(principal=current["principal"], service=current["service"], url=current["url"], state="stored" if row["stored"] else "failed", reason=row["reason"][:DETAIL_LIMIT], ts=now))
            self.audit.append("principal.credential", "host client", f"credential:{current['principal']}:{current['service']}", {"stored": row["stored"], "reason": row["reason"][:DETAIL_LIMIT]})
            kept += 1
        return {"acts": done, "credentials": kept, "clears": cleared, "revocations": revoked}
