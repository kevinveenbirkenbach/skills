"""Args:
    The further OpenProject instances of the operator (requirement 375): the
    host file LIST_FILE lies beside openproject.json and, once it is there,
    takes its place:
    instances: [{name, url, projects, boards}]: NAME, then the fields of
        openproject_sources.HOST_KEYS; the first is DEFAULT, the one every
        other part of the hub works with.
    The token of each stays in the keyring under its own url.

Returns:
    Pure functions; the hub imports this module too, so it reads no file and
    reaches no network.
"""

from __future__ import annotations

import re
from pathlib import Path

import openproject_sources as sources

LIST_FILE = "openproject-instances.json"
IMPORTED = ".imported"
DEFAULT = "default"
FOLDER = "instances"
SAMPLE = "openproject.json"
LIMIT = 8
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?")


def further(name: object) -> bool:
    """Returns:
        Whether name can be one of a further instance, so never DEFAULT.
    """
    return isinstance(name, str) and name != DEFAULT and NAME.fullmatch(name) is not None


def sample_of(sample: Path, name: str) -> Path:
    """Args:
        sample: openproject.json of the default instance.

    Returns:
        The one of the instance called name.
    """
    return sample if name == DEFAULT else sample.parent / FOLDER / name / SAMPLE


def row_problem(raw: object) -> str:
    name = raw.get("name") if isinstance(raw, dict) else None
    if name != DEFAULT and not further(name):
        return "an instance needs a name of small letters, digits and dashes, at most 30"
    found = sources.host_problem({key: value for key, value in raw.items() if key != "name"})
    if not found and not raw["url"] and name != DEFAULT:
        found = "url must not be empty"
    return f"{name}: {found}" if found else ""


def list_problem(raw: object) -> str:
    """Returns:
        "" when raw is a list file as above, its names and addresses each
        once, so no two instances share a token; else what is wrong.
    """
    rows = raw.get("instances") if isinstance(raw, dict) and set(raw) == {"instances"} else None
    if not isinstance(rows, list) or not 0 < len(rows) <= LIMIT:
        return f"the OpenProject instances must be an object with instances, a list of 1 to {LIMIT}"
    return next(filter(None, map(row_problem, rows)), "") or order_problem(rows)


def order_problem(rows: list[dict]) -> str:
    if rows[0]["name"] != DEFAULT:
        return f"the first instance is called {DEFAULT}"
    twice = next((key for key in ("name", "url") if len({row[key] for row in rows}) != len(rows)), "")
    return f"two instances hold the same {twice}" if twice else ""


def with_row(rows: list[dict], row: dict) -> list[dict]:
    """Returns:
        rows with row in the place of the one of its name, else at the end.
    """
    if any(one["name"] == row["name"] for one in rows):
        return [row if one["name"] == row["name"] else one for one in rows]
    return [*rows, row]
