from __future__ import annotations

import functools
import itertools
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from kvbq_common import (
    ALIASES,
    CLAIMS,
    COMPOSE_FILES,
    COMPOSE_NAME,
    IONICE,
    NICE,
    PROJECT_CHARS,
    PROJECT_ENV,
    SLOT,
    SLOT_ENV,
    SLOT_FILES,
    STACK,
    STACK_COMMAND,
    history,
    hubrows,
    signing,
    watch,
)

DEPLOY_TARGET = "deploy_target"
TARGET_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}")
LIMIT_FLAGS = ("-l", "--limit")
LIMIT_JOINED = re.compile(r"(?:--limit=|-l)(.+)")
SHELLS = frozenset({"sh", "bash", "dash", "zsh"})
SCRIPT_FLAG = re.compile(r"-[A-Za-z]*c[A-Za-z]*")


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


@functools.cache
def origin(path: str) -> str:
    """Returns:
        The name of the repository path was cloned from: the last component
        of its remote.origin.url without a `.git` suffix, so every sidetree
        of one repository shares it; repository() of path without an
        origin (requirement 337, decision 4).
    """
    try:
        url = subprocess.run(["git", "config", "--get", "remote.origin.url"], cwd=path, capture_output=True, text=True, check=False)
    except OSError:
        return repository(path)
    name = os.path.basename(url.stdout.strip().rstrip("/").replace(":", "/")).removesuffix(".git")
    return name if url.returncode == 0 and name else repository(path)


def aliases(workdir: str, argv: list[str], cwd: str | None) -> tuple[str, ...]:
    """Args:
        workdir: the hold's workdir, which names the repository.
        argv: the command as held.
        cwd: the directory the hold runs it in, None when unknown.

    Returns:
        signing.aliases() under the repository (repository()): the
        directory holding the main checkout's .git, so every worktree of one
        repository shares it, else the workdir's name; one make test of two
        repositories stays apart.
    """
    return signing.aliases(repository(workdir), argv, cwd, watch, history)


def discovered(words: list[str], argv: list[str], args: list[str], cwd: str | None) -> object:
    prefix = argv[: argv.index(words[0])] if words[0] in argv else []
    return watch.one_discovered(args[1:], watch.started_in(prefix, cwd))


def each_file(name: str, named: list[str]) -> object:
    return bool(named) and all(name == "unittest" or watch.TEST_FILE.fullmatch(test) for test in named)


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


def claims_for(path: str, command: str) -> list[str]:
    """Args:
        path: the job's workdir.
        command: the job's command line.

    Returns:
        claims_of(path) when the command can reach a compose stack or slot
        (STACK_COMMAND: make, docker, compose, podman, act, swarm), else the
        workdir alone, so a scan, pytest or lint run never waits behind
        another worktree's stack.
    """
    return claims_of(path) if STACK_COMMAND.search(command) else [path]


def inline_script(words: list[str]) -> str | None:
    shell = next((at for at, word in enumerate(words) if os.path.basename(word) in SHELLS), None)
    options = list(itertools.takewhile(lambda word: word.startswith("-"), words[shell + 1:])) if shell is not None else []
    flag = next((at for at, word in enumerate(options) if SCRIPT_FLAG.fullmatch(word)), None)
    script = None if flag is None else shell + flag + 2
    return None if script is None else words[script] if script < len(words) else ""


def deploy_target(argv: list[str]) -> str | None:
    """Args:
        argv: the job's command, its innermost inline shell script (bash
            -lc '...') read in its place.

    Returns:
        The value of its first -l or --limit option, given as the next word
        or joined, when that is one TARGET_HOST: the host the hub's galaxy
        lights for the job once it is a history row (406 decision 9); None
        for none, a pattern or a script that does not split. The hub's
        galaxy/stations.py target_of() reads a running job's command alike.
    """
    words, script = argv, inline_script(argv)
    while script is not None:
        try:
            words = shlex.split(script)
        except ValueError:
            return None
        script = inline_script(words)
    found = limit_value(words)
    return found if found is not None and TARGET_HOST.fullmatch(found) else None


def target_field(argv: list[str]) -> dict:
    found = deploy_target(argv)
    return {} if found is None else {DEPLOY_TARGET: found}


def limit_value(words: list[str]) -> str | None:
    for at, word in enumerate(words):
        if word in LIMIT_FLAGS:
            return words[at + 1] if at + 1 < len(words) else None
        joined = LIMIT_JOINED.fullmatch(word)
        if joined:
            return joined.group(1)
    return None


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
        entry an older queue stored without them), the workdir dropped for
        an entry of hubrows.OPERATOR_KIND: a hub row that waits on a human
        neither holds nor waits in its workdir's line.
    """
    stored = entry[CLAIMS] if CLAIMS in entry else [entry["workdir"]]
    return [c for c in stored if c != entry["workdir"]] if entry["kind"] == hubrows.OPERATOR_KIND else stored


def niced(command: list[str], held_nice: int) -> list[str]:
    """Args:
        command: the held command's argv.
        held_nice: load_limits.held_nice (heat()): 1 lets held jobs yield,
            0 runs them plain ("Jobs nachrangig" off, requirement 308).

    Returns:
        With held_nice 1 the argv behind `nice -n 10` and, where it exists,
        `ionice -c3`, so a held job yields CPU and disk to the operator's
        live sessions; both exec, so the child keeps the pid the queue
        records. With 0 the argv unchanged.
    """
    if not held_nice:
        return list(command)
    return [*NICE, *(IONICE if shutil.which(IONICE[0]) else ()), *command]


def workdir() -> str:
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False
        )
    except OSError:
        return os.path.realpath(os.getcwd())
    path = top.stdout.strip() if top.returncode == 0 else ""
    return os.path.realpath(path or os.getcwd())


@functools.cache
def branch(path: str) -> str | None:
    """Returns:
        The branch checked out at path, None outside git or on a detached
        HEAD.
    """
    try:
        head = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=path, capture_output=True, text=True, check=False)
    except OSError:
        return None
    name = head.stdout.strip()
    return name if head.returncode == 0 and name and name != "HEAD" else None
