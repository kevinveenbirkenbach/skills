#!/usr/bin/env python3
"""Mark the open operator rows of the kvb-org-rasci register whose command runs in a terminal now.

The hub's Match greys the card of a marked row with its RUNNING or QUEUED
stamp and the note "in CLI" and refuses its release, so nobody runs it a
second time.

Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves; the register is
        <root>/rasci.json.

Args:
    mark --directory <dir> --pid <pid>: read one command line from stdin, so
        it never shows in the process list, and mark running every open
        command row whose command equals it after whitespace normalization
        and whose directory is dir, both resolved, unless a live process of
        this host or a process of another host marked it already. The shell
        hook ../hooks/cli-mark.sh calls it before every command line; while
        no row matches it reads the register without its lock and never
        loads rasci.py.
    unmark --pid <pid>: drop every mark of that process on this host; the
        hook calls it at the next prompt.
    sweep: drop every mark of this host whose process is gone and print
        `kept <n>`, the marks of this host left; the hub's runner calls it.

Output:
    A mark is the row's FIELD, {"state": "queued" or "running", "pid",
    "started", "host"}, written under the register lock; operator.py run
    and granted set and drop it through marked() and unmarked().

Exit codes:
    0 done (mark: a row was marked), 1 mark: no row was marked, 2 usage error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
RASCI = SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
COUNCIL_ROOT = SKILLS / "kvb-org-organize" / "scripts" / "councilroot.py"
REGISTER = "rasci.json"
FIELD = "cli"
STATES = ("queued", "running")
PREFIX = "operator/"
UNMARKED = 1
BREAKS = ("\n", "\r")


def script(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def normalized(command: str) -> str:
    return " ".join(command.split())


def here() -> str:
    return os.uname().nodename


def alive(pid: object) -> bool:
    """Returns:
        Whether a process with that id lives on this host; a process of
        another user counts as alive.
    """
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def mark_of(entry: dict) -> dict | None:
    found = entry.get(FIELD)
    return found if isinstance(found, dict) and found.get("state") in STATES else None


def ours(entry: dict, pid: int) -> bool:
    found = mark_of(entry)
    return found is not None and found.get("pid") == pid and found.get("host") == here()


def held_elsewhere(entry: dict, pid: int) -> bool:
    found = mark_of(entry)
    if found is None or ours(entry, pid):
        return False
    return found.get("host") != here() or alive(found.get("pid"))


def stamped(rasci: ModuleType, entry: dict, state: str, pid: int) -> None:
    entry[FIELD] = {"state": state, "pid": pid, "started": rasci.stamp(), "host": here()}


def matches(task: str, entry: dict, command: str, directory: str) -> bool:
    """Args:
        command: the normalized command line.
        directory: the directory it runs in.

    Returns:
        Whether the register entry is a command row of that command and
        directory, its status aside.
    """
    title, workdir = entry.get("title"), entry.get("workdir")
    return (
        task.startswith(PREFIX) and entry.get("check") != "decision" and isinstance(title, str) and isinstance(workdir, str)
        and normalized(title) == command and os.path.realpath(workdir) == os.path.realpath(directory)
    )


def marked(rasci: ModuleType, row: dict, state: str, pid: int) -> bool:
    """Args:
        row: an operator row as operator.py showed it, with task, command
            and directory.
        state: queued while queue.py hold waits, running while the command
            runs.
        pid: the process whose end makes the mark stale.

    Returns:
        Whether the row, still open with that command and directory, now
        carries the mark, replacing any other.
    """
    with rasci.database() as tasks:
        entry = tasks.get(row["task"])
        if not entry or entry.get("status") in rasci.ENDED or (entry.get("title"), entry.get("workdir")) != (row["command"], row["directory"]):
            return False
        stamped(rasci, entry, state, pid)
    return True


def unmarked(rasci: ModuleType, pid: int) -> int:
    """Returns:
        How many marks of pid on this host were dropped; the register is
        written only when it holds one.
    """
    if not any(ours(entry, pid) for entry in rasci.load().values()):
        return 0
    dropped = 0
    with rasci.database() as tasks:
        for entry in tasks.values():
            if ours(entry, pid):
                entry.pop(FIELD)
                dropped += 1
    return dropped


def swept(rasci: ModuleType) -> int:
    """Returns:
        How many marks of this host are left once the marks whose process
        is gone were dropped.
    """
    def dead(entry: dict) -> bool:
        found = mark_of(entry)
        return found is not None and found.get("host") == here() and not alive(found.get("pid"))

    def kept(tasks: dict[str, dict]) -> int:
        return sum(1 for entry in tasks.values() if (mark_of(entry) or {}).get("host") == here() and not dead(entry))

    tasks = rasci.load()
    if not any(dead(entry) for entry in tasks.values()):
        return kept(tasks)
    with rasci.database() as tasks:
        for entry in tasks.values():
            if dead(entry):
                entry.pop(FIELD)
        return kept(tasks)


def candidates(root: Path, command: str, directory: str) -> list[str]:
    """Returns:
        The operator rows of the register file below root that match
        command in directory, read without the lock, whatever their status;
        [] at once when the command's longest word is nowhere in the file.
    """
    try:
        text = (root / REGISTER).read_text(encoding="utf-8")
    except OSError:
        return []
    if json.dumps(max(command.split(), key=len))[1:-1] not in text:
        return []
    try:
        tasks = json.loads(text)
    except ValueError:
        return []
    if not isinstance(tasks, dict):
        return []
    return [task for task, entry in tasks.items() if isinstance(entry, dict) and matches(task, entry, command, directory)]


def cmd_mark(args: argparse.Namespace) -> int:
    typed = sys.stdin.read()
    command = normalized(typed)
    if not command or any(mark in typed.strip() for mark in BREAKS):
        return UNMARKED
    # Trip-wire: rasci.py takes about 40 ms to load, too slow before every shell command; it loads only for a candidate.
    found = candidates(script("kvb_climark_councilroot", COUNCIL_ROOT).root(), command, args.directory)
    if not found:
        return UNMARKED
    rasci = script("kvb_climark_rasci", RASCI)
    hits = 0
    with rasci.database() as tasks:
        for task in found:
            entry = tasks.get(task)
            if entry and entry.get("status") not in rasci.ENDED and matches(task, entry, command, args.directory) and not held_elsewhere(entry, args.pid):
                stamped(rasci, entry, "running", args.pid)
                hits += 1
    return 0 if hits else UNMARKED


def cmd_unmark(args: argparse.Namespace) -> int:
    unmarked(script("kvb_climark_rasci", RASCI), args.pid)
    return 0


def cmd_sweep(_: argparse.Namespace) -> int:
    print(f"kept {swept(script('kvb_climark_rasci', RASCI))}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("mark")
    p.add_argument("--directory", required=True)
    p.add_argument("--pid", type=int, required=True)
    p.set_defaults(func=cmd_mark)
    p = sub.add_parser("unmark")
    p.add_argument("--pid", type=int, required=True)
    p.set_defaults(func=cmd_unmark)
    p = sub.add_parser("sweep")
    p.set_defaults(func=cmd_sweep)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
