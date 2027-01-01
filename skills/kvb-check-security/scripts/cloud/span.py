"""Output:
    What a cloud session changed: since which commit, and in which versions of
    the files.

    The range is every file changed since the common ancestor of HEAD and the
    base: the commit the order of this session names, else the base of an open
    pull request of the branch, asked with `gh api` and fetched; of several
    orders or pull requests each counts. In a repository without an origin the
    branch CLAUDE_CODE_BASE_REF names is the base. The output says which it is.

    The versions are the working tree, and what HEAD and the index hold where
    a file on disk differs from it: a fix nobody committed does not clean the
    commit, and a file kept off the disk is still part of it.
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

import order
import security

ASK_SECONDS = 120
REMOTE = re.compile(r"([^/:]+)/([^/]+?)(?:\.git)?/?$")
UNSPELLED = "\N{REPLACEMENT CHARACTER}"


class Stuck(Exception):
    """Args:
        reason, command: why there is no number and what helps, both public.
        detail: what the tools said, private.
    """

    def __init__(self, reason: str, command: str, detail: str) -> None:
        super().__init__(reason)
        self.told = {"reason": reason, "command": command, "detail": detail}


class Scope(NamedTuple):
    """Args:
        bases: the commit the work started from, one for each pull request.
        named: their branches in words, public.
        state: what pictured() returns.
        shown: the changed files HEAD holds, whose names the pull request shows anyway.
    """

    root: Path
    head: str
    bases: list[str]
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


def heard(root: Path, reason: str, helps: str, *argv: str) -> str:
    """Args:
        reason, helps: what Stuck says when the command fails or is missing.
    """
    try:
        done = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=ASK_SECONDS, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Stuck(reason, helps, str(error)) from None
    if done.returncode:
        raise Stuck(reason, helps, done.stderr.strip())
    return done.stdout.strip("\n")


def said(root: Path, *argv: str) -> str | None:
    """Returns:
        What the command printed, None when it fails or is missing.
    """
    try:
        return heard(root, "", "", *argv)
    except Stuck:
        return None


def pull_bases(root: Path, origin: str, branch: str) -> tuple[list[tuple[str, str]], str]:
    """Returns:
        Where to fetch the base of every open pull request of the branch from
        and its name, in origin's repository and in the one it was forked from,
        and a public note. A session often cannot read the second one: with a
        pull request in the first the note says so, without one it is Stuck.
    """
    place, note = REMOTE.search(origin), ""
    if not place or not branch:
        return [], note
    silent, bases = "GitHub did not say which pull request this branch has", []
    ask = ("gh", "api", f"repos/{place[1]}/{place[2]}", "--jq", ".full_name, .parent.full_name // empty")
    homes = heard(root, silent, shlex.join(ask), *ask)
    for number, home in enumerate(homes.split()):
        ask = ("gh", "api", f"repos/{home}/pulls?state=open&head={place[1]}:{quote(branch, safe='')}", "--jq", ".[].base | .repo.clone_url, .ref")
        try:
            # Exception: a branch name may hold wide spaces and dashes, so only a line end parts two answers.
            answer = heard(root, silent, shlex.join(ask), *ask)
        except Stuck:
            if not bases:
                raise
            answer, note = "", ", pull requests to the repository it was forked from unknown"
        if not answer.replace("\n", "").isprintable():
            raise Stuck("a base branch has a hidden character in its name", shlex.join(ask), "")
        words = answer.split("\n") if answer else []
        bases += [(url if number else "origin", name) for url, name in zip(words[::2], words[1::2], strict=True)]
    return bases, note


def tip(root: Path, where: str, name: str) -> str:
    """Args:
        where: the remote or address to fetch the branch from, "" for the local one.

    Returns:
        The commit the branch is at now.
    """
    ref, gone = f"refs/heads/{name}", "the base branch cannot be fetched"
    if not where:
        helps = f"git branch -- {shlex.quote(name)} <the commit your work started from>"
        return heard(root, "the base branch is missing here", helps, "git", "rev-parse", "--verify", f"{ref}^{{commit}}")
    asked, fetch = ("git", "ls-remote", "--", where, ref), ("git", "fetch", "--quiet", "--no-tags", "--", where, ref)
    # Exception: FETCH_HEAD is the last fetch of anybody in this working tree.
    rows = heard(root, gone, shlex.join(asked), *asked).split("\n")
    heard(root, gone, shlex.join(fetch), *fetch)
    found = next((row.partition("\t")[0] for row in rows if row.endswith(f"\t{ref}")), None)
    if found is None:
        raise Stuck(gone, shlex.join(fetch), "")
    return heard(root, gone, shlex.join(fetch), "git", "rev-parse", "--verify", f"{found}^{{commit}}")


def deepened(root: Path, where: str, name: str) -> str:
    """Returns:
        The command that brings a branch or commit with its whole history.
    """
    shallow = ["--unshallow"] * (said(root, "git", "rev-parse", "--is-shallow-repository") == "true")
    return shlex.join(["git", "fetch", *shallow, "--", where, name])


def begun(root: Path, base: str) -> str:
    """Args:
        base: the commit an order names.

    Returns:
        The commit the work left it at, older than base on a branch that
        never held it.
    """
    helps = deepened(root, "origin", base)
    if said(root, "git", "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}") is None:
        heard(root, "the base of the order cannot be fetched", helps, "git", "fetch", "--quiet", "--no-tags", "--", "origin", base)
    return heard(root, "the history back to the base of the order is missing here", helps, "git", "merge-base", "HEAD", base)


def trunk(root: Path) -> str:
    """Returns:
        The name of origin's default branch, as origin tells it now.
    """
    ask = ("git", "ls-remote", "--symref", "--", "origin", "HEAD")
    rows = heard(root, "origin names no default branch", shlex.join(ask), *ask).split("\n")
    found = next((row.removeprefix("ref: refs/heads/").partition("\t")[0] for row in rows if row.startswith("ref: refs/heads/")), None)
    if found is None:
        raise Stuck("origin names no default branch", shlex.join(ask), "")
    return found


def ancestor(root: Path, where: str, name: str) -> str:
    """Args:
        where: as in tip().
    """
    helps = deepened(root, where, name) if where else f"git branch --force -- {shlex.quote(name)} <the commit your work started from>"
    return heard(root, "the history back to the base branch is missing here", helps, "git", "merge-base", "HEAD", tip(root, where, name))


def ranged(root: Path) -> tuple[list[str], str]:
    """Returns:
        (the commits the work started from, what named them).
    """
    origin, branch = said(root, "git", "remote", "get-url", "origin"), git(root, "branch", "--show-current").strip()
    place = REMOTE.search(origin) if origin else None
    ordered = order.bases(f"{place[1]}/{place[2]}") if place else []
    if ordered:
        main = trunk(root)
        return list(dict.fromkeys([*(begun(root, base) for base in ordered), ancestor(root, "origin", main)])), f"of the order of this session and {main}"
    if origin is None:
        name, note = os.environ.get("CLAUDE_CODE_BASE_REF"), " from CLAUDE_CODE_BASE_REF, there is no origin"
        if name in (None, "", branch):
            raise Stuck("without an origin no pull request names a base", "scan with CLAUDE_CODE_BASE_REF=<the branch your work started from>", "")
        pulls = [("", name)]
    else:
        pulls, note = pull_bases(root, origin, branch)
        if not pulls:
            raise Stuck("no open pull request names a base", "open the draft pull request of this branch, under the name the branch has here, then scan again", "")
    return [ancestor(root, where, name) for where, name in pulls], " and ".join(name for _, name in pulls) + note


def scoped(root: Path) -> Scope:
    head, (bases, named) = git(root, "rev-parse", "HEAD").strip(), ranged(root)
    return Scope(root, head, bases, named, pictured(root, bases), sorted(listed(root, bases, head)))


def git(root: Path, *args: str) -> str:
    """Returns:
        What git printed; raises Stuck where it fails, for what it says then may quote a file.
    """
    done = subprocess.run(["git", *args], cwd=root, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    if done.returncode:
        raise Stuck("git cannot read the change", f"git -C {shlex.quote(str(root))} status", done.stderr.decode(errors="replace"))
    return done.stdout.decode(errors="replace")


def differing(root: Path, form: str, bases: list[str], *against: str) -> list[str]:
    """Args:
        form: --raw or --name-only.
        against: a commit, --cached for the index, nothing for the working tree.
    """
    # Exception: with rename detection a moved file lists only its new path.
    form = (form, "-z", "--no-abbrev", "--no-renames", "--ignore-submodules=none")
    return "".join(git(root, "diff", *form, base, *against, "--") for base in bases).split("\0")


def changed(root: Path, bases: list[str]) -> list[str]:
    untracked = git(root, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    return sorted(filter(None, {*differing(root, "--name-only", bases), *untracked}))


def listed(root: Path, bases: list[str], against: str) -> dict[str, tuple[str, str]]:
    """Args:
        against: a commit, or --cached for the index.

    Returns:
        Mode and blob id there of every file changed since a base, without the deleted ones.
    """
    words = differing(root, "--raw", bases, against)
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


def pictured(root: Path, bases: list[str]) -> str:
    """Returns:
        A digest that moves with HEAD, the index and every changed file.
    """
    files = [(name, on_disk(root, name)) for name in changed(root, bases)]
    return security.digest(json.dumps([said(root, "git", "rev-parse", "HEAD"), listed(root, bases, "--cached"), files]))


def plain(entries: dict[str, tuple[str, str]]) -> dict[str, str]:
    return {name: blob for name, (mode, blob) in entries.items() if mode.startswith("100") and spelled(name)}


def exported(root: Path, blobs: dict[str, str], folder: Path) -> tuple[list[str], set[str]]:
    """Returns:
        The names whose blobs now lie in folder, and the names no file here can have.
    """
    failed = set()
    for name, blob in blobs.items():
        try:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            with (folder / name).open("wb") as out:
                subprocess.run(["git", "cat-file", "blob", blob], cwd=root, stdout=out, stderr=subprocess.DEVNULL, check=True)
        except (OSError, subprocess.CalledProcessError):
            failed.add(name)
    return sorted(blobs.keys() - failed), failed


def unreadable(root: Path, names: list[str]) -> set[str]:
    return {name for name in names if not scannable(root, name) and (os.path.lexists(root / name) or UNSPELLED in name)}


def versions(scope: Scope, work: Path) -> tuple[list[Version], set[str]]:
    """Returns:
        The working tree, then what HEAD and the index hold where no file of it
        is the same, written below work; and the changed names of no plain file.
    """
    root, there, seen = scope.root, changed(scope.root, scope.bases), {}
    found, missed = [Version(root, None, there)], unreadable(root, there)
    for commit, against in ((scope.head, scope.head), ("", "--cached")):
        entries = {name: entry for name, entry in listed(root, scope.bases, against).items() if seen.get(name) != entry}
        seen |= entries
        blobs, folder = plain(entries), work / f"version{len(found)}"
        behind, failed = exported(root, {name: blob for name, blob in blobs.items() if name not in there or on_disk(root, name) != blob}, folder)
        missed |= entries.keys() - blobs.keys() | failed
        found += [Version(folder, commit, behind)] if behind else []
    return found, missed
