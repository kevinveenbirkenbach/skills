"""The users of OpenProject, and its groups a circle of the hub can mirror (requirement 373)."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path
from typing import NamedTuple

from halclient import ApiError, Client, links
from halrows import named, named_link, shaped, text, user

GROUPS = "/groups"
PEOPLE = "people.db"
MIRRORED = "SELECT DISTINCT target FROM circle_sources WHERE source = 'openproject'"


def users_of(client: Client, previous: dict) -> list[dict]:
    """Returns:
        The users the token may see, those of the last run when the
        instance refuses to list them.
    """
    try:
        return shaped(client.users(), user)
    except ApiError:
        return previous.get("users") or []


class Mirrored(NamedTuple):
    """Args:
        groups: the groups a circle mirrors.
        problem: why nobody can read which ones these are, "" when one can.
    """

    groups: frozenset[int]
    problem: str

    def wanted(self, previous: dict) -> frozenset[int]:
        """Args:
            previous: the last openproject.json.

        Returns:
            The groups whose members are kept: those a circle mirrors, those
            that had members in the last run while nobody can read which.
        """
        return frozenset(row["id"] for row in previous.get("groups") or [] if "members" in row) if self.problem else self.groups


def mirrored(state: Path) -> Mirrored:
    """Args:
        state: the state folder of the hub.

    Returns:
        The groups a circle mirrors now, none before the hub made its first
        database.
    """
    file = state / PEOPLE
    if not file.is_file():
        return Mirrored(frozenset(), "")
    try:
        with contextlib.closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as db:
            return Mirrored(frozenset(int(target) for (target,) in db.execute(MIRRORED)), "")
    except sqlite3.Error as error:
        return Mirrored(frozenset(), f"{PEOPLE}: {error}")


def group(raw: dict) -> dict | None:
    """Returns:
        {id, name, members} of a group document, members as {id, name}; None
        for anything else.
    """
    if not named(raw):
        return None
    listed = links(raw).get("members")
    return {"id": raw["id"], "name": text(raw["name"]), "members": [found for link in (listed if isinstance(listed, list) else []) if (found := named_link(link)) is not None and found["id"] is not None]}


def kept(groups: list[dict], wanted: frozenset[int]) -> list[dict]:
    """Args:
        wanted: the groups a circle mirrors.

    Returns:
        groups, the members of each other one left out.
    """
    return [{key: value for key, value in row.items() if key != "members" or row["id"] in wanted} for row in groups]


def groups_of(client: Client, previous: dict, wanted: frozenset[int]) -> dict:
    """Args:
        previous: the last openproject.json.
        wanted: the groups a circle mirrors.

    Returns:
        {groups, groups_error}: kept() of the groups the token may see, and
        ""; of those of the last run and why when the instance refuses to
        list them, as it does for a user who may see no groups.
    """
    try:
        return {"groups": kept(shaped(client.collection(GROUPS), group), wanted), "groups_error": ""}
    except ApiError as error:
        return {"groups": kept(previous.get("groups") or [], wanted), "groups_error": str(error)}
