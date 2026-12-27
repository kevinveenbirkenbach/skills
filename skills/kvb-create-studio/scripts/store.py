"""Keep rendered segments under their content key and hand out only what still matches its checksum."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from fields import Refused, load
from shots import Segment, Shot

HIT, MISSING, DAMAGED = "hit", "missing", "damaged"
ENTRY = "entry.json"


@dataclass(frozen=True)
class Evidence:
    frames: int
    seam: float | None


def checksum(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def state(cache: Path, segment: Segment) -> str:
    home = cache / segment.key
    if not home.is_dir():
        return MISSING
    try:
        entry = load(home / ENTRY)
        name = str(entry["file"])
        whole = (
            Path(name).name == name
            and entry["key"] == segment.key
            and entry["frames"] == segment.frames
            and entry["sha256"] == checksum(home / name)
        )
    except (Refused, KeyError, OSError):
        return DAMAGED
    return HIT if whole else DAMAGED


def accept(shot: Shot, segment: Segment, evidence: Evidence) -> None:
    if evidence.frames != segment.frames:
        raise Refused(f"{segment.key}: {evidence.frames} frames counted, {segment.frames} expected")
    if shot.loop_tolerance is None:
        return
    if evidence.seam is None:
        raise Refused(f"shot {shot.name}: a loop needs the measured difference at its seam")
    if not 0 <= evidence.seam <= shot.loop_tolerance:
        raise Refused(f"shot {shot.name}: the seam differs by {evidence.seam}, {shot.loop_tolerance} is allowed")


def keep(cache: Path, segment: Segment, source: Path) -> str:
    """Args:
        source: the finished picture file, already accepted.

    Returns:
        "kept", or "already kept" for the same bytes.
    """
    home, found = cache / segment.key, state(cache, segment)
    try:
        digest = checksum(source)
        if found == HIT:
            if load(home / ENTRY)["sha256"] == digest:
                return "already kept"
            raise Refused(f"{segment.key}: a verified file with other bytes is already kept")
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as scratch:
            fresh = Path(scratch) / "fresh"
            fresh.mkdir()
            name = f"picture{source.suffix}"
            shutil.copyfile(source, fresh / name)
            if checksum(fresh / name) != digest:
                raise Refused(f"{source}: it changed while it was copied")
            entry = {"key": segment.key, "file": name, "frames": segment.frames, "sha256": digest}
            (fresh / ENTRY).write_text(json.dumps(entry, sort_keys=True), encoding="utf-8")
            if found == DAMAGED:
                home.rename(Path(scratch) / "damaged")
            fresh.rename(home)
    except OSError as error:
        raise Refused(f"{segment.key}: {error}") from error
    return "kept"
