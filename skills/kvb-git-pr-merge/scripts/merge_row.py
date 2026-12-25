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
SHELLS = ("bash", "sh", "zsh", "dash", "ksh", "eval", "$SHELL", "su", "flock", "script", "parallel", "watch", "ssh")
TEXTS = (*SHELLS, "env")
INNER = ("$(", "`")
QUOTING = str.maketrans("", "", "\"'\\$")
EXPANDED = re.compile(r"[$`{}*?\[]")
MENTION = re.compile(r"(?<![\w.-])(?<!\.config/)gh(?![\w./-])")
REDIRECTED = re.compile(r"(?<=\s)\d(?=[<>])")
API = re.compile(r"/merges?(?=$|[?#])|mergePullRequest|mergeBranch|enqueuePullRequest|enablePullRequestAutoMerge")
ROW_FLAG = re.compile(r"--co(m|mm|mma|mman|mmand)?")
SOMEWHERE_ELSE = re.compile(r"\$(\w+|\{[^}]*\}|\(.*\))?|`.*`|", re.DOTALL)
ASSIGNED = re.compile(r"\w+=")
SWITCHES = (("--admin",), ("--disable-auto",), ("--delete-branch", "-d"), ("--merge", "-m"), ("--rebase", "-r"), ("--squash", "-s"))
TEXT_FLAGS = ("--subject", "--body", "--title", "--message", "--notes", "-t", "-b", "-m", "-n")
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
    if rest and (EXPANDED.search(rest[0]) or (rest[0].startswith("-") and len(rest) > 1)):
        raise ValueError(f"nobody can tell what gh pr {rest[0]} does; write the call out")
    return merge_at(rest[1:], place.repo) if rest[:1] == ["merge"] else None


def bare(command: str) -> str:
    """Returns:
        The text without the marks that split a name in two; a written line
        end separates words.
    """
    return re.sub(r"\\[nrt]", " ", command).translate(QUOTING)


def mentions(command: str) -> int:
    """Returns:
        How often the text of a command that says merge names gh, in any
        program, order or quoting; 0 when it says no merge.
    """
    text = bare(command)
    return len(MENTION.findall(text)) if "merge" in text else 0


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
        if mentions(command):
            raise ValueError(f"a command that merges cannot be read: {error}") from error
        return []


def ending(word: str) -> bool:
    return bool(word) and set(word) <= set(ENDS)


def waiting(part: list[str]) -> bool:
    """Returns:
        Whether a shell is started without a command, so it reads its input.
    """
    return any(Path(word).name in SHELLS and all(after.startswith("-") for after in part[index + 1:]) for index, word in enumerate(part))


def inner(part: list[str]) -> list[str]:
    """Returns:
        The words that are commands themselves.
    """
    marks = (*INNER, " ") if any(Path(word).name in TEXTS for word in part) else INNER
    return [word for word in part if any(mark in word for mark in marks)]


def commands(command: str) -> Iterator[list[str]]:
    """Returns:
        The words of every simple command, also of the ones inside a text
        given to one of TEXTS or that a substitution holds; raises
        ValueError when a shell reads a merge from its input.
    """
    parts = [list(group) for ended, group in itertools.groupby(words_of(command), key=ending) if not ended]
    if any(map(waiting, parts)) and mentions(command):
        raise ValueError("a shell reads its commands from its input here; write the merge as a command of its own")
    for part in parts:
        yield part
        for word in inner(part):
            yield from commands(word)


def is_gh(word: str) -> bool:
    return MENTION.search(word) is not None and Path(word.rpartition("=")[2]).name == "gh"


def unclear(part: list[str], words: list[str]) -> bool:
    """Args:
        part: one simple command.
        words: what follows a gh in it.

    Returns:
        Whether xargs, the shell or a flag in front hides what gh does.
    """
    if "xargs" in part and (not words or (words[0] == "pr" and not "".join(words[1:2])[:1].isalpha())):
        return True
    return bool(words) and (EXPANDED.search(words[0]) is not None or (words[0].startswith("-") and len(words) > 1))


def told(parts: list[list[str]]) -> int:
    """Returns:
        How often a title, a message or a body given to git or gh talks of gh.
    """
    return sum(len(MENTION.findall(after)) for part in parts if "git" in part or any(map(is_gh, part)) for flag, after in itertools.pairwise(part) if flag in TEXT_FLAGS)


def refuse_unread(command: str, parts: list[list[str]]) -> None:
    """Args:
        parts: commands() of the command.

    Raises:
        ValueError: the command may merge where no gate reads it, as it
            names gh more often than its words call it.
    """
    if any(any("api.github.com" in word for word in part) and any(map(API.search, part)) for part in parts):
        raise ValueError("nobody can gate a merge through the address of GitHub's API; use gh pr merge")
    calls = [(part, part[index + 1:]) for part in parts for index, word in enumerate(part) if is_gh(word)]
    if any(itertools.starmap(unclear, calls)):
        raise ValueError("what follows gh is known only once the row runs; write the call out")
    if mentions(command) > len(calls) + told(parts):
        raise ValueError("the merge gate cannot read every gh call of this row; write each as a command of its own, and a long text into a file")


def calls_of_gh(part: list[str]) -> list[list[str]]:
    """Returns:
        What follows each gh of one simple command; whatever stands before
        pr, in a variable or in a substitution counts as gh.
    """
    after = [part[index + 1:] for index, word in enumerate(part) if is_gh(word) or part[index + 1:index + 2] == ["pr"] or (word and SOMEWHERE_ELSE.fullmatch(word))]
    return [part, *after] if part[:1] == ["pr"] else after


def targets(command: str) -> list[Merge]:
    """Returns:
        Every merge of a pull request in command; raises ValueError when one
        cannot be read or does not name its repository.
    """
    parts = list(commands(command))
    refuse_unread(command, parts)
    found = [merge_of(words) for part in parts for words in calls_of_gh(part)]
    return [merge for merge in found if merge is not None]


def suspicious(command: str) -> bool:
    """Returns:
        Whether the command adds an operator row that may merge.
    """
    text = bare(command)
    return "operator.py" in text and ("merge" in text or MENTION.search(text) is not None)


def row_of(part: list[str]) -> Iterator[str]:
    """Returns:
        What stands behind the command flag of an `add`, whatever stands for
        operator.py.
    """
    start = part.index("add") if "add" in part else len(part)
    for word, after in itertools.pairwise([*part[start:], ""]):
        flag, joined, value = word.partition("=")
        if ROW_FLAG.fullmatch(flag):
            yield value if joined else after


def merge_rows(command: str) -> list[str]:
    """Returns:
        The command of every row that command adds; raises ValueError when it
        stands somewhere else, or when it holds a variable while another one
        keeps a call of gh.
    """
    parts = list(commands(command))
    rows = [row for part in parts for row in row_of(part)]
    aside = any(ASSIGNED.match(word) and MENTION.search(word) for part in parts for word in part)
    if any(SOMEWHERE_ELSE.fullmatch(row) or (aside and "$" in row) for row in rows):
        raise ValueError("the command of the row stands in a variable or another file; write it out, so the merge gate can read it")
    return rows
