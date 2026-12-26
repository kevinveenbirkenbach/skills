from __future__ import annotations

import hashlib
import os
import re
from types import ModuleType

SETUP = frozenset({"cd", "pushd", "set", "source", ".", "export", "umask", "shopt", "trap"})
PYTEST = frozenset({"pytest", "py.test"})
XDIST = frozenset({"-n", "--numprocesses"})
XDIST_LONG = "--numprocesses="
ADDOPTS = "PYTEST_ADDOPTS="
JOINER = " + "
ROW_PREFIX = "row-"
DIGEST_CHARS = 16
TRAP = "trap"
EVAL = "eval"
SOURCES = frozenset({"source", "."})
HERE_STRING = "<<<"
HERE_MARK = "kvbherestring"
CODE_FLAG = re.compile(r"-[A-Za-z]*[eEp][A-Za-z]*|--(?:eval|print)(?:=.*)?", re.DOTALL)
UNREAD = re.compile(r"\$|[<>]\(|(?<![\w./-])(?:BASH_)?ENV(?![\w./-])")
UNWRAPPED = frozenset({"builtin", "coproc"})
SYSTEMD_RUN = "systemd-run"
SYSTEMD_RUN_VALUES = frozenset({
    "-p", "--property", "-u", "--unit", "--description", "--slice", "-E", "--setenv", "--uid", "--gid", "-M", "--machine",
    "-H", "--host", "-C", "--capsule", "--nice", "--working-directory", "--service-type", "--timer-property",
    "--path-property", "--socket-property", "--on-active", "--on-boot", "--on-startup", "--on-unit-active",
    "--on-unit-inactive", "--on-calendar",
})


def command_words(argv: list[str], watch: ModuleType) -> list[str]:
    """Args:
        argv: the command as held.
        watch: the kvb-org-organize watch module.

    Returns:
        The command a wrapper runs: watch.program() unwrapped, the first simple
        command of `sh -c` code that is no setup such as cd, set or source,
        the tail after `--` of a Python script such as gate.py hold or
        operator.py granted, the command of `systemd-run` (scope_tail()).
    """
    run = watch.program(argv) or argv
    code = watch.inline_code(run)
    inner = first_command(code, watch) if code is not None else script_tail(run, watch) or scope_tail(run)
    return run if inner is None else command_words(inner, watch)


def simple(code: str, watch: ModuleType) -> list[list[str]]:
    """Returns:
        Every simple command of the shell code that is no SETUP,
        watch.program() unwrapped; [] for an unbalanced quote.
    """
    try:
        return [part for part in map(watch.program, watch.segments(code)) if part and os.path.basename(part[0]) not in SETUP]
    except ValueError:
        return []


def first_command(code: str, watch: ModuleType) -> list[str] | None:
    parts = simple(code, watch)
    return parts[0] if parts else None


def script_tail(run: list[str], watch: ModuleType) -> list[str] | None:
    if len(run) > 2 and watch.PYTHON.fullmatch(os.path.basename(run[0])) and run[1].endswith(".py") and "--" in run[2:-1]:
        return run[run.index("--", 2) + 1 :]
    return None


def scope_tail(run: list[str]) -> list[str] | None:
    """Returns:
        The command `systemd-run` starts (such as `systemd-run --user --scope
        -p MemoryMax=30G -- pytest`): the words after its `--`, else after its
        options and the values of SYSTEMD_RUN_VALUES; None for another
        program or a systemd-run without a command.
    """
    if not run or os.path.basename(run[0]) != SYSTEMD_RUN:
        return None
    rest = run[1:]
    if "--" in rest:
        return rest[rest.index("--") + 1 :] or None
    at = 0
    while at < len(rest) and rest[at].startswith("-"):
        at += 2 if rest[at] in SYSTEMD_RUN_VALUES else 1
    return rest[at:] or None


def aliases(repo: str, argv: list[str], cwd: str | None, watch: ModuleType, history: ModuleType) -> tuple[str, ...]:
    """Args:
        repo: the repository the hold's workdir belongs to.
        argv: the command as held.
        cwd: the directory the hold runs it in, None when unknown
            (runner_signature()).
        watch: the kvb-org-organize watch module.
        history: the kvb-org-queue history module (history.signature()).

    Returns:
        `<repo>: <runner_signature or else history.signature of
        command_words>`, then `<repo>: <history.signature>`, the signature
        history rows before the runner naming carry, when it differs.
    """
    words = command_words(argv, watch)
    plain = f"{repo}: {history.signature(words)}"
    runner = runner_signature(words, argv, cwd, watch)
    return (plain,) if runner is None else tuple(dict.fromkeys((f"{repo}: {runner}", plain)))


def row_steps(code: str, watch: ModuleType, history: ModuleType) -> list[list[str]] | None:
    """Returns:
        Every simple command of the shell code, watch.program() unwrapped
        and SETUP left out, with row_steps() of the code it runs (pieces())
        in its place; None, unsignable, at any depth for code
        watch.segments() cannot split, a command substitution, UNREAD in
        what exposed() keeps, and a command whose code row_steps() does not
        read.
    """
    marked = watch.marked_heredocs(code.replace(HERE_STRING, f" {HERE_MARK} "))[0]
    plain, codes = watch.substituted(watch.uncommented(marked))
    if codes or UNREAD.search(exposed(plain)):
        return None
    try:
        parts = [here_strings(words, watch) for words in watch.segments(plain)]
    except ValueError:
        return None
    found: list[list[str]] = []
    for run, bodies in parts:
        got = pieces(run, bodies, watch, history)
        if got is None:
            return None
        for piece in got:
            nested = [piece] if isinstance(piece, list) else row_steps(piece, watch, history)
            if nested is None:
                return None
            found += nested
    return found


def here_strings(words: list[str], watch: ModuleType) -> tuple[list[str], list[str]]:
    """Returns:
        The words without each HERE_MARK and the word behind it,
        watch.program() unwrapped, and those words: the here-strings.
    """
    kept: list[str] = []
    bodies: list[str] = []
    rest = iter(words)
    for word in rest:
        if word == HERE_MARK:
            bodies.append(next(rest, ""))
        else:
            kept.append(word)
    return watch.program(kept), bodies


def pieces(run: list[str], bodies: list[str], watch: ModuleType, history: ModuleType) -> list[list[str] | str] | None:
    """Args:
        run: a simple command from its program on.
        bodies: its here-strings.

    Returns:
        Behind UNWRAPPED and the name of a coproc group, its step, a sourced
        file as `bash <file> ...`, or else the code it runs: the action of a
        TRAP, the arguments of EVAL, the -c code of a shell and the
        here-strings and heredocs a shell reads; None for a shell reading
        code from elsewhere, for interpreted() and for a source of anything
        but a file word; [] for SETUP.
    """
    while run and run[0] in UNWRAPPED:
        run = watch.program(run[2:] if run[2:3] == ["{"] else run[1:])
    name = os.path.basename(run[0]) if run else ""
    inline = watch.inline_code(run)
    if name == TRAP:
        return [next((word for word in run[1:] if word != "--"), "")]
    if name == EVAL:
        return [" ".join(run[1:])]
    if inline is not None:
        return [inline]
    if watch.reads_stdin(run):
        return [*bodies, *watch.fed_bodies([run])] or None
    if interpreted(run, watch, history):
        return None
    if name in SOURCES:
        return [["bash", *run[1:]]] if run[1:2] and not run[1].startswith("-") else None
    return [run] if run and name not in SETUP else []


def interpreted(run: list[str], watch: ModuleType, history: ModuleType) -> bool:
    """Returns:
        Whether run is an interpreter of history.INTERPRETERS but a shell
        that takes its code inline (python's -c, CODE_FLAG) or on stdin, not
        from a file.
    """
    name = os.path.basename(run[0]) if run else ""
    if not history.INTERPRETERS.fullmatch(name) or name in watch.SHELLS:
        return False
    args = [word for word in run[1:] if not watch.MARK_WORD.fullmatch(word)]
    if watch.PYTHON.fullmatch(name):
        return watch.python_target(args)[0] in ("", "-")
    script = next((at for at, word in enumerate(args) if word == "-" or not word.startswith("-")), None)
    return script is None or args[script] == "-" or any(CODE_FLAG.fullmatch(word) for word in args[:script])


def exposed(code: str) -> str:
    """Returns:
        The shell code with every character the shell takes literally
        blanked: the text of single quotes and each character a backslash
        escapes.
    """
    shown: list[str] = []
    quote, escaped = "", False
    for char in code:
        literal = escaped or quote == "'" and char != "'"
        if escaped:
            escaped = False
        elif quote == "'":
            quote = "" if char == "'" else quote
        elif char == "\\":
            escaped = True
        elif char == '"' and quote == '"' or char in "'\"" and not quote:
            quote = "" if quote else char
        shown.append(" " if literal else char)
    return "".join(shown)


def step_signature(step: list[str], watch: ModuleType, history: ModuleType) -> str:
    """Returns:
        history.signature() of the command_words() of step behind its
        program and, for an interpreter of history.INTERPRETERS, its first
        operand, both as written.
    """
    words = command_words(step, watch)
    script = next((word for word in words[1:] if not word.startswith("-")), "") if history.INTERPRETERS.fullmatch(os.path.basename(words[0])) else ""
    return " ".join(word for word in (words[0], script, history.signature(words)) if word)


def row_aliases(repo: str, command: str, watch: ModuleType, history: ModuleType) -> tuple[str, ...]:
    """Args:
        repo: the repository the hold's workdir belongs to.
        command: the command line of a hub runner row (hubrows.command()).
        watch: the kvb-org-organize watch module.
        history: the kvb-org-queue history module.

    Returns:
        (`<repo>: ROW_PREFIX<the first DIGEST_CHARS of the sha256>`,) over
        step_signature() of each of row_steps(), joined by JOINER (requirements
        287 and 279); () for a row that holds HERE_MARK or
        watch.HEREDOC_MARK, has no step, or row_steps() finds unsignable.
    """
    steps = None if HERE_MARK in command or watch.HEREDOC_MARK in command else row_steps(command, watch, history)
    if not steps:
        return ()
    signed = JOINER.join(step_signature(step, watch, history) for step in steps)
    return (f"{repo}: {ROW_PREFIX}{hashlib.sha256(signed.encode(errors='surrogatepass')).hexdigest()[:DIGEST_CHARS]}",)


def runner_signature(words: list[str], argv: list[str], cwd: str | None, watch: ModuleType) -> str | None:
    """Args:
        words: the command, command_words() of argv.
        argv: the command as held; a PYTEST_ADDOPTS= word in it adds its
            options before the command's own.
        cwd: the directory the hold runs it in, None when unknown; a
            discover run then counts by its pattern alone
            (watch.one_discovered()).
        watch: the kvb-org-organize watch module.

    Returns:
        `<runner> files=N` when each of the N tests a pytest or unittest run
        names is one file or module, a discover pattern only when exactly
        one file below its start directory matches it, else `<runner>
        paths=N` (0 for the whole suite), then ` workers=W` for the last
        pytest-xdist count; None for other commands. One test file and a
        suite never share what they learn.
    """
    name, args = watch.tool(words)
    named = tests_named(name, args, watch)
    if named is None:
        return None
    if name == "unittest" and args[:1] == ["discover"]:
        prefix = argv[: argv.index(words[0])] if words[0] in argv else []
        files = watch.one_discovered(args[1:], watch.started_in(prefix, cwd))
    else:
        files = bool(named) and all(name == "unittest" or watch.TEST_FILE.fullmatch(test) for test in named)
    shape = f"{'unittest' if name == 'unittest' else 'pytest'} {'files' if files else 'paths'}={len(named)}"
    count = workers([*addopts(argv), *args]) if name in PYTEST else None
    return shape if count is None else f"{shape} workers={count}"


def addopts(argv: list[str]) -> list[str]:
    found = [word[len(ADDOPTS):] for word in argv if word.startswith(ADDOPTS)]
    return found[-1].split() if found else []


def tests_named(name: str, args: list[str], watch: ModuleType) -> list[str] | None:
    if name in PYTEST:
        return watch.operands(args, watch.PYTEST_VALUE_OPTIONS)
    if name != "unittest":
        return None
    if args[:1] == ["discover"]:
        return watch.discover_patterns(args[1:])
    return watch.operands(args, watch.UNITTEST_VALUE_OPTIONS)


def workers(args: list[str]) -> str | None:
    found = None
    for at, word in enumerate(args):
        if word in XDIST and at + 1 < len(args):
            found = args[at + 1]
        elif word.startswith(XDIST_LONG):
            found = word[len(XDIST_LONG):]
        elif word.startswith("-n") and not word.startswith("--") and len(word) > 2:
            found = word[2:].removeprefix("=")
    return found
