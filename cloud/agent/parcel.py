"""The package a cloud agent hands over: exactly the files the laptop expects, nothing else."""

from __future__ import annotations

import hashlib
import re
import time
import zipfile
from pathlib import Path

import door

NEEDED = ("HANDOVER.md", "PRIVATE.md", "changes.patch")
NOTES = "notes"
SAID = {"Set-up minutes: <number>": r"^[ \t*_>-]*set-up minutes:[ \t*_]*\d{1,4}(?:\.\d+)?(?!\w|[.,:]\d)", "Installed by hand: <what, or nothing>": r"^[ \t*_>-]*installed by hand:[ \t*_]*(?=.*\w|-)[^\s*_]"}
LIMIT = 100 * 1024 * 1024


def notes_of(folder: Path) -> list[Path]:
    """Returns:
        Everything below notes/ but plain folders; a link counts, so that
        contents() can refuse it.
    """
    if not (folder / NOTES).is_dir():
        return []
    return sorted(path for path in (folder / NOTES).rglob("*") if not path.is_dir() or path.is_symlink())


def lacking(folder: Path, notes: list[Path]) -> list[str]:
    missing = [name for name in NEEDED if not (folder / name).is_file()]
    return missing if notes else [*missing, f"a file in {NOTES}/"]


def linked(folder: Path, files: list[Path]) -> list[str]:
    return [str(path.relative_to(folder)) for path in files if path.is_symlink() or not path.is_file()]


def unsaid(handover: Path) -> list[str]:
    try:
        text = handover.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise door.Refused("HANDOVER.md is no UTF-8 text, write it anew") from error
    return [line for line, form in SAID.items() if not re.search(form, text, re.IGNORECASE | re.MULTILINE)]


def contents(folder: Path) -> list[Path]:
    """Returns:
        The files of the package; door.Refused names everything that is
        missing, a link or too large, and each line on the set-up the
        hand-over lacks.
    """
    notes = notes_of(folder)
    missing = lacking(folder, notes)
    if missing:
        raise door.Refused(f"{folder} lacks {', '.join(missing)}")
    files = [*(folder / name for name in NEEDED), *notes]
    links = linked(folder, files)
    if links or (folder / NOTES).is_symlink():
        raise door.Refused(f"only plain files may go: {', '.join(links) or NOTES}")
    lines = unsaid(folder / "HANDOVER.md")
    if lines:
        raise door.Refused(f"HANDOVER.md lacks the line {' and the line '.join(lines)}")
    size = sum(path.stat().st_size for path in files)
    if size > LIMIT:
        raise door.Refused(f"the package holds {size} bytes, at most {LIMIT}")
    return files


def packed(folder: Path, topic: str, at: float) -> Path:
    """Returns:
        The archive <topic>-<time>.zip beside the folder.
    """
    files = contents(folder)
    target = folder.parent / f"{topic}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(at))}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(folder).as_posix())
    return target


def described(package: Path, commit: str, at: str) -> dict:
    data = package.read_bytes()
    return {"name": package.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "commit": commit, "at": at}
