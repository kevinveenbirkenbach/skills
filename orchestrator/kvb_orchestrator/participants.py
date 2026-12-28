from __future__ import annotations

import functools
from pathlib import Path

from .clientfacts import BOTS, LOGIN, OP_USER, PARTICIPANTS_LIMIT
from .people import IDENTITY_KINDS, NEW_PRINCIPAL, folded, identity_key
from .peopleitems import NAME
from .records import read_json

OPENPROJECT = "openproject"
SUGGESTIONS_LIMIT = 200
SAMPLES_CACHED = 8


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


def opened_by(row: object) -> str | None:
    """Returns:
        The GitHub login a sampled PR or issue names as its author, None for
        a bot and for a malformed row.
    """
    login = row.get("author") if isinstance(row, dict) else None
    return login if isinstance(login, str) and LOGIN.fullmatch(login) and not bot(login) else None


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
    for login in map(opened_by, rows):
        if login is not None and login.lower() != viewer:
            counts[login] = counts.get(login, 0) + 1
    return counts


def openproject_user(row: object) -> dict | None:
    """Returns:
        One user of the OpenProject host sample as {id (digits), name, login
        ("" for none)}, None for a malformed row.
    """
    if not isinstance(row, dict):
        return None
    user_id, name, login = row.get("id"), row.get("name"), row.get("login")
    user_id = str(user_id) if isinstance(user_id, int) and not isinstance(user_id, bool) else user_id
    if not (isinstance(user_id, str) and OP_USER.fullmatch(user_id) and isinstance(name, str) and NAME.fullmatch(name)):
        return None
    return {"id": user_id, "name": name, "login": login if isinstance(login, str) and LOGIN.fullmatch(login) else ""}


def openproject_users(raw: object) -> list[dict]:
    """Args:
        raw: the OpenProject host sample, {"users": [{id, name, login?}]},
            as client/openproject.py writes it (requirement 145).

    Returns:
        Its users as {id (digits), name, login ("" for none)}; malformed
        rows are dropped.
    """
    rows = raw.get("users") if isinstance(raw, dict) else None
    return [user for user in map(openproject_user, rows) if user is not None] if isinstance(rows, list) else []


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
