#!/usr/bin/env python3
"""
Args:
    migrate: import the JSON stores from before requirement 178 into the
        store: <council root>/security-cache/*.json and, below every --root
        (default the pkgmgr repository and worktree roots, N levels deep,
        default councilroot.PROJECT_DEPTH), every git directory holding kvb-review-cache.json or
        kvb-review.json. Each imported file is renamed to <name>.migrated;
        the security-cache folder stays, as kvb-quality-security still
        writes it; a record the store already holds keeps its value.

Returns:
    Exit 0 and `review store: imported <n> record(s) from <m> store(s) into
    <path>`, 1 and the reason on stderr.

Attributes:
    NAME: the store <council root>/review.sqlite3, one table `records` of
        (section, key, value JSON, level JSON or NULL, at).
    SECTIONS: files and diffs (lens results), verdicts (skeptic answers),
        stamps (verdict per tree), scans (MEDUSA results, written by
        kvb-check-security), briefs (the parts a printed brief named), runs
        (what a run says about itself while it waits and works,
        review_progress.py), origins and clouds (what was read in the cloud,
        review_origin.py).
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import importlib.util
import json
import os
import sqlite3
import sys
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from types import ModuleType

NAME = "review.sqlite3"
SECTIONS = ("files", "diffs", "verdicts", "stamps", "scans", "briefs", "runs", "origins", "clouds")
CACHED = ("files", "diffs", "verdicts")
LEGACY_CACHE = "kvb-review-cache.json"
LEGACY_STAMPS = "kvb-review.json"
LEGACY_SCANS = "security-cache"
MIGRATED = ".migrated"
TIMEOUT = 30.0
BATCH = 500
FILE_MODE = 0o600
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS records (section TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
    "level TEXT, at REAL NOT NULL, PRIMARY KEY (section, key)) WITHOUT ROWID"
)
ORGANIZE = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"


@functools.cache
def organize(name: str) -> ModuleType:
    """Args:
        name: a script of kvb-org-organize below its scripts folder, without
            its ending.
    """
    spec = importlib.util.spec_from_file_location(f"kvb_review_{Path(name).name}", ORGANIZE / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def councilroot() -> ModuleType:
    return organize("councilroot")


def location() -> Path:
    return councilroot().root() / NAME


@contextlib.contextmanager
def opened(where: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Args:
        where: the database file, location() unless given.

    Returns:
        A connection in autocommit mode on the WAL journal; written() wraps
        each write in one transaction.
    """
    path = where or location()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=TIMEOUT, isolation_level=None)
    try:
        os.chmod(path, FILE_MODE)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute(SCHEMA)
        yield connection
    finally:
        connection.close()


def section_of(name: str) -> str:
    if name not in SECTIONS:
        raise ValueError(f"no store section {name}; sections: {', '.join(SECTIONS)}")
    return name


def fetched(connection: sqlite3.Connection, section: str, keys: Iterable[str]) -> dict[str, dict]:
    """Returns:
        Per key the store holds: {"value", "level", "at"}, value and level
        decoded from JSON.
    """
    wanted, found = sorted(set(keys)), {}
    for start in range(0, len(wanted), BATCH):
        part = wanted[start:start + BATCH]
        marks = ",".join("?" * len(part))
        rows = connection.execute(f"SELECT key, value, level, at FROM records WHERE section = ? AND key IN ({marks})", (section_of(section), *part))
        for key, value, level, at in rows:
            found[key] = {"value": json.loads(value), "level": json.loads(level) if level is not None else None, "at": at}
    return found


def written(connection: sqlite3.Connection, section: str, rows: Iterable[tuple[str, object, dict | None]], keep: bool = False, at: float | None = None) -> int:
    """Args:
        rows: (key, value, level) per record; level None for a record no
            model or effort made.
        keep: leave a record the store holds unchanged (the migration).
        at: the record time, now unless given.

    Returns:
        How many records were written.
    """
    verb = "INSERT OR IGNORE" if keep else "INSERT OR REPLACE"
    stamp = time.time() if at is None else at
    values = [(section_of(section), key, json.dumps(value), None if level is None else json.dumps(level, sort_keys=True), stamp) for key, value, level in rows]
    with transaction(connection):
        before = connection.total_changes
        connection.executemany(f"{verb} INTO records (section, key, value, level, at) VALUES (?, ?, ?, ?, ?)", values)
        return connection.total_changes - before


def dropped(connection: sqlite3.Connection, section: str, before: float) -> None:
    with transaction(connection):
        connection.execute("DELETE FROM records WHERE section = ? AND at < ?", (section_of(section), before))


@contextlib.contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[None]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")


def legacy(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"{path} holds no JSON object")
    return data


def retired(path: Path) -> None:
    path.rename(path.with_name(path.name + MIGRATED))


def adopt(connection: sqlite3.Connection, common: Path) -> int:
    """Args:
        common: a git common directory that may still hold the JSON stores.

    Returns:
        The records imported from them; both files are renamed afterwards.
    """
    count = 0
    cache, stamps = common / LEGACY_CACHE, common / LEGACY_STAMPS
    if cache.is_file():
        data = legacy(cache)
        for section in CACHED:
            held = data.get(section, {})
            if isinstance(held, dict):
                count += written(connection, section, ((key, value, None) for key, value in held.items()), keep=True)
        retired(cache)
    if stamps.is_file():
        count += written(connection, "stamps", ((tree, entry, None) for tree, entry in legacy(stamps).items() if isinstance(entry, dict)), keep=True)
        retired(stamps)
    return count


def adopt_scans(connection: sqlite3.Connection, root: Path) -> int:
    folder = root / LEGACY_SCANS
    if not folder.is_dir():
        return 0
    count = 0
    for entry in sorted(folder.glob("*.json")):
        try:
            found = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(found, list):
            count += written(connection, "scans", [(entry.stem, found, None)], keep=True, at=entry.stat().st_mtime)
    return count


def git_dirs(roots: Iterable[Path], depth: int) -> Iterator[Path]:
    pruned = councilroot().PRUNED - {".git"}
    for root in roots:
        if not root.is_dir():
            continue
        base = len(root.parts)
        for current, directories, _ in os.walk(root):
            here = Path(current)
            if ".git" in directories and any((here / ".git" / name).is_file() for name in (LEGACY_CACHE, LEGACY_STAMPS)):
                yield here / ".git"
            directories[:] = [name for name in directories if name != ".git" and name not in pruned and len(here.parts) - base < depth]


def default_roots() -> list[Path]:
    return [Path(path).expanduser() for path in councilroot().PKGMGR_DIRECTORIES.values()]


def migrate(roots: list[Path], depth: int, where: Path | None = None) -> tuple[int, int]:
    """Returns:
        The records imported and the stores they came from.
    """
    records = stores = 0
    with opened(where) as connection:
        scans = adopt_scans(connection, councilroot().root())
        records, stores = scans, int(scans > 0)
        for common in git_dirs(roots, depth):
            records += adopt(connection, common)
            stores += 1
    return records, stores


def main() -> int:
    parser = argparse.ArgumentParser(prog="review_store")
    commands = parser.add_subparsers(dest="command", required=True)
    migrating = commands.add_parser("migrate")
    migrating.add_argument("--root", type=Path, action="append", default=[])
    migrating.add_argument("--depth", type=int, default=None)
    args = parser.parse_args()
    try:
        records, stores = migrate(args.root or default_roots(), args.depth or councilroot().PROJECT_DEPTH)
    except (OSError, ValueError, TypeError, sqlite3.Error) as error:
        print(f"review store: migration failed: {error}", file=sys.stderr)
        return 1
    print(f"review store: imported {records} record(s) from {stores} store(s) into {location()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
