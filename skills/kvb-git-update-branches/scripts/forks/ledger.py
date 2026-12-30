"""Keep what a board shows, and say each problem once."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from pins import Refused, Settings
from standing import DIVERGED, FAILED, IDENTITY, STAMP, Standing

VERSION = 1
FAILS = 3
FILES_SHOWN = 3
LASTING = {DIVERGED: ("diverged", "conflict"), IDENTITY: ("identity",)}


@contextmanager
def locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(f"{path.name}.lock").open("w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def kept(path: Path) -> dict:
    if not path.exists():
        return {"listing": "", "forks": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] != VERSION:
            raise ValueError(data["version"])
        return {"listing": data["listing"], "forks": data["forks"]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Refused(f"{path} is no state file of this version") from error


def save(path: Path, data: dict) -> None:
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.")
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=1, ensure_ascii=False)
    os.replace(name, path)


def merged(old: dict | None, seen: Standing, stamp: str, counting: bool) -> dict:
    """Returns:
        The new row. A failed read keeps the last known commits; the files in
        conflict stay only as long as both sides do.
    """
    before = {"failed": 0, "told": [], "checked": None} if old is None else old
    row = {**seen._asdict(), "checked": stamp, "tried": stamp, "failed": 0}
    if seen.problem == FAILED:
        lasting = before["told"]
        row = {**row, **before, "status": seen.status, "problem": seen.problem, "reason": seen.reason, "tried": stamp, "failed": before["failed"] + counting}
    else:
        still = LASTING.get(seen.problem or seen.status, ())
        lasting = [alarm for alarm in before["told"] if alarm in still]
    if seen.status == DIVERGED and before.get("status"):
        same = (before["upstream_sha"], before["fork_sha"]) == (seen.upstream_sha, seen.fork_sha)
        row["conflicts"] = before["conflicts"] if same and seen.conflicts is None else seen.conflicts
        row["pull"] = seen.pull or before["pull"]
    return {**row, "told": lasting}


def alarm(row: dict) -> str:
    if row["problem"] == IDENTITY:
        return "identity"
    if row["problem"] == FAILED:
        return "unreadable" if row["failed"] >= FAILS else ""
    if row["status"] == DIVERGED:
        return "conflict" if row["conflicts"] else "diverged"
    return ""


def line(settings: Settings, kind: str, row: dict) -> str:
    files = ", ".join((row["conflicts"] or [])[:FILES_SHOWN])
    text = settings.messages[kind].format(name=row["name"], upstream=row["upstream"], files=files, pull=row["pull"])
    return " ".join(text.split())


def recorded(settings: Settings, seen: list[Standing], now: datetime, scheduled: bool, listing: str | None = None) -> list[str]:
    """Args:
        scheduled: count failed reads and mark new problems as told.
        listing: None when seen is only a part of the forks, which leaves the
            other rows alone; else why other forks could not be listed.

    Returns:
        A line for each problem nobody was told of yet; none unless scheduled.
    """
    with locked(settings.state):
        old = kept(settings.state)
        rows = {row.name: merged(old["forks"].get(row.name), row, now.strftime(STAMP), scheduled) for row in seen}
        lines = []
        for row in rows.values():
            kind = alarm(row)
            if scheduled and kind and kind not in row["told"]:
                row["told"].append(kind)
                lines.append(line(settings, kind, row))
        whole = {"listing": old["listing"], "forks": {**old["forks"], **rows}} if listing is None else {"listing": listing, "forks": rows}
        save(settings.state, {"version": VERSION, "written": now.strftime(STAMP), **whole})
    return lines
