"""Returns:
    steps_of(): the simple commands a row runs on this machine, each with the
    folder it starts in and whether what it lacks may still come
    (requirement 455).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from types import ModuleType
from typing import NamedTuple

SHELL_WORDS = frozenset({
    ".", ":", "[", "[[", "]]", "{", "}", "!", "alias", "bg", "bind", "break", "builtin", "caller", "case", "cd", "command",
    "compgen", "complete", "compopt", "continue", "coproc", "declare", "dirs", "disown", "do", "done", "echo", "elif", "else",
    "enable", "esac", "eval", "exec", "exit", "export", "false", "fc", "fg", "fi", "for", "function", "getopts", "hash", "help",
    "history", "if", "in", "jobs", "kill", "let", "local", "logout", "mapfile", "popd", "printf", "pushd", "pwd", "read",
    "readarray", "readonly", "return", "select", "set", "shift", "shopt", "source", "suspend", "test", "then", "time", "times",
    "trap", "true", "type", "typeset", "ulimit", "umask", "unalias", "unset", "until", "wait", "while",
})
QUIET = frozenset({":", "cat", "cd", "chmod", "echo", "export", "printf", "pwd", "set", "sleep", "true", "umask"})
MADE = "kvb-made:"
MOVERS = re.compile(r"-C.*|-D.*|-i|--login|--chdir(?:=.*)?|--directory(?:=.*)?")
CHOICE = re.compile(r"\|\||(?:^|[\s;&|(])(?:if|while|until|case|!)\s")
WANDERS = re.compile(r"[(){}]|\|\||(?<![&>])&(?![&>])|(?:^|[\s;&|])(?:pushd|popd|if|for|while|until|case)\s")
ESCAPED = re.compile(r"\\.")
PLAIN = re.compile(r"(?!-)[\w.+/~:@%,=-]+")
DEFINED = re.compile(r"(?:^|[\s;&|(])(?:function\s+)?([\w.-]+)\s*\(\s*\)")
PATH_CHANGED = re.compile(r"(?:^|[\s;&|(])PATH=|(?:^|[\n;&|({]|\b(?:then|do|else)\s)\s*(?:source|\.)\s")
UNREADABLE = re.compile(r"(?:^|[\s;&|(])case\s|\w\+?=\(|\[\[(?:(?!\]\]).)*[&|()<>]|\(\(")
WRITTEN = r"""(?<!<)(?:(?<=\s)\d+|&)?>>?(?:\||&(?![\d-]))?\s*(?P<file>(?:'[^']*'|"[^"]*"|[^\s;&|<>()"'])+)"""
GIVEN = re.compile(r"""\s*(?P<name>[A-Za-z_]\w*)=(?P<quote>["']?)(?P<value>(?!-)[\w./+-]+)(?P=quote)\s*;\s*(?P<around>"?)\$(?:(?P=name)|\{(?P=name)\})(?P=around)(?=[\s;]|$)""")
READ_IN = re.compile(r"(?<![<>\d&])<(?![<&(])\s*([^\s;&|<>()]+)")


class Line(NamedTuple):
    """Args:
        text: what a shell of this machine reads.
        folder: the folder it starts in, None when only the shell knows it.
        before: the words of the steps in front of it, a file one of them
            writes as MADE<file>.
        sure: whether it runs in any case, as nothing in front of it may
            change what it finds.
        known: the names given a meaning so far, None once the row changes
            where names are looked up.
    """

    text: str
    folder: str | None
    before: tuple[list[str], ...]
    sure: bool
    known: frozenset[str] | None


class Step(NamedTuple):
    """Args:
        folder: the folder a simple command starts in, None when only the
            shell knows it.
        words: its words.
        run: its words from the program on.
        made: the words earlier steps name, among them what they may make.
        sure: as in Line; what an unsure step lacks is no reason to refuse.
        followed: as sure, but steps of git may stand in front, as
            serverstate.py follows what they do.
        known: as in Line.
    """

    folder: str | None
    words: list[str]
    run: list[str]
    made: frozenset[str]
    sure: bool
    followed: bool
    known: frozenset[str] | None


def placed(folder: str | None, word: str) -> str | None:
    """Returns:
        The absolute path of a plain word, None when only the shell knows it.
    """
    path = os.path.expanduser(word)
    if not PLAIN.fullmatch(word) or not (os.path.isabs(path) or folder):
        return None
    return os.path.normpath(path if os.path.isabs(path) else os.path.join(folder, path))


def spelled(command: str) -> str:
    """Returns:
        The command with its plain program in place of the name it gives it, as
        in `tool=/usr/bin/env; $tool true`, so whatever reads the row sees what
        runs; unchanged for any other one and when the name is used again.
    """
    found = GIVEN.match(command)
    if not found or re.search(rf"\b{found['name']}\b", command[found.end():]):
        return command
    return command[: found.start("around")] + found["value"] + command[found.end():]


def plain_of(text: str, watch: ModuleType) -> tuple[str, list[str]]:
    """Returns:
        The text without comments, each heredoc and command substitution as
        one word, and the code of the substitutions.
    """
    marked, _ = watch.marked_heredocs(text)
    return watch.substituted(watch.uncommented(marked))


def shown_of(plain: str, watch: ModuleType) -> str:
    """Args:
        plain: plain_of() a text.

    Returns:
        It with its quoted parts and escaped characters blanked.
    """
    return ESCAPED.sub("  ", watch.QUOTED.sub("''", plain))


def names_known(line: Line, shown: str) -> frozenset[str] | None:
    if line.known is None or PATH_CHANGED.search(shown) or UNREADABLE.search(shown):
        return None
    return line.known.union(DEFINED.findall(shown))


def quiet(words: list[str], watch: ModuleType) -> bool:
    """Returns:
        Whether a step makes nothing and decides nothing, so a later step runs
        and finds what stands there now.
    """
    if any(word.startswith(MADE) or watch.PLACEHOLDER in word for word in words):
        return False
    run = watch.program(words)
    return run[0] in QUIET if run else all(watch.ASSIGNMENT.fullmatch(word) for word in words)


def marked(plain: str, watch: ModuleType) -> str:
    """Args:
        plain: plain_of() a text.

    Returns:
        It with each file it writes as the word MADE<file>, and without what
        it writes to a device; what stands in quotes stays as it is.
    """

    def written(match: re.Match[str]) -> str:
        if match["file"] is None:
            return match[0]
        return " " if match["file"].startswith("/dev/") else f" {MADE}{match['file']} "

    return re.sub(rf"{watch.QUOTED.pattern}|{ESCAPED.pattern}|{WRITTEN}", written, plain)


def named_in(before: tuple[list[str], ...]) -> frozenset[str]:
    return frozenset(word.removeprefix(MADE) for words in before for at, word in enumerate(words) if at or word.startswith(MADE))


def left_in(step: Step, shown: str) -> str | None:
    """Returns:
        The folder the next step of the line starts in, None when only the
        shell knows it.
    """
    if step.run[:1] != ["cd"]:
        return None if WANDERS.search(shown) and "cd" in shown.split() else step.folder
    if WANDERS.search(shown):
        return None
    return placed(step.folder, step.run[1]) if step.run[1:] else os.path.expanduser("~")


def step_of(found: list[str], line: Line, watch: ModuleType) -> Step:
    """Args:
        found: the words of a simple command, each file it writes as
            MADE<file> among them.
        line: its row up to this command.
    """
    words = [word for word in found if not word.startswith(MADE)]
    run = watch.program(words)
    moved = any(MOVERS.fullmatch(word) for word in words[: len(words) - len(run)])
    loud = [other for other in line.before if not quiet(other, watch)]
    followed = line.sure and all(watch.program(other)[:1] == ["git"] for other in loud)
    return Step(None if moved else line.folder, words, run, named_in(line.before), line.sure and not loud, followed, line.known)


def steps_of(line: Line, watch: ModuleType) -> Iterator[Step]:
    """Yields:
        One Step per simple command this machine runs, in their order, those
        of command substitutions last. Behind pins.py run and in code_of() a
        step, the steps start as that step does, so its own words are not
        taken for what an earlier step made. What another program starts,
        such as docker, ssh or flock, is not among them.

    Raises:
        ValueError: on an unbalanced quote.
    """
    plain, codes = plain_of(line.text, watch)
    shown = shown_of(plain, watch)
    line = line._replace(sure=line.sure and CHOICE.search(shown) is None, known=names_known(line, shown))
    for found in filter(None, watch.segments(marked(plain, watch))):
        step = step_of(found, line, watch)
        yield step
        yield from inner_steps(step, line.before, watch)
        line = line._replace(before=(*line.before, found), folder=left_in(step._replace(folder=line.folder), shown))
    for code in (code for code in codes if not code.startswith("(")):
        yield from steps_of(line._replace(text=code, folder=None if "cd" in shown.split() else line.folder, sure=False), watch)


def code_of(run: list[str], watch: ModuleType) -> str | None:
    """Returns:
        The code a step has a shell of this machine run: the words of eval,
        the action of trap, the -c value of a shell; None without any.
    """
    match run:
        case ["eval", *words]:
            return " ".join(words)
        case ["trap", action, _, *_] if not action.startswith("-") and not action.isdigit():
            return action
        case _:
            return watch.inline_code(run)


def inner_steps(step: Step, before: tuple[list[str], ...], watch: ModuleType) -> Iterator[Step]:
    pinned, code = watch.pinned_argv(step.run), code_of(step.run, watch)
    if pinned:
        inner = step._replace(words=pinned, run=watch.program(pinned))
        yield inner
        yield from inner_steps(inner, before, watch)
    if code:
        yield from steps_of(Line(code, None if step.run[0] == "trap" else step.folder, before, step.sure, step.known), watch)
