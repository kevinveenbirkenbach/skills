"""The copies of the agents' journals that outlive a restart, kept up to date by watch.py."""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import TextIO


def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_mirror_{name}", Path(__file__).resolve().parents[1] / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


nofollow = sibling("nofollow")


def history_rows(text: str) -> list[tuple[str, str]]:
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict) and "id" in row:
            rows.append((row["id"], line))
    return rows


def mirror_mark(target: Path) -> Path:
    return target.with_name(f".{target.name}.mirrored")


def whole_lines(data: bytes) -> tuple[str, int]:
    """Returns:
        The complete lines of data as text and their byte length; a line still
        being written stays for the next mirror.
    """
    end = data.rfind(b"\n") + 1
    return data[:end].decode("utf-8", errors="replace"), end


def keep_rows(root: Path, origin: Path, durable: Path, target: Path) -> None:
    """Mirror the rows of origin into target.

    Args:
        root: the council root.
        origin: the agents' file below it.
        durable: the folder a restart keeps.
        target: the kept copy of origin below it. Its marker holds the source's
            [inode, offset] of the last mirror: the same inode at its marked
            size is skipped without reading the source, past that offset only
            the rows after it are appended, any other source merges every row
            whose id the copy lacks. An mtime match is no skip: a copy created
            or a row appended in the source's timestamp tick shares its mtime.
    """
    try:
        with open(nofollow.open_below(root, origin, os.O_RDONLY, 0), "rb") as source:
            info = os.fstat(source.fileno())
            durable.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(nofollow.open_below(durable, target, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600), "a+", encoding="utf-8") as kept:
                own = os.fstat(kept.fileno())
                if (own.st_dev, own.st_ino) == (info.st_dev, info.st_ino):
                    return
                fcntl.flock(kept, fcntl.LOCK_EX | fcntl.LOCK_NB)
                offset = mirror_offset(durable, target, info)
                if offset == info.st_size:
                    return
                start = 0 if offset is None else offset
                source.seek(start)
                text, length = whole_lines(source.read(nofollow.READ_LIMIT))
                if offset is None:
                    merge_rows(kept, text)
                else:
                    kept.write("".join(line + "\n" for _, line in history_rows(text)))
                kept.flush()
                nofollow.replace(durable, mirror_mark(target), json.dumps([info.st_ino, start + length]), 0o600)
    except (FileNotFoundError, BlockingIOError):
        return
    except (OSError, ValueError, TypeError) as error:
        print(f"kvb-org-organize: {origin} is not kept in {target} ({type(error).__name__}: {error}); fix it before the next start of the computer", file=sys.stderr)


def mirror_offset(durable: Path, target: Path, info: os.stat_result) -> int | None:
    """Args:
        durable: the folder a restart keeps.
        target: the kept copy below it.
        info: the source's stat.

    Returns:
        The source offset its tail starts at, None when the source has
        another inode or is shorter than marked and takes the full merge.
    """
    try:
        inode, offset = json.loads(nofollow.read_text(durable, mirror_mark(target)))
    except (OSError, ValueError, TypeError, RecursionError):
        return None
    return offset if inode == info.st_ino and isinstance(offset, int) and 0 <= offset <= info.st_size else None


def merge_rows(kept: TextIO, text: str) -> None:
    kept.seek(0)
    known = {row_id for row_id, _ in history_rows(kept.read())}
    for row_id, line in history_rows(text):
        if row_id not in known:
            known.add(row_id)
            kept.write(line + "\n")
