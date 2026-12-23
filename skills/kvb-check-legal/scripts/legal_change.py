"""What a branch changed since its merge base, read from commits alone."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import NamedTuple

SUBMODULE = "160000"
NOBODY = "0" * 40
CHANGES = {"A": "added", "C": "added", "D": "deleted", "M": "changed", "R": "changed", "T": "changed"}
GIT = ("git", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false")


class Refused(Exception):
    """The branch cannot be judged; the text says what to do."""


class File(NamedTuple):
    """One changed file: path names it at HEAD, or where it was when change
    is `deleted`; before and after are blob ids, "" where there is none.
    """

    path: str
    change: str
    before: str
    after: str
    submodule: bool


def git(repo: Path, *args: str) -> bytes:
    """Raises:
        Refused: git failed, with its last line.
    """
    done = subprocess.run([*GIT, "-C", str(repo), *args], capture_output=True, check=False)
    if done.returncode:
        said = done.stderr.decode(errors="replace").strip().splitlines()
        raise Refused(said[-1] if said else f"git {args[0]} ended with {done.returncode}")
    return done.stdout


def commit(repo: Path, ref: str) -> str:
    try:
        return git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}").decode().strip()
    except Refused as error:
        raise Refused(f"{ref} names no commit in {repo}: fetch it first, as in `git fetch origin <branch>`") from error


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
        raise Refused(f"{base} holds every commit of HEAD already: name the branch the pull request goes to")
    return start, head


def changed(repo: Path, start: str, head: str) -> list[File]:
    """Returns:
        Every file that differs between the two commits; a file that only
        moved is left out, one that moved and changed keeps its old content
        as before.
    """
    parts = git(repo, "diff-tree", "-r", "-z", "-M", "--raw", "--no-commit-id", start, head).split(b"\0")
    files, at = [], 0
    while at < len(parts) - 1:
        old_mode, new_mode, before, after, status = parts[at].decode().lstrip(":").split()
        moved = status[0] in "RC"
        path = os.fsdecode(parts[at + 2 if moved else at + 1])
        at += 3 if moved else 2
        if before != after:
            files.append(File(path, CHANGES[status[0]], before.replace(NOBODY, ""), after.replace(NOBODY, ""), SUBMODULE in (old_mode, new_mode)))
    return files


def content(repo: Path, blob: str) -> bytes:
    return git(repo, "cat-file", "blob", blob) if blob else b""


def tree(repo: Path, head: str) -> dict[str, str]:
    """Returns:
        The blob id of every file of the commit by its path.
    """
    held = {}
    for entry in git(repo, "ls-tree", "-r", "-z", head).split(b"\0"):
        if entry:
            about, path = entry.split(b"\t", 1)
            held[os.fsdecode(path)] = about.split()[2].decode()
    return held


def uncommitted(repo: Path) -> list[str]:
    """Returns:
        The paths with changes no commit holds, so no verdict covers them.
    """
    entries = git(repo, "status", "--porcelain", "-z", "--no-renames").split(b"\0")
    return [os.fsdecode(entry[3:]) for entry in entries if entry]


def own_slug(repo: Path) -> str:
    """Returns:
        owner/name of the remote origin in small letters, "" without one.
    """
    try:
        address = git(repo, "remote", "get-url", "origin").decode().strip()
    except Refused:
        return ""
    return "/".join(address.removesuffix(".git").replace(":", "/").split("/")[-2:]).lower()
