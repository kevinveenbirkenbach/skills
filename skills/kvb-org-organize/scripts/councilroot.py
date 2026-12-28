#!/usr/bin/env python3
"""Usage:
    councilroot.py root
    councilroot.py durable
    councilroot.py dir PART [PART ...]
    councilroot.py logs [AGENT]
    councilroot.py release VERSION
    councilroot.py migrate [--legacy DIR] [--catch-up]
    councilroot.py preflight [--legacy DIR] [--settings FILE] [--managed DIR]
    councilroot.py retire [--days N]

Environment:
    AGENTS_COUNCIL_ROOT: the council root when it is an absolute path.
    XDG_STATE_HOME: else both roots lie below it, when it is an absolute path.
    HOME: else both lie below ~/.local/state.
    AGENTS_COUNCIL_LEGACY: the default DIR of migrate and preflight, LEGACY
        unless set.

Args:
    root: print the council root.
    durable: print the host-only root; AGENTS_COUNCIL_ROOT never moves it.
    dir: create <root>/PART/... with mode 700 where missing, refusing a
        level that is a link, not the current user's or writable by group or
        others, and print it:
        pages holds the kvb-git-diff review pages the hub reads, gates the
        gate logs; approvals prints ~/.local/state/kvb-orchestrator-approvals
        of the account instead, the one trust-store home approval.py accepts
        a --replay under (approval.REPLAY_ROOT).
    logs: create <root>/logs/<AGENT> as logs_dir() does and print it: the
        default home of the agent's command logs and card evidence files
        instead of /tmp; AGENT defaults to this session's (session_agent()).
    release: create agents-release/VERSION beside the roots with mode 700
        and print it: the kvb-release drafts, which the release skills write
        with the Edit and Write tools.
    migrate: move every regular file below DIR, LEGACY unless given, to the
        same place below the root and remove the emptied directories, through
        nofollow.py, so no link on either side is followed; each copy is
        written to a temp file and linked into place, so it never replaces a
        file. Refuses, moving nothing, while a *.lock below DIR is held or
        its queue.json holds a job, and, under those locks and unless
        --catch-up is given, while a regular file cannot be opened or its
        place below the root is reached through a link (`unmoved <path>:
        <reason>`) or a whole file the root holds differs (`conflict <file>
        differs from <legacy file>`). A file the root already holds is never
        overwritten: an identical one leaves only the root's copy; a .jsonl
        journal gets the legacy rows it lacks, by id when every row on both
        sides carries one, else each exact line as often as the legacy side
        holds it more often, appended or, when every row carries a ts, in ts
        order; with --catch-up a differing whole file is copied beside its
        namesake as <name>.legacy-<12 hex digits of its sha256> (`kept
        <legacy file> beside <file> as <copy>`). Each file is first renamed
        to <name>.<16 hex digits>.migrating and copied from there, so a
        writer that opens the old name meanwhile makes a new file for the
        catch-up; a later run moves a staged file to its old name. A link or
        another non-regular entry stays (`skipped <path>: <reason>`); a file
        that fails after the check stays (`unmoved <path>: <reason>`).
        <durable>/migrate.started exists from the first move to the end of
        the run, so after a crash it tells the install the move stopped
        halfway; a completed run removes it. A second run moves nothing new
        and duplicates no journal row. Run it while no agent, unit or queue
        job writes either root; the install runs it again with --catch-up
        after the copy for what the old skills wrote meanwhile.
    preflight: print to stderr every reason migrate would refuse, and every
        missing or wrong sandbox.filesystem.allowWrite entry, all files only
        read: the root and agents-release must be in the user file
        (--settings, ~/.claude/settings.json unless given); no entry of it,
        of the managed and user files settings_files() lists (--managed DIR,
        /etc/claude-code unless given, with its managed-settings.d drop-ins;
        the queue's permission check reads the same list), of a
        .claude/settings.json or .claude/settings.local.json up to 8 levels
        below the pkgmgr repositories and worktrees directories, directory
        links followed, or in the start directory of a session listed in
        ~/.claude/projects may be the host-only root, inside it or above it.
        It warns, without failing, while the agents are not suspended. The
        global install runs it before it copies anything.
    retire: move every regular file below <root>/gates and <root>/pages
        changed more than N days ago (30 unless given) to the same place
        below <root>/archive/<date>, which no reader opens, never following
        a link, and print the count.

Exit codes:
    0 done, 2 usage error, a refused preflight, a busy legacy root, a root
    that cannot be created, or a legacy or council root that is a link, not
    a directory of the current user, writable by group or others, or inside
    the other, 3 a whole file migrate kept in both roots or beside its
    namesake, 4 nothing moved for the unmoved and conflict lines printed, 5
    a partial move: a file that failed after the check stays in DIR; any
    other code is a crash.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import importlib.util
import json
import os
import pwd
import re
import stat
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType

NAME = "agents-council"
SHARED = "agents-shared"
RELEASES = "agents-release"
APPROVALS = "approvals"
TRUST_STORES = "kvb-orchestrator-approvals"
ARCHIVE = "archive"
RETIRED = ("gates", "pages")
RETIRE_DAYS = 30
DAY_SECONDS = 86400
LEGACY = Path("/tmp/agents-council")
DIRECTORY_MODE = 0o700
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
LOGS = "logs"
LOG_DAYS = 14
LOG_UNSAFE = re.compile(r"[^A-Za-z0-9 ._-]")
MANAGED = Path("/etc/claude-code")
PROJECT_FILES = ("settings.json", "settings.local.json")
PROJECT_DEPTH = 8
PRUNED = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".cache", ".mypy_cache", ".pytest_cache", ".ruff_cache", "site-packages"})
PKGMGR_DIRECTORIES = {"repositories": "~/Repositories/", "worktrees": "~/.local/share/worktrees/"}


def state_home() -> Path:
    state = os.environ.get("XDG_STATE_HOME", "")
    return Path(state) if os.path.isabs(state) else Path.home() / ".local" / "state"


def durable() -> Path:
    return state_home() / NAME


def root() -> Path:
    explicit = os.environ.get("AGENTS_COUNCIL_ROOT", "")
    return Path(explicit) if os.path.isabs(explicit) else state_home() / SHARED


def guard(base: Path, hook: bool) -> int | None:
    """Args:
        base: the council root.
        hook: True for a hook, which must never block on a broken root.

    Returns:
        None once the root exists as a directory of the current user that
        group and others cannot write; otherwise the exit code after the
        reason was printed: 0 for a hook (to stdout), 2 otherwise (to stderr).
    """
    stream, code = (sys.stdout, 0) if hook else (sys.stderr, 2)
    try:
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
    except FileExistsError:
        pass
    except OSError as error:
        print(
            f"agents council: cannot create {base} ({error.strerror or error}); a sandbox needs it in allowWrite; "
            "the council hooks stay off until it exists",
            file=stream,
        )
        return code
    st = base.lstat()
    if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o022:
        return None
    print(
        f"agents council: {base} must be a directory of uid {os.getuid()} that group and others cannot write; "
        "the council hooks stay off until it is",
        file=stream,
    )
    return code


def directory(base: Path, *parts: str) -> Path:
    """Args:
        base: the directory the parts lie below; its missing parents are
            created with the default mode.
        parts: path segments, each matching PART.

    Returns:
        base/parts, each level from base down created with mode 700 where
        missing; ValueError for a part that does not match PART or a level
        that refusal() names: a link, not a directory of the current user,
        or writable by group or others.
    """
    bad = [part for part in parts if not PART.fullmatch(part)]
    if bad:
        raise ValueError(f"not a directory name: {bad[0]!r}")
    base.parent.mkdir(parents=True, exist_ok=True)
    levels = [base]
    for part in parts:
        levels.append(levels[-1] / part)
    for level in levels:
        with contextlib.suppress(FileExistsError):
            level.mkdir(mode=DIRECTORY_MODE)
        problem = refusal(level)
        if problem is not None:
            raise ValueError(problem)
    return levels[-1]


def logs_dir(base: Path, agent: str) -> Path:
    """Args:
        base: the council root.
        agent: the agent's name; every character outside letters, digits,
            space, dot, underscore and dash becomes _, leading and trailing
            dots and spaces go, the folder name kvb-org-rasci's reboot check
            keeps its mark in.

    Returns:
        <base>/logs/<agent>, each level created with mode 700 where missing:
        the default home of an agent's command logs and card evidence;
        ValueError for a level that refusal() names.
    """
    level = directory(base, LOGS) / (LOG_UNSAFE.sub("_", agent).strip(". ") or "unknown")
    with contextlib.suppress(FileExistsError):
        level.mkdir(mode=DIRECTORY_MODE)
    problem = refusal(level)
    if problem is not None:
        raise ValueError(problem)
    return level


def session_agent() -> str:
    """Returns:
        The name ~/.claude/sessions gives the session CLAUDE_CODE_SESSION_ID
        names, else that session id, else "unknown".
    """
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    with contextlib.suppress(OSError):
        for path in (Path.home() / ".claude" / "sessions").glob("*.json"):
            with contextlib.suppress(OSError, ValueError):
                data = json.loads(path.read_text(encoding="utf-8"))
                if session and isinstance(data, dict) and data.get("sessionId") == session and isinstance(data.get("name"), str) and data["name"]:
                    return data["name"]
    return session or "unknown"


@functools.cache
def sibling(name: str) -> ModuleType:
    """Exception: only a command that needs a neighbour loads it, so root and
    dir also work where councilroot.py lies alone; cached, so a name a test
    replaces in a neighbour is the one its command uses.
    """
    spec = importlib.util.spec_from_file_location(f"kvb_councilroot_{name}", Path(__file__).resolve().parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def refusal(path: Path) -> str | None:
    info = path.lstat()
    if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o022:
        return None
    return f"{path} must be a directory of uid {os.getuid()} that group and others cannot write"


def settings_files(project: Path | None, managed: Path | None = None) -> list[Path]:
    """Args:
        project: the start directory of a session; None for only the managed
            and user files.
        managed: the managed settings directory, MANAGED unless given.

    Returns:
        Every Claude Code settings file that can apply there:
        managed-settings.json and managed-settings.d/*.json in name order,
        ~/.claude/settings.json and settings.local.json, then the project's
        .claude/settings.json and settings.local.json.
    """
    managed = managed or MANAGED
    files = [managed / "managed-settings.json", *sorted((managed / "managed-settings.d").glob("*.json"))]
    files += [Path.home() / ".claude" / name for name in PROJECT_FILES]
    return files + ([] if project is None else [project / ".claude" / name for name in PROJECT_FILES])


def retire(base: Path, days: int, now: float) -> tuple[Path, int]:
    """Args:
        base: the council root.
        days: files changed longer ago than this move.
        now: the current epoch time.

    Returns:
        The dated archive directory and the number of files moved there.
    """
    helper = sibling("nofollow")
    archive = base / ARCHIVE / time.strftime("%Y-%m-%d", time.localtime(now))
    cutoff, count = now - days * DAY_SECONDS, 0
    for part in RETIRED:
        top = base / part
        if top.is_symlink() or not top.is_dir():
            continue
        for folder, _, files in os.walk(top):
            for name in files:
                path = Path(folder) / name
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_mtime > cutoff:
                    continue
                *dirs, _ = helper.parts_below(base, path)
                source = helper.directory(base, tuple(dirs), False)
                try:
                    target = helper.directory(base, (*helper.parts_below(base, archive), *dirs), True)
                    try:
                        os.rename(name, name, src_dir_fd=source, dst_dir_fd=target)
                    finally:
                        os.close(target)
                finally:
                    os.close(source)
                count += 1
    return archive, count


def expire_logs(base: Path, days: int, now: float) -> int:
    """Args:
        base: the council root.
        days: agent log files changed longer ago than this go.
        now: the current epoch time.

    Returns:
        How many regular files below <base>/logs/<agent>/ were deleted; the
        queue's own job logs directly in <base>/logs stay (kvb-org-queue
        sweeps them), links are never followed and stay.
    """
    top = base / LOGS
    if top.is_symlink() or not top.is_dir():
        return 0
    cutoff, count = now - days * DAY_SECONDS, 0
    for agent in top.iterdir():
        if agent.is_symlink() or not agent.is_dir():
            continue
        for folder, _, files in os.walk(agent):
            for name in files:
                path = Path(folder) / name
                with contextlib.suppress(OSError):
                    info = path.lstat()
                    if stat.S_ISREG(info.st_mode) and info.st_mtime <= cutoff:
                        path.unlink()
                        count += 1
    return count


def legacy_default() -> Path:
    return Path(os.environ.get("AGENTS_COUNCIL_LEGACY") or LEGACY)


def parsed(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="councilroot.py", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("root")
    commands.add_parser("durable")
    commands.add_parser("dir").add_argument("parts", nargs="+")
    commands.add_parser("logs").add_argument("agent", nargs="?")
    commands.add_parser("release").add_argument("version")
    moving = commands.add_parser("migrate")
    moving.add_argument("--legacy", type=Path, default=legacy_default())
    moving.add_argument("--catch-up", action="store_true")
    check = commands.add_parser("preflight")
    check.add_argument("--legacy", type=Path, default=legacy_default())
    check.add_argument("--settings", type=Path, default=Path.home() / ".claude" / "settings.json")
    check.add_argument("--managed", type=Path, default=MANAGED)
    commands.add_parser("retire").add_argument("--days", type=int, default=RETIRE_DAYS)
    commands.add_parser("expire-logs").add_argument("--days", type=int, default=LOG_DAYS)
    return parser.parse_args(argv)


def made(args: argparse.Namespace) -> Path:
    if args.parts[0] == APPROVALS:
        return directory(Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local" / "state", TRUST_STORES, *args.parts[1:])
    return directory(root(), *args.parts)


def run_preflight(args: argparse.Namespace) -> int:
    check = sibling("parts/councilcheck")
    problems = check.preflight(args.settings, args.managed, args.legacy)
    for problem in problems:
        print(f"councilroot: preflight: {problem}; fix it, then run the install again", file=sys.stderr)
    if not check.suspended(args.legacy):
        print("councilroot: preflight: warning: the agents are not suspended (kvb-org-suspend); the install moves what they write meanwhile in a second migrate after the copy", file=sys.stderr)
    return 2 if problems else 0


def run_migrate(args: argparse.Namespace) -> int:
    mover = sibling("parts/councilmove")
    try:
        report = mover.migrate(args.legacy, root(), args.catch_up)
    except mover.Blocked as blocked:
        print("\n".join([*blocked.lines, f"nothing moved from {args.legacy}"]))
        return 4
    print("\n".join(report) or f"nothing to move from {args.legacy}")
    for code, kinds in ((5, ("unmoved ",)), (3, ("conflict ", "kept "))):
        if any(line.startswith(kinds) for line in report):
            return code
    return 0


def run_retire(args: argparse.Namespace) -> int:
    archive, count = retire(root(), args.days, time.time())
    print(f"archived {count} files into {archive}")
    return 0


def run_expire_logs(args: argparse.Namespace) -> int:
    print(f"deleted {expire_logs(root(), args.days, time.time())} agent log files older than {args.days} days")
    return 0


PATHS: dict[str, Callable[[argparse.Namespace], Path]] = {
    "root": lambda _: root(),
    "durable": lambda _: durable(),
    "dir": made,
    "logs": lambda args: logs_dir(root(), args.agent or session_agent()),
    "release": lambda args: directory(state_home() / RELEASES, args.version),
}
RUNS = {"migrate": run_migrate, "preflight": run_preflight, "retire": run_retire, "expire-logs": run_expire_logs}


def main(argv: Sequence[str] | None = None) -> int:
    args = parsed(argv)
    try:
        if args.command in PATHS:
            print(PATHS[args.command](args))
            return 0
        return RUNS[args.command](args)
    except (OSError, ValueError) as error:
        print(f"councilroot: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
