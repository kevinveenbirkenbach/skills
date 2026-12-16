#!/usr/bin/env python3
"""Args:
    suggest <command> [--pick <n>=<class>]...: prints the regex of an ask
        rule that allows <command> and the commands like it, for a chain one
        alternative per segment. Each word of the command is one of CLASSES:
        literal, number, sha, word (hub_limits.WORD, so an option stays
        written out), or path, which allows any path below the
        word's own directory, or below <directory> with path:<directory>,
        never below / alone or a directory with a . or .. part. A word
        without --pick keeps the class default_picks() gives it, the same
        the hub's Allow like this wizard starts with; a program word,
        and every word of a program whose operands are code, stays literal;
        n counts the words from 1. The regex covers each segment past its
        plain env prefix; the variables that prefix sets go into the rule's
        env (draft_env()), not into the regex.

Returns:
    suggest: exit code 0 and the regex on stdout; 1 and the reason on stderr
        when a pick does not fit its word or signing.regex_problem() refuses
        the regex.
"""

from __future__ import annotations

import argparse
import posixpath
import re
import sys

import hub_limits
import rule_match
import shell_segments
import signing

CLASSES = ("literal", "number", "sha", "word", "path")
PIECES = re.compile(r"""(?P<space>\s+)|(?P<word>(?:[^\s'"\\]|\\.|'[^']*'|"(?:[^"\\]|\\.)*"|['"\\])+)""", re.DOTALL)
QUOTED = re.compile(r"""(?P<head>[^\s'"\\]*)(?:'[^']*'|"[^"\\]*")""")
SPECIAL = re.compile(r"[\\.^$*+?{}\[\]|()]")
CONTROLS = {"\t": r"\t", "\n": r"\n", "\r": r"\r"}
NUMBER = re.compile(r"[0-9]+")
ANY = {"number": "[0-9]+", "sha": "[0-9a-f]{7,40}", "word": hub_limits.WORD}
QUOTES = {"'": "'[^']*'", '"': r'"[^"\\]*"'}
SEGMENTS = r"(?:/[\w@%+=:,-][\w.@%+=:,-]*)+"
NOTHING = "(?!)"
TWO_VALUES = "the command sets it to two values, and a rule names one value glob per variable"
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


def text_words(text: str) -> list[str]:
    return [found for kind, found in pieces(text) if kind == "word"]


def kept(text: str, part: shell_segments.Segment | None) -> frozenset[int]:
    """Returns:
        The positions of the text's words every draft keeps literal:
        rule_match.fixed() of the segment the text is; every position when
        there is none or the parser counts its words otherwise.
    """
    count = len(text_words(text))
    return rule_match.fixed(part) if part is not None and len(part.values) == count else frozenset(range(count))


def drafted(command: str) -> list[tuple[str, frozenset[int]]]:
    """Returns:
        The texts a draft covers one alternative each, with their kept()
        positions: the segments of the command as shell_segments.parsed()
        reads it, each past its plain env prefix (shell_segments.program()),
        whose variables the draft names apart (draft_env()), or the whole
        command when it refuses it.
    """
    parts, refused = shell_segments.parsed(command)
    return [(command, kept(command, None))] if refused else [(run.text, kept(run.text, run)) for run in map(shell_segments.program, parts)]


def draft_env(command: str) -> tuple[dict[str, str], list[dict]]:
    """Returns:
        ({name: value} of each variable the command's plain env prefixes set
        (shell_segments.settings()) set to one value throughout that
        signing.env_value_problem() accepts, which holds no glob character
        (shell_segments.env_count()) and so is the rule's exact glob;
        [{"name", "reason"}] of every other variable it sets, which the
        draft leaves out, so its rule does not allow the command).
    """
    values: dict[str, set[str]] = {}
    for name, value in shell_segments.settings(command):
        values.setdefault(name, set()).add(value)
    reasons = {name: TWO_VALUES if len(found) > 1 else signing.env_value_problem(name, next(iter(found))) for name, found in values.items()}
    env = {name: next(iter(values[name])) for name, reason in reasons.items() if not reason}
    refused = [{"name": name, "reason": reason} for name, reason in reasons.items() if reason]
    return env, refused


def segment_words(command: str) -> list[tuple[list[str], frozenset[int]]]:
    return [(text_words(text), fixed) for text, fixed in drafted(command)]


def words(command: str) -> list[str]:
    return [word for segment, _ in segment_words(command) for word in segment]


def parent(word: str) -> str:
    return word[: word.rfind("/")] if "/" in word else ""


def class_regex(word: str, name: str, directory: str) -> str:
    """Args:
        word: one word of the command.
        name: one of CLASSES.
        directory: for path, the directory the paths must lie below.

    Returns:
        The regex of the word as that class: a quoted word keeps its head and
        quote and allows any text inside the quotes but a backslash; a path
        allows segments that start with no dot below a directory that is
        its own normpath with no . or .. part, NOTHING below / alone or any
        other directory.
    """
    if name == "literal":
        return literal(word)
    if name == "path":
        below = directory.rstrip("/")
        plain = below == posixpath.normpath(below) and not {".", ".."} & set(below.split("/"))
        return f"{literal(below)}{SEGMENTS}" if below and plain else NOTHING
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
        Per word {"text", "classes": offered(), only literal for a kept()
        word, "directory": its parent, "starts": whether it is the first
        word of a drafted() text}, as the wizard lists them.
    """
    return [{"text": word, "classes": ["literal"] if index in fixed else offered(word), "directory": parent(word), "starts": not index}
            for segment, fixed in segment_words(command) for index, word in enumerate(segment)]


def default_picks(command: str) -> list[str]:
    """Returns:
        Per word number when it is digits only, sha when it is 7 to 40 hex
        digits, else literal; a kept() word stays literal.
    """
    picks = []
    for segment, fixed in segment_words(command):
        for index, word in enumerate(segment):
            shaped = "number" if NUMBER.fullmatch(word) else "sha" if "sha" in offered(word) else "literal"
            picks.append("literal" if index in fixed else shaped)
    return picks


def word_regex(word: str, pick: str, index: int) -> str:
    """Args:
        word: one word of the command.
        pick: a class of CLASSES, or path:<directory>.
        index: the word's number from 1, named in a refusal.

    Raises:
        ValueError when the pick is no class, a path class_regex() gives
        NOTHING, or its regex does not match the word.
    """
    name, colon, directory = pick.partition(":")
    if name not in CLASSES or (colon and name != "path"):
        raise ValueError(f"word {index} ({word}): the pick must be one of {', '.join(CLASSES)}, or path:<directory>")
    regex = class_regex(word, name, directory if colon else parent(word))
    if regex == NOTHING:
        raise ValueError(f"word {index} ({word}): a path needs a folder other than / without a . or .. part")
    if not re.fullmatch(regex, word):
        raise ValueError(f"word {index} ({word}) is no {name}{f' below {directory}' if colon else ''}")
    return regex


def suggest(command: str, picks: list[str]) -> str:
    """Args:
        command: the command of an ask.
        picks: one pick per word, as word_regex() takes it.

    Returns:
        The anchored regex that matches each drafted() text, each space run
        as written and each word as picked; for a chain their alternation.

    Raises:
        ValueError when the command has no word, the picks do not count one
        per word, a kept() word is picked other than literal, or a pick does
        not fit its word.
    """
    count = len(words(command))
    if not count:
        raise ValueError("the command has no word")
    if not isinstance(picks, list) or len(picks) != count or not all(isinstance(pick, str) for pick in picks):
        raise ValueError(f"the picks must list one text per word, {count} in all")
    left = iter(enumerate(picks, start=1))
    drafts = []
    for segment, fixed in drafted(command):
        parts, at = [], 0
        for kind, text in pieces(segment):
            if kind == "space":
                parts.append(literal(text))
                continue
            index, pick = next(left)
            parts.append(word_regex(text, pick, index))
            if at in fixed and pick != "literal":
                raise ValueError(f"word {index} ({text}) names a program or code and stays literal")
            at += 1
        drafts.append("".join(parts))
    return f"^{drafts[0]}$" if len(drafts) == 1 else f"^(?:{'|'.join(drafts)})$"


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
