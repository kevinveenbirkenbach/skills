#!/usr/bin/env python3
"""Args:
    suggest <command> [--pick <n>=<class>]...: prints the regex of an ask
        rule that allows <command> and the commands like it. Each word of the
        command is one of CLASSES: literal, number, sha, word, or path, which
        allows any path below the word's own directory, or below <directory>
        with path:<directory>. A word without --pick keeps the class
        default_picks() gives it, the same the hub's Allow similar commands
        wizard starts with; n counts the words from 1.

Returns:
    suggest: exit code 0 and the regex on stdout; 1 and the reason on stderr
        when a pick does not fit its word or signing.regex_problem() refuses
        the regex.
"""

from __future__ import annotations

import argparse
import re
import sys

import signing

CLASSES = ("literal", "number", "sha", "word", "path")
PIECES = re.compile(r"""(?P<space>\s+)|(?P<word>(?:[^\s'"\\]|\\.|'[^']*'|"(?:[^"\\]|\\.)*"|['"\\])+)""", re.DOTALL)
QUOTED = re.compile(r"""(?P<head>[^\s'"\\]*)(?:'[^']*'|"[^"]*")""")
SPECIAL = re.compile(r"[\\.^$*+?{}\[\]|()]")
CONTROLS = {"\t": r"\t", "\n": r"\n", "\r": r"\r"}
NUMBER = re.compile(r"[0-9]+")
ANY = {"number": "[0-9]+", "sha": "[0-9a-f]{7,40}", "word": r"""[^\s'"\\]+"""}
QUOTES = {"'": "'[^']*'", '"': '"[^"]*"'}
SEGMENTS = r"(?:/[\w@%+=:,-][\w.@%+=:,-]*)+"
PICK = re.compile(r"(?P<index>[1-9][0-9]{0,3})=(?P<pick>.+)", re.DOTALL)


def literal(text: str) -> str:
    """Returns:
        text as a regex that matches exactly it: the special characters
        escaped, a tab or line break as its escape, a space and a dash kept
        readable.
    """
    escaped = SPECIAL.sub(lambda found: f"\\{found.group()}", text)
    return "".join(CONTROLS.get(char, char) for char in escaped)


def pieces(command: str) -> list[tuple[str, str]]:
    """Returns:
        The command cut into ("space", text) and ("word", text) pieces that
        join back to it; a quoted part stays inside its word.
    """
    return [("space" if found["space"] else "word", found.group()) for found in PIECES.finditer(command)]


def words(command: str) -> list[str]:
    return [text for kind, text in pieces(command) if kind == "word"]


def parent(word: str) -> str:
    return word[: word.rfind("/")] if "/" in word else ""


def class_regex(word: str, name: str, directory: str) -> str:
    """Args:
        word: one word of the command.
        name: one of CLASSES.
        directory: for path, the directory the paths must lie below.

    Returns:
        The regex of the word as that class: a quoted word keeps its head and
        quote and allows any text inside the quotes; a path allows segments
        that start with no dot, so neither .. nor a hidden entry passes.
    """
    if name == "literal":
        return literal(word)
    if name == "path":
        return f"{literal(directory.rstrip('/'))}{SEGMENTS}"
    quoted = QUOTED.fullmatch(word) if name == "word" else None
    if quoted:
        return f"{literal(quoted['head'])}{QUOTES[word[len(quoted['head'])]]}"
    return ANY[name]


def offered(word: str) -> list[str]:
    """Returns:
        The CLASSES whose regex matches the word itself, path with the word's
        own parent directory.
    """
    return [name for name in CLASSES if re.fullmatch(class_regex(word, name, parent(word)), word) and (name != "path" or "/" in word)]


def word_rows(command: str) -> list[dict]:
    """Returns:
        Per word {"text", "classes": offered(), "directory": its parent}, as
        the wizard lists them.
    """
    return [{"text": word, "classes": offered(word), "directory": parent(word)} for word in words(command)]


def default_picks(command: str) -> list[str]:
    """Returns:
        Per word number when it is digits only, sha when it is 7 to 40 hex
        digits, else literal; the first word, the program, stays literal.
    """
    picks = []
    for index, word in enumerate(words(command)):
        shaped = "number" if NUMBER.fullmatch(word) else "sha" if "sha" in offered(word) else "literal"
        picks.append(shaped if index else "literal")
    return picks


def word_regex(word: str, pick: str, index: int) -> str:
    """Args:
        word: one word of the command.
        pick: a class of CLASSES, or path:<directory>.
        index: the word's number from 1, named in a refusal.

    Raises:
        ValueError when the pick is no class or its regex does not match the
        word.
    """
    name, colon, directory = pick.partition(":")
    if name not in CLASSES or (colon and name != "path"):
        raise ValueError(f"word {index} ({word}): the pick must be one of {', '.join(CLASSES)}, or path:<directory>")
    regex = class_regex(word, name, directory if colon else parent(word))
    if not re.fullmatch(regex, word):
        raise ValueError(f"word {index} ({word}) is no {name}{f' below {directory}' if colon else ''}")
    return regex


def suggest(command: str, picks: list[str]) -> str:
    """Args:
        command: the command of an ask.
        picks: one pick per word, as word_regex() takes it.

    Returns:
        The anchored regex that matches the command, each space run as
        written and each word as picked.

    Raises:
        ValueError when the command has no word, the picks do not count one
        per word, or a pick does not fit its word.
    """
    cut = pieces(command)
    count = sum(1 for kind, _ in cut if kind == "word")
    if not count:
        raise ValueError("the command has no word")
    if not isinstance(picks, list) or len(picks) != count or not all(isinstance(pick, str) for pick in picks):
        raise ValueError(f"the picks must list one text per word, {count} in all")
    left = iter(enumerate(picks, start=1))
    parts = []
    for kind, text in cut:
        if kind == "space":
            parts.append(literal(text))
            continue
        index, pick = next(left)
        parts.append(word_regex(text, pick, index))
    return f"^{''.join(parts)}$"


def overridden(picks: list[str], changes: list[str]) -> list[str]:
    """Args:
        picks: one pick per word.
        changes: <n>=<pick> texts, n counting the words from 1.

    Returns:
        picks with each change applied.
    """
    result = list(picks)
    for change in changes:
        found = PICK.fullmatch(change)
        if not found or int(found["index"]) > len(result):
            raise ValueError(f"--pick {change}: give <n>=<class> with n from 1 to {len(result)}")
        result[int(found["index"]) - 1] = found["pick"]
    return result


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="rules.py", description="Build ask rule regexes for the Orchestrator.")
    actions = parser.add_subparsers(dest="action", required=True)
    suggesting = actions.add_parser("suggest", help="print the regex that allows a command and the commands like it")
    suggesting.add_argument("command")
    suggesting.add_argument("--pick", action="append", default=[], metavar="N=CLASS", help=f"word N as one of {', '.join(CLASSES)}, or path:<directory>")
    args = parser.parse_args(argv)
    try:
        regex = suggest(args.command, overridden(default_picks(args.command), args.pick))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    problem = signing.regex_problem(regex)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    print(regex)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
