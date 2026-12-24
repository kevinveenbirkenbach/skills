"""What a shell command pushes, read out of its words."""

from __future__ import annotations

import itertools
import re
import shlex
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import review_scope
import review_tiers

ENDS = ";&|()`\n"
CUT = re.compile(r"[ \t\r;&|()`\n]")
UNMARKED = str.maketrans("", "", "'\"\\")
VARIABLE = re.compile(r"(\$(\w+|\{[^}]*\}|[@*])?)+")
SHELL_TEXT = re.compile(r"-[a-z]*c|eval")
BLANKS = " \t\r"
UNREAD = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*"|\\\n|\\.|(?<![^\s;&|()`])\#[^\n]*|&?\d*[<>]+""", re.DOTALL)
FUSED = re.compile(r"\d*[<>]&[\d-]+|&(?=>)")
PUSH_TOOLS = ("gipsn", "git-sign-push")
APPROVAL = "approval.py"
PUSH_WORDS = ("push", "gipsn")
QUOTES = "'\""
REDIRECTED = re.compile(r"(\d*[<>]+)(.*)", re.DOTALL)
EVERYTHING = ("--all", "--branches", "--mirror")
NOTHING = ("--delete", "-d")
CURRENT = ("HEAD", "@")


def ended(word: str) -> bool:
    """Returns:
        Whether the word is a run of the marks that end a simple command.
    """
    return bool(word) and set(word) <= set(ENDS)


def spaced(found: re.Match) -> str:
    """Returns:
        The piece as it is, a redirection as the start of a word, nothing for
        a comment or an escaped line end.
    """
    piece = found[0]
    if piece.startswith(("#", "\\\n")):
        return ""
    return piece if piece.strip("&0123456789<>") else f" {piece}"


def shell_words(command: str) -> list[str]:
    """Returns:
        The words of the command as the shell splits them, a run of ENDS as a
        word of its own, a comment and an escaped line end left out;
        ValueError for a command nobody can read.
    """
    lexer = shlex.shlex(FUSED.sub(" ", UNREAD.sub(spaced, command)), posix=True, punctuation_chars=ENDS)
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = BLANKS, True, ""
    return list(lexer)


def folded(words: Iterable[str]) -> Iterator[list[str]]:
    """Returns:
        Every simple command of the words, one inside brackets or `...` in
        front of the one it stands in, which goes on behind it.
    """
    levels: list[list[str]] = [[]]
    opened = [""]
    for word in words:
        if not ended(word):
            levels[-1].append(word)
            continue
        for mark in word:
            if mark == "(" or (mark == "`" and opened[-1] != "`"):
                levels.append([])
                opened.append(mark)
            elif mark in ")`" and len(levels) > 1:
                opened.pop()
                yield levels.pop()
            else:
                yield levels[-1]
                levels[-1] = []
    yield from levels


def simple(command: str) -> Iterator[list[str]]:
    """Returns:
        The words of every simple command, also of each one in a quoted text;
        ValueError for a command nobody can read.
    """
    for part in folded(shell_words(command)):
        yield part
        for text in filter(CUT.search, part):
            try:
                yield from list(simple(text))
            except ValueError:
                yield from simple(text.translate(UNMARKED))


def hidden(command: str) -> bool:
    """Returns:
        Whether a program of the command, the step of git or approval.py, or
        the text given to a shell is nothing but a variable or what $(...)
        prints.
    """
    pairs = (pair for part in folded(shell_words(command)) for pair in itertools.pairwise(["eval", *part]))
    return any(VARIABLE.fullmatch(word) for before, word in pairs if SHELL_TEXT.fullmatch(before) or Path(before).name in ("git", APPROVAL))


def options(tokens: list[str], flags: tuple[str, ...]) -> dict[str, str]:
    """Args:
        tokens: the shell words after `operator.py add` or `approval.py push`.
        flags: the options to read.

    Returns:
        The last value of each of flags up to the end of the command, as
        `--flag value` or `--flag=value`.
    """
    found = {}
    for position, item in enumerate(tokens):
        if ended(item):
            break
        name, joined, value = item.partition("=")
        if joined and name in flags:
            found[name] = value
        elif item in flags and position + 1 < len(tokens):
            found[item] = tokens[position + 1]
    return found


def approval_steps(words: list[str]) -> list[tuple[int, str]]:
    """Returns:
        (position, step) of each approval.py step the words run: the word
        after one whose name is APPROVAL.
    """
    return [(position, words[position + 1]) for position, word in enumerate(words[:-1]) if word == APPROVAL]


def of_git(before: list[str]) -> bool:
    """Returns:
        Whether a push behind these words is one of git, or of a program in a
        variable, and not of approval.py.
    """
    return any(name == "git" or VARIABLE.fullmatch(name) for name in before) and before[-1] != APPROVAL


def of_approval(before: list[str]) -> bool:
    return before[-1:] == [APPROVAL]


def behind_push(command: str, meant: Callable[[list[str]], bool]) -> list[list[str]]:
    """Args:
        meant: tells from the names of the words in front whose push it is.

    Returns:
        What follows each such push in its simple command, kept() of it;
        ValueError for a command nobody can read.
    """
    return [list(kept(part[at + 1 :])) for part in simple(command) for at, word in enumerate(part) if word == "push" and meant([Path(name).name for name in part[:at]])]


def git_pushes(command: str) -> list[list[str]]:
    return behind_push(command, of_git)


def approval_pushes(command: str) -> list[list[str]]:
    """Returns:
        Per approval.py push the command runs the words after it, none for a
        command nobody can read.
    """
    try:
        return behind_push(command, of_approval)
    except ValueError:
        return []


def pushes(command: str) -> bool:
    """Returns:
        Whether the command pushes or hides what it runs in a variable.
    """
    try:
        tools = any(Path(word).name in PUSH_TOOLS for part in simple(command) for word in part)
        return tools or hidden(command) or bool(git_pushes(command)) or bool(approval_pushes(command))
    except ValueError:
        return any(word in command for word in PUSH_WORDS)


def pushed_value(command: str, flag: str) -> str | None:
    """Returns:
        The value of flag of the first approval.py push the command runs;
        None for a command without one.
    """
    found = approval_pushes(command)
    return options(found[0], (flag,)).get(flag) if found else None


def pushed_tree(command: str) -> str | None:
    """Returns:
        The tree the push names, which its stamp must cover; ValueError for a
        command with a second approval.py push, as that sends another tree.
    """
    if len(approval_pushes(command)) > 1:
        raise ValueError("a row runs approval.py push once, as one stamp covers one tree; add a row for each push")
    return pushed_value(command, "--tree")


def kept(words: list[str]) -> Iterator[str]:
    """Returns:
        The words without the redirections and the files they name.
    """
    rest = iter(words)
    for word in rest:
        redirected = REDIRECTED.fullmatch(word)
        if redirected is None:
            yield word
        elif not redirected[2]:
            next(rest, None)


def place_of(given: list[str], usual: str, default: str | None) -> str:
    """Args:
        given: what follows one git push.
        usual: the occasion of a push of the checked out branch.

    Returns:
        The occasion of the destination it names, usual when it names none
        or the checked out branch by one of CURRENT.
    """
    rest = [part for word in given for part in (word.split("=", 1) if word.startswith("--") else [word])]
    refs = [word.lstrip("+") for word in rest if not word.startswith("-")][1:]
    if not refs and set(review_tiers.TAGS).isdisjoint(rest):
        return usual
    found = review_tiers.destination(rest, default)
    return usual if found == review_tiers.PUSH and not set(CURRENT).isdisjoint(refs) else found


def approved_place(given: list[str], usual: str, default: str | None) -> str:
    """Args:
        given: what follows one approval.py push.
        usual: the occasion when it names no branch.
    """
    branch = options(given, ("--branch",)).get("--branch")
    return usual if branch is None else review_tiers.destination(["", branch], default)


def occasion_of(command: str, branch: str | None, default: str | None) -> str:
    """Args:
        command: the push row's --command, empty for a `--check pushed:` row.
        branch: the checked out branch of the row's --dir.
        default: that repository's default branch.

    Returns:
        The highest occasion a push of the command needs a review for: its
        destination where it names one, else MERGE when the checked out
        branch is the default branch, else PUSH; ValueError for a command
        nobody can read.
    """
    usual = review_tiers.MERGE if branch and branch == default else review_tiers.PUSH
    places = [place_of(given, usual, default) for given in git_pushes(command)]
    places += [approved_place(given, usual, default) for given in approval_pushes(command)]
    return max(places, key=review_tiers.OCCASIONS.index, default=usual)


def named_remotes(command: str) -> list[str | None]:
    """Returns:
        The remote or address each git push of the command names, None for
        one that names none; ValueError for a command nobody can read.
    """
    return [next((word for word in rest if not word.startswith("-")), options(rest, ("--repo",)).get("--repo")) for rest in git_pushes(command)]


def refs_in(given: list[str]) -> list[str]:
    """Returns:
        The words of a git push behind the remote it names.
    """
    named = any(word.startswith("--repo=") for word in given)
    return [word for word in given if not word.startswith("-")][0 if named else 1 :]


def sent_by(rest: list[str]) -> list[str]:
    """Args:
        rest: what follows one git push.

    Returns:
        What it sends, by the names git knows it by: HEAD when it names
        nothing, the flag itself for one of EVERYTHING.
    """
    if not set(NOTHING).isdisjoint(rest):
        return []
    refs = refs_in(rest)
    sent = [ref.lstrip("+").partition(":")[0] for ref in refs] if refs else ["HEAD"]
    return [*filter(EVERYTHING.__contains__, rest), *filter(None, sent)]


def sources(command: str) -> list[str]:
    """Returns:
        What every git push of the command sends, as sent_by() names it;
        ValueError for a command nobody can read.
    """
    return [source for rest in git_pushes(command) for source in sent_by(rest)]


def pushed_to(repo: Path, command: str) -> list[str]:
    """Returns:
        The address of every push of the command: the --url of approval.py
        push and that of the remote each git push names, else of the
        branch's own one; the name itself for one the repository does not
        know, empty for a command nobody can read.
    """
    given = [url for url in [pushed_value(command, "--url")] if url is not None]
    try:
        named = named_remotes(command)
    except ValueError:
        return [""]
    return [*given, *(review_scope.push_url(repo, name) for name in (named if named or given else [None]))]
