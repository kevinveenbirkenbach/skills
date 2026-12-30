from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from . import agentaccess as access
from . import agentkeys
from .council import CLASSES, HUMAN, NEWS, agent
from .errors import ToolError, Unsigned
from .fields import decode, expect
from .hostpair import first_time
from .names import PSEUDO
from .people import EXTERNAL, OPERATOR_ROLE
from .presence import fresh_snapshot
from .principals import PRINCIPALS_ROUTE
from .records import read_json, write_atomic
from .register import REGISTER, read_register
from .sharedrows import read_rows
from .signed import signing
from .skill_scripts import RADIO_ACL, RASCI, script_module
from .tasks import editable

ACCESS_FILE = "principal-access.json"
LEARNINGS_FILE = "learnings.json"
EXTERNALS_ROUTE = "/api/externals"
LEARNINGS_EXPORT = "/api/learnings/export"
EXTERNAL_READS = {PRINCIPALS_ROUTE: "principals_view", EXTERNALS_ROUTE: "externals_view", LEARNINGS_EXPORT: "learnings_export"}
ACCESS_SIGN = "/api/externals/access/sign"
ACCESS_ROUTE = "/api/externals/access"
TOKEN_SIGN = "/api/externals/token/sign"
TOKEN_ROUTE = "/api/externals/token"
ASSIGN_SIGN = "/api/externals/assign/sign"
ASSIGN_ROUTE = "/api/externals/assign"
EXTERNAL_ACTIONS = {
    ACCESS_SIGN: "sign_access",
    ACCESS_ROUTE: "confirm_access",
    TOKEN_SIGN: "sign_token",
    TOKEN_ROUTE: "confirm_token",
    ASSIGN_SIGN: "sign_assign",
    ASSIGN_ROUTE: "confirm_assign",
}
ACCESS_FIELDS = ("principal", "name", "key", "read", "post", "scopes", "assignable")
TOKEN_FIELDS = ("principal", "token")
ASSIGN_FIELDS = ("task", "principal")
PARTS = {"access": access.access_problem, "token": access.token_problem}
SEEN_LIMIT = 1024
REFUSAL_SECONDS = 60
TAKEN = "an agent, the operator or another principal holds this radio name"
NO_RADIO = "the radio skill is not installed: no principal reads the radio"
RASCI_REFUSED = "rasci.py refused the change"
ORGANIZE = "kvb-org-organize/scripts/council.py"


@dataclass
class AccessDesk:
    """Args:
        lock: guards current, the caches below and every write of
            ACCESS_FILE.
        current: the verified parts by principal, {"access": item, "token":
            item}, as loaded once: None before the first read.
        seen: per principal, the nonces of its signed requests of the last
            2 * agentkeys.WINDOW seconds, so each one is taken once.
        refused: per (principal or "unknown", reason) of a refused request,
            the minute of its refusals, how many came and how many the
            newest audit row of that minute counted.
        watched: the names of the live claims and host sessions the radio
            ACL was last written for; None after a write that failed.
        started: the whole second the hub started in.
    """

    lock: threading.RLock = field(default_factory=threading.RLock)
    current: dict | None = None
    seen: dict[str, dict[str, float]] = field(default_factory=dict)
    refused: dict[tuple[str, str], dict] = field(default_factory=dict)
    watched: frozenset | None = None
    started: int = field(default_factory=lambda: int(time.time()))

    def fresh(self, principal: str, nonce: str, now: float) -> str | None:
        with self.lock:
            return first_time(self.seen.setdefault(principal, {}), nonce, now, SEEN_LIMIT, agentkeys.WINDOW)

    def refusal(self, key: tuple[str, str], now: float) -> dict | None:
        """Args:
            key: (principal or "unknown", reason) of one refused request.

        Returns:
            {count, carried} for an audit row when the minute's count of
            key reaches a power of two, None else; count is that count,
            carried on a minute's first row the refusals of key's minute
            before that no row showed, else 0.
        """
        minute = int(now // REFUSAL_SECONDS)
        with self.lock:
            held = self.refused.get(key)
            carried = held["count"] - held["shown"] if held and held["minute"] != minute else 0
            if held is None or held["minute"] != minute:
                held = self.refused[key] = {"minute": minute, "count": 0, "shown": 0}
            held["count"] += 1
            if held["count"] & (held["count"] - 1):
                return None
            held["shown"] = held["count"]
            return {"count": held["count"], "carried": carried}


class ExternalAgents:
    def access_file(self) -> Path:
        return self.humans.file.with_name(ACCESS_FILE)

    def part_rows(self, part: str, principal: str) -> list[dict]:
        return self.audit.item_rows(f"principal.{part}:{principal}")

    def next_after(self, part: str, principal: str) -> int:
        """Returns:
            The audit seq of the newest row of the principal's part, 0 for
            none: the slot the next signed item of that part names.
        """
        rows = self.part_rows(part, principal)
        return rows[0]["seq"] if rows else 0

    def verified_part(self, part: str, principal: str, stored: object) -> dict | None:
        """Returns:
            The stored item of the principal's part once a pinned key signed
            it and it is the newest one: its after names the audit row
            before the newest row of that part, and its sha256 is the one
            that newest row recorded; None otherwise.
        """
        item = stored.get("item") if isinstance(stored, dict) else None
        if PARTS[part](item) or item["principal"] != principal or not isinstance(stored.get("proof"), dict):
            return None
        rows = self.part_rows(part, principal)
        if not rows or item["after"] != (rows[1]["seq"] if len(rows) > 1 else 0):
            return None
        newest = json.loads(rows[0]["payload"])
        if not isinstance(newest, dict) or newest.get("sha256") != signing.item_hash(item):
            return None
        try:
            self.still_signed(stored["proof"], item)
        except (ToolError, KeyError, TypeError, ValueError, AttributeError):
            return None
        return item

    def verified_access(self) -> dict[str, dict]:
        raw = read_json(self.access_file())
        entries = raw.get("principals") if isinstance(raw, dict) else None
        found: dict[str, dict] = {}
        for principal, parts in entries.items() if isinstance(entries, dict) else ():
            kept = {part: item for part in PARTS if (item := self.verified_part(part, principal, parts.get(part) if isinstance(parts, dict) else None)) is not None}
            if kept:
                found[principal] = kept
        return found

    def access_records(self) -> dict[str, dict]:
        """Returns:
            By principal, its verified parts; the file is read and verified
            once, at the hub's start, then every signed change updates the
            cache.
        """
        desk = self.access_desk
        with desk.lock:
            if desk.current is None:
                desk.current = self.verified_access()
                self.sync_radio_acl()
            return {principal: dict(parts) for principal, parts in desk.current.items()}

    def radio_acl(self) -> ModuleType | None:
        return script_module(self.scripts.skills / RADIO_ACL)

    def radio_names(self) -> ModuleType:
        """Returns:
            radio_acl(); ToolError NO_RADIO while it does not load.
        """
        acl = self.radio_acl()
        if acl is None:
            raise ToolError(NO_RADIO)
        return acl

    def sync_radio_acl(self) -> bool:
        """Returns:
            Whether the radio's ACL file holds every principal with a signed
            access, an issued token, its signed kind and no hold(), computed
            and written under the desk lock; False sets watched to None.
        """
        acl = self.radio_acl()
        if acl is None:
            return False
        with self.access_desk.lock:
            try:
                live = self.live_claims(acl)
                scopes = {person["id"]: person["scope"] for person in self.person_records()}
                entries = {principal: {"name": held["name"], "read": held["read"], "post": held["post"]}
                           for principal, parts in self.access_records().items()
                           if (held := parts.get("access")) and parts.get("token", {}).get("token") and principal in scopes
                           and (scopes[principal] == EXTERNAL) == (held["kind"] == access.EXTERNAL_KIND) and not self.hold(acl, principal, held["name"], live)}
                path, body = self.council / acl.FILE, json.dumps(acl.document(entries)).encode("utf-8")
                if (path.read_bytes() if path.exists() else (None if entries else body)) != body:
                    self.council.mkdir(mode=0o700, parents=True, exist_ok=True)
                    write_atomic(path, body)
            except OSError:
                self.access_desk.watched = None
                return False
        return True

    def watch_names(self) -> None:
        """Returns:
            Nothing; once the live_claims() and session_names() differ from
            those the radio ACL was last written for, sync_radio_acl() writes
            it and they count as written; a sync that fails is tried again at
            the next call.
        """
        acl = self.radio_acl()
        if acl is None:
            return
        seen = frozenset([*self.live_claims(acl), *self.session_names(False)])
        with self.access_desk.lock:
            if self.access_desk.watched != seen and self.sync_radio_acl():
                self.access_desk.watched = seen

    def live_claims(self, acl: ModuleType) -> list[str]:
        """Args:
            acl: radio_acl(), loaded.

        Returns:
            The names of the acl.claims() of the council that
            kvb-org-organize's council.py is_stale() holds live against the
            sessions of the host snapshot; of every claim while the snapshot
            is missing or stale, or while that script does not load or
            raises.
        """
        found = acl.claims(self.council)
        sessions = fresh_snapshot(self.agent_sessions, time.time())
        try:
            organize = script_module(self.scripts.skills / ORGANIZE) if sessions is not None else None
            live = {sid: record.get("name") for sid, record in (sessions or {}).items()}
            return [claim["name"] for claim in found if organize is None or not organize.is_stale(claim, live)]
        except Exception:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a broken organize script keeps every claim instead of failing the page
            return [claim["name"] for claim in found]

    def keep_part(self, part: str, item: dict, proof: dict) -> None:
        principal = item["principal"]
        with self.access_desk.lock:
            current = self.access_records()
            raw = read_json(self.access_file())
            entries = raw["principals"] if isinstance(raw, dict) and isinstance(raw.get("principals"), dict) else {}
            kept = entries.get(principal) if isinstance(entries.get(principal), dict) else {}
            entries[principal] = {**kept, part: {"item": item, "proof": proof}}
            write_atomic(self.access_file(), json.dumps({"principals": entries}).encode("utf-8"))
            shown = {key: value for key, value in item.items() if key != "token"}
            self.audit.append(f"principal.{part}", "operator", f"principal.{part}:{principal}", {**shown, "sha256": signing.item_hash(item)})
            current[principal] = {**current.get(principal, {}), part: item}
            self.access_desk.current = current
            self.sync_radio_acl()

    def principal_record(self, principal: object) -> dict:
        record = self.humans.get(principal) if isinstance(principal, str) and access.PRINCIPAL.fullmatch(principal) else None
        if record is None:
            raise ToolError(access.NO_PRINCIPAL)
        return record

    def session_names(self, fresh: bool) -> list[str]:
        """Args:
            fresh: whether only a fresh host snapshot counts.

        Returns:
            The name of every session record of the host snapshot file,
            fresh or stale; none while fresh asks for a fresh one it is not.
        """
        data = read_json(self.agent_sessions)
        records = data.get("sessions") if isinstance(data, dict) and (not fresh or fresh_snapshot(self.agent_sessions, time.time()) is not None) else None
        return [record["name"] for record in records.values() if isinstance(record, dict) and isinstance(record.get("name"), str)] if isinstance(records, dict) else []

    def known_names(self, principal: str, live: list[str], fresh: bool) -> list[str]:
        """Args:
            live: live_claims().
            fresh: session_names() of a fresh host snapshot only, the names
                a principal may address; else of any, the names that hold
                its own.

        Returns:
            The operator's name, every other principal's signed name, live
            and the session_names().
        """
        others = [parts["access"]["name"] for other, parts in self.access_records().items() if other != principal and "access" in parts]
        return [HUMAN, *others, *live, *self.session_names(fresh)]

    def hold(self, acl: ModuleType | None, principal: str, name: str, live: list[str]) -> str:
        """Args:
            live: live_claims().

        Returns:
            Why the principal may not send under name: NO_RADIO while the
            radio's acl.py does not load, TAKEN while name is acl.alike() one
            of the known_names() that hold it; "" for none.
        """
        if acl is None:
            return NO_RADIO
        return TAKEN if acl.alike(name, self.known_names(principal, live, False)) is not None else ""

    def taken_names(self, principal: str, acl: ModuleType) -> list[str]:
        """Returns:
            The names the principal's radio name may have no collision with
            to be signed: the known_names() that hold it, the name of every
            person with the operator role, every name the name registry holds
            for a session and the sender of every radio row that does not
            carry the principal's id.
        """
        operators = [person["name"] for person in self.person_records() if OPERATOR_ROLE in person["roles"]]
        registered = [entry["name"] for entry in self.names.listed() if not entry["session"].startswith(PSEUDO)]
        senders = [row.get("from") for row in read_rows(self.council / NEWS) if row.get("principal") != principal]
        return [*self.known_names(principal, self.live_claims(acl), False), *operators, *registered, *senders]

    def access_change(self, payload: dict) -> dict:
        """Returns:
            The access item of the payload for its slot; ToolError when it
            breaks access_problem(), names another principal's key, or gives
            the principal a new radio name that acl.authority() reads as an
            authority or that has an acl.collision() with taken_names().
        """
        record = self.principal_record(payload["principal"])
        item = access.access_item(record["id"], record["scope"] == EXTERNAL, payload, self.next_after("access", record["id"]))
        problem = access.access_problem(item)
        if problem:
            raise ToolError(f"access: {problem}")
        records = self.access_records()
        if any(parts["access"]["key"] == item["key"] for principal, parts in records.items() if principal != record["id"] and "access" in parts):
            raise ToolError("access: another principal holds this key")
        if records.get(record["id"], {}).get("access", {}).get("name") != item["name"]:
            acl = self.radio_names()
            if acl.authority(item["name"]):
                raise ToolError(f"access: the name may neither start with {acl.SUBAGENT} nor read as one of {', '.join((*acl.AUTHORITY, *acl.WORDS))}")
            if acl.collision(item["name"], self.taken_names(record["id"], acl)) is not None:
                raise ToolError(f"access: {TAKEN}")
        return item

    def sign_access(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ACCESS_FIELDS)
        return self.challenge_for([self.access_change(payload)])

    def confirm_access(self, body: bytes) -> dict:
        """Args:
            body: ACCESS_FIELDS and the proof over access_item(): radio
                name, key, the channels the principal reads and sends, its
                scope per area and whether tasks may be assigned to it, in
                one signature.

        Returns:
            {principal, kind, fingerprint} of the stored access.
        """
        payload = decode(body)
        expect(payload, (*ACCESS_FIELDS, "proof"))
        with self.access_desk.lock:
            item = self.access_change(payload)
            self.keep_part("access", item, self.operator_proven(payload["proof"], item))
        return {"principal": item["principal"], "kind": item["kind"], "fingerprint": agentkeys.fingerprint(agentkeys.raw_key(item["key"]))}

    def token_change(self, payload: dict) -> dict:
        record = self.principal_record(payload["principal"])
        if "access" not in self.access_records().get(record["id"], {}):
            raise ToolError("token: sign the principal's access first")
        item = access.token_item(record["id"], payload["token"], self.next_after("token", record["id"]))
        problem = access.token_problem(item)
        if problem:
            raise ToolError(f"token: {problem}")
        return item

    def sign_token(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, TOKEN_FIELDS)
        return self.challenge_for([self.token_change(payload)])

    def confirm_token(self, body: bytes) -> dict:
        """Args:
            body: {principal, token, proof}: token is the sha256 of the token
                the page drew and shows once, "" to revoke it; the hub
                never holds the token.

        Returns:
            {principal, issued}.
        """
        payload = decode(body)
        expect(payload, (*TOKEN_FIELDS, "proof"))
        with self.access_desk.lock:
            item = self.token_change(payload)
            self.keep_part("token", item, self.operator_proven(payload["proof"], item))
        return {"principal": item["principal"], "issued": bool(item["token"])}

    def assign_change(self, payload: dict) -> tuple[dict, dict]:
        record = self.principal_record(payload["principal"])
        held = self.access_records().get(record["id"], {}).get("access")
        if not access.offers(held):
            raise Unsigned(f"forbidden: {record['name']} is not assignable")
        task = payload["task"]
        row = read_register(self.council / REGISTER).get(task) if isinstance(task, str) else None
        if row is None or not editable(task, row):
            raise ToolError("task must name an open task of the register")
        return access.assign_item(task, record["id"]), held

    def sign_assign(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ASSIGN_FIELDS)
        return self.challenge_for([self.assign_change(payload)[0]])

    def confirm_assign(self, body: bytes) -> dict:
        """Args:
            body: {task, principal, proof}: the operator assigns the task to
                an assignable principal.

        Returns:
            {task, worker}, once rasci.py set the principal's radio name as
            worker.
        """
        payload = decode(body)
        expect(payload, (*ASSIGN_FIELDS, "proof"))
        item, held = self.assign_change(payload)
        self.operator_proven(payload["proof"], item)
        if self.scripts.run(RASCI, ["set", item["task"], f"--worker={held['name']}"])["code"] != 0:
            raise ToolError(RASCI_REFUSED)
        self.audit.append(access.ASSIGN_KIND, "operator", f"task:{item['task']}", item)
        return {"task": item["task"], "worker": held["name"]}

    def access_row(self, person: dict, parts: dict, acl: ModuleType | None, live: list[str]) -> dict:
        """Args:
            acl: radio_acl().
            live: live_claims(); held is the hold() of the signed name.
        """
        item = parts.get("access")
        external = person["scope"] == EXTERNAL
        return {
            "id": person["id"], "name": person["name"], "scope": person["scope"], "external": external, "kind": access.EXTERNAL_KIND if external else access.ACCESS_KIND,
            "held": self.hold(acl, person["id"], item["name"], live) if item else "",
            "radio": item["name"] if item else " ".join(agent(person["name"]).split()),
            "key": item["key"] if item else "", "fingerprint": agentkeys.fingerprint(agentkeys.raw_key(item["key"])) if item else "",
            "read": item["read"] if item else [], "post": item["post"] if item else [],
            "scopes": item["scopes"] if item else dict.fromkeys(access.AREAS, access.LEVELS[0]),
            "assignable": bool(access.offers(item)), "signed": item is not None, "issued": bool(parts.get("token", {}).get("token")), "offers": access.offers(item),
            "after": {part: self.next_after(part, person["id"]) for part in PARTS},
        }

    def externals_view(self) -> dict:
        """Returns:
            {principals, channels, areas, levels, kinds}: per principal its
            item kind, signed radio name, key and fingerprint, channels,
            scopes, assignability, whether a token is issued (never the
            token), why it may not send under its name (held) and the audit
            slot each next signature names; unsigned
            ones closed and not assignable. kinds names the token
            and assign item kinds the page computes what it signs from.
        """
        acl = self.radio_acl()
        records, live = self.access_records(), self.live_claims(acl) if acl else []
        return {"principals": [self.access_row(person, records.get(person["id"], {}), acl, live) for person in self.person_records()],
                "channels": list(CLASSES), "areas": list(access.AREAS), "levels": list(access.LEVELS),
                "kinds": {"token": access.TOKEN_KIND, "assign": access.ASSIGN_KIND}}

    def learning_rows(self) -> list[dict]:
        return access.learning_rows(read_json(self.humans.file.with_name(LEARNINGS_FILE)))

    def learnings_export(self) -> dict:
        """Returns:
            {learnings}: the shared ones only, the one label that leaves the
            host.
        """
        return {"learnings": access.leaving(self.learning_rows())}
