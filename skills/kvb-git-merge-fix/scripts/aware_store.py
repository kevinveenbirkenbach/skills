"""
Environment:
    AWARE_DB: the database path; default <council root>/aware.sqlite3.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ORGANIZE = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"
GIT = ("git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false",
       "-c", "hook.reference-transaction.enabled=false", "-c", "hook.post-index-change.enabled=false")
PROGRAMS = r"^(filter\..*\.(clean|smudge|process)|hook\..*\.command|remote\..*\.uploadpack|extensions\.partialclone)$"
PLAIN = ("--no-ext-diff", "--no-textconv")
SCHEMA = """
create table if not exists commits (repo text, sha text, patch text, subject text, ts integer, primary key (repo, sha));
create table if not exists paths (repo text, sha text, path text, status text, print integer);
create index if not exists paths_by_stem on paths (repo, path);
create table if not exists tips (repo text, ref text, tip text, primary key (repo, ref));
create table if not exists answers (key text primary key, at real, value text);
"""
BATCH = 500
WINDOW_DAYS = 365
FINGERPRINT_BYTES = 512 * 1024


def homeless() -> str:
    """Returns:
        That no place for the database is known, with the setting that names
        one; "" when one is.
    """
    script = ORGANIZE / "councilroot.py"
    return "" if os.environ.get("AWARE_DB") or script.is_file() else f"{script} is not installed; AWARE_DB=<file outside the checkout> names a place for the index"


def council_root() -> Path:
    spec = importlib.util.spec_from_file_location("kvb_aware_councilroot", ORGANIZE / "councilroot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.root()


def connect() -> sqlite3.Connection:
    path = Path(os.environ.get("AWARE_DB") or council_root() / "aware.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.execute("pragma journal_mode=wal")
    db.executescript(SCHEMA)
    return db


def run(repo: Path, args: tuple[str, ...], stdin: bytes | None) -> subprocess.CompletedProcess:
    return subprocess.run([*GIT, *args], cwd=repo, capture_output=True, check=False, input=stdin, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})


def git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes:
    return run(repo, args, stdin).stdout


def text(repo: Path, *args: str) -> str:
    return git(repo, *args).decode("utf-8", "replace")


def quiet(tree: Path) -> bool:
    """Returns:
        Whether tree is a checkout whose own settings, unlike those of the
        user, name none of PROGRAMS; one that does is named on stderr.
    """
    if not (tree / ".git").exists():
        return False
    done = run(tree, ("config", "--show-scope", "--includes", "--get-regexp", PROGRAMS), None)
    if done.returncode in (0, 1) and all(row.partition(b"\t")[0] in (b"global", b"system") for row in done.stdout.splitlines()):
        return True
    print(f"{tree} is left out: its own git settings name a program or cannot be read; look at them with git config --list --show-origin", file=sys.stderr)
    return False


def root_commit(repo: Path) -> str:
    roots = text(repo, "rev-list", "--max-parents=0", "HEAD").split()
    return min(roots) if roots else ""


def simhash(data: bytes) -> int:
    """Args:
        data: file content.

    Returns:
        A 63-bit simhash over its normalised three-line shingles; close
        values mean similar files.
    """
    lines = [" ".join(line.split()) for line in data.decode("utf-8", "replace").splitlines()]
    lines = [line for line in lines if line]
    shingles = ["\n".join(lines[i : i + 3]) for i in range(max(len(lines) - 2, 1))] if lines else []
    weights = [0] * 63
    for shingle in shingles:
        value = int.from_bytes(hashlib.sha256(shingle.encode()).digest()[:8], "big")
        for bit in range(63):
            weights[bit] += 1 if value >> bit & 1 else -1
    return sum(1 << bit for bit in range(63) if weights[bit] > 0)


def blob_print(repo: Path, sha: str, path: str) -> int:
    data = git(repo, "cat-file", "blob", f"{sha}:{path}")
    return simhash(data[:FINGERPRINT_BYTES]) if data else 0


def patch_ids(repo: Path, shas: list[str]) -> dict[str, str]:
    stream = git(repo, "log", "--no-walk=unsorted", "--stdin", "-p", *PLAIN, "--format=commit %H", stdin="\n".join(shas).encode() + b"\n")
    pairs = text_lines(git(repo, "patch-id", "--stable", stdin=stream))
    return {commit: patch for patch, commit in pairs}


def text_lines(data: bytes) -> list[tuple[str, str]]:
    return [tuple(line.split()[:2]) for line in data.decode().splitlines() if len(line.split()) >= 2]


def changed_paths(repo: Path, shas: list[str]) -> dict[str, list[tuple[str, str]]]:
    raw = git(repo, "log", "--no-walk=unsorted", "--stdin", "--no-renames", "--diff-filter=AD", "--name-status", "--format=@%H", stdin="\n".join(shas).encode() + b"\n").decode("utf-8", "replace")
    found: dict[str, list[tuple[str, str]]] = {}
    current = ""
    for line in raw.splitlines():
        if line.startswith("@"):
            current = line[1:]
            found[current] = []
        elif "\t" in line and current:
            status, path = line.split("\t", 1)
            found[current].append((status[:1], path))
    return found


def index(db: sqlite3.Connection, repo: Path) -> tuple[str, int]:
    """Args:
        db: connect().
        repo: a worktree of the repository.

    Returns:
        (root commit, commits added): every commit of the last WINDOW_DAYS on
        any local or remote ref that is not indexed yet; refs whose tip is
        unchanged since the last run cost one query.
    """
    key = root_commit(repo)
    refs = dict(line.split(" ", 1)[::-1] for line in text(repo, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/remotes").splitlines() if " " in line)
    known = dict(db.execute("select ref, tip from tips where repo = ?", (key,)).fetchall())
    moved = [tip for ref, tip in refs.items() if known.get(ref) != tip]
    if not moved:
        return key, 0
    since = f"--since={WINDOW_DAYS} days ago"
    listed = [line.split(" ", 2) for line in text(repo, "log", since, "--format=%H %ct %s", *moved).splitlines() if line]
    have = {sha for (sha,) in db.execute("select sha from commits where repo = ?", (key,))}
    fresh = [row for row in listed if row[0] not in have]
    for start in range(0, len(fresh), BATCH):
        part = fresh[start : start + BATCH]
        shas = [row[0] for row in part]
        patches = patch_ids(repo, shas)
        paths = changed_paths(repo, shas)
        db.executemany("insert or ignore into commits values (?, ?, ?, ?, ?)", [(key, sha, patches.get(sha, ""), (rest[0] if rest else ""), int(ts)) for sha, ts, *rest in part])
        rows = [(key, sha, path, status, blob_print(repo, sha, path) if status == "A" else 0) for sha in shas for status, path in paths.get(sha, [])]
        db.executemany("insert into paths values (?, ?, ?, ?, ?)", rows)
    db.executemany("insert or replace into tips values (?, ?, ?)", [(key, ref, tip) for ref, tip in refs.items()])
    db.commit()
    return key, len(fresh)


def remembered(db: sqlite3.Connection, key: str, ttl: float, compute) -> object:
    """Args:
        key: the answer's key, e.g. the gh command line.
        ttl: seconds an answer stays valid.
        compute: callable giving the JSON-serialisable answer.

    Returns:
        The stored answer while it is younger than ttl, else a fresh one,
        stored.
    """
    row = db.execute("select at, value from answers where key = ?", (key,)).fetchone()
    if row and time.time() - row[0] < ttl:
        return json.loads(row[1])
    value = compute()
    db.execute("insert or replace into answers values (?, ?, ?)", (key, time.time(), json.dumps(value)))
    db.commit()
    return value


STEM = re.compile(r"[-_.\s]+")


def stem(path: str) -> str:
    name = path.rsplit("/", 1)[-1].lower()
    base = name.rsplit(".", 1)[0] if "." in name else name
    base = STEM.sub("", base)
    return base.removesuffix("s")
