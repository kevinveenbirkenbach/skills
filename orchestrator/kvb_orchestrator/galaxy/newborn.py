"""Repositories the galaxy shows before the tree lists them: in construction, or failed (400)."""

from __future__ import annotations

from pathlib import Path

from ..harbour_steer import creations
from ..register import failed_row, failure_words


def planet(name: str) -> dict:
    """Args:
        name: host/owner/name of a repository whose creation runs.

    Returns:
        Its planet row as world.planet_of() builds one: nothing of it is
        known yet but that it is being built.
    """
    return {"id": name, "sun": name.rsplit("/", 1)[0], "size": None, "activity": None, "ci": None, "building": True, "sites": 0}


def failed(council: Path, standing: set[str]) -> list[dict]:
    """Args:
        council: the council directory holding the register.
        standing: the repositories that are or become planets.

    Returns:
        The plots {id, sun, task, why} of the creations that failed: the
        operator row stays listed until the operator adds it again or
        dismisses it, and so does its plot.
    """
    rows = {name: (task, row) for name, task, row in creations(council) if name not in standing and failed_row(task, row)}
    return [{"id": name, "sun": name.rsplit("/", 1)[0], "task": task, "why": failure_words(row)} for name, (task, row) in sorted(rows.items())]


def grown(listed: list[dict], built: dict, council: Path) -> tuple[list[dict], list[dict]]:
    """Args:
        listed: the planets of the tree.
        built: the repositories whose creation runs, by their id.
        council: the council directory holding the register.

    Returns:
        (every planet, every plot): planet() of a repository the tree does
        not list yet, failed() of the rest.
    """
    ids = {row["id"] for row in listed}
    planets = [*listed, *(planet(name) for name in sorted(set(built) - ids))]
    return planets, failed(council, ids | set(built))
