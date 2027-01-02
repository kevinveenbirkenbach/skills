from __future__ import annotations

import re
from pathlib import Path

from .errors import ToolError
from .records import read_json
from .signed import client_module

sources = client_module("openproject_sources", {})
instances = client_module("openproject_instances", {"openproject_sources": sources})

OPENPROJECT = "openproject"
OPENPROJECT_FILE = "openproject.json"
VERSION = 1
ITEMS_LIMIT = 5000
VERSIONS_LIMIT = 500
USERS_LIMIT = 2000
FIELDS_LIMIT = 200
VALUES_LIMIT = 100
LIST_LIMIT = 20
TEXT_CHARS = 300
BODY_CHARS = 2000
STATUSES_LIMIT = 200
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
FIELD_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
SOURCE_ID = re.compile(r"(project|board):[0-9]{1,10}")
STATUS_KEY = re.compile(r"[0-9]{1,10}")
GITHUB_URL = "https://github.com/"
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
VERSION_STATES = ("open", "locked", "closed")
DEFAULTS = {"statuses": {}}


def openproject_setting(raw: object, columns: tuple[str, ...]) -> dict:
    """Args:
        raw: the openproject section of the settings (requirement 145):
            statuses maps an OpenProject status id, as a string, to the board
            column it lands in, overriding the generated mapping of the page;
            at most STATUSES_LIMIT entries.
        columns: the board columns a status may map to.
    """
    if not isinstance(raw, dict) or set(raw) != set(DEFAULTS):
        raise ToolError("openproject must be an object with statuses")
    statuses = raw["statuses"]
    if not isinstance(statuses, dict) or len(statuses) > STATUSES_LIMIT or not all(isinstance(key, str) and STATUS_KEY.fullmatch(key) for key in statuses):
        raise ToolError(f"openproject.statuses must map at most {STATUSES_LIMIT} status ids to a column")
    if not all(isinstance(column, str) and column in columns for column in statuses.values()):
        raise ToolError(f"openproject.statuses must map to one of {', '.join(columns)}")
    return {"statuses": dict(sorted(statuses.items()))}


def whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def text(value: object, limit: int = TEXT_CHARS) -> str:
    return value[:limit] if isinstance(value, str) else ""


def day(value: object) -> str:
    return value if isinstance(value, str) and DAY.fullmatch(value) else ""


def strings(value: object, limit: int) -> list[str]:
    return [entry[:TEXT_CHARS] for entry in value[:limit] if isinstance(entry, str)] if isinstance(value, list) else []


def named(value: object) -> dict | None:
    if not isinstance(value, dict) or not isinstance(value.get("name"), str):
        return None
    return {"id": whole(value.get("id")), "name": text(value["name"])}


def own_link(value: object, base: str) -> str:
    return value if isinstance(value, str) and base and value.startswith(f"{base}/") and len(value) <= TEXT_CHARS else ""


def github_refs(value: object) -> list[dict]:
    rows = value[:LIST_LIMIT] if isinstance(value, list) else []
    return [
        {"repo": row["repo"], "number": row["number"], "url": row["url"]}
        for row in rows
        if isinstance(row, dict) and isinstance(row.get("repo"), str) and REPO.fullmatch(row["repo"]) and whole(row.get("number")) is not None
        and isinstance(row.get("url"), str) and row["url"].startswith(GITHUB_URL) and len(row["url"]) <= TEXT_CHARS
    ]


def field_values(value: object) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        return {}
    return {key: strings(found, LIST_LIMIT) for key, found in list(value.items())[:FIELDS_LIMIT] if isinstance(key, str) and FIELD_KEY.fullmatch(key) and strings(found, LIST_LIMIT)}


def work_package(raw: object, base: str) -> dict | None:
    """Returns:
        The served fields of a work package the client wrote, each checked
        for its type and cut to its limit; None without an id, a subject or
        a url on the instance.
    """
    if not isinstance(raw, dict) or whole(raw.get("id")) is None or not isinstance(raw.get("subject"), str) or not own_link(raw.get("url"), base):
        return None
    return {
        "id": raw["id"], "subject": text(raw["subject"]), "lock_version": whole(raw.get("lock_version")) or 0, "url": raw["url"],
        **{name: named(raw.get(name)) for name in ("project", "type", "status", "assignee", "priority", "version")},
        "start": day(raw.get("start")), "due": day(raw.get("due")), "created": text(raw.get("created")), "updated": text(raw.get("updated")),
        "description": text(raw.get("description"), BODY_CHARS), "fields": field_values(raw.get("fields")), "github": github_refs(raw.get("github")),
        "sources": [entry for entry in strings(raw.get("sources"), LIST_LIMIT) if SOURCE_ID.fullmatch(entry)],
        "boards": [entry for entry in raw.get("boards") or [] if whole(entry) is not None][:LIST_LIMIT] if isinstance(raw.get("boards"), list) else [],
    }


def version(raw: object, base: str) -> dict | None:
    if not isinstance(raw, dict) or whole(raw.get("id")) is None or not isinstance(raw.get("name"), str) or whole(raw.get("project")) is None:
        return None
    state = raw.get("status") if raw.get("status") in VERSION_STATES else "open"
    return {"id": raw["id"], "name": text(raw["name"]), "project": raw["project"], "start": day(raw.get("start")), "due": day(raw.get("due")), "status": state, "url": own_link(raw.get("url"), base)}


def status(raw: object) -> dict | None:
    if not isinstance(raw, dict) or whole(raw.get("id")) is None or not isinstance(raw.get("name"), str):
        return None
    return {"id": raw["id"], "name": text(raw["name"]), "closed": raw.get("closed") is True, "default": raw.get("default") is True, "position": whole(raw.get("position")) or 0}


def schema(raw: object) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    return {
        key: {"name": text(entry["name"]), "type": text(entry.get("type")), "custom": entry.get("custom") is True, "values": strings(entry.get("values"), VALUES_LIMIT)}
        for key, entry in list(raw.items())[:FIELDS_LIMIT]
        if isinstance(key, str) and FIELD_KEY.fullmatch(key) and isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }


def source(raw: object) -> dict | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not SOURCE_ID.fullmatch(raw["id"]):
        return None
    return {"id": raw["id"], "kind": raw["id"].split(":")[0], "name": text(raw.get("name")), "error": text(raw.get("error")), "t": whole(raw.get("t")), "count": whole(raw.get("count")) or 0}


def listed(raw: object, shape, limit: int) -> list[dict]:
    rows = raw[:limit] if isinstance(raw, list) else []
    return [found for row in rows if (found := shape(row)) is not None]


def discovered(raw: object) -> dict:
    data = raw if isinstance(raw, dict) else {}
    projects = [{"id": row["id"], "identifier": text(row.get("identifier")), "name": text(row.get("name"))} for row in data.get("projects") or [] if isinstance(row, dict) and whole(row.get("id")) is not None][:ITEMS_LIMIT]
    boards = [{"id": row["id"], "name": text(row.get("name")), "project": whole(row.get("project"))} for row in data.get("boards") or [] if isinstance(row, dict) and whole(row.get("id")) is not None][:ITEMS_LIMIT]
    return {"projects": projects, "boards": boards}


def config_of(data: dict) -> dict:
    url = data.get("url") if isinstance(data.get("url"), str) and sources.URL.fullmatch(data["url"]) else ""
    picked = data.get("config") if isinstance(data.get("config"), dict) else {}
    ids = {name: [entry for entry in picked.get(name) or [] if whole(entry) is not None][: sources.IDS_LIMIT] if isinstance(picked.get(name), list) else [] for name in ("projects", "boards")}
    return {"url": url, **ids}


def served(folder: Path) -> dict:
    """Args:
        folder: the kept directory client/openproject.py writes
            openproject.json into on the host; the hub only reads it and asks
            OpenProject nothing.

    Returns:
        {t, checked, url, error, sources, discovered, statuses, schema,
        users, work_packages, versions, host}: every part rebuilt from the
        fields this module knows, so nothing else of the file, a token
        least of all, reaches the page; host {projects, boards, command,
        store} the ticked ids as the client read them, the operator row
        that rewrites them and the one that stores the token. Empty while
        the file is missing or of another version.
    """
    data = read_json(folder / OPENPROJECT_FILE)
    data = data if isinstance(data, dict) and data.get("version") == VERSION else {}
    config = config_of(data)
    base = config["url"]
    return {
        "t": whole(data.get("t")), "checked": whole(data.get("checked")), "url": base, "error": text(data.get("error")),
        "sources": listed(data.get("sources"), source, sources.IDS_LIMIT * 2), "discovered": discovered(data.get("discovered")),
        "statuses": listed(data.get("statuses"), status, STATUSES_LIMIT), "schema": schema(data.get("schema")),
        "users": listed(data.get("users"), lambda row: {"id": row["id"], "name": text(row["name"]), "login": text(row.get("login"))} if isinstance(row, dict) and whole(row.get("id")) is not None and isinstance(row.get("name"), str) else None, USERS_LIMIT),
        "work_packages": listed(data.get("work_packages"), lambda row: work_package(row, base), ITEMS_LIMIT),
        "versions": listed(data.get("versions"), lambda row: version(row, base), VERSIONS_LIMIT),
        "host": {"projects": config["projects"], "boards": config["boards"], "command": sources.command(config), "store": sources.store_command(base), "file": sources.HOST_PATH, "script": sources.SCRIPT_PATH},
    }
