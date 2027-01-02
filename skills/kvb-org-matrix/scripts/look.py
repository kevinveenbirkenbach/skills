#!/usr/bin/env python3
"""Args:
    --repo: a directory inside the git work tree to look at.
    --session: the session that looks, where the runtime sets no
        CLAUDE_CODE_SESSION_ID; each session and repository has its own last
        look.
    --all: print every item as it stands, also one that did not change.

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves. It holds the register, the
        offices, the queue, the targets of track.py and the radio, which are
        read and never written, and looks/, which keeps the last look of
        each session for KEPT_DAYS days.

Output:
    One line per item that differs from the last look of this session:
    `new\\t<source>\\t<item>\\t<state>`, `changed\\t<source>\\t<item>\\t<state before>
    -> <state>` or `gone\\t<source>\\t<item>\\t<state before>`, then the radio
    since then, framed as foreign words. The one line `no change since
    <time>` when nothing differs. The first look prints all that is open. A
    source nobody can read is named on stderr and keeps its last state.
    GitHub is not asked: add a run or a pull request to track.py.

Exit codes:
    0 looked, 2 usage error or no git work tree, 3 a source could not be read.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
ENDED = ("done", "stopped")
ACKS = "acks.json"
LOOKS = "looks"
LINES = 60
WIDTH = 160
KEPT_DAYS = 14
DAY_SECONDS = 86400
FILE_MODE = 0o600
UNREADABLE = 3
GIT = ("git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")
OWN_SCOPES = ("global", "system")
FILTER = re.compile(r"(?:filter|lfs\.extension)\..*\.(?:clean|smudge|process)", re.DOTALL)

State = dict[str, list[str]]


def load(skill: str, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_look_{name}", SKILLS / skill / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COUNCILROOT = load("kvb-org-organize", "councilroot")
NOFOLLOW = load("kvb-org-organize", "nofollow")
COUNCIL = load("kvb-org-organize", "council")
RASCI = load("kvb-org-rasci", "rasci")
RADIO = load("kvb-org-radio", "radio")
ROOT = COUNCILROOT.root()


class Unread(Exception):
    pass


def held(path: Path) -> dict:
    """Returns:
        The JSON object in a file of the council, {} without the file.
    """
    try:
        data = json.loads(NOFOLLOW.read_text(ROOT, path))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise Unread(f"{path} holds no object")
    return data


def git(repo: Path, *argv: str) -> str:
    done = subprocess.run([*GIT, *argv], cwd=repo, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1"}, capture_output=True, check=False)
    if done.returncode:
        raise Unread(f"git {argv[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "surrogateescape")


def worktree(folder: Path) -> Path:
    """Returns:
        The top folder of the work tree.

    Raises:
        Unread: its repository works in yet another folder, so a check of its settings there would not count here.
    """
    top = Path(git(folder, "rev-parse", "--show-toplevel").rstrip("\n"))
    if git(top, "rev-parse", "--show-toplevel").rstrip("\n") != str(top):
        raise Unread(f"core.worktree names another folder, so name that one or remove the setting in {top}")
    return top


def tasks(_: Path) -> State:
    return {task: [f"{row['status']}, {row['worker'] if row.get('worker') else 'nobody'}", ""] for task, row in RASCI.merged(True).items()}


def offices(_: Path) -> State:
    live = COUNCIL.live_sessions()
    return {office: [f"{'stale' if COUNCIL.is_stale(claim, live) else 'live'}, {claim['name'] or claim['session']}", claim["work"]] for office, claim in COUNCIL.claims()}


def jobs(_: Path) -> State:
    queue = held(ROOT / "queue.json")
    return {str(entry["id"]): [f"{entry['status']}, {entry['task']}", ""] for entry in (queue["entries"] if queue else [])}


def runs(_: Path) -> State:
    """Returns:
        The targets of kvb-ci-observe's track.py as its last poll left them.
    """
    found = {}
    for path in sorted((ROOT / "track").glob("*.json")):
        if path.name != ACKS:
            target = held(path)
            found[target["id"]] = [f"{'ended' if target['terminal'] else 'watched'}, {len(target['clusters'])} failures", " ".join(sorted(target["clusters"]))]
    return found


def branch(repo: Path) -> State:
    names = git(repo, "for-each-ref", "--format=%(HEAD)%(refname:short) %(objectname:short=12) %(upstream:track)", "refs/heads").splitlines()
    current = [name[1:].strip() for name in names if name.startswith("*")]
    return {"HEAD": [current[0] if current else f"detached {git(repo, 'rev-parse', '--short=12', 'HEAD').strip()}", ""]}


def files(repo: Path) -> State:
    """Returns:
        Each file that differs from the last commit, with its size and time:
        a second edit is a change too.

    Raises:
        Unread: the repository itself names a filter, a program git status runs.
    """
    settings = (line.partition("\t") for line in git(repo, "config", "--list", "--includes", "--show-scope", "--name-only").split("\n"))
    filters = sorted({name for scope, _, name in settings if scope not in OWN_SCOPES and FILTER.fullmatch(name)})
    if filters:
        raise Unread(f"the repository sets {', '.join(filters)}, a program git would run: read it, then set it in your global git settings or remove it")
    found = {}
    for entry in git(repo, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--ignore-submodules=dirty").split("\0")[:-1]:
        name, mark = entry[3:], ""
        if os.path.lexists(repo / name):
            stat = (repo / name).lstat()
            mark = f"{stat.st_size} {stat.st_mtime_ns}"
        found[name] = [entry[:2].replace(" ", "."), mark]
    return found


SOURCES: dict[str, Callable[[Path], State]] = {"task": tasks, "office": offices, "job": jobs, "run": runs, "branch": branch, "file": files}


def opened(source: str, now: State) -> Iterator[tuple[str, str, str, str]]:
    """Returns:
        What a first look names: all but the tasks that ended before it.
    """
    yield from (("new", source, item, state) for item, (state, _) in now.items() if source != "task" or not state.startswith(ENDED))


def differing(source: str, before: State, now: State) -> Iterator[tuple[str, str, str, str]]:
    for item, (state, mark) in now.items():
        if item not in before:
            yield "new", source, item, state
        elif before[item] != [state, mark]:
            yield "changed", source, item, f"{before[item][0]} -> {state}" if before[item][0] != state else f"{state}, again"
    yield from (("gone", source, item, state) for item, (state, _) in before.items() if item not in now)


def shown(cells: tuple[str, ...]) -> str:
    """Returns:
        One line no foreign name breaks or colours.
    """
    return "\t".join("".join(char if char.isprintable() else "?" for char in cell)[:WIDTH] for cell in cells)


def heard(since: float) -> tuple[list[str], float]:
    """Args:
        since: the time of the newest row the last look saw.

    Returns:
        (the radio rows after it as radio.py show --all sums them up, the
        time of the newest one).
    """
    rows = [row for row in RADIO.items() if row["ts"] > since]
    lines = RADIO.sibling("summary").summary(RADIO, rows)
    return (RADIO.untrusted.framed(lines) if lines else []), max([since, *(row["ts"] for row in rows)])


def looked(repo: Path, last: dict) -> tuple[dict[str, State], list[str]]:
    """Returns:
        (the state of each source, why some could not be read); such a one
        keeps the state of the last look.
    """
    found, unread = {}, []
    for source, read in SOURCES.items():
        try:
            found[source] = read(repo)
        except (Unread, OSError, ValueError, KeyError, TypeError, SystemExit) as error:
            unread.append(f"{source}: {error!r}")
            if last and source in last["sources"]:
                found[source] = last["sources"][source]
    return found, unread


def forgotten(folder: Path, now: float) -> None:
    for path in folder.glob("*.json"):
        if now - path.lstat().st_mtime > KEPT_DAYS * DAY_SECONDS:
            NOFOLLOW.unlink(ROOT, path)


def told(found: dict[str, State], last: dict, whole: bool) -> list[str]:
    """Args:
        whole: every item as it stands, not only what differs from last.
    """
    if whole:
        return [shown((source, item, state)) for source, items in found.items() for item, (state, _) in items.items()]
    before = last["sources"] if last else {}
    lines = [shown(cells) for source, state in found.items() for cells in (differing(source, before[source], state) if source in before else opened(source, state))]
    return lines if len(lines) <= LINES else [*lines[:LINES], f"and {len(lines) - LINES} more; --all prints every item"]


def look(repo: Path, session: str, whole: bool) -> int:
    now, folder = time.time(), COUNCILROOT.directory(ROOT, LOOKS)
    path = folder / f"{hashlib.sha256(f'{session} {repo}'.encode()).hexdigest()[:16]}.json"
    last = held(path)
    found, unread = looked(repo, last)
    said, newest = heard(last["heard"] if last else now - DAY_SECONDS)
    NOFOLLOW.replace(ROOT, path, json.dumps({"at": now, "heard": newest, "sources": found}), FILE_MODE)
    forgotten(folder, now)
    for reason in unread:
        print(f"look: not read, {shown((reason,))}", file=sys.stderr)
    lines = [*told(found, last, whole), *said]
    if not lines:
        since = f"since {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(last['at']))}" if last else "at the first look"
        lines = [f"no change {since}"]
    print("\n".join(lines))
    return UNREADABLE if unread else 0


def main() -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--session")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    session, _ = COUNCIL.caller(args.session)
    try:
        return look(worktree(args.repo), session, args.all)
    except (Unread, OSError, ValueError) as error:
        print(f"look: {shown((str(error),))}; fix that and look again", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
