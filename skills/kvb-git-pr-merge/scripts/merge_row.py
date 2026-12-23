"""Which pull requests an operator row merges; what a script file merges stays unread."""

from __future__ import annotations

import argparse
import itertools
import re
import shlex
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

PINNED = "--match-head-commit"
PR_URL = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)")
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
ENDS = "();<>|&`"
SHELLS = ("bash", "sh", "zsh", "dash", "ksh", "eval", "$SHELL", "su", "flock", "script")
INNER = ("$(", "`")
REDIRECTED = re.compile(r"(?<=\s)\d(?=[<>])")
MERGING = re.compile(r"\bgh\b.*\bmerge", re.DOTALL)
API = re.compile(r"/merges?$|mergePullRequest|enablePullRequestAutoMerge")
ROW_FLAG = re.compile(r"--co(m|mm|mma|mman|mmand)?")
SOMEWHERE_ELSE = re.compile(r"\$(\w+|\{[^}]*\}|\(.*\))?|`.*`|", re.DOTALL)
SWITCHES = (("--admin",), ("--auto",), ("--disable-auto",), ("--delete-branch", "-d"), ("--merge", "-m"), ("--rebase", "-r"), ("--squash", "-s"))
VALUES = (("--body", "-b"), ("--body-file", "-F"), ("--subject", "-t"), ("--author-email", "-A"))


class Merge(NamedTuple):
    """One `gh pr merge`; pinned is the commit it is bound to, empty for none."""

    repo: str
    number: int
    pinned: str


class Reader(argparse.ArgumentParser):
    """Reads words as gh does and raises ValueError where argparse would end the program."""

    def error(self, message: str) -> None:
        raise ValueError(f"a merge row must be readable word by word: {message}")


def reader(*names: str) -> Reader:
    found = Reader(add_help=False, allow_abbrev=False)
    for name in names:
        found.add_argument(name)
    return found


def merge_reader() -> Reader:
    found = reader("pull", PINNED)
    for names in SWITCHES:
        found.add_argument(*names, action="store_true")
    for names in VALUES:
        found.add_argument(*names)
    return found


def merge_at(words: list[str], place: str | None) -> Merge:
    """Args:
        words: what follows one `gh pr merge`.
        place: the repository a --repo of the same command names.
    """
    asked = merge_reader().parse_args(words)
    url = PR_URL.fullmatch(asked.pull)
    repo, number = (url[1], url[2]) if url else (place, asked.pull)
    if repo is None or not number.isdigit() or not REPO.fullmatch(repo):
        raise ValueError("a merge row names its pull request as a URL or as <number> --repo <owner/repo>")
    pinned = vars(asked)[PINNED.strip("-").replace("-", "_")]
    return Merge(repo, int(number), pinned if pinned else "")


def merge_of(words: list[str]) -> Merge | None:
    """Args:
        words: what follows one `gh`.
    """
    if words[:1] == ["api"] and any(API.search(word) for word in words):
        raise ValueError("nobody can gate a merge through gh api; use gh pr merge")
    if words[:1] != ["pr"]:
        return None
    outer = reader()
    outer.add_argument("--repo", "-R")
    place, rest = outer.parse_known_args(words[1:])
    return merge_at(rest[1:], place.repo) if rest[:1] == ["merge"] else None


def words_of(command: str) -> list[str]:
    """Returns:
        The words of the command, a run of ENDS as a word of its own; none
        when no shell can read it and it merges nothing.
    """
    lexer = shlex.shlex(REDIRECTED.sub("", command), posix=True, punctuation_chars=ENDS)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        return list(lexer)
    except ValueError as error:
        if MERGING.search(command):
            raise ValueError(f"a command that merges cannot be read: {error}") from error
        return []


def ending(word: str) -> bool:
    return bool(word) and set(word) <= set(ENDS)


def shell(part: list[str]) -> bool:
    return any(Path(word).name in SHELLS for word in part)


def waiting(part: list[str]) -> bool:
    """Returns:
        Whether a shell is started without a command, so it reads its input.
    """
    return shell(part) and all(word.startswith("-") for word in part[1:])


def inner(part: list[str]) -> list[str]:
    """Returns:
        The words that are commands themselves.
    """
    return [word for word in part if any(mark in word for mark in (*INNER, *([" "] if shell(part) else [])))]


def commands(command: str) -> Iterator[list[str]]:
    """Returns:
        The words of every simple command, also of the ones inside a text
        given to one of SHELLS or that a substitution holds; raises
        ValueError when a shell reads a merge from its input.
    """
    parts = [list(group) for ended, group in itertools.groupby(words_of(command), key=ending) if not ended]
    if any(map(waiting, parts)) and MERGING.search(command):
        raise ValueError("a shell reads its commands from its input here; write the merge as a command of its own")
    for part in parts:
        yield part
        for word in inner(part):
            yield from commands(word)


def targets(command: str) -> list[Merge]:
    """Returns:
        Every merge of a pull request in command; raises ValueError when one
        cannot be read or does not name its repository.
    """
    parts = list(commands(command))
    if any("api.github.com" in word and API.search(word) for part in parts for word in part):
        raise ValueError("nobody can gate a merge through the address of GitHub's API; use gh pr merge")
    found = [merge_of(part[index + 1:]) for part in parts for index, word in enumerate(part) if Path(word).name == "gh"]
    return [merge for merge in found if merge is not None]


def merge_rows(command: str) -> list[str]:
    """Returns:
        The command of every row an `add` in command brings, whatever stands
        for operator.py; raises ValueError when it stands somewhere else.
    """
    rows = []
    for part in commands(command):
        start = part.index("add") if "add" in part else len(part)
        for word, after in itertools.pairwise([*part[start:], ""]):
            flag, joined, value = word.partition("=")
            if ROW_FLAG.fullmatch(flag):
                rows.append(value if joined else after)
    if any(SOMEWHERE_ELSE.fullmatch(row) for row in rows):
        raise ValueError("the command of the row stands in a variable or another file; write it out, so the merge gate can read it")
    return rows
