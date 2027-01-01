"""Deletes the file of an old package that is merged or declined (requirement 464)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import cloudlines
import cloudpart_merged
import cloudset
from cloudpart_store import STORE

if TYPE_CHECKING:
    from cloudparts import Turn

FILE = "cloud-deleted.json"
MERGED, DECLINED = "merged", "declined"
DAY = 86400


def ended(package: dict, merged: dict[str, float]) -> tuple[str, float] | None:
    """Args:
        merged: when this host saw each merge, by fingerprint.

    Returns:
        (MERGED or DECLINED, since when), None for a package that still counts.
    """
    if package["fingerprint"] in merged:
        return MERGED, merged[package["fingerprint"]]
    said = cloudlines.said(package)
    return (DECLINED, said["at"]) if said and said["stands"] == DECLINED else None


def run(turn: Turn) -> None:
    """Returns:
        Nothing; the record of each deleted file stays, and so does the row of
        its package, which says that its agent handed in. A copy in the store
        itself is not touched.
    """
    state = {"deleted": [], **turn.held(), "error": ""}
    store, seen = turn.read(turn.out / STORE), turn.read(turn.out / cloudpart_merged.FILE)
    packages = store["packages"] if isinstance(store, dict) and "packages" in store else {}
    merged = seen["at"] if isinstance(seen, dict) and "at" in seen else {}
    errors = []
    for topic, package in packages.items():
        file, over = Path(package["file"]), ended(package, merged)
        if over is None or not file.is_file():
            continue
        try:
            days = cloudset.of(turn, package["repository"], topic)["keep_days"]
            if turn.now - over[1] >= days * DAY:
                file.with_suffix(".questions.md").unlink(missing_ok=True)
                file.unlink()
                state["deleted"].append({"topic": topic, "version": package["version"], "fingerprint": package["fingerprint"], "name": file.name, "stands": over[0], "since": over[1], "at": turn.now, "days": days})
        except (ValueError, OSError) as error:
            errors.append(f"{topic}: {error}")
    turn.save({**state, "error": "; ".join(errors)})
