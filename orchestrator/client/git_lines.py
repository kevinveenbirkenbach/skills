from __future__ import annotations

import dataclasses
import itertools
import re

import hub_limits
import shell_segments
import staged_tree

GRANTS = hub_limits.GIT_GRANTS
GIT_TOKEN = re.compile(r"(?<![A-Za-z0-9_.-])git(?![A-Za-z0-9_.])")
GIT_WORD = re.compile(r"(?<![\w-])git(?![\w-])")
COMMIT_WORD = re.compile(r"(?<![\w-])commit(?![\w-])")
QUOTING = re.compile(r"[\"'\\]")
EXPANDING = shell_segments.SUBSTITUTIONS
REDIRECTS = shell_segments.REDIRECTIONS
CONTROLS = ";&|()\n"
CLEAN_WORD = re.compile(r"[^'\"\\*?\[$`]+|'[^']*'|\"[^\"\\$`]*\"")
BRACE_LIST = re.compile(r"\{[^}]*(?:,|\.\.)")
CHDIR = ("-C", "--chdir")
CHDIR_JOINED = "--chdir="
ENV_FLAGS = ("-i", "--ignore-environment", "--")
ENV_VALUED = ("-u", "--unset", "-C", "--chdir")
ENV_JOINED = ("--unset=", "--chdir=")
RUNNING = (*hub_limits.LAUNCHING, *hub_limits.SHELLS, "evaluators")


@dataclasses.dataclass(slots=True)
class Splitting:
    """Args:
        commands: the simple commands shell_commands() has read so far, the
            last one still open.
        raw: the characters of the open word as written, [] while none is
            open.
        decoded: those after quote removal and backslash escapes.
        quote: the quote the open word stands in, "" outside of one.
        redirected: whether an unquoted REDIRECTS character appeared.
        substituted: whether an expansion or substitution may run.
    """

    commands: list[list[tuple[str, str]]]
    raw: list[str] = dataclasses.field(default_factory=list)
    decoded: list[str] = dataclasses.field(default_factory=list)
    quote: str = ""
    redirected: bool = False
    substituted: bool = False

    def end_word(self) -> None:
        if self.raw:
            self.commands[-1].append(("".join(self.raw), "".join(self.decoded)))
        self.raw, self.decoded = [], []

    def separator(self, char: str) -> None:
        """Args:
            char: an unquoted one of BLANKS or CONTROLS.
        """
        if char == "(" and self.raw and self.raw[-1] in REDIRECTS:
            self.substituted = True
        self.end_word()
        if char in CONTROLS:
            self.commands.append([])

    def escaped(self, following: str) -> None:
        """Args:
            following: the character after a backslash outside single
                quotes; inside double quotes the backslash stays as text
                before all but ", \\, $ and a backtick.
        """
        self.raw += ("\\", following)
        if following in EXPANDING:
            self.substituted = True
        if self.quote and following not in '"\\$`\n':
            self.decoded.append("\\")
        if following != "\n":
            self.decoded.append(following)

    def quoted(self, char: str) -> None:
        self.raw.append(char)
        if char == self.quote:
            self.quote = ""
            return
        if self.quote == '"' and char in EXPANDING:
            self.substituted = True
        self.decoded.append(char)

    def plain(self, char: str) -> None:
        self.raw.append(char)
        if char in "'\"":
            self.quote = char
            return
        if char in REDIRECTS:
            self.redirected = True
        if char in EXPANDING:
            self.substituted = True
        self.decoded.append(char)


def shell_commands(command: str) -> tuple[list[list[tuple[str, str]]], bool, bool] | None:
    """Returns:
        The simple commands of command as a POSIX shell splits it at
        unquoted CONTROLS characters, one more than there are of them, empty
        ones kept, each a list of its words split at
        unquoted BLANKS as (raw text, text after quote removal and backslash
        escapes, a backslash newline dropped); whether an unquoted REDIRECTS
        character appears; and whether an expansion or substitution may run
        (one of EXPANDING outside single quotes, escaped or not, or a "("
        right after one of REDIRECTS). None for an unterminated quote or a
        trailing backslash. page-inbox.js shellCommands() splits the same
        way.
    """
    line = Splitting([[]])
    chars = iter(command)
    for char in chars:
        if char == "\\" and line.quote != "'":
            following = next(chars, None)
            if following is None:
                return None
            line.escaped(following)
        elif line.quote:
            line.quoted(char)
        elif char in shell_segments.BLANKS or char in CONTROLS:
            line.separator(char)
        else:
            line.plain(char)
    if line.quote:
        return None
    line.end_word()
    return line.commands, line.redirected, line.substituted


def clean_word(raw: str) -> bool:
    """Returns:
        Whether the shell passes the word as written: plain text without a
        quote, backslash, glob, $, backtick or brace list, or one quoted span
        that is the whole word ('...', or "..." without backslash, $ or
        backtick).
    """
    return CLEAN_WORD.fullmatch(raw) is not None and (raw[:1] in "'\"" or BRACE_LIST.search(raw) is None)


def plain_assignment(raw: str) -> bool:
    found = shell_segments.ASSIGNMENT.match(raw)
    return found is not None and "[" not in found.group()


def env_git(words: list[str]) -> list[str] | None:
    """Returns:
        For the decoded words of one simple command that is env with
        exactly one -C <dir>, --chdir <dir> or --chdir=<dir> naming a
        directory, followed directly by the git word, its words from that
        git word on; None for any other command, a second -C included.
    """
    if words[:1] != ["env"] or len(words) < 3:
        return None
    if words[1] in CHDIR and words[2] and words[3:4] == ["git"]:
        return words[3:]
    return words[2:] if words[1].startswith(CHDIR_JOINED) and words[1] != CHDIR_JOINED and words[2] == "git" else None


def command_words(words: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Args:
        words: (as written, decoded) of one simple command past its variable
            assignments.

    Returns:
        Its command words: every word when the first is of
        hub_limits.LAUNCHING, the git word of an env_git() prefix, else the
        first word alone.
    """
    if words and hub_limits.named(words[0][1], *hub_limits.LAUNCHING):
        return words
    rest = env_git([decoded for _, decoded in words])
    return words[:1] if rest is None else words[len(words) - len(rest) :][:1]


def launch_plain(words: list[tuple[str, str]]) -> bool:
    """Returns:
        Whether every command_words() word of one simple command, past its
        variable assignments without a subscript, is a clean_word() that
        names no word of hub_limits.SHELLS or hub_limits.BUILTINS
        (hub_limits.named()).
    """
    named = list(itertools.dropwhile(lambda word: plain_assignment(word[0]), words))
    return all(clean_word(raw) and not hub_limits.named(decoded, *hub_limits.SHELLS, *hub_limits.BUILTINS) for raw, decoded in command_words(named))


def plain_segment(part: shell_segments.Segment) -> bool:
    """Returns:
        launch_plain() of one segment the one parser reads, whose words hold
        no assignment and no evaluator: every command_words() word is a
        clean_word() naming no word of hub_limits.SHELLS, and the command
        bash runs (its head) is none of hub_limits.BUILTINS.
    """
    words = list(zip(part.words, part.values, strict=True))
    return all(clean_word(raw) and not hub_limits.named(value, *hub_limits.SHELLS) for raw, value in command_words(words)) and not hub_limits.named(part.values[part.head], *hub_limits.BUILTINS)


def reaches_git(command: str, commands: list[list[tuple[str, str]]]) -> bool:
    return GIT_TOKEN.search(command) is not None or any(GIT_TOKEN.search(decoded) is not None for words in commands for _, decoded in words)


def refused_option(word: str) -> bool:
    """Returns:
        Whether a git argument is a long option GRANTS refused_long names in
        full or by an abbreviation git expands, or a short option word that
        holds a letter of refused_short.
    """
    if word.startswith("--"):
        name = word[2:].partition("=")[0]
        return name != "" and any(refused.startswith(name) for refused in GRANTS["refused_long"])
    return word.startswith("-") and any(letter in word[1:] for letter in GRANTS["refused_short"])


def listed_option(options: list[str], word: str) -> bool:
    return word in options or any(option.endswith("=") and word.startswith(option) for option in options)


def fits(spec: dict, words: list[str]) -> bool:
    """Args:
        spec: a GRANTS verbs entry or one of its forms.
        words: the git arguments after the verb or the form's word.
    """
    if "forms" in spec:
        form = spec["forms"].get(words[0] if words else "")
        return form is not None and fits(form, words[1:])
    if "options" not in spec:
        return True
    operands = spec["operands"] is True or (isinstance(spec["operands"], list) and any(word in spec["operands"] for word in words))
    return all(listed_option(spec["options"], word) if word.startswith("-") else operands for word in words)


def granted_verb(words: list[str]) -> str | None:
    """Returns:
        For the decoded words of one simple command: GRANTS commit for git,
        GRANTS globals only, then that verb, whatever follows, which the
        permission hook then binds or refuses, also behind an env_git()
        prefix; a GRANTS verbs entry whose arguments fit() it and hold no
        refused_option(); None for any other command, a read-only verb
        behind env included.
    """
    rest = env_git(words)
    if rest is not None:
        return GRANTS["commit"] if granted_verb(rest) == GRANTS["commit"] else None
    if words[:1] != ["git"]:
        return None
    rest = list(itertools.dropwhile(lambda word: word in GRANTS["globals"], words[1:]))
    if not rest:
        return None
    verb, arguments = rest[0], rest[1:]
    if verb == GRANTS["commit"]:
        return verb
    spec = GRANTS["verbs"].get(verb)
    if spec is None or any(refused_option(word) for word in arguments) or not fits(spec, arguments):
        return None
    return verb


def written_verb(words: list[tuple[str, str]]) -> str | None:
    """Returns:
        granted_verb() of one simple command, its words (as written,
        decoded); None unless every word is a clean_word().
    """
    return granted_verb([decoded for _, decoded in words]) if all(clean_word(raw) for raw, _ in words) else None


def line_grant(command: str) -> str | None:
    """Returns:
        command_grant() of a line the one parser refuses, which no rule allows:
        None when an expansion or substitution may run or a simple command
        is not launch_plain(); "" for a line that does not reach git (no
        GIT_TOKEN as written or decoded), which only the operator may
        grant; for one that does, written_verb() of its only simple command
        when no redirect appears and no variable is assigned, else None.
    """
    found = shell_commands(command)
    if found is None or found[2] or not all(launch_plain(words) for words in found[0]):
        return None
    commands, redirected, _ = found
    if not reaches_git(command, commands):
        return ""
    return None if redirected or len(commands) != 1 else written_verb(commands[0])


def segment_grant(part: shell_segments.Segment) -> str | None:
    """Returns:
        command_grant() of one segment as the program past its plain env
        prefix (shell_segments.program()) runs: None for such a prefix on a
        segment that reaches git, and unless plain_segment(), so for env
        behind env too; "" when it does not reach git; else written_verb()
        of it.
    """
    run = shell_segments.program(part)
    if run is not part and reaches_git(part.text, [list(zip(part.words, part.values, strict=True))]):
        return None
    if not plain_segment(run):
        return None
    words = list(zip(run.words, run.values, strict=True))
    return written_verb(words) if reaches_git(run.text, [words]) else ""


def command_grant(command: str) -> str | None:
    """Returns:
        What the hub may grant of command as written. A line the one parser
        (shell_segments.parsed()) reads is judged per segment
        (segment_grant()): None when one segment is None, or when a chain
        holds GRANTS commit; else the first git verb, "" for a line that
        reaches no git. Any other line goes by line_grant(). Unknown verbs
        of a later git, a git global option, an alias and any GIT_ or HOME
        assignment fall to None.
    """
    parts, refused = shell_segments.parsed(command)
    if refused:
        return line_grant(command)
    grants = [segment_grant(part) for part in parts]
    verbs = [grant for grant in grants if grant]
    if None in grants or (GRANTS["commit"] in verbs and len(parts) > 1):
        return None
    return next(iter(verbs), "")


def git_grant(command: str, directory: str) -> str | None:
    """Args:
        command: the line the hook is asked to run.
        directory: the absolute directory it runs in.

    Returns:
        command_grant() of the line, None for a read-only git verb while
        staged_tree.filtered() holds for its directory; GRANTS commit as is.
    """
    grant = command_grant(command)
    return None if grant and grant != GRANTS["commit"] and staged_tree.filtered(directory) else grant


def commit_line(command: str) -> bool:
    """Returns:
        Whether the line's text, as typed or with every quote and backslash
        dropped, holds the word git and the word commit (commit-tree is no
        such word).
    """
    return any(GIT_WORD.search(text) and COMMIT_WORD.search(text) for text in (command, QUOTING.sub("", command)))


def text_clean(word: tuple[str, str]) -> bool:
    return clean_word(word[0]) and clean_word(word[1])


def env_program(words: list[tuple[str, str]]) -> list[tuple[str, str]] | None:
    """Args:
        words: (as written, decoded) of one simple command from its env word on.

    Returns:
        Its words from the program env runs on, past ENV_FLAGS, each
        ENV_VALUED option with its value, ENV_JOINED options and NAME=VALUE
        words; None when another option comes first (-S splits a string into
        the program).
    """
    at = 1
    while at < len(words):
        value = words[at][1]
        if value in ENV_VALUED:
            at += 2
        elif value in ENV_FLAGS or value.startswith(ENV_JOINED) or ("=" in value and not value.startswith("-")):
            at += 1
        else:
            break
    return None if at < len(words) and words[at][1].startswith("-") else words[at:]


def plain_name(words: list[tuple[str, str]]) -> bool:
    """Args:
        words: (as written, decoded) of one simple command.

    Returns:
        Whether it names the program it runs in the clear: past variable
        assignments without a subscript and each literal env with its
        options and assignments (env_program()), the first word is a
        clean_word(); a first word of RUNNING runs what follows, so then
        every later word is text_clean().
    """
    named = list(itertools.dropwhile(lambda word: plain_assignment(word[0]), words))
    while named and named[0] == ("env", "env"):
        named = env_program(named)
        if named is None:
            return False
    if not named:
        return True
    if not clean_word(named[0][0]):
        return False
    return not hub_limits.named(named[0][1], *RUNNING) or all(text_clean(word) for word in named[1:])


def raw_card(command: str) -> bool:
    """Args:
        command: the line a Bash call runs, never the hook's summary() of it.

    Returns:
        Whether a line the permission hook cannot verify may reach the hub
        as a raw card, which runs it exactly as typed: as shell_commands()
        splits it, no expansion or substitution may run, it reaches no git
        (reaches_git(), commit_line()), so a git line never becomes a raw
        card, and it names every program in the clear (plain_name()).
    """
    found = shell_commands(command)
    if found is None or found[2] or commit_line(command) or reaches_git(command, found[0]):
        return False
    return all(plain_name(words) for words in filter(None, found[0]))


def refused_line(command: str) -> bool:
    return command_grant(command) is None


def verb_hardened(words: list[str]) -> tuple[int, list[str]]:
    """Args:
        words: the decoded words of a line granted_verb() grants as a
            read-only verb.

    Returns:
        (at, options): the index of the word right after the verb, or after
        its form's word, and the hardened options of that verb's or form's
        GRANTS verbs entry, [] when it names none.
    """
    at = 1 + sum(1 for _ in itertools.takewhile(lambda word: word in GRANTS["globals"], words[1:]))
    spec, at = GRANTS["verbs"][words[at]], at + 1
    if "forms" in spec:
        form = words[at] if at < len(words) else ""
        spec, at = spec["forms"][form], at + (1 if form else 0)
    return at, spec.get("hardened", [])


def hardened_words(words: list[tuple[str, str]]) -> str:
    """Args:
        words: (as written, decoded) of a simple command granted_verb()
            grants as a read-only verb.

    Returns:
        Its words as written, GRANTS hardened right after the git word and
        verb_hardened() options right after the verb.
    """
    at, options = verb_hardened([decoded for _, decoded in words])
    raw = [written for written, _ in words]
    return " ".join([raw[0], *GRANTS["hardened"], *raw[1:at], *options, *raw[at:]])


def hardened_line(command: str) -> str | None:
    """Returns:
        For a line command_grant() grants as a read-only verb, the line the
        permission hook runs in its place: each git segment as
        hardened_words(), with no hook, fsmonitor, pager, external diff,
        textconv driver or signature program of the repository config and
        no index refresh written, every other segment and separator as
        written; None for every other line. page-inbox.js hardenedLine()
        builds the same line for a line of one simple command and shows it
        on the ask.
    """
    grant = command_grant(command)
    if not grant or grant == GRANTS["commit"]:
        return None
    parts, refused = shell_segments.parsed(command)
    if refused:
        return hardened_words(shell_commands(command)[0][0])
    texts = [hardened_words(list(zip(part.words, part.values, strict=True))) if segment_grant(part) else part.text for part in parts]
    marks = [next(mark for mark in shell_segments.JOINS if command.startswith(mark, part.end)) for part in parts[:-1]]
    return texts[0] + "".join(f" {mark} {text}" for mark, text in zip(marks, texts[1:], strict=True))
