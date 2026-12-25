"""Findings security.py remembers per file, so a later scan reads only the changed files."""

from __future__ import annotations

import hashlib
import importlib.util
import re
import sqlite3
import time
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from types import ModuleType

SCANS = "scans"
STORE = Path(__file__).resolve().parents[2] / "kvb-code-review" / "scripts" / "review_store.py"
CACHE_SECONDS = 24 * 3600
SOLE = frozenset({".py", ".js", ".mjs", ".cjs", ".md", ".sh", ".bash"})
SETTINGS = re.compile(r"(^|/)(\.[^/]*|[^/]*\.config\.[cm]?[jt]s|package\.json|[^/]+\.(toml|cfg|ini))$")
NOTHING = type(None)
SHAPE = {
    "severity": (str,), "rule": (str, NOTHING), "path": (str,), "line": (int, NOTHING),
    "sha1": (str, NOTHING), "context": (str, NOTHING),
}
SEVERITIES = frozenset({"critical", "high", "medium", "low", "info"})


def store() -> ModuleType | None:
    """Returns:
        The review store module, None when it is missing or does not load.
    """
    try:
        spec = importlib.util.spec_from_file_location("kvb_security_store", STORE)
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
    except (OSError, ImportError, AttributeError, SyntaxError):
        return None
    return loaded


def alone(name: str) -> bool:
    """Returns:
        Whether medusa and the tools it starts read the file without its
        neighbours.
    """
    return PurePosixPath(name).suffix.lower() in SOLE and not SETTINGS.search(name)


def marked(tree: Path, scratch: str, name: str) -> bytes:
    path = tree / scratch
    head = f"{scratch}\0{name}\0{path.stat().st_mode & 0o777:o}\0".encode()
    return head + hashlib.sha256(path.read_bytes()).digest()


def keys(tree: Path, names: dict[str, str], setting: bytes) -> dict[str, str]:
    """Args:
        names: the tree path of every copied file mapped to its repository path.
        setting: what holds for every file: the scripts, the medusa binary,
            PATH and MEDUSA_*.

    Returns:
        the key of every file by its tree path. The key of a file read
        alone() holds the digest of the files SETTINGS names, as a linter
        looks for them above it; every other file is judged with all of its
        kind, so a change of one rescans them all.
    """
    marks = {scratch: marked(tree, scratch, name) for scratch, name in sorted(names.items())}
    rules = hashlib.sha256(b"".join(mark for scratch, mark in marks.items() if SETTINGS.search(scratch))).digest()
    others = hashlib.sha256(b"".join(mark for scratch, mark in marks.items() if not alone(scratch))).digest()
    return {
        scratch: hashlib.sha256(setting + (b"alone" + rules if alone(scratch) else b"others" + others) + mark).hexdigest()
        for scratch, mark in marks.items()
    }


def sound(found: object) -> bool:
    """Returns:
        whether a stored value is a list of findings in the shape a scan writes.
    """
    return isinstance(found, list) and all(
        isinstance(f, dict) and f.keys() == SHAPE.keys() and all(isinstance(f[k], t) for k, t in SHAPE.items())
        and f["severity"] in SEVERITIES
        for f in found
    )


def recalled(shelf: ModuleType, wanted: Iterable[str]) -> dict[str, list[dict]]:
    """Returns:
        the findings of every wanted key a complete scan stored within CACHE_SECONDS.
    """
    try:
        with shelf.opened() as connection:
            records = shelf.fetched(connection, SCANS, wanted)
    except (OSError, ValueError, sqlite3.Error):
        return {}
    oldest = time.time() - CACHE_SECONDS
    return {key: record["value"] for key, record in records.items() if record["at"] >= oldest and sound(record["value"])}


def unread(keyed: dict[str, str], kept: dict[str, list[dict]], scanned: Iterable[str]) -> set[str]:
    """Args:
        keyed: the key of every file by its tree path.
        kept: what recalled() found.
        scanned: the tree paths medusa takes up.

    Returns:
        the tree paths medusa has to read: without kept findings, and every
        file that is not judged alone as soon as one of those is among them.
    """
    paths = set(scanned)
    missing = {scratch for scratch in paths if keyed[scratch] not in kept}
    if all(alone(scratch) for scratch in missing):
        return missing
    return missing | {scratch for scratch in paths if not alone(scratch)}


def remember(shelf: ModuleType, found: dict[str, list[dict]]) -> None:
    try:
        with shelf.opened() as connection:
            shelf.dropped(connection, SCANS, time.time() - CACHE_SECONDS)
            shelf.written(connection, SCANS, [(key, rows, None) for key, rows in found.items()])
    except (OSError, ValueError, sqlite3.Error):
        return
