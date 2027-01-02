"""The camera of a repository: its command, what it learns of this computer and whose work it shows."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import review_scope

FILE, COMMAND = ".design.json", "camera"
KEPT = ("PATH", "HOME", "LANG", "TMPDIR")
MADE = re.compile(
    r"commit(?: \([\w ]+\))?: .*|(?:am|cherry-pick|revert): (?!fast-forward$).*|(?:merge|pull)\b[^:]*: Merge made by .*"
    r"|(?:pull\b[^:(]*|rebase(?: -i)?) \((?:pick|reword|edit|squash|fixup|continue|merge)\): .*",
)


def commanded(text: str) -> list[str] | None:
    """Returns:
        The words of COMMAND in the text of FILE, None without them.

    Raises:
        ValueError: COMMAND is no list of words.
    """
    try:
        found = json.loads(text)
    except ValueError:
        return None
    if not isinstance(found, dict) or COMMAND not in found:
        return None
    command = found[COMMAND]
    if not isinstance(command, list) or not command or not all(isinstance(word, str) and word for word in command):
        raise ValueError(f'{FILE} must name its camera as {{"{COMMAND}": [the words of the command]}}')
    return command


def named(repo: Path, tree: str) -> list[str] | None:
    """Returns:
        The command the tree names in FILE as the browser test that takes its
        pictures, None when FILE is not there or names no COMMAND, as another
        tool may use such a file too.

    Raises:
        ValueError: this clone lacks FILE, or its COMMAND is no list of words.
    """
    done = review_scope.started(repo, ["show", f"{tree}:{FILE}"])
    if done.returncode:
        if review_scope.git(repo, "ls-tree", "--name-only", tree, "--", FILE).strip():
            raise ValueError(f"this clone lacks {FILE}: look at the change in a clone made without --filter")
        return None
    return commanded(done.stdout)


def surroundings() -> dict[str, str]:
    """Returns:
        The little a browser test needs of the environment.
    """
    return {name: os.environ[name] for name in KEPT if name in os.environ}


def trusted(repo: Path) -> list[str]:
    """Returns:
        The ref of the default branch of origin, or of the only remote under
        another name; empty without one.
    """
    names = review_scope.git(repo, "remote").split()
    name = review_scope.ORIGIN if review_scope.ORIGIN in names else names[0] if len(names) == 1 else None
    ref = review_scope.default_of(repo, name) if name else None
    return [ref] if ref else []


def made(repo: Path) -> set[str]:
    """Returns:
        The commits somebody made in this clone, as its reflogs tell; one that
        came by a fetch, a checkout or a fast-forward is none.
    """
    rows = (row.split("\0", 1) for row in review_scope.git(repo, "log", "--walk-reflogs", "--all", "--format=%H%x00%gs").split("\n") if row)
    return {sha for sha, told in rows if MADE.fullmatch(told)}


def foreign(repo: Path, head: str, *bases: str) -> str | None:
    """Args:
        head: the commit the change ends at.
        bases: others whose files a command is about to run; the one the
            review itself builds for a merge is of this clone.

    Returns:
        A commit up to them that trusted() does not hold and nobody wrote in
        this clone, None without one.
    """
    rows = [row.split("\0") for row in review_scope.git(repo, "log", "--format=%H%x00%ae%x00%ce", head, *bases, "--not", *trusted(repo)).split("\n") if row]
    own, built = made(repo) if rows else set(), review_scope.ROOT_IDENTITY["GIT_COMMITTER_EMAIL"]
    own |= {sha for sha, _, committer in rows if sha in bases and committer == built}
    return next((sha for sha, author, committer in rows if sha not in own or author != committer), None)
