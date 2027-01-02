from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import astuple, dataclass
from pathlib import Path

from .ledger import unused
from .records import read_json, stamp
from .sqlitedb import Database

PEOPLE_DB = "people.db"
IDENTITY_KINDS = ("git_email", "github", "matrix", "openproject", "claude", "sso", "email", "radio")
EXACT_KINDS = ("sso",)
RECORD_KINDS = ("github", "openproject", "matrix")
IMPORTED = ".imported"
INTERNAL, EXTERNAL = "internal", "external"
SCOPES = (INTERNAL, EXTERNAL)
OPERATOR_ROLE, AGENT_ROLE, GUEST_ROLE = "operator", "agent", "guest"
ROLES = (OPERATOR_ROLE, AGENT_ROLE, GUEST_ROLE)
EXTERNAL_ROLES = (GUEST_ROLE,)
NEW_PRINCIPAL = {"scope": EXTERNAL, "roles": [GUEST_ROLE]}
MIGRATED_PRINCIPAL = {"scope": INTERNAL, "roles": [GUEST_ROLE]}
PRINCIPAL_COLUMNS = (
    ("scope", f"ALTER TABLE people ADD COLUMN scope TEXT NOT NULL DEFAULT '{MIGRATED_PRINCIPAL['scope']}' CHECK (scope IN ('{INTERNAL}', '{EXTERNAL}'))"),
    ("roles", f"ALTER TABLE people ADD COLUMN roles TEXT NOT NULL DEFAULT '{json.dumps(MIGRATED_PRINCIPAL['roles'])}'"),
)
IDENTITY_COLUMNS = (("proof", "ALTER TABLE identities ADD COLUMN proof TEXT NOT NULL DEFAULT 'null'"),)
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS people (id TEXT PRIMARY KEY, name TEXT NOT NULL, created TEXT NOT NULL, created_ts REAL NOT NULL, proof TEXT NOT NULL)",
    ("CREATE TABLE IF NOT EXISTS identities (seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, value TEXT NOT NULL, folded TEXT NOT NULL, "
     "person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE, UNIQUE (kind, folded))"),
    "CREATE TABLE IF NOT EXISTS profile (key TEXT PRIMARY KEY, value TEXT NOT NULL, proof TEXT NOT NULL, ts REAL NOT NULL)",
    ("CREATE TABLE IF NOT EXISTS grants (principal TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE, service TEXT NOT NULL, target TEXT NOT NULL, "
     "item TEXT NOT NULL, proof TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY (principal, service, target))"),
    ("CREATE TABLE IF NOT EXISTS credentials (principal TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE, service TEXT NOT NULL, url TEXT NOT NULL, "
     "state TEXT NOT NULL CHECK (state IN ('queued', 'stored', 'failed', 'revoking', 'revoked')), reason TEXT NOT NULL, ts REAL NOT NULL, PRIMARY KEY (principal, service))"),
)
CREDENTIAL_STATES = ("queued", "stored", "failed", "revoking", "revoked")


@dataclass(frozen=True, slots=True)
class CredentialState:
    """Args:
        principal: the person the credential belongs to.
        service: the service it opens.
        url: that service's address.
        state: one of CREDENTIAL_STATES.
        reason: why it is in that state, "" for none.
        ts: the moment it came into that state.
    """

    principal: str
    service: str
    url: str
    state: str
    reason: str
    ts: float


def folded(value: str) -> str:
    return value.strip().lower()


def parsed(text: str) -> object:
    """Returns:
        The JSON text as a value, None for text that holds no JSON.
    """
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def identity_key(kind: str, value: str) -> str:
    """Returns:
        The value an identity of kind is stored and matched by: an sso
        identity byte-exact, since an OIDC subject is case-sensitive, every
        other kind folded().
    """
    return value if kind in EXACT_KINDS else folded(value)


def elsewhere(identity: dict) -> bool:
    """Args:
        identity: {kind, value}.

    Returns:
        Whether it is one on a further OpenProject instance (375), which the
        record, its picture and the agents' own copy know nothing of.
    """
    return identity["kind"] == "openproject" and "@" in identity["value"]


def roles_problem(scope: object, roles: object) -> str | None:
    """Args:
        scope: one of SCOPES.
        roles: the principal's roles, each of ROLES once, in ROLES order.

    Returns:
        Why the pair is no principal, or None; an external principal holds
        EXTERNAL_ROLES only.
    """
    if scope not in SCOPES:
        return f"scope must be one of {', '.join(SCOPES)}"
    if not isinstance(roles, list) or not roles or any(role not in ROLES for role in roles) or roles != sorted(set(roles), key=ROLES.index):
        return f"roles must name at least one of {', '.join(ROLES)}, each once, in that order"
    if scope == EXTERNAL and any(role not in EXTERNAL_ROLES for role in roles):
        return f"an external principal holds only {', '.join(EXTERNAL_ROLES)}"
    return None


def identities_of(fields: dict) -> list[dict]:
    """Args:
        fields: a person record as Ledger callers pass it: github,
            openproject and matrix as text, "" for none, and optionally
            identities as [{kind, value}].

    Returns:
        Every identity the fields name, the listed ones first, each kind and
        value once.
    """
    listed = [*fields.get("identities", []), *({"kind": kind, "value": fields.get(kind, "")} for kind in RECORD_KINDS)]
    seen, found = set(), []
    for identity in listed:
        key = (identity["kind"], identity_key(identity["kind"], identity["value"]))
        if identity["value"] and key not in seen:
            seen.add(key)
            found.append({"kind": identity["kind"], "value": identity["value"]})
    return found


class People(Database):
    """Args:
        file: the people database, next to the audit database; one from
            before requirement 226 gains each person's principal scope and
            roles as MIGRATED_PRINCIPAL.
        legacy: the humans.json of the person ledger before requirement 192;
            its records move in once while the database holds no person, and
            the file is renamed with IMPORTED after.
    """

    def __init__(self, file: Path, legacy: Path) -> None:
        super().__init__(file, SCHEMA)
        self.migrated()
        self.imported(legacy)

    def migrated(self) -> None:
        with self.transaction() as db:
            for table, added in (("people", PRINCIPAL_COLUMNS), ("identities", IDENTITY_COLUMNS)):
                columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                for name, statement in added:
                    if name not in columns:
                        db.execute(statement)

    def imported(self, legacy: Path) -> None:
        raw = read_json(legacy) if legacy.is_file() else None
        if not isinstance(raw, dict):
            return
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM people LIMIT 1").fetchone() is not None:
                return
            for record in sorted(raw.values(), key=lambda record: (record.get("created", ""), record.get("id", ""))):
                self.inserted(db, record["id"], {**record, **MIGRATED_PRINCIPAL})
        legacy.rename(legacy.with_name(legacy.name + IMPORTED))

    def inserted(self, db: sqlite3.Connection, person_id: str, fields: dict) -> None:
        principal = {key: fields.get(key, NEW_PRINCIPAL[key]) for key in NEW_PRINCIPAL}
        db.execute("INSERT INTO people (id, name, created, created_ts, proof, scope, roles) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (person_id, fields["name"], fields.get("created") or stamp(), float(fields.get("created_ts") or 0.0), json.dumps(fields.get("proof")),
                    principal["scope"], json.dumps(principal["roles"])))
        for identity in identities_of(fields):
            db.execute("INSERT INTO identities (kind, value, folded, person) VALUES (?, ?, ?, ?)", (identity["kind"], identity["value"], identity_key(identity["kind"], identity["value"]), person_id))

    def records(self, db: sqlite3.Connection, where: str, args: tuple) -> list[dict]:
        rows = db.execute(f"SELECT id, name, created, created_ts, proof, scope, roles FROM people {where} ORDER BY created, id", args).fetchall()
        held: dict[str, list[dict]] = {}
        for identity in db.execute("SELECT kind, value, person FROM identities ORDER BY seq"):
            held.setdefault(identity["person"], []).append({"kind": identity["kind"], "value": identity["value"]})
        found = []
        for row in rows:
            identities = held.get(row["id"], [])
            first = {kind: next((identity["value"] for identity in identities if identity["kind"] == kind and not elsewhere(identity)), "") for kind in RECORD_KINDS}
            found.append({"id": row["id"], "name": row["name"], "created": row["created"], "created_ts": row["created_ts"], "proof": json.loads(row["proof"]), **first, "identities": identities,
                          "scope": row["scope"], "roles": json.loads(row["roles"])})
        return found

    def listed(self) -> list[dict]:
        """Returns:
            Every person, oldest first, as the person ledger served it (id,
            name, created, created_ts, proof, the first github, openproject
            and matrix identity or ""), plus identities: every identity it
            holds as {kind, value} in the order they were mapped, and its
            principal scope and roles.
        """
        with self.reading() as db:
            return self.records(db, "", ())

    def get(self, person_id: str) -> dict | None:
        with self.reading() as db:
            found = self.records(db, "WHERE id = ?", (person_id,))
        return found[0] if found else None

    def add(self, fields: dict) -> dict:
        with self.transaction() as db:
            taken = {row["id"]: {} for row in db.execute("SELECT id FROM people")}
            person_id = unused(taken)
            self.inserted(db, person_id, fields)
        return self.get(person_id)

    def add_checked(self, fields: dict, check: Callable[[list[dict]], None]) -> dict:
        """Args:
            fields: the person to add.
            check: raises to refuse it; it sees every person under the lock
                the add holds.
        """
        with self.lock:
            check(self.listed())
            return self.add(fields)

    def remove(self, person_id: str) -> bool:
        with self.transaction() as db:
            return db.execute("DELETE FROM people WHERE id = ?", (person_id,)).rowcount > 0

    def keep_principal(self, person_id: str, scope: str, roles: list[str]) -> bool:
        """Returns:
            Whether a person of person_id took the scope and roles; the
            caller checked them with roles_problem() and the operator's
            signature.
        """
        with self.transaction() as db:
            return db.execute("UPDATE people SET scope = ?, roles = ? WHERE id = ?", (scope, json.dumps(roles), person_id)).rowcount > 0

    def identity_rows(self, kind: str) -> list[dict]:
        """Returns:
            Every identity of kind as {value, person, proof}, oldest first;
            proof is the passkey proof stored with the mapping, None for one
            mapped without.
        """
        with self.reading() as db:
            rows = db.execute("SELECT value, person, proof FROM identities WHERE kind = ? ORDER BY seq", (kind,)).fetchall()
        return [{"value": row["value"], "person": row["person"], "proof": parsed(row["proof"])} for row in rows]

    def holder(self, kind: str, value: str) -> str | None:
        with self.reading() as db:
            row = db.execute("SELECT person FROM identities WHERE kind = ? AND folded = ?", (kind, identity_key(kind, value))).fetchone()
        return row["person"] if row else None

    def assign(self, kind: str, value: str, person_id: str, proof: dict | None) -> str | None:
        """Args:
            proof: the operator's passkey proof over the mapping, kept with
                it so a reader can verify it again (an sso identity counts
                only then), None for none.

        Returns:
            The person that held the identity before, None for a new one; the
            identity moves to person_id, the last of its identities. KeyError
            when person_id names no person.
        """
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone() is None:
                raise KeyError(person_id)
            key = identity_key(kind, value)
            before = db.execute("SELECT person FROM identities WHERE kind = ? AND folded = ?", (kind, key)).fetchone()
            db.execute("DELETE FROM identities WHERE kind = ? AND folded = ?", (kind, key))
            db.execute("INSERT INTO identities (kind, value, folded, person, proof) VALUES (?, ?, ?, ?, ?)", (kind, value, key, person_id, json.dumps(proof)))
        return before["person"] if before else None

    def release(self, kind: str, value: str) -> str | None:
        """Returns:
            The person that held the identity, None when none did.
        """
        with self.transaction() as db:
            key = identity_key(kind, value)
            before = db.execute("SELECT person FROM identities WHERE kind = ? AND folded = ?", (kind, key)).fetchone()
            db.execute("DELETE FROM identities WHERE kind = ? AND folded = ?", (kind, key))
        return before["person"] if before else None

    def profile(self, key: str) -> str:
        with self.reading() as db:
            row = db.execute("SELECT value FROM profile WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else ""

    def grants(self, principal: str | None = None) -> list[dict]:
        """Returns:
            Every grant {principal, service, target, item, proof, ts}, of one
            principal when named, oldest first.
        """
        where, args = ("WHERE principal = ?", (principal,)) if principal else ("", ())
        with self.reading() as db:
            rows = db.execute(f"SELECT principal, service, target, item, proof, ts FROM grants {where} ORDER BY ts, service, target", args).fetchall()
        return [{**dict(row), "item": json.loads(row["item"]), "proof": json.loads(row["proof"])} for row in rows]

    def grant(self, principal: str, service: str, target: str) -> dict | None:
        found = [row for row in self.grants(principal) if row["service"] == service and row["target"] == target]
        return found[0] if found else None

    def keep_grant(self, item: dict, proof: dict, ts: float) -> bool:
        """Args:
            item: a signed grant item; action grant stores it with its proof,
                revoke drops the row.

        Returns:
            Whether a row changed.
        """
        with self.transaction() as db:
            if item["action"] == "revoke":
                return db.execute("DELETE FROM grants WHERE principal = ? AND service = ? AND target = ?", (item["principal"], item["service"], item["target"])).rowcount > 0
            db.execute("INSERT INTO grants (principal, service, target, item, proof, ts) VALUES (?, ?, ?, ?, ?, ?) "
                       "ON CONFLICT(principal, service, target) DO UPDATE SET item = excluded.item, proof = excluded.proof, ts = excluded.ts",
                       (item["principal"], item["service"], item["target"], json.dumps(item), json.dumps(proof), ts))
            return True

    def credentials(self, principal: str | None = None) -> list[dict]:
        """Returns:
            What the hub knows of each principal's credentials: principal,
            service, url, state (CREDENTIAL_STATES), reason and ts; never the
            credential itself, which only the Secret Service holds.
        """
        where, args = ("WHERE principal = ?", (principal,)) if principal else ("", ())
        with self.reading() as db:
            return [dict(row) for row in db.execute(f"SELECT principal, service, url, state, reason, ts FROM credentials {where} ORDER BY principal, service", args)]

    def credential(self, principal: str, service: str) -> dict | None:
        found = [row for row in self.credentials(principal) if row["service"] == service]
        return found[0] if found else None

    def keep_credential(self, kept: CredentialState) -> None:
        with self.transaction() as db:
            db.execute("INSERT INTO credentials (principal, service, url, state, reason, ts) VALUES (?, ?, ?, ?, ?, ?) "
                       "ON CONFLICT(principal, service) DO UPDATE SET url = excluded.url, state = excluded.state, reason = excluded.reason, ts = excluded.ts",
                       astuple(kept))

    def keep_profile(self, key: str, value: str, proof: dict, ts: float) -> None:
        with self.transaction() as db:
            db.execute("INSERT INTO profile (key, value, proof, ts) VALUES (?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, proof = excluded.proof, ts = excluded.ts",
                       (key, value, json.dumps(proof), ts))
