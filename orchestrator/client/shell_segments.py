from __future__ import annotations

import functools
import re
from typing import NamedTuple

import hub_limits

BLANKS = " \t"
JOINS = ("&&", "||", ";", "|")
PIPE = "|"
BACKGROUND = "&"
STDERR_PIPE = "|&"
SINGLE = "'"
DOUBLE = '"'
ESCAPE = "\\"
DOUBLE_ESCAPED = ('"', "\\")
SUBSTITUTIONS = ("$", "`")
REDIRECTIONS = ("<", ">")
GROUPINGS = ("(", ")", "{", "}")
DELETE = "\x7f"
PREFIXES = frozenset(hub_limits.GIT_GRANTS["prefixes"])
EVALUATORS = frozenset(hub_limits.GIT_GRANTS["evaluators"])
STATEFUL = frozenset((*hub_limits.GIT_GRANTS["setters"], *hub_limits.GIT_GRANTS["stateful"]))
ASSIGNING = {"printf": "-v"}
RESERVED = frozenset({"!", "[[", "]]", "case", "coproc", "do", "done", "elif", "else", "esac", "fi", "for", "function", "if", "in", "select", "then", "time", "until", "while"})
ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(?:\[[^\]]*\])?\+?=")
CACHE = 1024
CONTROL = "is a line break or a control character"
UNBALANCED = "opens a quote that never closes"
SUBSTITUTED = "is a substitution: $ or a backtick outside single quotes"
REDIRECTED = "is a redirection"
GROUPED = "is a subshell, a group or a brace expansion"
BACKGROUNDED = "sends a command to the background"
STDERR = "pipes stderr as well"
EMPTY = "leaves an empty command"
DANGLING = "escapes nothing"
ASSIGNED = "sets a variable before the command"
COMPOUND = "starts a compound command"
EVALUATED = "runs text as code"
MOVED = "changes what the later commands of the chain run in"


class Unparsed(Exception):
    def __init__(self, index: int, size: int, reason: str) -> None:
        """Args:
            index: the position of the first character that stops the parse,
                the length of the command at its end.
            size: how many characters from index stop it, 1 but for a word.
            reason: what they do, worded to follow them.
        """
        super().__init__(reason)
        self.index = index
        self.size = size
        self.reason = reason


class Segment(NamedTuple):
    """Args:
        text: the simple command as written, stripped of blanks.
        values: its words as bash passes them on, quotes and escapes removed.
        piped: whether a | feeds it the output of the segment before.
        end: the position of the separator after it, the length of the
            command for the last one.
        words: its words as written, quotes and escapes kept.
        head: the position of the word bash runs as the command (head()).
    """

    text: str
    values: tuple[str, ...]
    piped: bool
    end: int
    words: tuple[str, ...]
    head: int


def control(char: str) -> bool:
    return (char < " " and char != "\t") or char == DELETE


def quoted(command: str, index: int) -> tuple[int, str]:
    """Args:
        command: the command.
        index: the position of an opening single or double quote.

    Returns:
        The position after its closing quote and the text between, inside
        double quotes without the backslash of an escaped quote or backslash.
        Inside single quotes every character is text; inside double quotes a
        backslash before a quote never ends the span.

    Raises:
        Unparsed for a quote that never closes, a control character, or $ or
        a backtick inside double quotes, escaped or not.
    """
    quote, value, position = command[index], [], index + 1
    while position < len(command):
        char = command[position]
        if control(char):
            raise Unparsed(position, 1, CONTROL)
        if char == quote:
            return position + 1, "".join(value)
        if quote == DOUBLE and char in SUBSTITUTIONS:
            raise Unparsed(position, 1, SUBSTITUTED)
        following = command[position + 1:position + 2]
        if quote == DOUBLE and char == ESCAPE and following in DOUBLE_ESCAPED:
            value.append(following)
            position += 2
            continue
        value.append(char)
        position += 1
    raise Unparsed(index, 1, UNBALANCED)


def head(values: tuple[str, ...]) -> int:
    """Returns:
        The position of the word bash runs as the command: the first one, or
        the one after PREFIXES and their options, which run a builtin by its
        name.
    """
    position = 0
    while position + 1 < len(values) and values[position] in PREFIXES:
        position += 1
        while position + 1 < len(values) and values[position].startswith("-"):
            position += 1
    return position


def stateful(segment: Segment) -> bool:
    """Returns:
        Whether its command is one of STATEFUL, or one of ASSIGNING with that
        option right after it.
    """
    name, *rest = segment.values[segment.head:]
    return name in STATEFUL or (name in ASSIGNING and rest[:1] != [] and rest[0].startswith(ASSIGNING[name]))


class Scan:
    def __init__(self, command: str) -> None:
        self.command = command
        self.position = 0
        self.start = 0
        self.word = -1
        self.piped = False
        self.value: list[str] = []
        self.words: list[tuple[int, str, str]] = []
        self.found: list[tuple[Segment, tuple[int, str, str]]] = []

    def close_word(self) -> None:
        if self.word >= 0:
            self.words.append((self.word, self.command[self.word:self.position], "".join(self.value)))
        self.word, self.value = -1, []

    def close_segment(self) -> None:
        """Raises:
            Unparsed for an empty segment, a leading variable assignment, a
            reserved word as the command word or an evaluator as the command.
        """
        self.close_word()
        text = self.command[self.start:self.position].strip(BLANKS)
        if not text:
            end = self.position < len(self.command)
            raise Unparsed(self.position if end else max(self.start - 1, 0), 1, EMPTY)
        first, raw, value = self.words[0]
        if ASSIGNMENT.match(raw):
            raise Unparsed(first, len(raw), ASSIGNED)
        if value in RESERVED:
            raise Unparsed(first, len(raw), COMPOUND)
        values = tuple(word[2] for word in self.words)
        at = head(values)
        command = self.words[at]
        if command[2] in EVALUATORS:
            raise Unparsed(command[0], len(command[1]), EVALUATED)
        self.found.append((Segment(text, values, self.piped, self.position, tuple(word[1] for word in self.words), at), command))
        self.words = []

    def separator(self) -> str:
        if self.command.startswith(STDERR_PIPE, self.position):
            raise Unparsed(self.position, len(STDERR_PIPE), STDERR)
        mark = next((mark for mark in JOINS if self.command.startswith(mark, self.position)), "")
        if mark or not self.command.startswith(BACKGROUND, self.position):
            return mark
        if self.command.startswith(REDIRECTIONS[1], self.position + 1):
            raise Unparsed(self.position, 2, REDIRECTED)
        raise Unparsed(self.position, 1, BACKGROUNDED)

    def escaped(self) -> None:
        following = self.command[self.position + 1:self.position + 2]
        if not following:
            raise Unparsed(self.position, 1, DANGLING)
        if control(following):
            raise Unparsed(self.position + 1, 1, CONTROL)
        if following in SUBSTITUTIONS:
            raise Unparsed(self.position + 1, 1, SUBSTITUTED)
        self.value.append(following)
        self.position += 2

    def step(self) -> None:
        char = self.command[self.position]
        if control(char):
            raise Unparsed(self.position, 1, CONTROL)
        if char in BLANKS:
            self.close_word()
            self.position += 1
            return
        mark = self.separator()
        if mark:
            self.close_segment()
            self.position += len(mark)
            self.start = self.position
            self.piped = mark == PIPE
            return
        if char in SUBSTITUTIONS:
            raise Unparsed(self.position, 1, SUBSTITUTED)
        if char in REDIRECTIONS:
            raise Unparsed(self.position, 1, REDIRECTED)
        if char in GROUPINGS:
            raise Unparsed(self.position, 1, GROUPED)
        if self.word < 0:
            self.word = self.position
        if char in (SINGLE, DOUBLE):
            self.position, text = quoted(self.command, self.position)
            self.value.append(text)
        elif char == ESCAPE:
            self.escaped()
        else:
            self.value.append(char)
            self.position += 1


def segments(command: str) -> list[Segment]:
    """Args:
        command: a Bash command as an ask names it.

    Returns:
        Its simple commands in order, split at ;, &&, || and | outside
        quotes and escapes: the parts a rule's pattern must each match on
        its own (requirement 261).

    Raises:
        Unparsed for any command outside that form, naming the first
        character that leaves it: a line break or control character, a quote
        that never closes, $ or a backtick outside single quotes, a
        redirection, a subshell, group or brace, a & anywhere, |&, an empty
        command, a trailing backslash, a leading variable assignment, a
        reserved word as the command word, one of EVALUATORS as the command,
        or in a chain a stateful() command.
    """
    scan = Scan(command)
    while scan.position < len(command):
        scan.step()
    scan.close_segment()
    changing = next((word for segment, word in scan.found if stateful(segment)), None) if len(scan.found) > 1 else None
    if changing is not None:
        raise Unparsed(changing[0], len(changing[1]), MOVED)
    return [segment for segment, _ in scan.found]


def blocked(command: str, index: int, size: int, reason: str) -> str:
    """Returns:
        The refusal naming the characters of command from index on with
        their position counted from 1, or the end of the command, then reason.
    """
    if index >= len(command):
        return f"the end of the command {reason}"
    return f"`{command[index:index + size]}` at position {index + 1} {reason}"


@functools.lru_cache(maxsize=CACHE)
def parsed(command: str) -> tuple[tuple[Segment, ...], str]:
    """Returns:
        The segments() of the command and "", or none and the blocked()
        refusal of what stops the parse.
    """
    try:
        return tuple(segments(command)), ""
    except Unparsed as error:
        return (), blocked(command, error.index, error.size, error.reason)
