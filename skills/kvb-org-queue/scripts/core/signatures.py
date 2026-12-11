from __future__ import annotations

import functools
import os
import re
import shlex
import subprocess
from pathlib import Path

from kvbq_common import (
    ADDOPTS,
    ALIASES,
    CLAIMS,
    COMPOSE_FILES,
    COMPOSE_NAME,
    PROJECT_CHARS,
    PROJECT_ENV,
    PYTEST,
    SETUP,
    SLOT,
    SLOT_ENV,
    SLOT_FILES,
    STACK,
    XDIST,
    XDIST_LONG,
    history,
    watch,
)


@functools.cache
def repository(path: str) -> str:
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=path, capture_output=True, text=True, check=False,
        )
    except OSError:
        return os.path.basename(path)
    if common.returncode != 0:
        return os.path.basename(path)
    return os.path.basename(os.path.dirname(common.stdout.strip()))


def command_words(argv: list[str]) -> list[str]:
    """Returns:
        The command a wrapper runs: watch.program() unwrapped, the first simple
        command of `sh -c` code that is no setup such as cd, set or source,
        the tail after `--` of a Python script such as gate.py hold or
        operator.py granted.
    """
    run = watch.program(argv) or argv
    code = watch.inline_code(run)
    inner = first_command(code) if code is not None else script_tail(run)
    return run if inner is None else command_words(inner)


def first_command(code: str) -> list[str] | None:
    try:
        parts = [part for part in map(watch.program, watch.segments(code)) if part and os.path.basename(part[0]) not in SETUP]
    except ValueError:
        return None
    return parts[0] if parts else None


def script_tail(run: list[str]) -> list[str] | None:
    if len(run) > 2 and watch.PYTHON.fullmatch(os.path.basename(run[0])) and run[1].endswith(".py") and "--" in run[2:-1]:
        return run[run.index("--", 2) + 1 :]
    return None


def aliases(workdir: str, argv: list[str], cwd: str | None) -> tuple[str, ...]:
    """Args:
        workdir: the hold's workdir, which names the repository.
        argv: the command as held.
        cwd: the directory the hold runs it in, None when unknown
            (runner_signature()).

    Returns:
        `<repository>: <runner_signature or else history.signature of
        command_words>`, then `<repository>: <history.signature>`, the
        signature history rows before the runner naming carry, when it
        differs. The repository is the directory holding the main checkout's
        .git, so every worktree of one repository shares it, else the
        workdir's name; one make test of two repositories stays apart.
    """
    words = command_words(argv)
    repo = repository(workdir)
    plain = f"{repo}: {history.signature(words)}"
    runner = runner_signature(words, argv, cwd)
    return (plain,) if runner is None else tuple(dict.fromkeys((f"{repo}: {runner}", plain)))


def runner_signature(words: list[str], argv: list[str], cwd: str | None) -> str | None:
    """Args:
        words: the command, command_words() of argv.
        argv: the command as held; a PYTEST_ADDOPTS= word in it adds its
            options before the command's own.
        cwd: the directory the hold runs it in, None when unknown; a
            discover run then counts by its pattern alone
            (watch.one_discovered()).

    Returns:
        `<runner> files=N` when each of the N tests a pytest or unittest run
        names is one file or module, a discover pattern only when exactly
        one file below its start directory matches it, else `<runner>
        paths=N` (0 for the whole suite), then ` workers=W` for the last
        pytest-xdist count; None for other commands. One test file and a
        suite never share what they learn.
    """
    name, args = watch.tool(words)
    named = tests_named(name, args)
    if named is None:
        return None
    if name == "unittest" and args[:1] == ["discover"]:
        files = discovered(words, argv, args, cwd)
    else:
        files = each_file(name, named)
    shape = f"{'unittest' if name == 'unittest' else 'pytest'} {'files' if files else 'paths'}={len(named)}"
    count = workers([*addopts(argv), *args]) if name in PYTEST else None
    return shape if count is None else f"{shape} workers={count}"


def discovered(words: list[str], argv: list[str], args: list[str], cwd: str | None) -> object:
    prefix = argv[: argv.index(words[0])] if words[0] in argv else []
    return watch.one_discovered(args[1:], watch.started_in(prefix, cwd))


def each_file(name: str, named: list[str]) -> object:
    return bool(named) and all(name == "unittest" or watch.TEST_FILE.fullmatch(test) for test in named)


def addopts(argv: list[str]) -> list[str]:
    found = [word[len(ADDOPTS):] for word in argv if word.startswith(ADDOPTS)]
    return found[-1].split() if found else []


def tests_named(name: str, args: list[str]) -> list[str] | None:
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


def aliases_of(entry: dict) -> tuple[str, ...]:
    """Returns:
        The aliases the holder stored at enqueue, in the directory the
        command starts in, else (an entry of older code, whose directory is
        unknown) those derived here.
    """
    if ALIASES in entry:
        return tuple(entry[ALIASES])
    return aliases(entry["workdir"], shlex.split(entry["cmd"]), None)


def key_of(entry: dict) -> tuple[str, tuple[str, ...]]:
    return entry["kind"], aliases_of(entry)


def claims_of(path: str) -> list[str]:
    """Returns:
        What a job whose workdir is path holds alone: path, then
        `stack:<project>` when path holds a compose file, the project being
        COMPOSE_PROJECT_NAME of path/.env, else the top-level `name:` of the
        first of COMPOSE_FILES there, else the name of path normalized as
        docker compose normalizes it, then `slot:<n>` for the
        INFINITO_INSTANCE of the first of SLOT_FILES below path that pins
        one, so custom.env wins and an unpinned core checkout holds the slot
        of its default.env.
    """
    slots = slot_of(path)
    files = tuple(name for name in COMPOSE_FILES if os.path.isfile(os.path.join(path, name)))
    if not files:
        return [path, *slots]
    named = [value for value in pinned(path, PROJECT_ENV, (".env",)) if value][-1:]
    named = named or [value for value in pinned(path, COMPOSE_NAME, files[:1]) if value][:1]
    project = named[-1] if named else "".join(PROJECT_CHARS.findall(os.path.basename(path).lower()))
    return [path, f"{STACK}{project.lstrip('_-')}", *slots]


def slot_of(path: str) -> list[str]:
    for name in SLOT_FILES:
        found = [value for value in pinned(path, SLOT_ENV, (name,)) if value]
        if found:
            return [f"{SLOT}{found[-1]}"]
    return []


def pinned(path: str, key: re.Pattern, names: tuple[str, ...]) -> list[str]:
    """Returns:
        The values the env files names below path give the key, unquoted,
        in file order; an unreadable file gives none.
    """
    found: list[str] = []
    for name in names:
        try:
            found += [value.strip().strip("\"'") for value in key.findall(Path(path, name).read_text(encoding="utf-8"))]
        except (OSError, UnicodeDecodeError):
            continue
    return found


def claims(entry: dict) -> list[str]:
    """Returns:
        The claims stored at enqueue (claims_of(); the workdir alone for an
        entry an older queue stored without them).
    """
    return entry[CLAIMS] if CLAIMS in entry else [entry["workdir"]]


def workdir() -> str:
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
        )
    except OSError:
        return os.path.realpath(os.getcwd())
    path = top.stdout.strip() if top.returncode == 0 else ""
    return os.path.realpath(path or os.getcwd())
