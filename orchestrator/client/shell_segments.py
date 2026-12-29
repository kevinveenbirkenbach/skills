from __future__ import annotations

import functools
import re
import shlex
from pathlib import Path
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
ENV = "env"
ENV_SETTING = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=")
EXPANDS = "*?[~"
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
SHELL_MARKS = frozenset("$`<>\n\r;&|")
VERBS = ("commit", "commit-tree", "merge")
SURE = frozenset({"env", "git", "/usr/bin/env", "/usr/bin/git"})
COMMIT_LONGS = {
    "quiet", "verbose", "file", "author", "date", "message", "reedit-message", "reuse-message", "fixup", "squash", "reset-author", "trailer", "signoff",
    "template", "edit", "cleanup", "status", "gpg-sign", "all", "include", "interactive", "patch", "unified", "inter-hunk-context", "only", "no-verify",
    "dry-run", "short", "branch", "ahead-behind", "porcelain", "long", "null", "amend", "no-post-rewrite", "untracked-files", "pathspec-from-file",
    "pathspec-file-nul", "allow-empty", "allow-empty-message", "verify", "post-rewrite", "no-quiet", "no-verbose", "no-file", "no-author", "no-date",
    "no-message", "no-reedit-message", "no-reuse-message", "no-fixup", "no-squash", "no-reset-author", "no-trailer", "no-signoff", "no-template", "no-edit",
    "no-cleanup", "no-status", "no-gpg-sign", "no-all", "no-include", "no-interactive", "no-patch", "no-only", "no-dry-run", "no-short", "no-branch",
    "no-ahead-behind", "no-porcelain", "no-long", "no-null", "no-amend", "no-untracked-files", "no-pathspec-from-file", "no-pathspec-file-nul", "no-allow-empty",
    "no-allow-empty-message",
}
LONG_ARGS = {"message", "file", "reuse-message", "reedit-message", "template", "author", "date", "cleanup", "fixup", "squash", "trailer", "unified", "inter-hunk-context"}
NARROWING = {"only", "include", "interactive", "patch", "pathspec-from-file", "no-all"}
REWRITING = {"amend"}
SHORT_ARGS = set("mFcCtuSU")
PLAIN_VARS = {"GIT_TERMINAL_PROMPT", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE"}
KEPT_VARS = {"GIT_EDITOR", "GIT_SEQUENCE_EDITOR", "GIT_PAGER"} | PLAIN_VARS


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


def setting_name(part: Segment, at: int, names: list[str]) -> str | None:
    """Args:
        part: the segment.
        at: the index of a word of it holding an =.
        names: the variable names the words before it set.

    Returns:
        The variable the word sets when it is an ENV_SETTING of a name not in
        names and without EXPANDS as written; None for any other word.
    """
    found = ENV_SETTING.match(part.values[at])
    if found is None or found[1] in names or any(char in part.words[at] for char in EXPANDS):
        return None
    return found[1]


def env_count(part: Segment) -> int:
    """Returns:
        How many words open the segment as a plain env prefix: the word env
        as written and run as the command, then one or more ENV_SETTING
        words of distinct names with none of EXPANDS as written, which bash
        would glob or tilde-expand, then a program word that is no option
        and holds no =, which env would read as one more setting; 0 for any
        other segment, an env with an option among them.
    """
    if part.head or part.words[0] != ENV:
        return 0
    names = []
    for at, value in enumerate(part.values[1:], 1):
        if "=" not in value:
            return at if names and not value.startswith("-") else 0
        name = setting_name(part, at, names)
        if name is None:
            return 0
        names.append(name)
    return 0


def program(part: Segment) -> Segment:
    """Returns:
        The segment past its env_count() words: the program env runs with
        its text as written from that program word on; the segment itself
        when it opens with no plain env prefix.
    """
    count = env_count(part)
    if not count:
        return part
    text = part.text
    for word in part.words[:count]:
        text = text[len(word):].lstrip(BLANKS)
    values = part.values[count:]
    return Segment(text, values, part.piped, part.end, part.words[count:], head(values))


@functools.lru_cache(maxsize=CACHE)
def single_quoted(part: Segment) -> str:
    """Returns:
        The segment's text with each word that is one double-quoted span
        without a single quote in it written in single quotes: the same
        words to bash, as quoted() refuses all that double quotes expand.
    """
    pieces, start = [], 0
    for written, value in zip(part.words, part.values, strict=True):
        at = part.text.index(written, start)
        spans = written.startswith(DOUBLE) and quoted(written, 0)[0] == len(written) and SINGLE not in value
        pieces += [part.text[start:at], f"{SINGLE}{value}{SINGLE}" if spans else written]
        start = at + len(written)
    return "".join(pieces) + part.text[start:]


def environment(part: Segment) -> dict[str, str]:
    """Returns:
        {name: value} of what the segment's plain env prefix sets
        (env_count()), {} for none.
    """
    return dict(value.split("=", 1) for value in part.values[1:env_count(part)])


def settings(command: str) -> list[tuple[str, str]]:
    """Returns:
        The (name, value) pairs the plain env prefixes of the command's
        segments set, in order; none when parsed() refuses it.
    """
    return [pair for part in parsed(command)[0] for pair in environment(part).items()]


def git_words(command: str, cwd: str) -> tuple[Path, list[str]] | None:
    """Returns:
        For a command that is one git VERBS call, optionally behind what
        staged_diff.commit_of() passes, the directory it runs in and its
        words from the verb on; None for any other command, for one with any
        of SHELL_MARKS, for a merge or commit-tree not behind PLAIN_VARS only or not of SURE programs.
    """
    if not SHELL_MARKS.isdisjoint(command):
        return None
    try:
        every = shlex.split(command)
    except ValueError:
        return None
    place, words = launched(Path(cwd), every)
    if Path(*words[:1]).name != "git":
        return None
    names = {found.group(1) for word in every[: len(every) - len(words)] if (found := ASSIGNMENT.match(word))}
    place, rest = past_git_options(place, words[1:])
    return (place, rest) if rest and (rest[0] == "commit" or (names <= PLAIN_VARS and {*past_assignments(every)[:1], words[0]} <= SURE)) else None


def launched(place: Path, words: list[str]) -> tuple[Path, list[str]]:
    """Returns:
        The directory and the words of the program a command starts, past
        variable assignments and env with -C or --chdir; no words when an
        assignment names a GIT_ variable outside KEPT_VARS or env takes
        another option.
    """
    words = past_assignments(words)
    if words and Path(words[0]).name == "env":
        place, words = past_env_options(place, words[1:])
        words = past_assignments(words)
    return place, words


def past_assignments(words: list[str]) -> list[str]:
    while words and (assigned := ASSIGNMENT.match(words[0])):
        if assigned.group(1).startswith("GIT_") and assigned.group(1) not in KEPT_VARS:
            return []
        words = words[1:]
    return words


def past_env_options(place: Path, words: list[str]) -> tuple[Path, list[str]]:
    while words and words[0].startswith("-"):
        if words[0] in ("-C", "--chdir") and len(words) > 1:
            place, words = place / words[1], words[2:]
        elif words[0].startswith("--chdir="):
            place, words = place / words[0].partition("=")[2], words[1:]
        else:
            return place, []
    return place, words


def past_git_options(place: Path, rest: list[str]) -> tuple[Path, list[str]]:
    while rest and rest[0] not in VERBS:
        if rest[0] == "-C" and len(rest) > 1:
            place, rest = place / rest[1], rest[2:]
        elif rest[0] in ("--no-pager", "-P", "--no-optional-locks"):
            rest = rest[1:]
        else:
            return place, []
    return place, rest


def index_only(words: list[str]) -> bool:
    """Returns:
        True when git commit with these words records exactly the staged
        index on top of HEAD: every word an option() it knows or that
        option's argument, none -a or --all, NARROWING, REWRITING, -o, -i,
        -p, and no pathspec.
    """
    skip = False
    for at, word in enumerate(words):
        if skip:
            skip = False
            continue
        if word == "--":
            return not words[at + 1 :]
        found = option(word)
        if found is None or found[0]:
            return False
        skip = found[1]
    return True


def option(word: str) -> tuple[bool, bool] | None:
    """Returns:
        Whether a git commit option word is -a or --all and whether the next
        word is its argument, a long option named in full or by a prefix of
        exactly one of COMMIT_LONGS (what git 2.56 lists for git commit
        --git-completion-helper-all); None for NARROWING, REWRITING, -o,
        -i, -p, a pathspec and a long option it names no single one of.
    """
    if word.startswith("--"):
        name = long_option(word[2:].partition("=")[0])
        return None if name is None or name in NARROWING | REWRITING else (name == "all", name in LONG_ARGS and "=" not in word)
    if word.startswith("-") and word != "-":
        return cluster(word[1:])
    return None


def long_option(name: str) -> str | None:
    found = [name] if name in COMMIT_LONGS else [known for known in COMMIT_LONGS if known.startswith(name)]
    return found[0] if len(found) == 1 else None


def cluster(letters: str) -> tuple[bool, bool] | None:
    """Returns:
        Whether a short option cluster holds -a and whether the next word is
        its argument; None when it holds -o, -i or -p.
    """
    everything = False
    for at, letter in enumerate(letters):
        if letter in "oip":
            return None
        everything = everything or letter == "a"
        if letter in SHORT_ARGS:
            return everything, at == len(letters) - 1 and letter in "mFcCtU"
    return everything, False
