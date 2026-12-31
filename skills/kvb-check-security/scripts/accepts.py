"""Which reviewed false positives count for a finding: those of the same repository, rule and line."""

from __future__ import annotations

import functools
import json
import re
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

Row = tuple[str, str, str, str | None]
ORIGIN = "origin"
URL = re.compile(r"^(?:\w+://(?:[^@/]*@)?(?P<host>[^/:]+)(?::\d+)?|(?:[^@/:]*@)?(?P<short>[^/:]+):(?!//))/*(?P<path>[^/].*)$")


def git(root: Path, *words: str) -> str:
    """Returns:
        What git prints, "" when it fails.
    """
    done = subprocess.run(["git", *words], cwd=root, capture_output=True, text=True, check=False)
    return done.stdout.strip() if done.returncode == 0 else ""


def address(url: str) -> str:
    """Returns:
        host/path of the URL of a remote, the same for ssh and https, "" for
        a path on this host.
    """
    match = URL.match(url)
    return "" if match is None else f"{match['host'] or match['short']}/{match['path']}".rstrip("/").removesuffix(".git").lower()


@functools.cache
def names(root: Path) -> tuple[str, ...]:
    """Returns:
        What the repository of a folder is known by, the most lasting name
        first: the address of its remote, or what the clone on this host it
        came from is known by, then its git folder, which all its worktrees
        share; none outside of a repository.
    """
    folder, found, seen = root, [], []
    while folder.is_dir() and folder not in seen:
        seen.append(folder)
        own = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")
        remotes = git(folder, "remote").split() if own else []
        found = [own, *found] if own else found
        if not remotes or (ORIGIN not in remotes and len(remotes) > 1):
            break
        url = git(folder, "remote", "get-url", ORIGIN if ORIGIN in remotes else remotes[0])
        if address(url):
            return (address(url), *found)
        folder = (folder / url.removeprefix("file://")).resolve()
    return tuple(found)


def counts(row: dict, own: tuple[str, ...]) -> bool:
    """Args:
        own: names() of the repository that is scanned.

    Returns:
        Whether the row was accepted in that repository. A row from before
        2026-12-28 names only the folder it was accepted in: that counts for
        every worktree of its repository, and once the folder is gone by the
        address in its path, as pkgmgr keeps clones and worktrees below
        <host>/<owner>/<name>. So does a newer one once its repository has
        another address. A row without a repository counts nowhere.
    """
    if row.get("repository") in own:
        return True
    folder = row.get("repo")
    if not isinstance(folder, str) or not folder.startswith("/"):
        return False
    if names(Path(folder)):
        return not set(own).isdisjoint(names(Path(folder)))
    return any(f"/{name}/" in f"{folder.lower()}/" for name in own if not name.startswith("/"))


def rows(listings: Iterable[Path], wanted: Callable[[dict], bool]) -> Iterator[Row]:
    """Args:
        listings: the lists of accepted findings.
        wanted: says of a row whether it counts.

    Returns:
        Rule, path, sha1 and context of every row that counts; ValueError for
        one that is no JSON row with the first three.
    """
    for listing in filter(Path.is_file, listings):
        for number, line in enumerate(listing.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                entry = (row["rule"], row["path"], row["sha1"], row.get("context"))
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                raise ValueError(f"{listing}:{number}: want a JSON row with rule, path and sha1") from error
            if wanted(row):
                yield entry


def shares(findings: list[dict]) -> Counter:
    """Returns:
        How many findings have the same rule, path and text.
    """
    return Counter((f["rule"], f["path"], f["sha1"]) for f in findings)


def covered(finding: dict, reviewed: set[Row], shared: Counter, moved: dict[str, str]) -> bool:
    """Args:
        shared: shares() of every finding of the scan.
        moved: the new path of an exact rename mapped to its old path; a row
            on the old path covers the new one.
    """
    key = (finding["rule"], finding["path"], finding["sha1"])
    paths = {key[1], moved[key[1]]} if key[1] in moved else {key[1]}
    return any(
        (key[0], path, key[2], finding["context"]) in reviewed or (shared[key] == 1 and (key[0], path, key[2], None) in reviewed)
        for path in paths
    )


def carries(passed: list[dict], reviewed: set[Row], shared: Counter, moved: dict[str, str]) -> list[str]:
    """Returns:
        each rename of moved, as `<old> -> <new>`, whose old path's row alone
        covers a finding of passed.
    """
    return sorted({f"{moved[f['path']]} -> {f['path']}" for f in passed if not covered(f, reviewed, shared, {})})
