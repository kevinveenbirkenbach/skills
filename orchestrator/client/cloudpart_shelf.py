"""Lays what a page may show of each package on a shelf for the hub (requirement 464)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import cloudlines
import cloudshelf
import cloudunpack
from cloudpart_store import NAME, QUESTIONS, STORE

if TYPE_CHECKING:
    from cloudparts import Turn

SHELF, FOLDER = "cloud-shelf.json", "cloud-shelf"
SHOWN = ("fingerprint", "order", "version", "state", "finished", "at", "file", "owner", "repository", "branch", "tests", "checks", "e2e", "private", "held")
EMPTY = {"handover": "", "questions": [], "files": [], "patch": "", "more": []}


def texts_of(package: dict, lifted: bool) -> dict:
    """Args:
        lifted: whether the operator lifted the hold of the package.

    Returns:
        cloudshelf.shown() of it, and nothing of one that is held or whose
        file is deleted.
    """
    if (package["held"] and not lifted) or not Path(package["file"]).is_file():
        return EMPTY
    return cloudshelf.shown(Path(package["file"]), QUESTIONS)


def laid(turn: Turn, topic: str, package: dict, before: dict | None) -> dict:
    """Args:
        before: its row of the last run, None without one.

    Returns:
        Its row of the shelf. Its texts lie in a file of their own, written
        again only once the package or its hold changed.
    """
    lifted = package["fingerprint"] in cloudlines.released()
    row = {**{name: package[name] for name in SHOWN}, "lifted": lifted, "kept": Path(package["file"]).is_file()}
    file = turn.out / FOLDER / f"{topic}.json"
    if before != row or not file.is_file():
        file.parent.mkdir(mode=0o755, exist_ok=True)
        turn.write(file, json.dumps(texts_of(package, lifted)))
    return row


def refused(names: dict[str, dict]) -> list[dict]:
    """Args:
        names: what the store part says of every package of the store.

    Returns:
        {name, topic, at, reason, old} of each one that counts as none, the
        newest first.
    """
    rows = [{"name": name, "topic": NAME.fullmatch(name).group(1), "at": row["at"], "reason": row["trouble"], "old": row.get("old") is True} for name, row in names.items() if row["trouble"]]
    return sorted(rows, key=lambda row: -row["at"])


def run(turn: Turn) -> None:
    """Returns:
        Nothing; a package nobody can open any more leaves the others as they are.
    """
    store, before = turn.read(turn.out / STORE), turn.held().get("packages", {})
    packages, names = (store["packages"], store["names"]) if isinstance(store, dict) and "names" in store else ({}, {})
    rows, errors = {}, []
    for topic, package in packages.items():
        try:
            rows[topic] = laid(turn, topic, package, before.get(topic))
        except (*cloudunpack.UNREADABLE, OSError, KeyError) as error:
            errors.append(f"{topic}: {type(error).__name__}")
    turn.save({"at": turn.now, "packages": rows, "refused": refused(names), "error": "; ".join(errors)})
