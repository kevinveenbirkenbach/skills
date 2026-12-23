"""Find what a cloud session changed: since which commit, and in which versions of the files.

Range:
    Every file changed since the common ancestor of HEAD and the base of each
    open pull request of the branch, asked with `gh api` and fetched. In a
    repository without an origin the branch CLAUDE_CODE_BASE_REF names is the
    base, and the output says so.

Versions:
    The working tree, and what HEAD and the index hold where a file on disk
    differs from it: a fix nobody committed does not clean the commit, and a
    file kept off the disk is still part of it.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path, PurePosixPath
from typing import NamedTuple
from urllib.parse import quote

import security

ASK_SECONDS = 120
REMOTE = re.compile(r"([^/:]+)/([^/]+?)(?:\.git)?/?$")
UNSPELLED = "\N{REPLACEMENT CHARACTER}"


class Stuck(Exception):
    """Args:
        reason, command: why there is no number and what helps, both public.
        detail: what the tools said, private.
    """

    def __init__(self, reason: str, command: str, detail: str = "") -> None:
        super().__init__(reason)
        self.told = {"reason": reason, "command": command, "detail": detail}


class Scope(NamedTuple):
    """Args:
        named: the base in words, public.
        state: what pictured() returns.
        shown: the changed files the branch at origin holds, so everybody sees their names.
    """

    root: Path
    head: str
    base: str
    named: str
    state: str
    shown: list[str]


class Version(NamedTuple):
    """Args:
        root: the folder that holds the files.
        commit: what `git show <commit>:<path>` reads them from, "" the index
            and None the working tree.
        paths: their repository paths.
    """

    root: Path
    commit: str | None
    paths: list[str]


def said(root: Path, *argv: str) -> str | None:
    """Returns:
        What the command printed, None when it fails or is missing.
    """
    try:
        done = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=ASK_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def pushed(root: Path) -> str:
    """Returns:
        The name the current branch has at origin, "" on no branch.
    """
    branch = said(root, "git", "branch", "--show-current") or ""
    there = said(root, "git", "rev-parse", "--abbrev-ref", "@{push}") or "" if branch else ""
    return there.removeprefix("origin/") if there.startswith("origin/") else branch


def pull_bases(root: Path, origin: str, branch: str) -> list[tuple[str, str]]:
    """Returns:
        Where to fetch the base of every open pull request of the branch from
        and its name, in origin's repository and in the one that was forked from.
    """
    place = REMOTE.search(origin)
    if not place or not branch:
        return []
    ask, bases = f"gh api repos/{place[1]}/{place[2]}", []
    homes = said(root, *ask.split(), "--jq", ".full_name, .parent.full_name // empty")
    for number, home in enumerate((homes or "").split()):
        query = f"repos/{home}/pulls?state=open&head={place[1]}:{quote(branch, safe='')}"
        rows = said(root, "gh", "api", query, "--jq", ".[].base | .repo.clone_url, .ref")
        if rows is None:
            homes = None
            break
        words = rows.split()
        bases += [(url if number else "origin", name) for url, name in zip(words[::2], words[1::2], strict=True)]
    if not homes:
        raise Stuck("GitHub did not say which pull request this branch has", ask)
    return bases


def tip(root: Path, where: str, name: str) -> str:
    """Args:
        where: the remote or address to fetch the branch from, "" for the local one.

    Returns:
        The commit the branch is at now.
    """
    ref = f"refs/heads/{name}"
    fetch = ("git", "fetch", "--quiet", "--no-tags", where, ref)
    if where and said(root, *fetch) is None:
        raise Stuck("the base branch cannot be fetched", shlex.join(fetch))
    found = said(root, "git", "rev-parse", "--verify", "--quiet", "FETCH_HEAD^{commit}" if where else f"{ref}^{{commit}}")
    if found is None:
        raise Stuck("the base branch is missing here", f"git branch {shlex.quote(name)} <the commit your work started from>")
    return found


def scoped(root: Path) -> Scope:
    origin, branch = said(root, "git", "remote", "get-url", "origin"), pushed(root)
    if origin is None:
        name, note = os.environ.get("CLAUDE_CODE_BASE_REF", ""), " from CLAUDE_CODE_BASE_REF, there is no origin"
        if name in ("", branch):
            raise Stuck("without an origin no pull request names a base", "scan with CLAUDE_CODE_BASE_REF=<the branch your work started from>")
        bases = [("", name)]
    else:
        bases, note = pull_bases(root, origin, branch), ""
        if not bases:
            raise Stuck("no open pull request names a base", "open the draft pull request of this branch, then scan again")
    tips = [tip(root, *base) for base in bases]
    base = said(root, "git", "merge-base", "--octopus", "HEAD", *tips)
    if not base:
        shallow = "--unshallow " if said(root, "git", "rev-parse", "--is-shallow-repository") == "true" else ""
        raise Stuck("the history back to the base branch is missing here", f"git fetch {shallow}origin {shlex.quote(bases[0][1])}")
    there = said(root, "git", "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}^{{commit}}")
    shown = sorted(listed(root, base, there)) if there else []
    return Scope(root, git(root, "rev-parse", "HEAD").strip(), base, " and ".join(name for _, name in bases) + note, pictured(root, base), shown)


def git(root: Path, *args: str) -> str:
    """Returns:
        What git printed; raises Stuck where it fails, for what it says then may quote a file.
    """
    done = subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    if done.returncode:
        raise Stuck("git cannot read the change", f"git -C {shlex.quote(str(root))} status", done.stderr.decode(errors="replace"))
    return done.stdout.decode(errors="replace")


def changed(root: Path, base: str) -> list[str]:
    # Trip-wire: with rename detection a moved file lists only its new path.
    names = git(root, "diff", "--name-only", "-z", "--no-renames", "--ignore-submodules=none", base, "--")
    return sorted(set(filter(None, (names + git(root, "ls-files", "-z", "--others", "--exclude-standard")).split("\0"))))


def listed(root: Path, *against: str) -> dict[str, tuple[str, str]]:
    """Returns:
        Mode and blob id after the change of every file this git diff names, without the deleted ones.
    """
    words = git(root, "diff", "--raw", "-z", "--no-abbrev", "--no-renames", "--ignore-submodules=none", *against, "--").split("\0")
    rows = ((meta.split(), name) for meta, name in zip(words[::2], words[1::2], strict=False))
    return {name: (meta[1], meta[3]) for meta, name in rows if meta[3].strip("0")}


def spelled(name: str) -> bool:
    path = PurePosixPath(name)
    return UNSPELLED not in name and not path.is_absolute() and ".." not in path.parts


def scannable(root: Path, name: str) -> bool:
    source = root / name
    return (
        spelled(name) and not source.is_symlink() and source.is_file()
        and source.resolve().is_relative_to(root.resolve()) and os.access(source, os.R_OK)
    )


def on_disk(root: Path, name: str) -> str | None:
    """Returns:
        The blob id of the file as it lies on disk, None for what is no plain readable file.
    """
    try:
        return security.raw_blob(root / name) if scannable(root, name) else None
    except OSError:
        return None


def pictured(root: Path, base: str) -> str:
    """Returns:
        A digest that moves with HEAD, the index and every changed file.
    """
    files = [(name, on_disk(root, name)) for name in changed(root, base)]
    return security.digest(json.dumps([said(root, "git", "rev-parse", "HEAD"), listed(root, "--cached", base), files]))


def exported(root: Path, blobs: dict[str, str], folder: Path) -> tuple[list[str], set[str]]:
    """Returns:
        The names whose file on disk differs from its blob, those blobs written
        to folder, and the names no file here can have.
    """
    behind, failed = [name for name, blob in sorted(blobs.items()) if on_disk(root, name) != blob], set()
    for name in behind:
        try:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            with (folder / name).open("wb") as out:
                subprocess.run(["git", "cat-file", "blob", blobs[name]], cwd=root, stdout=out, stderr=subprocess.DEVNULL, check=True)
        except (OSError, subprocess.CalledProcessError):
            failed.add(name)
    return [name for name in behind if name not in failed], failed


def unreadable(root: Path, names: list[str]) -> set[str]:
    return {name for name in names if not scannable(root, name) and (os.path.lexists(root / name) or UNSPELLED in name)}


def versions(scope: Scope, work: Path) -> tuple[list[Version], set[str]]:
    """Returns:
        The working tree, then what HEAD and the index hold where the file on
        disk differs, written below work; and the changed names of no plain file.
    """
    root, there, seen = scope.root, changed(scope.root, scope.base), {}
    found, missed = [Version(root, None, there)], unreadable(root, there)
    for commit, against in ((scope.head, (scope.base, scope.head)), ("", ("--cached", scope.base))):
        entries = {name: entry for name, entry in listed(root, *against).items() if seen.get(name) != entry}
        seen |= entries
        plain = {name: blob for name, (mode, blob) in entries.items() if mode.startswith("100") and spelled(name)}
        folder = work / f"version{len(found)}"
        behind, failed = exported(root, plain, folder)
        missed |= entries.keys() - plain.keys() | failed
        found += [Version(folder, commit, behind)] if behind else []
    return found, missed
