#!/usr/bin/env python3
"""Args:
    --repo: a worktree of the repository.
    --json: print the leads as a JSON list.

Returns:
    One lead per file the staged change and an unmerged branch both changed
    since they parted. `conflict`: git cannot merge both versions of the
    file. `same file`: git can, or the branch renamed it, so read whether
    both still mean the same.
    Local and fetched branches with a commit in the last WINDOW_DAYS days
    count; the current branch and its pushed copies do not.
    The trial merge writes loose objects and moves no branch, index or file.
    Exit 0 without a lead, 3 with leads, 2 on a usage error, a git failure
    (git before 2.38 has no such merge), without a staged change or on a
    shallow clone, where branches lose the commit they parted at.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

NONE, USAGE, FOUND = 0, 2, 3
WINDOW_DAYS = 365
DAY = 86400
CONFLICT, SAME = "conflict", "same file"
FORMAT = "%(objectname) %(committerdate:unix) %(refname) %(symref)"
PREFIX = re.compile(r"^refs/(?:heads|remotes)/")
NOBODY = {f"GIT_{role}_{key}": "kvb-check-branch" for role in ("AUTHOR", "COMMITTER") for key in ("NAME", "EMAIL")}


class Refused(Exception):
    pass


class Lead(NamedTuple):
    kind: str
    path: str
    branch: str


def answered(repo: Path, codes: tuple[int, ...], *args: str) -> tuple[int, str]:
    """Args:
        codes: the exit codes of git that carry an answer.

    Returns:
        The exit code and stdout; Refused with git's reason on another code.
    """
    done = subprocess.run(["git", *args], cwd=repo, env={**os.environ, **NOBODY}, capture_output=True, check=False)
    if done.returncode not in codes:
        raise Refused(f"git {args[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.returncode, done.stdout.decode("utf-8", "surrogateescape")


def git(repo: Path, *args: str) -> str:
    return answered(repo, (0,), *args)[1]


def names(text: str) -> set[str]:
    return set(filter(None, text.split("\0")))


def branches(repo: Path) -> dict[str, str]:
    """Returns:
        The tip of every branch to compare to its short name; branches with
        the same tip count once.
    """
    current = git(repo, "branch", "--show-current").strip()
    own = re.compile(rf"refs/(?:heads|remotes/[^/]+)/{re.escape(current)}")
    oldest = time.time() - WINDOW_DAYS * DAY
    found: dict[str, str] = {}
    for line in git(repo, "for-each-ref", "--no-merged=HEAD", f"--format={FORMAT}", "refs/heads", "refs/remotes").splitlines():
        tip, stamp, name, alias = line.split(" ")
        if not alias and not own.fullmatch(name) and int(stamp) >= oldest:
            found.setdefault(tip, PREFIX.sub("", name))
    return found


def collided(repo: Path, mine: str, theirs: str) -> set[str]:
    """Returns:
        The paths git leaves in conflict when it merges both commits.
    """
    _, text = answered(repo, (0, 1), "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", mine, theirs)
    return names(text.partition("\0")[2])


def leads(repo: Path) -> list[Lead]:
    root = Path(git(repo, "rev-parse", "--show-toplevel").rstrip("\n"))
    if git(root, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise Refused("this clone is shallow, older commits are missing: git fetch --unshallow")
    changed = names(git(root, "diff", "--cached", "--name-only", "--no-renames", "-z"))
    if not changed:
        raise Refused("nothing staged")
    snapshot = git(root, "commit-tree", git(root, "write-tree").strip(), "-p", "HEAD", "-m", "staged").strip()
    found = []
    for tip, name in branches(root).items():
        unrelated, base = answered(root, (0, 1), "merge-base", "HEAD", tip)
        if unrelated:
            continue
        shared = changed & names(git(root, "diff", "--name-only", "--no-renames", "-z", base.strip(), tip))
        clash = collided(root, snapshot, tip) if shared else set()
        found += [Lead(CONFLICT if path in clash else SAME, path, name) for path in shared]
    return sorted(found)


def shown(lead: Lead) -> str:
    text = f"{lead.path}: {lead.kind} on {lead.branch}"
    return "".join(char if char.isprintable() else "?" for char in text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        found = leads(args.repo)
    except (Refused, OSError) as error:
        print(f"branch: {error}", file=sys.stderr)
        return USAGE
    if args.json:
        print(json.dumps([lead._asdict() for lead in found]))
    else:
        print("\n".join([*map(shown, found), f"{len(found)} place(s) to read; a lead is no finding"]))
    return FOUND if found else NONE


if __name__ == "__main__":
    sys.exit(main())
