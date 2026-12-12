from __future__ import annotations

import itertools
import os
import re
import subprocess

import hub_limits
import shell_segments
import staged_diff

GRANTS = hub_limits.GIT_GRANTS
GIT_TOKEN = re.compile(r"(?<![A-Za-z0-9_.-])git(?![A-Za-z0-9_.])")
EXPANDING = shell_segments.SUBSTITUTIONS
REDIRECTS = shell_segments.REDIRECTIONS
CONTROLS = ";&|()\n"
CLEAN_WORD = re.compile(r"[^'\"\\*?\[$`]+|'[^']*'|\"[^\"\\$`]*\"")
BRACE_LIST = re.compile(r"\{[^}]*(?:,|\.\.)")
FILTER_KEYS = r"^filter\..*\.(clean|smudge|process)$"
OPERATOR_SCOPES = ("global", "system")
CONFIG_SECONDS = 5
GITLINK = b"160000 "
SUBMODULE_LIMIT = 16
SUBMODULE_DEPTH = 3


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
    commands: list[list[tuple[str, str]]] = [[]]
    raw, decoded, quote, started, redirected, substituted = "", "", "", False, False, False
    chars = iter(command)
    for char in chars:
        if quote:
            substituted = substituted or (quote == '"' and char in EXPANDING)
            raw += char
            if char == quote:
                quote = ""
            elif quote == '"' and char == "\\":
                following = next(chars, None)
                if following is None:
                    return None
                raw, substituted = raw + following, substituted or following in EXPANDING
                decoded += "" if following == "\n" else following if following in '"\\$`' else char + following
            else:
                decoded += char
        elif char in shell_segments.BLANKS or char in CONTROLS:
            substituted = substituted or (char == "(" and raw != "" and raw[-1] in REDIRECTS)
            if started:
                commands[-1].append((raw, decoded))
            raw, decoded, started = "", "", False
            if char in CONTROLS:
                commands.append([])
        else:
            started, raw = True, raw + char
            if char in "'\"":
                quote = char
            elif char == "\\":
                following = next(chars, None)
                if following is None:
                    return None
                raw, decoded = raw + following, decoded + ("" if following == "\n" else following)
                substituted = substituted or following in EXPANDING
            else:
                redirected = redirected or char in REDIRECTS
                substituted = substituted or char in EXPANDING
                decoded += char
    if quote:
        return None
    if started:
        commands[-1].append((raw, decoded))
    return commands, redirected, substituted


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


def launch_plain(words: list[tuple[str, str]]) -> bool:
    """Returns:
        Whether every command word of one simple command is a clean_word()
        that names no word of hub_limits.SHELLS or hub_limits.BUILTINS
        (hub_limits.named()): its first word past variable assignments
        without a subscript, and every later word when that one is of
        hub_limits.LAUNCHING.
    """
    named = list(itertools.dropwhile(lambda word: plain_assignment(word[0]), words))
    head = named if named and hub_limits.named(named[0][1], *hub_limits.LAUNCHING) else named[:1]
    return all(clean_word(raw) and not hub_limits.named(decoded, *hub_limits.SHELLS, *hub_limits.BUILTINS) for raw, decoded in head)


def plain_segment(part: shell_segments.Segment) -> bool:
    """Returns:
        launch_plain() of one segment the one parser reads, whose words hold
        no assignment and no evaluator: its first word, and every later word
        when that one is of hub_limits.LAUNCHING, is a clean_word() naming
        no word of hub_limits.SHELLS, and the command bash runs (its head)
        is none of hub_limits.BUILTINS.
    """
    words = list(zip(part.words, part.values, strict=True))
    head = words if hub_limits.named(part.values[0], *hub_limits.LAUNCHING) else words[:1]
    return all(clean_word(raw) and not hub_limits.named(value, *hub_limits.SHELLS) for raw, value in head) and not hub_limits.named(part.values[part.head], *hub_limits.BUILTINS)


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
    listed = spec["options"]
    return all((word in listed or any(option.endswith("=") and word.startswith(option) for option in listed)) if word.startswith("-") else operands for word in words)


def granted_verb(words: list[str]) -> str | None:
    """Returns:
        For the decoded words of one simple command: GRANTS commit for git,
        GRANTS globals only, then that verb, whatever follows, which the
        permission hook then binds or refuses; a GRANTS verbs entry whose
        arguments fit() it and hold no refused_option(); None for any other
        command.
    """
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


def line_grant(command: str) -> str | None:
    """Returns:
        command_grant() of a line the one parser refuses, which no rule allows:
        None when an expansion or substitution may run or a simple command
        is not launch_plain(); "" for a line that does not reach git (no
        GIT_TOKEN as written or decoded), which only the operator may
        grant; for one that does, granted_verb() of its only simple command
        when every word is a clean_word(), no redirect appears and no
        variable is assigned, else None.
    """
    found = shell_commands(command)
    if found is None or found[2] or not all(launch_plain(words) for words in found[0]):
        return None
    commands, redirected, _ = found
    if not reaches_git(command, commands):
        return ""
    if redirected or len(commands) != 1 or not all(clean_word(raw) for raw, _ in commands[0]):
        return None
    return granted_verb([decoded for _, decoded in commands[0]])


def segment_grant(part: shell_segments.Segment) -> str | None:
    """Returns:
        command_grant() of one segment: None unless plain_segment(); "" when
        it does not reach git; else granted_verb() of it when every word is
        a clean_word(), None otherwise.
    """
    if not plain_segment(part):
        return None
    if not reaches_git(part.text, [list(zip(part.words, part.values, strict=True))]):
        return ""
    if not all(clean_word(raw) for raw in part.words):
        return None
    return granted_verb(list(part.values))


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


def configured(directory: str, env: dict) -> bool:
    """Returns:
        Whether git config, run as staged_diff.SAFE in directory with env,
        lists a FILTER_KEYS entry of a scope other than OPERATOR_SCOPES, or
        the call fails or outlasts CONFIG_SECONDS.
    """
    try:
        done = subprocess.run([*staged_diff.SAFE, "config", "--show-scope", "--includes", "--get-regexp", FILTER_KEYS], cwd=directory, capture_output=True,
                              text=True, timeout=CONFIG_SECONDS, check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return True
    if done.returncode not in (0, 1) or (done.returncode == 1 and done.stdout):
        return True
    return any(line.partition("\t")[0] not in OPERATOR_SCOPES for line in done.stdout.splitlines())


def gitlinks(directory: str, env: dict) -> list[str] | None:
    """Returns:
        The absolute folders of the gitlinks in the index of the whole
        repository that hold a .git entry, the submodules git status and
        git diff enter, as git ls-files lists them without refreshing the
        index; None when the call fails, also outside a work tree, or
        outlasts CONFIG_SECONDS.
    """
    try:
        done = subprocess.run([*staged_diff.SAFE, "ls-files", "--stage", "-z", "--", ":/"], cwd=directory, capture_output=True, timeout=CONFIG_SECONDS,
                              check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode:
        return None
    paths = [record.partition(b"\t")[2].decode("utf-8", "surrogateescape") for record in done.stdout.split(b"\0") if record.startswith(GITLINK)]
    folders = [os.path.normpath(os.path.join(directory, path)) for path in paths]
    return [folder for folder in folders if os.path.lexists(os.path.join(folder, ".git"))]


def reaches_filter(directory: str, env: dict, depth: int) -> bool:
    """Args:
        depth: how many levels of submodules below directory are checked.

    Returns:
        Whether configured() holds in directory or, through gitlinks(), in
        a submodule down to depth levels; also when gitlinks() fails, finds
        more than SUBMODULE_LIMIT, or finds one below depth.
    """
    if configured(directory, env):
        return True
    folders = gitlinks(directory, env)
    if folders is None or len(folders) > SUBMODULE_LIMIT or (folders and depth == 0):
        return True
    return any(reaches_filter(folder, env, depth - 1) for folder in folders)


def filtered(directory: str) -> bool:
    """Args:
        directory: the absolute directory the line runs in.

    Returns:
        Whether git may run a filter driver of the repository's own there,
        or of a submodule it enters: reaches_filter() down SUBMODULE_DEPTH
        levels, run in staged_diff.git_env() with the account's own home and
        global config.
    """
    if not directory.startswith("/"):
        return True
    env = {**{key: value for key, value in staged_diff.git_env().items() if key != "GIT_CONFIG_GLOBAL"}, "HOME": str(staged_diff.ACCOUNT_HOME)}
    return reaches_filter(directory, env, SUBMODULE_DEPTH)


def git_grant(command: str, directory: str) -> str | None:
    """Args:
        command: the line the hook is asked to run.
        directory: the absolute directory it runs in.

    Returns:
        command_grant() of the line, None for a read-only git verb while
        filtered() holds for its directory; GRANTS commit as is.
    """
    grant = command_grant(command)
    return None if grant and grant != GRANTS["commit"] and filtered(directory) else grant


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
