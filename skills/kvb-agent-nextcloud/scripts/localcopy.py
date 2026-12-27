from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from davclient import Cloud, Entry
from pathrules import Changed, Refused, parts, sensitive, unsafe

FETCH, FETCHED, KEPT, CONFLICT, CHANGED = "fetch", "fetched", "kept", "conflict", "changed"
TOO_LARGE, OVER_TOTAL, NO_SPACE = "too_large", "over_total", "no_space"
UNSAFE, SENSITIVE = "unsafe", "sensitive"
INCOMPLETE = (CONFLICT, CHANGED, TOO_LARGE, OVER_TOTAL, NO_SPACE, UNSAFE)
OTHERS = 0o077


@dataclass(frozen=True)
class Limits:
    entries: int
    file: int
    total: int
    free: int


class Row(NamedTuple):
    fileid: str
    etag: str
    sha256: str
    size: str

    def matches(self, entry: Entry) -> bool:
        return (self.fileid, bare(self.etag), self.size) == (entry.fileid, bare(entry.etag), str(entry.size))


def bare(etag: str) -> str:
    return etag.removeprefix("W/").strip('"')


def checksum(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def private(root: Path) -> None:
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise Refused("--root must be an existing absolute folder, not a link")
    if root.stat().st_mode & OTHERS:
        raise Refused("--root is open to other users of this computer; it needs mode 700")


class Copy:
    def __init__(self, root: Path, name: str, number: str) -> None:
        self.root, self.folder = root, root / name
        self.index = root / f"index-{number}.json"
        self.partial = root / f".partial-{number}"
        self.rows = self.load()

    def load(self) -> dict[str, Row]:
        try:
            raw = json.loads(self.index.read_text(encoding="utf-8"))
            found = {path: Row(*(str(value) for value in row)) for path, row in raw.items()}
        except FileNotFoundError:
            if self.folder.exists() and any(self.folder.iterdir()):
                raise Refused(f"{self.folder.name} holds files but {self.index.name} is missing") from None
            return {}
        except (ValueError, TypeError, AttributeError):
            raise Refused(f"{self.index.name} is damaged") from None
        for path, row in found.items():
            parts(path)
            if not row.size.isdecimal():
                raise Refused(f"{self.index.name} is damaged")
        return found

    def save(self) -> None:
        fresh = self.root / f".{self.index.name}"
        with self.fresh(fresh) as handle:
            handle.write(json.dumps(self.rows, ensure_ascii=False, indent=1).encode())
        os.replace(fresh, self.index)

    @contextmanager
    def fresh(self, path: Path) -> Iterator:
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
        with os.fdopen(os.open(path, flags, 0o600), "wb") as handle:
            yield handle
            handle.flush()
            os.fsync(handle.fileno())

    def reachable(self, target: Path) -> bool:
        """Returns:
            Whether the target is absent or a plain file, below plain folders.
        """
        above = [self.root / part for part in target.relative_to(self.root).parents if part.name]
        if any(folder.is_symlink() or (folder.exists() and not folder.is_dir()) for folder in above):
            return False
        return not target.is_symlink() and (not target.exists() or target.is_file())

    def used(self, without: str) -> int:
        return sum(int(row.size) for path, row in self.rows.items() if path != without)

    def state(self, path: str, entry: Entry) -> str:
        target, row = self.folder / path, self.rows.get(path)
        if not self.reachable(target):
            return CONFLICT
        if not target.exists():
            return FETCH
        size = target.stat().st_size
        if size == entry.size:
            return KEPT if row and row.matches(entry) else FETCH
        return FETCH if row and size == int(row.size) and checksum(target) == row.sha256 else CONFLICT

    def room(self, path: str, entry: Entry, limits: Limits) -> str:
        if entry.size > limits.file:
            return TOO_LARGE
        if self.used(path) + entry.size > limits.total:
            return OVER_TOTAL
        if shutil.disk_usage(self.root).free - entry.size < limits.free:
            return NO_SPACE
        return FETCH

    def take(self, path: str, entry: Entry, cloud: Cloud) -> str:
        with self.fresh(self.partial) as handle:
            sha256 = cloud.fetch(entry, handle.write)
        target, row = self.folder / path, self.rows.get(path)
        if target.exists() and checksum(target) not in (sha256, row.sha256 if row else sha256):
            return CONFLICT
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.partial, target)
        self.rows[path] = Row(entry.fileid, entry.etag, sha256, str(entry.size))
        self.save()
        return FETCHED

    def update(self, path: str, entry: Entry, limits: Limits, cloud: Cloud) -> str:
        state = self.state(path, entry)
        if state == FETCH:
            state = self.room(path, entry, limits)
        if state != FETCH:
            return state
        try:
            return self.take(path, entry, cloud)
        except Changed:
            return CHANGED


@contextmanager
def opened(root: Path, name: str, number: str) -> Iterator[Copy]:
    """Yields:
        The copy under the lock of its root. Only the own unfinished download
        is removed at the end, never a mirrored file.
    """
    private(root)
    with (root / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("another run works on this root") from None
        copy = Copy(root, name, number)
        try:
            yield copy
        finally:
            copy.partial.unlink(missing_ok=True)


def walk(cloud: Cloud, top: Entry, limit: int, notes: dict[str, list[str]]) -> list[Entry]:
    """Args:
        notes: gets the file ids of what is left out, under the reason.

    Returns:
        Every file below top that may be mirrored.
    """
    files, waiting, seen = [], [top], 0
    while waiting:
        here = waiting.pop()
        for entry in cloud.listing(here.path, "1"):
            if entry.parts == here.parts:
                continue
            seen += 1
            if entry.parts[:-1] != here.parts or seen > limit:
                raise Refused("the listing leaves its folder or has more entries than --max-entries")
            name = entry.parts[-1]
            if unsafe(name) or sensitive(name):
                notes[UNSAFE if unsafe(name) else SENSITIVE].append(entry.fileid)
            else:
                (waiting if entry.folder else files).append(entry)
    return files


def sync(cloud: Cloud, copy: Copy, top: Entry, limits: Limits) -> dict:
    notes: dict[str, list[str]] = defaultdict(list)
    files = {"/".join(entry.parts[len(top.parts):]): entry for entry in walk(cloud, top, limits.entries, notes)}
    for path, entry in sorted(files.items()):
        notes[copy.update(path, entry, limits, cloud)].append(entry.fileid)
    fetched, kept = notes.pop(FETCHED, []), notes.pop(KEPT, [])
    return {
        "complete": not any(notes.get(reason) for reason in INCOMPLETE),
        "fetched": len(fetched),
        "kept": len(kept),
        "not_listed_any_more": len(copy.rows.keys() - files.keys()),
        "bytes": copy.used(""),
        "free_bytes": shutil.disk_usage(copy.root).free,
        "left_out_file_ids": dict(notes),
    }


def verify(copy: Copy) -> dict:
    if not copy.rows:
        raise Refused(f"{copy.index.name} lists no file, so there is nothing to verify")
    found = defaultdict(list)
    for path, row in copy.rows.items():
        target = copy.folder / path
        if not copy.reachable(target) or not target.exists():
            found["missing"].append(row.fileid)
        elif checksum(target) != row.sha256:
            found["differs"].append(row.fileid)
    return {"complete": not found, "checked": len(copy.rows), "file_ids": dict(found)}
