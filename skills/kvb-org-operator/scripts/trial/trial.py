"""Returns:
    tried(): what stops an operator row before it runs (requirement 455).
    operator.py asks at add, before the operator sees the row.
"""

from __future__ import annotations

import errno
import importlib.util
import os
import pwd
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

OWN_PATHS = frozenset({"uv", "uvx", "poetry", "pdm", "pipenv", "coverage", "npx", "pnpx", "bunx"})
ASSIGNING = frozenset({"", "env", "sudo"})
SOURCING = frozenset({"source", "."})
SHELL_SECONDS = 10
OTHER_SCRIPTS = {"node": re.compile(r".+\.[cm]?js"), "perl": re.compile(r".+\.pl"), "ruby": re.compile(r".+\.rb")}
ROOT_PATH = ("/usr/local/sbin", "/usr/sbin", "/sbin")
PUSH_TOOLS = ("gipsn", "git-sign-push")
APPROVAL = "approval.py"
OWN_EDITOR = re.compile(r"(?:core|sequence)\.editor=(.*)", re.IGNORECASE | re.DOTALL)
GIT_FOLDERS = frozenset({"--git-dir", "--work-tree"})
GIT_VALUED = GIT_FOLDERS | {"-C", "-c", "--namespace", "--config-env"}
MISSING = (errno.ENOENT, errno.ENOTDIR)
NO_PROGRAM = "names no program on PATH ({name!r})"
NO_FILE = "names no file: {path} does not exist"
NO_FOLDER = "names no folder: {path} does not exist"
NOT_RUN = "names a program that may not run: {path} is not executable"
MAYBE = "; an earlier step may make it, or the row goes another way"
UNASKED = "names no program on PATH ({name!r}), and the shell gave no answer whether it knows it"
UNSPLIT = "the steps of the row cannot be told apart here"
HIDDEN = "{path} cannot be looked at here ({reason})"


class Row(NamedTuple):
    """Args:
        command: the row's command as stored.
        directory: the folder it starts in.
        commands: the words of every simple command it runs, here or in a
            container or on another host.
        attended: whether a terminal runs it, where the operator can answer.
        gated: whether a gate holds it, so files and servers may change
            before it runs.
    """

    command: str
    directory: str
    commands: list[list[str]]
    attended: bool
    gated: bool


class Found(NamedTuple):
    """Args:
        refusal: the first reason the row must not run, None to go on.
        untried: what could not be tried, for the row to say.
    """

    refusal: str | None
    untried: list[str]


def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_operator_{name}", Path(__file__).resolve().with_name(f"{name}.py"))
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = loaded
    spec.loader.exec_module(loaded)
    return loaded


LINES = sibling("lines")
SHELL_WORDS, Step = LINES.SHELL_WORDS, LINES.Step


def syntax_problem(command: str) -> str | None:
    shell = next(found for found in map(shutil.which, ("bash", "sh")) if found)
    done = subprocess.run([shell, "-n"], input=f"{command}\n", capture_output=True, text=True, check=False)
    if done.returncode == 0:
        return None
    said = next(iter(done.stderr.strip().splitlines()), f"exit {done.returncode}")
    return f"does not parse as a shell command: {said.partition(': ')[2] or said}"


def missing(path: str) -> str | None:
    """Returns:
        "" for a path that does not exist, why it cannot be looked at, None
        for one that is there.
    """
    try:
        os.stat(path)
    except OSError as error:
        return "" if error.errno in MISSING else error.strerror or type(error).__name__
    return None


def programs_of(step: Step, watch: ModuleType) -> list[str]:
    """Returns:
        The wrappers in front of the step's program and the program itself,
        but for one a wrapper of OWN_PATHS looks up on a path of its own. A
        NAME=value is none of them where no wrapper but ASSIGNING takes it.
    """
    front = [""]
    for word in step.words[: len(step.words) - len(step.run)]:
        name = os.path.basename(word)
        if name in watch.WRAPPERS and not (watch.ASSIGNMENT.fullmatch(word) and os.path.basename(front[-1]) in ASSIGNING):
            front.append(word)
    front.pop(0)
    own = any(os.path.basename(word) in OWN_PATHS for word in front)
    return [*front, *([] if own else step.run[:1])]


def program_problem(step: Step, name: str) -> tuple[bool, str] | None:
    """Args:
        name: a word of programs_of(); without the known names of the step
            only a path is judged.
    """
    if name in step.made or not LINES.PLAIN.fullmatch(name):
        return None
    if "/" in name:
        return path_problem(LINES.placed(step.folder, name))
    return None if step.known is None or name in step.known else name_problem(step, name)


def path_problem(path: str | None) -> tuple[bool, str] | None:
    if path is None:
        return None
    return file_problem(path, NO_FILE) or (None if os.access(path, os.X_OK) else (True, NOT_RUN.format(path=path)))


def name_problem(step: Step, name: str) -> tuple[bool, str] | None:
    front = map(os.path.basename, step.words[: len(step.words) - len(step.run)])
    where = os.pathsep.join([*os.get_exec_path(), *(ROOT_PATH if "sudo" in front else ())])
    if shutil.which(name, path=where):
        return None
    known = shell_knows(name)
    return None if known else (known is False, (UNASKED if known is None else NO_PROGRAM).format(name=name))


def shell_knows(name: str) -> bool | None:
    """Returns:
        Whether the operator's own shell, which runs the row, finds the name
        among its aliases and functions or on its own PATH; None without an
        answer.
    """
    shell = {"SHELL": pwd.getpwuid(os.geteuid()).pw_shell, **os.environ}["SHELL"]
    try:
        code, _ = sibling("childrun").ended([shell, "-ic", f"type {name}"], "/", dict(os.environ), SHELL_SECONDS)
    except OSError:
        return None
    return None if code is None else code == 0


def file_problem(path: str, words: str) -> tuple[bool, str] | None:
    why = missing(path)
    if why is None:
        return None
    return (False, HIDDEN.format(path=path, reason=why)) if why else (True, words.format(path=path))


def sourced(run: list[str], _: ModuleType) -> str | None:
    return next(iter(run[1:]), None)


def shell_script(run: list[str], watch: ModuleType) -> str | None:
    if watch.inline_code(run) is not None or any(watch.STDIN_FLAG.fullmatch(word) for word in run[1:]):
        return None
    return next(iter(watch.shell_operands(run[1:])), None)


def python_script(run: list[str], watch: ModuleType) -> str | None:
    target, rest = watch.python_target(run[1:])
    head = run[1 : len(run) - len(rest)]
    return target if head[-1:] == [target] and not {"-m", "-"} & set(head) else None


def other_script(run: list[str], watch: ModuleType) -> str | None:
    suffix = OTHER_SCRIPTS[watch.bare(run[0])]
    return next((word for word in run[1:] if suffix.fullmatch(word)), None)


def reader_of(name: str, watch: ModuleType) -> Callable[[list[str], ModuleType], str | None] | None:
    if name in SOURCING:
        return sourced
    if name in watch.SHELLS:
        return shell_script
    if watch.PYTHON.fullmatch(name):
        return python_script
    return other_script if name in OTHER_SCRIPTS else None


def script_at(run: list[str], watch: ModuleType) -> int | None:
    """Returns:
        Where the script stands that a shell, python, source, node, perl or
        ruby runs, 0 for a program given by its path; None for neither.
    """
    if not run:
        return None
    reader = reader_of(watch.bare(run[0]), watch)
    if reader is None:
        return 0 if "/" in run[0] else None
    script = reader(run, watch)
    return run.index(script, 1) if script else None


def judged(step: Step, problem: tuple[bool, str]) -> tuple[bool, str]:
    certain, why = problem
    return problem if step.sure or not certain else (False, f"{why}{MAYBE}")


def step_problems(step: Step, watch: ModuleType) -> Iterator[tuple[bool, str]]:
    yield from filter(None, (program_problem(step, name) for name in programs_of(step, watch)))
    at = script_at(step.run, watch)
    script = step.run[at] if at else step.run[1] if step.run[:1] == ["cd"] and step.run[1:] else None
    if script is None or script in step.made:
        return
    path = LINES.placed(step.folder, script)
    found = path and file_problem(path, NO_FILE if at else NO_FOLDER)
    if found:
        yield found


def input_problems(row: Row, steps: list[Step], watch: ModuleType) -> Iterator[tuple[bool, str]]:
    shown = LINES.shown_of(LINES.plain_of(row.command, watch)[0], watch)
    if LINES.UNREADABLE.search(shown) or any(step.run[:1] == ["cd"] for step in steps):
        return
    for found in LINES.READ_IN.finditer(shown):
        *_, step = LINES.steps_of(LINES.Line(f"{shown[: found.start()]} -", row.directory, (), True, SHELL_WORDS), watch)
        path = None if found[1] in step.made else LINES.placed(row.directory, found[1])
        problem = path and file_problem(path, NO_FILE)
        if problem:
            yield judged(step, problem)


def local_problems(row: Row, steps: list[Step], watch: ModuleType) -> Iterator[tuple[bool, str]]:
    """Yields:
        (True, reason) for each program, script, folder or redirected input
        the row names and this machine lacks, (False, reason) for one it
        keeps from being looked at or an earlier step may still make. What an
        earlier step names or writes, what only the shell can read and what
        runs in a container or on another host is no finding.
    """
    folder = file_problem(row.directory, NO_FOLDER)
    if folder:
        yield folder
        return
    for step in steps:
        yield from (judged(step, problem) for problem in step_problems(step, watch))
    yield from input_problems(row, steps, watch)


def git_words(folder: str | None, rest: list[str]) -> tuple[str | None, list[str]]:
    """Args:
        folder: the folder the call starts in.
        rest: its words behind git.

    Returns:
        The folder it works in, None when only the shell knows it or it names
        its repository by one of GIT_FOLDERS, and its words from the git
        command on.
    """
    while rest[:1] and rest[0].startswith("-"):
        name = rest[0].partition("=")[0]
        if name == "-C":
            folder = LINES.placed(folder, "".join(rest[1:2]))
        elif name in GIT_FOLDERS:
            folder = None
        rest = rest[2 if rest[0] in GIT_VALUED else 1 :]
    return folder, rest


def git_call(step: Step) -> tuple[str | None, str, list[str]]:
    """Returns:
        The folder, git command and arguments of a git step, the push of
        approval.py, a PUSH_TOOLS alias or gh pr merge as one; an empty
        command for any other step.
    """
    names = [os.path.basename(word) for word in step.run]
    if names[:1] == ["git"]:
        folder, rest = git_words(step.folder, step.run[1:])
        return folder, "".join(rest[:1]), rest[1:]
    if names[:1] and names[0] in PUSH_TOOLS:
        return step.folder, "push", []
    if [*names[:1], *step.run[1:3]] == ["gh", "pr", "merge"]:
        return "/", "pr merge", step.run[3:]
    at = names.index(APPROVAL) + 1 if APPROVAL in names[:3] else len(names)
    return ("/", "approval push", step.run[at + 1 :]) if names[at : at + 1] == ["push"] else (None, "", [])


def server_problems(steps: list[Step]) -> Iterator[tuple[bool, str]]:
    server = sibling("serverstate")
    calls = []
    for step in steps:
        folder, name, args = git_call(step)
        if name not in server.STEPS:
            continue
        if folder is None or not os.path.isdir(folder):
            yield False, server.UNREAD.format(step=name)
            continue
        calls.append(server.Call(folder, name, args, step.followed))
    yield from server.compared(calls, sibling("childrun"))


def check_problems(row: Row, steps: list[Step], watch: ModuleType, pins: ModuleType) -> Iterator[tuple[bool, str]]:
    offered = sibling("offered")
    calls = []
    for step in steps:
        at = None if watch.pinned_argv(step.run) else script_at(step.run, watch)
        path = None if at is None or step.folder is None else LINES.placed(step.folder, step.run[at])
        if path is None or step.run[0] in SOURCING:
            continue
        front = step.words[: len(step.words) - len(step.run)]
        given = None if any(watch.PLACEHOLDER in word for word in step.run) else offered.given(front, row.command, watch)
        argv = [os.path.expanduser(word) for word in step.run]
        calls.append(offered.Call(path, [*argv[:at], path, offered.FLAG, *argv[at + 1 :]], at, step.folder, given, step.sure))
    yield from offered.asked(calls, dict(pins.pinned_in(row.command)), pins, sibling("readonly"), sibling("childrun"))


def asking_words(words: list[str], watch: ModuleType) -> list[str]:
    """Returns:
        A simple command without the options git takes in front of its own
        command, an editor they name in the way the environment names one.
    """
    run = watch.program(words)
    if run[:1] != ["git"]:
        return words
    _, rest = git_words(None, run[1:])
    editors = [f"GIT_EDITOR={found[1]}" for word in run[1 : len(run) - len(rest)] if (found := OWN_EDITOR.fullmatch(word))]
    return [*words[: len(words) - len(run)], *editors, "git", *rest]


def lasting_problem(row: Row, watch: ModuleType) -> str | None:
    """Returns:
        What no time mends: the row's syntax, or a program that waits for an
        answer in a row no terminal runs.
    """
    waiting, told = sibling("waiting"), sibling("told")
    asked = () if row.attended else (asking_words(words, watch) for words in row.commands)
    asking = (waiting.waits(row.command, words, watch) for words in asked if not told.answered(watch.program(words)))
    return syntax_problem(row.command) or next(filter(None, asking), None)


def tried(row: Row, watch: ModuleType, pins: ModuleType) -> Found:
    """Args:
        watch: the kvb-org-organize watch module, which reads the shell.
        pins: the pins module.

    Returns:
        The first reason the row must not run: a lasting_problem(), a pinned
        file that changed, a program, script or folder that is missing, a
        server that moved past it, a script whose own `--check` says no. A
        check never makes a step of the row. Of a gated row all but the
        first are untried, not refused, since they may come true before it
        runs.
    """
    lasting = lasting_problem(row, watch)
    if lasting:
        return Found(lasting, [])
    steps, untried = [], []
    try:
        steps.extend(LINES.steps_of(LINES.Line(row.command, row.directory, (), True, SHELL_WORDS), watch))
    except ValueError:
        untried.append(UNSPLIT)
    broken = pins.mismatch(pins.pinned_in(row.command))
    for problems in ([(True, broken)] if broken else [], local_problems(row, steps, watch), server_problems(steps), check_problems(row, steps, watch, pins)):
        for certain, why in problems:
            if certain and not row.gated:
                return Found(why, untried)
            untried.append(f"{why}; that may change until its gate opens" if certain else why)
    return Found(None, untried)
