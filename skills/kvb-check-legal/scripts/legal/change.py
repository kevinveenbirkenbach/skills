"""What a branch changed since its merge base, read from commits alone."""

from __future__ import annotations

import contextlib
import os
import subprocess
from pathlib import Path
from typing import NamedTuple

SUBMODULE = "160000"
CHANGES = {"A": "added", "C": "added", "D": "deleted", "M": "changed", "R": "changed", "T": "changed"}
GIT = ("git", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false")
# Exception: without the last flag a .gitmodules of the branch decides which submodules are listed
DIFF_TREE = ("diff-tree", "-r", "-z", "--raw", "--no-commit-id", "--ignore-submodules=none")
MIRRORS = {"github.com": "raw.githubusercontent.com"}


class Refused(Exception):
    """The branch cannot be judged; the text says what to do."""


class File(NamedTuple):
    """Attributes:
        path: names the changed file at HEAD, or where it was when change is
            `deleted`.
        was: its former path, "" unless it moved.
        before, after: blob ids, "" where there is none.
    """

    path: str
    was: str
    change: str
    before: str
    after: str
    submodule: bool


def git(repo: Path, *args: str) -> bytes:
    return fed(repo, b"", *args)


def fed(repo: Path, given: bytes, *args: str) -> bytes:
    """Args:
        given: what git reads on its standard input.

    Raises:
        Refused: git failed, with its last line.
    """
    done = subprocess.run([*GIT, "-C", str(repo), *args], capture_output=True, check=False, input=given)
    if done.returncode:
        said = done.stderr.decode(errors="replace").strip().splitlines()
        raise Refused(said[-1] if said else f"git {args[0]} ended with {done.returncode}")
    return done.stdout


def commit(repo: Path, ref: str) -> str:
    """Args:
        ref: a remote branch of exactly this name counts before a tag, which
            git alone would take.
    """
    for name in (f"refs/remotes/{ref}", ref):
        with contextlib.suppress(Refused):
            return git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}").decode().strip()
    raise Refused(f"{ref} names no commit in {repo}: name the base as origin/<branch>, after `git fetch origin <branch>:refs/remotes/origin/<branch>`")


def span(repo: Path, base: str) -> tuple[str, str]:
    """Args:
        base: the branch, tag or commit the work goes to.

    Returns:
        The merge base of base and HEAD, and HEAD.

    Raises:
        Refused: no common commit is there, or base holds HEAD already, which
            would call every branch clean.
    """
    onto, head = commit(repo, base), commit(repo, "HEAD")
    try:
        start = git(repo, "merge-base", onto, head).decode().strip()
    except Refused as error:
        raise Refused(f"{base} and HEAD share no commit here: load the full history with `git fetch --unshallow origin`") from error
    if start == head:
        raise Refused(f"{base} holds every commit of HEAD already: commit the work first, and name the branch the pull request goes to")
    return start, head


def changed(repo: Path, start: str, head: str) -> list[File]:
    """Returns:
        Every file that differs between the two commits; one that moved has
        its old content as before, the same as after when nothing else
        changed.
    """
    parts = git(repo, *DIFF_TREE, "-M", start, head).split(b"\0")
    files, at = [], 0
    while at < len(parts) - 1:
        old_mode, new_mode, before, after, status = parts[at].decode().lstrip(":").split()
        moved = status[0] in "RC"
        path, was = os.fsdecode(parts[at + 2 if moved else at + 1]), os.fsdecode(parts[at + 1]) if moved else ""
        at += 3 if moved else 2
        if before != after or was:
            files.append(File(path, was, CHANGES[status[0]], blob_of(before), blob_of(after), SUBMODULE in (old_mode, new_mode)))
    return files


def blob_of(name: str) -> str:
    return name if name.strip("0") else ""


def passing(repo: Path, start: str, head: str) -> list[tuple[str, File]]:
    """Returns:
        Each file a commit of the branch added or changed, with that commit,
        the oldest first. A merge commit adds nothing of its own.
    """
    commits = git(repo, "rev-list", "--reverse", f"{start}..{head}")
    shape = [flag for flag in DIFF_TREE if flag != "--no-commit-id"]
    parts = iter(fed(repo, commits, *shape, "--stdin", "--no-renames", "--root", "--diff-filter=AM").split(b"\0"))
    files, holder = [], ""
    for part in parts:
        if part.startswith(b":"):
            _, mode, before, after, _ = part.decode().lstrip(":").split()
            files.append((holder, File(os.fsdecode(next(parts)), "", "added", blob_of(before), after, mode == SUBMODULE)))
        else:
            holder = part.decode().strip()
    return files


def moved(repo: Path, start: str, head: str) -> dict[str, str]:
    """Returns:
        The last path of each file that a commit of the branch moved, by
        every path it had before. Two files that share no more than a long
        licence header are not one that moved, so git's half is too little.
    """
    shape = [flag for flag in DIFF_TREE if flag != "--no-commit-id"]
    parts = iter(fed(repo, git(repo, "rev-list", f"{start}..{head}"), *shape, "--stdin", "-M80%", "--diff-filter=R").split(b"\0"))
    last: dict[str, str] = {}
    for old, new in ((os.fsdecode(next(parts)), os.fsdecode(next(parts))) for part in parts if part.startswith(b":")):
        last[old] = new
        if new in last:
            last[old] = last[new]
    return last


def content(repo: Path, blob: str) -> bytes:
    return git(repo, "cat-file", "blob", blob) if blob else b""


def tree(repo: Path, head: str) -> dict[str, str]:
    """Returns:
        The blob id of every file of the commit by its path, submodules left
        out.
    """
    held = {}
    for entry in git(repo, "ls-tree", "-r", "-z", "--full-tree", head).split(b"\0"):
        about, _, path = entry.partition(b"\t")
        if about and not about.startswith(SUBMODULE.encode()):
            held[os.fsdecode(path)] = about.split()[2].decode()
    return held


def uncommitted(repo: Path) -> list[str]:
    """Returns:
        The paths with changes no commit holds, so no verdict covers them.
    """
    entries = git(repo, "status", "--porcelain", "-z", "--no-renames", "--ignore-submodules=none").split(b"\0")
    return [os.fsdecode(entry[3:]) for entry in entries if entry]


def own_places(repo: Path) -> set[str]:
    """Returns:
        host/owner/name of the remote origin in small letters, also on the
        host that serves its raw files; none without a remote.
    """
    try:
        address = git(repo, "remote", "get-url", "origin").decode().strip().lower()
    except Refused:
        return set()
    parts = address.removesuffix("/").removesuffix(".git").split("://")[-1].rsplit("@", 1)[-1].replace(":", "/").split("/")
    return {"/".join((host, *parts[-2:])) for host in (parts[0], MIRRORS.get(parts[0])) if host}
