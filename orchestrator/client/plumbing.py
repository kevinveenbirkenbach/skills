"""Args:
    cwd: the directory git runs in.
    oids: ids of blobs, side: the mode and object id of a path or None.

Returns:
    blob_sizes, blobs, streamed: the size and the bytes of blobs, read
        through gitobjects.git() and hashed again before they count.
    gitlink: whether a side is a submodule.

Raises:
    DiffError: when git fails, an object is missing or is of another kind
        (typed()), or its bytes are not what git names it.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

from gitobjects import (
    FOREIGN,
    GIT_TIMEOUT,
    GITLINK,
    SAFE,
    DiffError,
    git,
    git_env,
    naming,
    proven,
)

BINARY_PROBE = 8000
Side = tuple[str, str] | None
Pair = tuple[Side, Side]
Contents = dict[str, bytes | None]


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
        found[oid] = proven(oid, "blob", out[end + 1 : end + 1 + size])
        at = end + 2 + size
    return found


def streamed(cwd: Path, oid: str, expected: int) -> tuple[bytes, int, str]:
    """Args:
        expected: its size as blob_sizes() reads it.

    Returns:
        The first BINARY_PROBE bytes of blob oid, its size and its sha256,
        read in chunks so a blob over BLOB_LIMIT is never held whole;
        DiffError when those bytes are not what git names oid.
    """
    digest, running, probe, size = hashlib.sha256(), naming(oid, "blob", expected), b"", 0
    try:
        with subprocess.Popen([*SAFE, "cat-file", "blob", oid], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=git_env()) as process:
            for chunk in iter(lambda: process.stdout.read(1 << 20), b""):
                probe = probe or chunk[:BINARY_PROBE]
                digest.update(chunk)
                running.update(chunk)
                size += len(chunk)
            code = process.wait(timeout=GIT_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git cat-file failed to start: {error}") from error
    if code != 0:
        raise DiffError(f"git cat-file blob {oid} failed")
    if running.hexdigest() != oid:
        raise DiffError(FOREIGN.format(oid))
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
