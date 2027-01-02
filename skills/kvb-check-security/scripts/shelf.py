"""Findings security.py remembers per file, so a later scan reads only the changed files."""

from __future__ import annotations

import hashlib
import importlib.util
import math
import os
import re
import shutil
import sqlite3
import stat
import time
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from types import ModuleType

SCANS = "scans"
STORE = Path(__file__).resolve().parents[2] / "kvb-code-review" / "scripts" / "review_store.py"
CACHE_SECONDS = 24 * 3600
PART_FILES = 50
DEALER = "core/parallel.py"
RUNS_WHAT_IT_READS = "ansible-lint"
OWN = ("security.py", "scanbase.py", "scanfiles.py", "medusarun.py", "judged.py", "shelf.py", "launch.py", "trivydb.py", "trivyfetch.py", "literals.py", "scratch.py", "inside/locate.py", "inside/readers.py")
LOOKED_FOR = re.compile(r"""which\(\s*["']([\w.+-]+)["']|def get_tool_name\([^)]*\)[^:]*:\s+(?:\"{3}.*?\"{3}\s+)?return\s+["']([\w.+-]+)["']""", re.DOTALL)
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
    head = f"{scratch}\0{name}\0{path.stat().st_mode & stat.S_IXUSR:o}\0".encode()
    return head + hashlib.sha256(path.read_bytes()).digest()


def parts(files: list[str]) -> list[list[str]]:
    """Returns:
        files dealt out in turn to as few parts of at most PART_FILES as hold
        them, so every part mixes the kinds of files the change mixes and
        every machine makes the same ones; one empty part without a file.
    """
    count = max(1, math.ceil(len(files) / PART_FILES))
    return [files[start::count] for start in range(count)]


def programs(path: str, work: Path) -> str:
    """Returns:
        path with every folder that holds RUNS_WHAT_IT_READS replaced by one
        in work that links to everything else in it.
    """
    folders = path.split(os.pathsep)
    for number, folder in enumerate(folders):
        if folder and os.path.lexists(Path(folder) / RUNS_WHAT_IT_READS):
            beside = work / f"programs{number}"
            beside.mkdir()
            for program in Path(folder).iterdir():
                if program.name != RUNS_WHAT_IT_READS:
                    (beside / program.name).symlink_to(program)
            folders[number] = str(beside)
    return os.pathsep.join(folders)


def linters(folder: Path, path: str) -> list[str]:
    """Returns:
        The outside programs the scanners of medusa look for and path holds,
        by name: a scan without one of them finds less.
    """
    texts = [source.read_text(encoding="utf-8") for source in (folder / "scanners").glob("*.py")]
    named = {word for text in texts for pair in LOOKED_FOR.findall(text) for word in pair if word}
    return sorted(word for word in named if shutil.which(word, path=path))


def setting(folder: Path, env: dict[str, str]) -> bytes:
    """Args:
        folder: the medusa package.
        env: what medusa runs with.

    Returns:
        What the key of every file holds beside the files of the change: this
        folder's OWN scripts, every file of medusa but DEALER and the old copies
        a laptop keeps beside it under its name and one more ending, each MEDUSA_* variable and the names of its linters(), never a place or a
        time, so every machine with the same ones computes the same key.
    """
    scripts = [(name, Path(__file__).parent / name) for name in OWN]
    own = sorted((path.relative_to(folder).as_posix(), path) for path in folder.rglob("*") if path.is_file() and path.suffix != ".pyc")
    held = [f"{name}\0{hashlib.sha256(path.read_bytes()).hexdigest()}" for name, path in [*scripts, *own] if not name.startswith(DEALER)]
    knobs = [f"{name}={value}" for name, value in sorted(env.items()) if name.startswith("MEDUSA_")]
    return hashlib.sha256("\0".join([*held, *knobs, *linters(folder, env["PATH"])]).encode()).digest()


def keys(tree: Path, names: dict[str, str], setting: bytes) -> dict[str, str]:
    """Args:
        names: the tree path of every copied file mapped to its repository path.
        setting: what holds for every file, as setting() gives it.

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
