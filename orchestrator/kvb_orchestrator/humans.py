from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import re
import time
from pathlib import Path

from .accounts import EMAIL
from .clientfacts import (
    AVATAR_KEY,
    BOTS,
    HUMANS_WANTED,
    LOGIN,
    OP_USER,
    OPERATOR_KEY,
    PARTICIPANTS_LIMIT,
    RECORD_ID,
)
from .errors import Conflict, Missing, ToolError
from .fields import decode, expect
from .github import GITHUB, GITHUB_FILE, served
from .oidc import sso_identity
from .people import IDENTITY_KINDS, NEW_PRINCIPAL, folded, identity_key, roles_problem
from .records import epoch, read_json, write_atomic
from .signed import client_module, signing
from .transcripts import STREAM_CUT

shapes = client_module("matrix_jobs", {"signing": signing})

PERSON_KIND = "person"
PERSON_KEYS = ("kind", "action", "id", "name", "github", "openproject", "matrix")
PERSON_FIELDS = ("name", "github", "openproject", "matrix")
PERSON_IDS = ("github", "openproject", "matrix")
PERSON_ACTIONS = ("add", "remove")
NAME = re.compile(r"(?=[^\x00-\x1f\x7f]*\S)[^\x00-\x1f\x7f]{1,120}")
NODE = "person:"
OPENPROJECT = "openproject"
OPENPROJECT_FILE = "openproject.json"
SUGGESTIONS_LIMIT = 200
STATUS_FILE = "matrix-status.json"
NOT_SET_UP = "Matrix is not set up: the host client kvb-orchestrator-matrix has not reported a keyring token yet"
REASON_LIMIT = 300
MATRIX_SHOWN = 20
OUT, IN = "out", "in"
OPEN = ("queued", "running")
REPORTED = ("sent", "failed", "refused")
REPLIES_LIMIT = 200
ROOM = re.compile(r"![^\x00-\x20\x7f]{1,254}")
EVENT = re.compile(r"\$[^\x00-\x20\x7f]{1,254}")
HUMANS_ROUTE = "/api/humans"
HUMANS_SIGN = "/api/humans/sign"
AVATAR_ROUTE = re.compile(rf"/api/humans/({AVATAR_KEY})/avatar")
GRAVATAR_KEY = "gravatar_email"
GRAVATAR_KIND = "gravatar"
GRAVATAR_SIGN = "/api/humans/operator/sign"
GRAVATAR_ROUTE = "/api/humans/operator"
IDENTITIES_ROUTE = "/api/humans/identities"
IDENTITIES_SIGN = "/api/humans/identities/sign"
PRINCIPAL_ROUTE = "/api/humans/principal"
PRINCIPAL_SIGN = "/api/humans/principal/sign"
MATRIX_ROUTE = "/api/matrix"
MATRIX_SIGN = "/api/matrix/sign"
MATRIX_JOBS = "/api/matrix/jobs"
MATRIX_CLIENT = re.compile(r"/api/matrix/(?:(?P<job>[0-9a-f]{16})/(?P<verb>claim|report)|(?P<name>replies|status))")
BELT_SIGN = "/api/humans/belt/sign"
BELT_ROUTE = "/api/humans/belt"
HUMAN_ACTIONS = {
    HUMANS_SIGN: "sign_person", HUMANS_ROUTE: "confirm_person", IDENTITIES_SIGN: "sign_identity", IDENTITIES_ROUTE: "confirm_identity",
    GRAVATAR_SIGN: "sign_gravatar", GRAVATAR_ROUTE: "confirm_gravatar", MATRIX_SIGN: "sign_matrix", MATRIX_ROUTE: "send_matrix",
    PRINCIPAL_SIGN: "sign_principal", PRINCIPAL_ROUTE: "confirm_principal", BELT_SIGN: "sign_belt", BELT_ROUTE: "confirm_belt",
}
PRINCIPAL_KIND = "principal"
PRINCIPAL_KEYS = ("kind", "id", "scope", "roles")
PRINCIPAL_FIELDS = ("id", "scope", "roles")
ROLES_JOIN = ","
IDENTITY_KIND = "identity"
IDENTITY_KEYS = ("kind", "action", "identity", "value", "person")
IDENTITY_FIELDS = ("action", "identity", "value", "person")
IDENTITY_ACTIONS = ("assign", "release")
SAMPLES_CACHED = 8
CLIENT_READS = (HUMANS_WANTED, MATRIX_JOBS)


def person_item(action: str, record_id: str, name: str, github: str, openproject: str, matrix: str) -> dict:
    """Args:
        action: add for a new record, remove for a stored one.
        record_id: "" for add, the stored record's id for remove.
        name: the person's shown name.
        github: the GitHub login, "" for none.
        openproject: the OpenProject user id as digits, "" for none.
        matrix: the Matrix user id, "" for none.

    Returns:
        The item the operator's passkey signs; the hub stores or drops a
        person record only after a pinned key signed it.
    """
    return {"kind": PERSON_KIND, "action": action, "id": record_id, "name": name, "github": github, "openproject": openproject, "matrix": matrix}


def person_problem(item: object) -> str | None:
    """Returns:
        Why item is no valid person_item(), or None: each id is optional,
        but a record names at least one.
    """
    if not isinstance(item, dict) or set(item) != set(PERSON_KEYS) or item.get("kind") != PERSON_KIND or not all(isinstance(item[key], str) for key in PERSON_KEYS):
        return f"a person holds exactly {', '.join(PERSON_KEYS)} as text with kind {PERSON_KIND}"
    if item["action"] not in PERSON_ACTIONS:
        return f"action must be one of {', '.join(PERSON_ACTIONS)}"
    if (item["action"] == "add") != (item["id"] == "") or (item["id"] and not RECORD_ID.fullmatch(item["id"])):
        return "add names no id, remove the 16-hex id of the stored record"
    if not NAME.fullmatch(item["name"]):
        return "name must be one line of 1 to 120 characters"
    if item["github"] and not LOGIN.fullmatch(item["github"]):
        return "github must be a GitHub login"
    if item["openproject"] and not OP_USER.fullmatch(item["openproject"]):
        return "openproject must be the numeric id of an OpenProject user"
    if item["matrix"] and not shapes.matrix_user(item["matrix"]):
        return "matrix must be a Matrix user id @localpart:server"
    if not any(item[key] for key in PERSON_IDS):
        return "a person names at least one of a GitHub login, an OpenProject user and a Matrix id"
    return signing.encoding_problem(item, PERSON_KIND) or signing.hidden_problem(item, PERSON_KIND)


def identity_problem(kind: object, value: object) -> str | None:
    """Returns:
        Why value is no identity of kind, or None: a git author e-mail or a
        Claude account's e-mail, a GitHub login, a Matrix user id, the
        digits of an OpenProject user or an SSO identity, issuer|subject
        (228).
    """
    if kind not in IDENTITY_KINDS:
        return f"identity must be one of {', '.join(IDENTITY_KINDS)}"
    if not isinstance(value, str):
        return "value must be text"
    shapes_of = {"git_email": EMAIL.fullmatch, "claude": EMAIL.fullmatch, "github": LOGIN.fullmatch, "openproject": OP_USER.fullmatch, "matrix": shapes.matrix_user, "sso": sso_identity}
    shaped = shapes_of[kind](value)
    return None if shaped else f"value is no {kind} identity"


def identity_item(action: str, identity: str, value: str, person: str) -> dict:
    """Args:
        action: assign moves the identity to person, release drops it from
            whichever person holds it.
        identity: one of IDENTITY_KINDS.
        value: the e-mail, login, Matrix id or OpenProject user id.
        person: the 16-hex id of the person for assign, "" for release.

    Returns:
        The item the operator's passkey signs before the hub changes the
        mapping.
    """
    return {"kind": IDENTITY_KIND, "action": action, "identity": identity, "value": value, "person": person}


def identity_item_problem(item: object) -> str | None:
    if not isinstance(item, dict) or set(item) != set(IDENTITY_KEYS) or item.get("kind") != IDENTITY_KIND or not all(isinstance(item[key], str) for key in IDENTITY_KEYS):
        return f"an identity change holds exactly {', '.join(IDENTITY_KEYS)} as text with kind {IDENTITY_KIND}"
    if item["action"] not in IDENTITY_ACTIONS:
        return f"action must be one of {', '.join(IDENTITY_ACTIONS)}"
    if (item["action"] == "assign") != bool(RECORD_ID.fullmatch(item["person"])) or (item["action"] == "release" and item["person"]):
        return "assign names the 16-hex id of a person, release names none"
    return identity_problem(item["identity"], item["value"]) or signing.encoding_problem(item, IDENTITY_KIND) or signing.hidden_problem(item, IDENTITY_KIND)


def principal_item(record_id: str, scope: str, roles: list[str]) -> dict:
    """Args:
        record_id: the 16-hex id of a person record.
        scope: internal or external.
        roles: the roles it holds, as people.roles_problem() accepts them.

    Returns:
        The item the operator's passkey signs before the hub changes the
        principal's scope or roles; the roles join to one text.
    """
    return {"kind": PRINCIPAL_KIND, "id": record_id, "scope": scope, "roles": ROLES_JOIN.join(roles)}


def principal_problem(record_id: object, scope: object, roles: object) -> str | None:
    if not isinstance(record_id, str) or not RECORD_ID.fullmatch(record_id):
        return "id must be the 16-hex id of a person record"
    return roles_problem(scope, roles)


def participants(records: list[dict], authors: dict[str, int], users: list[dict], accounts: list[str]) -> list[dict]:
    """Args:
        records: the stored people with their identities, scope and roles.
        authors: github_authors() of the GitHub sample.
        users: openproject_users() of the OpenProject sample.
        accounts: the e-mails of the Claude accounts.

    Returns:
        Every identity a person holds or a sample names, once per kind and
        value: {kind, value, label, person (its id, "" while unmapped),
        sources, items, scope, roles}, sorted by kind in IDENTITY_KINDS
        order, then label; a mapped identity takes its person's scope and
        roles, an unmapped outside account is NEW_PRINCIPAL (external).
    """
    rows: dict[tuple[str, str], dict] = {}
    for record in records:
        for identity in record["identities"]:
            rows[(identity["kind"], identity_key(identity["kind"], identity["value"]))] = {**identity, "label": identity["value"], "person": record["id"], "sources": ["mapping"], "items": 0,
                                                                   "scope": record["scope"], "roles": record["roles"]}

    def seen(kind: str, value: str, label: str, source: str, items: int) -> None:
        row = rows.setdefault((kind, identity_key(kind, value)), {"kind": kind, "value": value, "label": label, "person": "", "sources": [], "items": 0, "scope": NEW_PRINCIPAL["scope"], "roles": [*NEW_PRINCIPAL["roles"]]})
        row.update({"label": label if row["label"] == row["value"] else row["label"], "items": row["items"] + items})
        row["sources"] = [*row["sources"], source] if source not in row["sources"] else row["sources"]

    for login, count in authors.items():
        seen("github", login, login, "github", count)
    for user in users:
        seen("openproject", user["id"], user["name"], OPENPROJECT, 0)
    for email in accounts:
        seen("claude", email, email, "accounts", 0)
    return sorted(rows.values(), key=lambda row: (IDENTITY_KINDS.index(row["kind"]), row["label"].lower(), row["value"]))[:PARTICIPANTS_LIMIT]


@functools.lru_cache(maxsize=SAMPLES_CACHED)
def cached_sample(path: str, mtime_ns: int, size: int) -> object:
    return read_json(Path(path))


def sample(path: Path) -> object:
    """Returns:
        The host sample at path, parsed once per change of its mtime and
        size, so every state poll reads the participants without parsing
        the file again; None while it is missing.
    """
    try:
        info = path.stat()
    except OSError:
        return None
    return cached_sample(str(path), info.st_mtime_ns, info.st_size)


def bot(login: str) -> bool:
    return login.lower() in BOTS


def github_authors(view: dict) -> dict[str, int]:
    """Args:
        view: github.served() of the host sample.

    Returns:
        Per GitHub login the number of sampled PRs and issues it opened,
        without bots and without the operator's own login (the viewer).
    """
    viewer = str(view.get("viewer") or "").lower()
    counts: dict[str, int] = {}
    rows = [row for name in ("prs", "issues") if isinstance(view.get(name), list) for row in view[name]]
    for row in rows:
        login = row.get("author") if isinstance(row, dict) else None
        if isinstance(login, str) and LOGIN.fullmatch(login) and not bot(login) and login.lower() != viewer:
            counts[login] = counts.get(login, 0) + 1
    return counts


def openproject_users(raw: object) -> list[dict]:
    """Args:
        raw: the OpenProject host sample, {"users": [{id, name, login?}]},
            as client/openproject.py writes it (requirement 145).

    Returns:
        Its users as {id (digits), name, login ("" for none)}; malformed
        rows are dropped.
    """
    rows = raw.get("users") if isinstance(raw, dict) else None
    users = []
    for row in rows if isinstance(rows, list) else []:
        user_id = row.get("id") if isinstance(row, dict) else None
        user_id = str(user_id) if isinstance(user_id, int) and not isinstance(user_id, bool) else user_id
        name = row.get("name") if isinstance(row, dict) else None
        if isinstance(user_id, str) and OP_USER.fullmatch(user_id) and isinstance(name, str) and NAME.fullmatch(name):
            login = row.get("login")
            users.append({"id": user_id, "name": name, "login": login if isinstance(login, str) and LOGIN.fullmatch(login) else ""})
    return users


def held(records: list[dict], kind: str) -> set[str]:
    """Returns:
        The folded values of kind every record holds, its identities and its
        first value of kind alike.
    """
    found = {folded(identity["value"]) for record in records for identity in record.get("identities", []) if identity["kind"] == kind}
    return found | {folded(record[kind]) for record in records if record.get(kind)}


def suggestions(authors: dict[str, int], users: list[dict], records: list[dict]) -> list[dict]:
    """Args:
        authors: github_authors().
        users: openproject_users().
        records: the stored person records.

    Returns:
        One suggestion per GitHub author and OpenProject user no record
        names yet, an OpenProject user whose login equals a GitHub login
        merged into that author's suggestion; most items first.
    """
    taken_logins = held(records, "github")
    taken_users = held(records, "openproject")
    found: dict[str, dict] = {}
    for login, count in authors.items():
        if login.lower() not in taken_logins:
            found[f"gh:{login.lower()}"] = {"name": login, "github": login, "openproject": "", "matrix": "", "sources": ["github"], "items": count}
    for user in users:
        if user["id"] in taken_users:
            continue
        twin = found.get(f"gh:{user['login'].lower()}") if user["login"] else None
        if twin is not None:
            twin.update({"name": user["name"], "openproject": user["id"], "sources": ["github", OPENPROJECT]})
        elif not user["login"] or user["login"].lower() not in taken_logins:
            found[f"op:{user['id']}"] = {"name": user["name"], "github": "", "openproject": user["id"], "matrix": "", "sources": [OPENPROJECT], "items": 0}
    return sorted(found.values(), key=lambda row: (-row["items"], row["name"].lower()))[:SUGGESTIONS_LIMIT]


def gravatar_item(email: str) -> dict:
    """Args:
        email: the operator's Gravatar e-mail, "" to forget it.

    Returns:
        The item the operator's passkey signs before the hub keeps it.
    """
    return {"kind": GRAVATAR_KIND, "email": email}


def gravatar_problem(item: object) -> str | None:
    if not isinstance(item, dict) or set(item) != {"kind", "email"} or item.get("kind") != GRAVATAR_KIND or not isinstance(item.get("email"), str):
        return f"the item holds exactly kind {GRAVATAR_KIND} and email as text"
    if item["email"] and not EMAIL.fullmatch(item["email"]):
        return "email must be an address like name@example.org, or empty"
    return signing.hidden_problem(item, GRAVATAR_KIND)


def node_of(record: dict, avatar: bool, rows: list[dict], belt: dict) -> dict:
    """Args:
        record: a person record.
        avatar: whether a picture of the person is kept.
        rows: its Matrix messages, oldest first.
        belt: {key, after, signed}: beltsigning.belt_key(), the audit slot its next signed belt names and the belt the operator
            signed for it, "" for none.

    Returns:
        The person as a principal of the Agents graph, the shape of a
        session's node (scope and roles included) plus person (its ids,
        every identity it holds, whether an avatar is kept and belt) and
        matrix (its last MATRIX_SHOWN messages, oldest first).
    """
    names = list(dict.fromkeys(name for name in (record["name"], record["github"], record["matrix"]) if name))
    person = {**{key: record[key] for key in ("id", *PERSON_IDS)}, "identities": record.get("identities", [])}
    return {
        "id": f"{NODE}{record['id']}", "kind": PERSON_KIND, "parent": None, "label": record["name"], "names": names,
        "timeline": [{"name": record["name"], "since": record["created_ts"]}], "tasks": [], "claims": [], "scope": record["scope"], "roles": record["roles"],
        "person": {**person, "avatar": avatar, "belt": belt}, "matrix": rows[-MATRIX_SHOWN:],
    }


def matrix_row(record: dict) -> dict:
    return {key: record.get(key) for key in ("id", "direction", "text", "status", "output", "created_ts")}


def checked_reply(raw: object, people: dict[str, dict]) -> dict | None:
    """Args:
        raw: one reply as the host client posts it: {user, room, event,
            text, ts}.
        people: the person records by Matrix id.

    Returns:
        The reply with its person, or None for a malformed one or one from a
        Matrix id no record names.
    """
    if not isinstance(raw, dict) or set(raw) != {"user", "room", "event", "text", "ts"}:
        return None
    user, room, event, text = raw["user"], raw["room"], raw["event"], raw["text"]
    shaped = isinstance(room, str) and ROOM.fullmatch(room) and isinstance(event, str) and EVENT.fullmatch(event) and isinstance(text, str) and text.strip() and len(text) <= shapes.TEXT_LIMIT
    if not shaped or user not in people or epoch(raw["ts"]) is None or signing.encoding_problem(text, "text"):
        return None
    return {"person": people[user]["id"], "user": user, "room": room, "event": event, "text": text, "ts": epoch(raw["ts"])}


class Humans:
    def person_records(self) -> list[dict]:
        return self.humans.listed()

    def human_view(self) -> dict:
        """Returns:
            {people, participants, operator, matrix, belt}: every confirmed
            person as node_of(), every participant() with the person it maps
            to and, unmapped, the key of its cached picture ("" for none),
            operator {avatar}: whether a picture of the operator is cached,
            the Matrix status the host client reported last, and belt
            {names, kind}: the belts the principal sheet offers and the kind
            of the item the passkey signs for one.
        """
        by_person: dict[str, list[dict]] = {}
        for record in self.matrix.listed():
            by_person.setdefault(record["person"], []).append(matrix_row(record))
        records = self.person_records()
        signed = self.signed_belts()
        people = [node_of(record, self.kept_avatar(record) is not None, sorted(by_person.get(record["id"], []), key=lambda row: row["created_ts"]), self.belt_view(record, signed)) for record in records]
        operator = {"avatar": self.kept_picture(self.operator_avatar(), "") is not None}
        return {"people": people, "participants": self.participant_rows(records), "operator": operator, "matrix": self.matrix_status(), "belt": self.belt_choices()}

    def sampled_participants(self, records: list[dict]) -> list[dict]:
        github = sample(self.kept / GITHUB / GITHUB_FILE)
        accounts = [account["email"] for account in self.accounts.ledger.listed() if isinstance(account.get("email"), str)]
        users = openproject_users(sample(self.kept / OPENPROJECT / OPENPROJECT_FILE))
        return participants(records, github_authors(github if isinstance(github, dict) else {}), users, accounts)

    def humans_page(self) -> dict:
        """Returns:
            human_view() plus suggestions() from the GitHub sample and the
            OpenProject sample.
        """
        view = served(self.kept / GITHUB, "")
        users = openproject_users(read_json(self.kept / OPENPROJECT / OPENPROJECT_FILE))
        return {**self.human_view(), "suggestions": suggestions(github_authors(view), users, self.person_records())}

    def gravatar_change(self, payload: dict) -> dict:
        email = payload["email"].strip() if isinstance(payload["email"], str) else payload["email"]
        item = gravatar_item(email)
        problem = gravatar_problem(item)
        if problem:
            raise ToolError(f"gravatar: {problem}")
        return item

    def sign_gravatar(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("email",))
        return self.challenge_for([self.gravatar_change(payload)])

    def confirm_gravatar(self, body: bytes) -> dict:
        """Args:
            body: {"email", "proof"}: the operator's Gravatar e-mail, "" to
                forget it, and the proof over gravatar_item().

        Returns:
            {"email"}: the e-mail kept, once a pinned key signed it.
        """
        payload = decode(body)
        expect(payload, ("email", "proof"))
        item = self.gravatar_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        self.humans.keep_profile(GRAVATAR_KEY, item["email"], proof, time.time())
        self.log.add({"kind": "approval", "title": "Gravatar e-mail set" if item["email"] else "Gravatar e-mail removed", "text": "", "ref": {"person": OPERATOR_KEY}})
        return {"email": item["email"]}

    def person_change(self, payload: dict) -> dict:
        item = person_item(*(payload.get(key) for key in ("action", "id", *PERSON_FIELDS)))
        problem = person_problem(item)
        if problem:
            raise ToolError(f"person: {problem}")
        if item["action"] == "remove":
            stored = self.humans.get(item["id"])
            if stored is None or any(stored[key] != item[key] for key in PERSON_FIELDS):
                raise ToolError("remove names a stored person record exactly as it is")
            return item
        self.unique_person(item, self.person_records())
        return item

    def unique_person(self, item: dict, records: list[dict]) -> None:
        for key in PERSON_IDS:
            clash = next((record for record in records if item[key] and folded(item[key]) in held([record], key)), None)
            if clash is not None:
                raise Conflict({"reason": f"{clash['name']} already holds {key} {item[key]}", "id": clash["id"]})

    def identity_change(self, payload: dict) -> dict:
        item = identity_item(*(payload.get(key) for key in IDENTITY_FIELDS))
        problem = identity_item_problem(item)
        if problem:
            raise ToolError(f"identity: {problem}")
        if item["action"] == "assign" and self.humans.get(item["person"]) is None:
            raise ToolError("person must name a confirmed person record")
        if item["action"] == "release" and self.humans.holder(item["identity"], item["value"]) is None:
            raise ToolError(f"no person holds {item['identity']} {item['value']}")
        return item

    def sign_identity(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, IDENTITY_FIELDS)
        return self.challenge_for([self.identity_change(payload)])

    def confirm_identity(self, body: bytes) -> dict:
        """Args:
            body: the identity_item() fields and the proof over that item.

        Returns:
            {identity, value, person, before}: the mapping after the change
            and the person that held the identity before ("" for none), only
            once a pinned key signed exactly this item, used here for the
            first time.
        """
        payload = decode(body)
        expect(payload, (*IDENTITY_FIELDS, "proof"))
        item = self.identity_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        try:
            before = self.humans.assign(item["identity"], item["value"], item["person"], proof) if item["action"] == "assign" else self.humans.release(item["identity"], item["value"])
        except KeyError:
            raise Missing(item["person"]) from None
        target = self.humans.get(item["person"]) if item["person"] else None
        title = f"Identity mapped to {target['name']}" if target else "Identity released"
        self.log.add({"kind": "approval", "title": title, "text": f"{item['identity']} {item['value']}", "ref": {"person": item["person"] or before or ""}})
        return {"identity": item["identity"], "value": item["value"], "person": item["person"], "before": before or ""}

    def principal_change(self, payload: dict) -> dict:
        problem = principal_problem(payload["id"], payload["scope"], payload["roles"])
        if problem:
            raise ToolError(f"principal: {problem}")
        if self.humans.get(payload["id"]) is None:
            raise ToolError("id must name a confirmed person record")
        return principal_item(payload["id"], payload["scope"], payload["roles"])

    def sign_principal(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, PRINCIPAL_FIELDS)
        return self.challenge_for([self.principal_change(payload)])

    def confirm_principal(self, body: bytes) -> dict:
        """Args:
            body: {"id", "scope", "roles", "proof"}: the person record, its
                new scope and roles (a list in ROLES order) and the proof
                over principal_item().

        Returns:
            {id, scope, roles, before}: the principal after the change and
            its scope and roles before, only once a pinned key signed
            exactly this item, used here for the first time.
        """
        payload = decode(body)
        expect(payload, (*PRINCIPAL_FIELDS, "proof"))
        item = self.principal_change(payload)
        self.operator_proven(payload["proof"], item)
        record = self.humans.get(item["id"])
        if record is None or not self.humans.keep_principal(item["id"], payload["scope"], payload["roles"]):
            raise Missing(item["id"])
        self.sync_radio_acl()
        self.log.add({"kind": "approval", "title": f"Principal changed: {record['name']}", "text": f"{item['scope']} · {item['roles']}", "ref": {"person": item["id"]}})
        return {"id": item["id"], "scope": item["scope"], "roles": payload["roles"], "before": {"scope": record["scope"], "roles": record["roles"]}}

    def sign_person(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("action", "id", *PERSON_FIELDS))
        return self.challenge_for([self.person_change(payload)])

    def confirm_person(self, body: bytes) -> dict:
        """Args:
            body: the person_item() fields and the proof over that item.

        Returns:
            {"id", "action"}: the record added or removed, only once a
            pinned key signed exactly this item, used here for the first
            time.
        """
        payload = decode(body)
        expect(payload, ("action", "id", *PERSON_FIELDS, "proof"))
        item = self.person_change(payload)
        proof = self.operator_proven(payload["proof"], item)
        if item["action"] == "remove":
            self.humans.remove(item["id"])
            self.sync_radio_acl()
            self.log.add({"kind": "approval", "title": f"Person removed: {item['name']}", "text": "", "ref": {"person": item["id"]}})
            return {"id": item["id"], "action": "remove"}
        fields = {key: item[key] for key in PERSON_FIELDS}
        record = self.humans.add_checked({**fields, "proof": proof, "created_ts": time.time()}, lambda records: self.unique_person(item, records))
        self.log.add({"kind": "approval", "title": f"Person confirmed: {item['name']}", "text": " · ".join(item[key] for key in PERSON_IDS if item[key]), "ref": {"person": record["id"]}})
        return {"id": record["id"], "action": "add"}

    def status_file(self) -> Path:
        return self.humans.file.with_name(STATUS_FILE)

    def matrix_status(self) -> dict:
        raw = read_json(self.status_file())
        if not isinstance(raw, dict) or not isinstance(raw.get("ready"), bool):
            return {"ready": False, "reason": NOT_SET_UP, "t": None}
        return {"ready": raw["ready"], "reason": str(raw.get("reason", ""))[:REASON_LIMIT], "t": epoch(raw.get("t"))}

    def matrix_target(self, payload: dict) -> dict:
        record = self.humans.get(payload["person"]) if isinstance(payload["person"], str) and RECORD_ID.fullmatch(payload["person"]) else None
        if record is None:
            raise ToolError("person must name a confirmed person record")
        if not record["matrix"]:
            raise ToolError(f"{record['name']} has no Matrix id")
        if payload["user"] != record["matrix"]:
            raise ToolError(f"{record['name']}'s Matrix id changed since the page showed it: reload the page")
        status = self.matrix_status()
        if not status["ready"]:
            raise ToolError(status["reason"] or NOT_SET_UP)
        item = shapes.matrix_item(record["id"], record["matrix"], payload["text"].strip() if isinstance(payload["text"], str) else payload["text"])
        problem = shapes.matrix_problem(item)
        if problem:
            raise ToolError(f"Matrix message: {problem}")
        return item

    def sign_matrix(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("person", "user", "text"))
        return self.challenge_for([self.matrix_target(payload)])

    def send_matrix(self, body: bytes) -> dict:
        """Args:
            body: {"person", "user", "text", "proof"}: user the Matrix id
                the page showed for the person, which must still be its
                record's.

        Returns:
            {"id", "status": "queued"}: the job the host client picks up; the
            hub never talks to the homeserver, the host verifies the
            signature again before it sends.
        """
        payload = decode(body)
        expect(payload, ("person", "user", "text", "proof"))
        item = self.matrix_target(payload)
        proof = self.proven(payload["proof"], [item])
        record = self.humans.get(item["person"])
        job = self.matrix.add({"direction": OUT, "person": item["person"], "user": item["user"], "text": item["text"], "item": item, "proof": proof, "status": "queued", "output": "", "created_ts": time.time()})
        self.log.add({"kind": "matrix", "agent": record["name"], "now": record["name"], "session": f"{NODE}{record['id']}", "title": f"Matrix to {record['name']} signed", "text": item["text"][:STREAM_CUT], "ref": {"person": record["id"], "id": job["id"], "direction": OUT, "status": "queued"}})
        return {"id": job["id"], "status": "queued"}

    def matrix_jobs(self) -> dict:
        """Returns:
            {jobs, people}: the queued outgoing messages with item and proof,
            and every person's Matrix id, whose direct room the host client
            reads replies from.
        """
        jobs = [{"id": record["id"], "item": record["item"], "proof": record["proof"]} for record in self.matrix.listed() if record["direction"] == OUT and record["status"] == "queued"]
        people = [{"person": record["id"], "user": record["matrix"]} for record in self.person_records() if record["matrix"]]
        return {"jobs": jobs, "people": people}

    def matrix_client(self, path: str, body: bytes) -> dict:
        found = MATRIX_CLIENT.fullmatch(path)
        payload = decode(body)
        if found["verb"] == "claim":
            record, moved = self.matrix.transition(found["job"], "queued", {"status": "running", "started": time.time()})
            if record is None or record["direction"] != OUT:
                raise Missing(found["job"])
            if not moved:
                raise Conflict({"status": record["status"]})
            return {"id": record["id"], "item": record["item"], "proof": record["proof"]}
        if found["verb"] == "report":
            return self.matrix_report(found["job"], payload)
        if found["name"] == "status":
            return self.matrix_reported(payload)
        return self.matrix_replies(payload)

    def matrix_report(self, job_id: str, payload: dict) -> dict:
        expect(payload, ("status", "output"))
        if payload["status"] not in REPORTED or not isinstance(payload["output"], str):
            raise ToolError(f"status must be one of {', '.join(REPORTED)} and output text")
        record, moved = self.matrix.transition(job_id, "running", {"status": payload["status"], "output": payload["output"][:REASON_LIMIT], "finished": time.time()})
        if record is None:
            raise Missing(job_id)
        if not moved:
            raise Conflict({"status": record["status"]})
        self.log.add({"kind": "matrix", "title": f"Matrix message {payload['status']}", "text": payload["output"][:REASON_LIMIT], "ref": {"person": record["person"], "id": job_id, "direction": OUT, "status": payload["status"]}})
        return {"id": job_id, "status": payload["status"]}

    def matrix_reported(self, payload: dict) -> dict:
        expect(payload, ("ready", "reason"))
        if not isinstance(payload["ready"], bool) or not isinstance(payload["reason"], str):
            raise ToolError("ready must be true or false and reason text")
        status = {"ready": payload["ready"], "reason": payload["reason"][:REASON_LIMIT], "t": time.time()}
        write_atomic(self.status_file(), json.dumps(status).encode("utf-8"))
        return status

    def matrix_replies(self, payload: dict) -> dict:
        """Args:
            payload: {"replies"}: the messages the host client's /sync found
                from a person in that person's direct room.

        Returns:
            {"stored"}: how many were new; each new one is kept once, by its
            event id, and shown in the Stream.
        """
        expect(payload, ("replies",))
        raw = payload["replies"]
        if not isinstance(raw, list) or len(raw) > REPLIES_LIMIT:
            raise ToolError(f"replies must be a list of at most {REPLIES_LIMIT}")
        people = {record["matrix"]: record for record in self.person_records() if record["matrix"]}
        stored = 0
        for reply in filter(None, (checked_reply(entry, people) for entry in raw)):
            reply_id = hashlib.sha256(reply["event"].encode("utf-8")).hexdigest()[:16]
            if self.matrix.get(reply_id) is not None:
                continue
            self.matrix.insert(reply_id, {**reply, "direction": IN, "status": "received", "output": "", "created_ts": reply["ts"]})
            record = people[reply["user"]]
            with contextlib.suppress(OSError):
                self.log.add({"kind": "matrix", "agent": record["name"], "now": record["name"], "session": f"{NODE}{record['id']}", "title": f"Matrix reply from {record['name']}", "text": reply["text"][:STREAM_CUT], "ref": {"person": record["id"], "id": reply_id, "direction": IN}})
            stored += 1
        return {"stored": stored}
