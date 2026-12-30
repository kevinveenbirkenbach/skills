from __future__ import annotations

import contextlib
import errno
import json
import os
import tempfile
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path
    from types import ModuleType

CROWDED = "this memory folder holds more than the history takes"
TOO_DEEP = "the path is too long"
GIT_FOLDER = ".git"
FOLDER_FILES = 2000
FOLDER_BYTES = 8_000_000
PATH_BYTES = 1024


def parted(below: str, names: list[str]) -> tuple[list[str], list[str]]:
    """Returns:
        The paths of the names in the folder below, sorted: those of at most
        PATH_BYTES and the longer ones.
    """
    fits, long = [], []
    for path in sorted(f"{below}/{name}" for name in names):
        (fits if len(os.fsencode(path)) <= PATH_BYTES else long).append(path)
    return fits, long


def files_of(home: Path, memory: Path) -> Iterator[tuple[str, str]]:
    """Args:
        home: the home of the notes.
        memory: a memory folder below it.

    Yields:
        Per file of the folder, none of a git repository in it, its path
        below the home and "", and per file or folder that cannot be taken
        the path and the reason.
    """
    refused: list[OSError] = []
    for count, (folder, folders, files) in enumerate(os.walk(memory, onerror=refused.append)):
        if count >= FOLDER_FILES:
            yield os.path.relpath(memory, home), CROWDED
            return
        below = os.path.relpath(folder, home)
        inner, deep = parted(below, [name for name in folders if name.lower() != GIT_FOLDER])
        notes, long = parted(below, files)
        folders[:] = map(os.path.basename, inner)
        yield from dict.fromkeys([*deep, *long], TOO_DEEP).items()
        yield from dict.fromkeys(notes, "").items()
    yield from ((os.path.relpath(error.filename, home), os.strerror(error.errno)) for error in refused if error.errno != errno.ENOENT)


def content(nofollow: ModuleType, home: Path, note: str, room: int) -> tuple[bytes | None, str]:
    """Args:
        nofollow: kvb-org-organize's nofollow.py.
        home: the home of the notes.
        note: a note below it.
        room: how many bytes its memory folder may still bring.

    Returns:
        (content, ""), or None and the reason for a link, for what is no
        regular file and for a note larger than room or nofollow's READ_LIMIT;
        None and "" for one that is gone by now.
    """
    try:
        with open(nofollow.open_below(home, home / note, os.O_RDONLY, 0), "rb") as file:
            if os.fstat(file.fileno()).st_size > nofollow.READ_LIMIT:
                return None, os.strerror(errno.EFBIG)
            data = file.read(room + 1)
    except FileNotFoundError:
        return None, ""
    except OSError as error:
        return None, os.strerror(error.errno)
    return (data, "") if len(data) <= room else (None, CROWDED)


def standing(nofollow: ModuleType, home: Path, note: str) -> tuple[bytes | None, str]:
    """Returns:
        content() of a note as it stands now, whatever its folder may still
        bring; None and "" also for a link and for a folder in its place,
        which hold no text of it.
    """
    data, reason = content(nofollow, home, note, nofollow.READ_LIMIT)
    with contextlib.suppress(OSError):
        if reason and ((home / note).is_symlink() or (home / note).is_dir()):
            return None, ""
    return data, reason


def rewrite(nofollow: ModuleType, home: Path, note: str, texts: tuple[str, str], mode: int) -> None:
    """Args:
        nofollow: kvb-org-organize's nofollow.py.
        home: the home of the notes.
        note: a note below it.
        texts: what the caller read in the note, and what it says from now on.
        mode: permission bits of the new file.

    Raises:
        LookupError: the note says something else by now.
    """
    before, after = texts
    if nofollow.read_text(home, home / note) != before:
        raise LookupError(f"{note} was changed in this moment; read it and mark it again")
    nofollow.replace(home, home / note, after, mode)


def read_state(file: Path) -> dict:
    """Returns:
        What a JSON file holds, {} while there is none.

    Raises:
        LookupError: it holds no JSON object.
    """
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:
        found = None
    if isinstance(found, dict):
        return found
    raise LookupError(f"{file} holds no JSON object; put its last state back from a copy")


def write_state(file: Path, content: dict) -> None:
    """Args:
        file: replaced as a whole, once the new content is on the disk.
        content: what it holds from now on.

    Raises:
        OSError: it could not be written; the old content stays and nothing
            is left beside it.
    """
    with tempfile.NamedTemporaryFile("w", dir=file.parent, delete=False, encoding="utf-8") as fresh:
        try:
            json.dump(content, fresh, sort_keys=True)
            fresh.flush()
            os.fsync(fresh.fileno())
            os.replace(fresh.name, file)
        except OSError:
            os.unlink(fresh.name)
            raise
