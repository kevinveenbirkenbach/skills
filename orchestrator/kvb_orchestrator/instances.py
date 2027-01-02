"""The further OpenProject instances of the operator as the hub serves them (requirement 375)."""

from __future__ import annotations

from pathlib import Path

from .openproject import OPENPROJECT_FILE, VERSION, instances
from .openproject import served as served_one
from .participants import openproject_users, sample
from .records import read_json

NAMES_FILE = "instances.json"


def names(folder: Path) -> list[str]:
    """Args:
        folder: the kept directory of client/openproject.py.

    Returns:
        The further instances its last run read, in the order of the host.
    """
    held = read_json(folder / NAMES_FILE)
    found = held["names"] if isinstance(held, dict) and held.get("version") == VERSION and isinstance(held.get("names"), list) else []
    return [name for name in found[: instances.LIMIT] if instances.further(name)]


def folder_of(folder: Path, name: str) -> Path:
    return instances.sample_of(folder / OPENPROJECT_FILE, name).parent


def served_on(folder: Path, name: str) -> dict:
    """Returns:
        openproject.served() of the instance called name; nothing of one the
        last run did not read, whatever files it left behind.
    """
    return served_one(folder_of(folder, name) if name == instances.DEFAULT or name in names(folder) else folder / instances.FOLDER)


def served(folder: Path) -> dict:
    """Returns:
        openproject.served() of the default instance with further: the same
        of every further one under its name.
    """
    return {**served_one(folder), "further": [{"name": name, **served_on(folder, name)} for name in names(folder)]}


def users(folder: Path) -> list[dict]:
    """Returns:
        openproject_users() of every instance; one of a further instance has
        the id of its identity, <user id>@<instance>, and no login, so it
        is merged with nobody.
    """
    first = openproject_users(sample(folder / OPENPROJECT_FILE))
    return [*first, *({**user, "id": f"{user['id']}@{name}", "login": ""} for name in names(folder) for user in openproject_users(sample(folder_of(folder, name) / OPENPROJECT_FILE)))]
