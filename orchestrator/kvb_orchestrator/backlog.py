from __future__ import annotations

import re
from pathlib import Path

from .github import link, whole
from .records import epoch, read_json

BACKLOG_FILE = "backlog.json"
VERSION = 1
POINTS_LIMIT = 2000
TITLE_CHARS = 200
TEXT_CHARS = 120
ERROR_CHARS = 240
GROUPS = ("reader", "issue", "nearly", "begun", "fresh")
KINDS = ("package", "issue", "document")
ID = re.compile(r"(?:package|issue|document):[\w.-]+/[\w.-]+:[A-Za-z0-9._-]+", re.ASCII)
ID_CHARS = 200
SESSION = "https://claude.ai/code/"


def words(value: object, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def address(value: object) -> str:
    """Returns:
        A link to GitHub or to a session, "" for any other value.
    """
    return link(value) or (value if isinstance(value, str) and value.startswith(SESSION) and len(value) <= TITLE_CHARS else "")


def tally(value: object) -> int:
    """Returns:
        A number of things the host counted, 0 for what it did not count.
    """
    found = whole(value)
    return 0 if found is None else found


def point_of(raw: object) -> dict | None:
    """Returns:
        The served fields of one point; None without an id, a group or a
        kind the board knows. One that does not say it is public is private.
    """
    if not isinstance(raw, dict) or raw.get("group") not in GROUPS or raw.get("kind") not in KINDS or not isinstance(raw.get("id"), str):
        return None
    if len(raw["id"]) > ID_CHARS or not ID.fullmatch(raw["id"]):
        return None
    return {
        "id": raw["id"], "kind": raw["kind"], "group": raw["group"], "repo": raw["id"].split(":")[1], "number": whole(raw.get("number")), "area": words(raw.get("area"), TEXT_CHARS), "title": words(raw.get("title"), TITLE_CHARS),
        "url": address(raw.get("url")), "ticked": tally(raw.get("ticked")), "boxes": tally(raw.get("boxes")), "small": raw.get("small") is True, "private": raw.get("private") is not False, "since": epoch(raw.get("since")),
    }


def backlog_in(folder: Path) -> dict | None:
    """Args:
        folder: the kept directory client/backlog.py writes BACKLOG_FILE into
            on the host; the hub only reads it and asks GitHub nothing.

    Returns:
        {t, checked, error, unread, homeless, scanners, failed, points}
        (requirement 497), at most POINTS_LIMIT points in the order of the queue; None
        while the host has not looked yet.
    """
    data = read_json(folder / BACKLOG_FILE)
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("points"), list):
        return None
    points = {point["id"]: point for raw in data["points"][:POINTS_LIMIT] if (point := point_of(raw)) is not None}
    return {
        "t": epoch(data.get("t")), "checked": epoch(data.get("checked")), "error": words(data.get("error"), ERROR_CHARS), "unread": tally(data.get("unread")), "homeless": tally(data.get("homeless")),
        "scanners": whole(data.get("scanners")), "failed": whole(data.get("failed")), "points": list(points.values()),
    }
