"""Args:
    cwd: a directory inside the worktree that is read.

Returns:
    toplevel: the worktree's root; denied_roots: what the sandbox denies
        reading there; head_of, head_tree: the commit HEAD names and its tree.
    binding: what a commit records, for the permission hook to bind an
        allow to: the sha256 of staged() (the mode, object id and name of
        every index entry git write-tree records, so no intent-to-add one;
        an index with unmerged paths fails).
    pinned_commit: the binding, tree, parent and branch the permission hook
        pins for a git commit; its git write-tree writes only tree objects
        of the staged index, and nothing else here writes at all.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

import sandbox_paths
from gitobjects import GIT_TIMEOUT, SAFE, DiffError, git, git_env, listed, tree_paths
from signing import scratch_root

INTENT_TO_ADD = 0x20000000
TOPLEVELS: dict[str, tuple[Path, tuple]] = {}
TOPLEVELS_KEPT = 64
DEBUG_LINES = 5
LS_FILES = ["ls-files", "-s", "-z", "--debug"]
LAYOUT = "unexpected ls-files --debug layout"
RECORD = re.compile(rb"[0-7]{6} (?:[0-9a-f]{40}|[0-9a-f]{64}) [0-3]\t.+", re.DOTALL)
FLAGS_LINE = re.compile(rb"  size: [0-9]+\tflags: ([0-9a-f]+)")


def stat_mark(path: Path) -> tuple[int, int] | None:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_ino, found.st_mtime_ns


def git_marks(top: Path) -> tuple:
    """Returns:
        The (inode, mtime) of top's .git, its HEAD, packed-refs and
        refs/heads, which change when the worktree, HEAD, a branch or
        packed-refs moves; () when the .git file cannot be read.
    """
    marker, gitdir = top / ".git", top / ".git"
    try:
        if marker.is_file():
            gitdir = Path(os.path.realpath(top / marker.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()))
        common = Path(os.path.realpath(gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip())) if (gitdir / "commondir").is_file() else gitdir
    except OSError:
        return ()
    return tuple(stat_mark(path) for path in (marker, gitdir / "HEAD", common / "packed-refs", common / "refs" / "heads"))


def toplevel(cwd: Path) -> Path:
    """Returns:
        The real path of cwd's worktree root, from git once per directory
        until git_marks() of that root changes.
    """
    key = os.path.realpath(cwd)
    held = TOPLEVELS.get(key)
    if held is not None and held[1] and held[1] == git_marks(held[0]):
        return held[0]
    top = Path(os.path.realpath(git(cwd, ["rev-parse", "--show-toplevel"], None).decode("utf-8", "surrogateescape").strip()))
    if len(TOPLEVELS) >= TOPLEVELS_KEPT:
        TOPLEVELS.clear()
    TOPLEVELS[key] = (top, git_marks(top))
    return top


def denied_roots(top: Path) -> list[str]:
    try:
        roots = sandbox_paths.denied_roots(top)
    except sandbox_paths.Unreadable as error:
        raise DiffError(str(error)) from error
    if sandbox_paths.denied(str(top), roots):
        raise DiffError(f"the working tree {top} lies under a path the sandbox denies reading")
    return roots


def head_of(cwd: Path) -> str:
    return git(toplevel(cwd), ["rev-parse", "--verify", "HEAD^{commit}"], None).decode("ascii").strip()


def head_tree(top: Path) -> dict[str, tuple[str, str]]:
    """Returns:
        The paths of HEAD's tree; none for an unborn HEAD, a symbolic ref
        to a branch that does not exist yet.

    Raises:
        DiffError: when HEAD resolves but its tree cannot be listed, or
            neither resolves nor is a symbolic ref.
    """
    try:
        head = git(top, ["rev-parse", "-q", "--verify", "HEAD"], None).decode("ascii").strip()
    except DiffError:
        git(top, ["symbolic-ref", "-q", "HEAD"], None)
        return {}
    return tree_paths(top, head)


def parent_tree(top: Path, parents: list[str]) -> dict[str, tuple[str, str]]:
    return tree_paths(top, parents[0]) if parents else {}


def flagged(raw: bytes) -> list[tuple[bytes, int]]:
    """Args:
        raw: what git ls-files -s -z --debug prints.

    Returns:
        Per index entry its -s -z record without the NUL and its flags.

    Raises:
        DiffError: with LAYOUT when a record is no RECORD or is not followed
            by DEBUG_LINES debug lines ending in a FLAGS_LINE.
    """
    chunks = raw.split(b"\0")
    found, record = [], chunks[0]
    for chunk in chunks[1:]:
        lines = chunk.split(b"\n", DEBUG_LINES)
        flags = FLAGS_LINE.fullmatch(lines[-2]) if len(lines) == DEBUG_LINES + 1 else None
        if flags is None or not RECORD.fullmatch(record):
            raise DiffError(LAYOUT)
        found.append((record, int(flags.group(1), 16)))
        record = lines[-1]
    if record:
        raise DiffError(LAYOUT)
    return found


def staged(top: Path) -> bytes:
    """Returns:
        The git ls-files -s -z records of the entries git write-tree and git
        commit record: every index entry but an intent-to-add one.

    Raises:
        DiffError: for an index with unmerged paths, as git write-tree.
    """
    return staged_of(git(top, LS_FILES, None))


def staged_of(raw: bytes) -> bytes:
    found = flagged(raw)
    if any(record.partition(b"\t")[0].split()[2:] != [b"0"] for record, _ in found):
        raise DiffError("the index holds unmerged paths")
    return b"".join(record + b"\0" for record, flags in found if not flags & INTENT_TO_ADD)


def binding(cwd: Path) -> str:
    return hashlib.sha256(staged(toplevel(cwd))).hexdigest()


def pinned_commit(cwd: Path) -> dict:
    """Returns:
        {binding, tree, parent, branch}: binding() of the staged index, the
        tree git write-tree writes of it, both read from one copy of the
        index file so the index itself is never written, the commit its
        branch names ("" for none yet) and that branch without refs/heads/;
        DiffError for a detached HEAD.
    """
    top = toplevel(cwd)
    ref = git(top, ["symbolic-ref", "-q", "HEAD"], None).decode("utf-8", "surrogateescape").strip()
    if not ref.startswith("refs/heads/"):
        raise DiffError("HEAD names no branch")
    parent = git(top, ["for-each-ref", "--format=%(objectname)", ref], None).decode("ascii").strip()
    index = Path(git(top, ["rev-parse", "--path-format=absolute", "--git-path", "index"], None).decode("utf-8", "surrogateescape").strip())
    with tempfile.TemporaryDirectory(prefix="kvb-pinned-index-", dir=scratch_root()) as scratch:
        copy = Path(scratch) / "index"
        try:
            copy.write_bytes(index.read_bytes())
        except OSError as error:
            raise DiffError(f"the index cannot be read: {error}") from error
        records = staged_of(indexed_git(top, LS_FILES, copy))
        tree = indexed_git(top, ["write-tree"], copy).decode("ascii").strip()
    if tree_paths(top, tree) != listed(records, 1):
        raise DiffError("the index names a tree its entries do not make; run git read-tree HEAD and stage again")
    return {"binding": hashlib.sha256(records).hexdigest(), "tree": tree, "parent": parent, "branch": ref.removeprefix("refs/heads/")}


def indexed_git(cwd: Path, args: list[str], index: Path) -> bytes:
    try:
        done = subprocess.run([*SAFE, *args], cwd=cwd, capture_output=True, timeout=GIT_TIMEOUT, check=False, env={**git_env(), "GIT_INDEX_FILE": str(index)})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DiffError(f"git {args[0]} failed to start: {error}") from error
    if done.returncode != 0:
        raise DiffError(f"git {' '.join(args)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout
