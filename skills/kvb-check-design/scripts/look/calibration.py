"""The marks beside what the operator said of the same pages."""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

from look import marks, pictures

PRAISED, REFUSED = "praised", "refused"


class Row(NamedTuple):
    """Args:
        name: the page.
        judged: what the operator said of it.
        total: its total.
        stopped: whether it breaks a limit.
    """

    name: str
    judged: str
    total: float
    stopped: bool

    @property
    def fits(self) -> bool:
        return self.stopped == (self.judged == REFUSED)


def listed(path: Path) -> list[dict]:
    """Returns:
        The judged pages, each folder taken from where the list lies.
    """
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise marks.Refused(f"{path} must hold a list of judged pages")
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"name", "folder", "judged"} or entry["judged"] not in (PRAISED, REFUSED):
            raise marks.Refused(f"each page needs name, folder and judged, which must be {PRAISED} or {REFUSED}: {entry}")
    return [{**entry, "folder": path.parent / entry["folder"]} for entry in entries]


def unread(path: Path) -> dict[str, Path]:
    """Returns:
        Per sum of pictures a reader still has to look at their folder.
    """
    folders = {pictures.total(entry["folder"]): entry["folder"] for entry in listed(path)}
    return {digest: folder for digest, folder in folders.items() if marks.wanting(marks.readings(digest))}


def compared(path: Path) -> list[Row]:
    """Raises:
        Refused: a page has no mark yet.
    """
    waiting = unread(path)
    if waiting:
        raise marks.Refused(f"{len(waiting)} pages need a reader first: {', '.join(sorted(folder.name for folder in waiting.values()))}")
    rows = []
    for entry in listed(path):
        seen = marks.weighed(marks.readings(pictures.total(entry["folder"])))
        rows.append(Row(entry["name"], entry["judged"], seen["total"], bool(marks.faults(seen, None))))
    return rows


def table(rows: list[Row]) -> str:
    lines = [f"| {row.name} | {row.judged} | {marks.number(row.total)} | {'stopped' if row.stopped else 'passes'} | {'yes' if row.fits else 'NO'} |" for row in rows]
    return "\n".join(["| Page | Operator | Total | Skeptic | Fits |", "| --- | --- | --- | --- | --- |", *lines])
