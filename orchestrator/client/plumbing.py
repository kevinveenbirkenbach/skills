"""Args:
    cwd: the directory git runs in.
    args: the git command behind SAFE.

Returns:
    git: what a git call prints. It runs GIT with core.fsmonitor,
        core.hooksPath, the attributes files, lazy fetching, replace refs,
        grafts, the system and the global config off, and an environment of
        only PASSED_ENV and FIXED_ENV (PATH set to TRUSTED_PATH), so every
        object reads as the bytes a commit records. The permission hook and
        the runner call it outside the sandbox in a directory the agent
        chose, where a planted repository config, hook, filter, diff driver,
        promisor remote or program on PATH must start nothing.
    listed, blob_sizes, blobs, streamed: trees and objects read through it.

Raises:
    DiffError: when git does not start, outlasts GIT_TIMEOUT or fails.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import subprocess
from pathlib import Path

GIT_TIMEOUT = 30
BINARY_PROBE = 8000
GIT = "/usr/bin/git"
TRUSTED_PATH = "/usr/bin:/bin"
SAFE = (GIT, "--no-pager", "--no-lazy-fetch", "--no-replace-objects", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.attributesFile=/dev/null")
PASSED_ENV = ("HOME", "LANG", "LC_ALL", "LC_CTYPE")
FIXED_ENV = {"GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_NO_REPLACE_OBJECTS": "1",
             "GIT_GRAFT_FILE": os.devnull, "GIT_ATTR_NOSYSTEM": "1", "PATH": TRUSTED_PATH}
GITLINK = "160000"
OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
Side = tuple[str, str] | None
Pair = tuple[Side, Side]
Contents = dict[str, bytes | None]


class DiffError(Exception):
    pass


def private_tmpdir() -> dict[str, str]:
    """Returns:
        {"TMPDIR": path} when the environment's TMPDIR is a real directory of
        this user that no group or other user can enter, else {}.
    """
    value = os.environ.get("TMPDIR", "")
    try:
        info = os.lstat(value) if os.path.isabs(value) else None
    except OSError:
        return {}
    private = info is not None and stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
    return {"TMPDIR": value} if private else {}


def git_env() -> dict[str, str]:
    return {**{key: os.environ[key] for key in PASSED_ENV if key in os.environ}, **private_tmpdir(), **FIXED_ENV}


def completed(cwd: Path, args: list[str], data: bytes | None, more: dict[str, str]) -> subprocess.CompletedProcess:
    """Args:
        data: what git reads on stdin, None for the caller's own stdin.
        more: variables on top of git_env().

    Raises:
        DiffError: when git does not start or outlasts GIT_TIMEOUT.
    """
    try:
        return subprocess.run([*SAFE, *args], cwd=cwd, input=data, capture_output=True, timeout=GIT_TIMEOUT, check=False, env={**git_env(), **more})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git {args[0]} failed to start: {error}") from error


def printed(args: list[str], done: subprocess.CompletedProcess) -> bytes:
    if done.returncode != 0:
        raise DiffError(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def git(cwd: Path, args: list[str], data: bytes | None) -> bytes:
    return printed(args, completed(cwd, args, data, {}))


def listed(raw: bytes, object_field: int) -> dict[str, tuple[str, str]]:
    found = {}
    for record in raw.split(b"\0"):
        head, _, path = record.partition(b"\t")
        if path:
            fields = head.decode("ascii").split()
            found[path.decode("utf-8", "surrogateescape")] = (fields[0], fields[object_field])
    return found


def blob_sizes(cwd: Path, oids: set[str]) -> dict[str, int]:
    order = sorted(oids)
    lines = git(cwd, ["cat-file", "--batch-check"], "".join(f"{oid}\n" for oid in order).encode()).decode("ascii").splitlines() if order else []
    fields = {oid: line.split() for oid, line in zip(order, lines, strict=True)}
    missing = sorted(oid for oid, found in fields.items() if len(found) != 3)
    if missing:
        raise DiffError(f"objects missing from the repository: {' '.join(missing)}")
    return {oid: int(found[2]) for oid, found in fields.items()}


def blobs(cwd: Path, oids: set[str]) -> dict[str, bytes]:
    order = sorted(oids)
    if not order:
        return {}
    out = git(cwd, ["cat-file", "--batch"], "".join(f"{oid}\n" for oid in order).encode())
    found, at = {}, 0
    for oid in order:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        found[oid] = out[end + 1 : end + 1 + size]
        at = end + 2 + size
    return found


def streamed(cwd: Path, oid: str) -> tuple[bytes, int, str]:
    """Returns:
        The first BINARY_PROBE bytes of blob oid, its size and its sha256,
        read in chunks so a blob over BLOB_LIMIT is never held whole.
    """
    digest, probe, size = hashlib.sha256(), b"", 0
    try:
        with subprocess.Popen([*SAFE, "cat-file", "blob", oid], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=git_env()) as process:
            for chunk in iter(lambda: process.stdout.read(1 << 20), b""):
                probe = probe or chunk[:BINARY_PROBE]
                digest.update(chunk)
                size += len(chunk)
            code = process.wait(timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git cat-file failed to start: {error}") from error
    if code != 0:
        raise DiffError(f"git cat-file blob {oid} failed")
    return probe, size, digest.hexdigest()


def gitlink(side: Side) -> bool:
    return side is not None and side[0] == GITLINK


def typed(top: Path, tree: str, parents: list[str]) -> None:
    """Raises:
        DiffError unless tree is a tree and every parent a commit of top's
        repository.
    """
    ids = [tree, *parents]
    kinds = git(top, ["cat-file", "--batch-check=%(objecttype)"], "".join(f"{oid}\n" for oid in ids).encode()).decode("ascii").split("\n")[:-1]
    if kinds != ["tree", *["commit"] * len(parents)]:
        raise DiffError("git commit-tree names a tree that is no tree or a parent that is no commit here")
