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
        loads rasci.py. A matching row the hub runner runs (a live HUB mark)
        stays unmarked and gets one warning line on stdout, "<task> is
        running in the hub since N min; ..." (requirement 263), which the
        hook shows; the pasted command still runs.
    unmark --pid <pid>: drop every mark of that process on this host; the
        hook calls it at the next prompt.
    sweep: drop every mark of this host whose process is gone and print
        `kept <n>`, the marks of this host left; the hub's runner calls it.
    hub-mark --task <task> --pid <pid>: the hub runner starts the open row
        task with its process pid: mark it running with source HUB. A live
        mark of another source or process, or a stop since the operator
        signed, keeps the row, prints why on stdout and exits HELD, so the
        runner refuses the job.
    hub-drop --task <task> --pid <pid>: drop the HUB mark of that process
        on this host from the row; the runner calls it when the job ends,
        whatever the outcome.
    hub-reset: drop every HUB mark of this host; the runner calls it at its
        start, when no job of an earlier runner runs any more.

Output:
    A mark is the row's FIELD, {"state": "queued" or "running", "pid",
    "started", "host", "source": "cli" or "gui"}, written under the
    register lock; a mark without source is a CLI mark. operator.py run
    and granted set and drop it through marked() and unmarked() and skip
    a row hub_minutes() names.

Exit codes:
    0 done (mark: a row was marked), 1 mark: no row was marked, hub-mark:
    HELD, 2 usage error.
"""

from __future__ import annotations

import os
import sys

sys.path.sort(key=lambda entry: os.path.realpath(entry) == os.path.dirname(os.path.realpath(__file__)))

import argparse
import datetime
import importlib.util
import json
import subprocess
import time
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
RASCI = SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
COUNCIL_ROOT = SKILLS / "kvb-org-organize" / "scripts" / "councilroot.py"
REGISTER = "rasci.json"
FIELD = "cli"
STATES = ("queued", "running")
CLI = "cli"
HUB = "gui"
SOURCES = (CLI, HUB)
PREFIX = "operator/"
UNMARKED = 1
HELD = 1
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
    return live(found)


def source_of(found: dict) -> str:
    return found["source"] if found.get("source") in SOURCES else CLI


def live(found: dict) -> bool:
    """Returns:
        Whether the mark's process may still run: it lives on this host, or
        the mark is of another host, which sweeps it itself.
    """
    return found.get("host") != here() or alive(found.get("pid"))


def minutes_since(started: object, now: float | None = None) -> int:
    """Returns:
        Whole minutes from the mark's ISO start to now, 0 for a start that
        is no ISO time.
    """
    try:
        begun = datetime.datetime.fromisoformat(started).timestamp()
    except (TypeError, ValueError):
        return 0
    return max(0, int(((time.time() if now is None else now) - begun) // 60))


def hub_minutes(entry: dict, now: float | None = None) -> int | None:
    """Args:
        entry: a register row.
        now: epoch seconds, the clock when None.

    Returns:
        The minutes since the hub runner started the row while a live HUB
        mark holds it (requirement 263), None without one.
    """
    found = mark_of(entry)
    if found is None or source_of(found) != HUB or not live(found):
        return None
    return minutes_since(found.get("started"), now)


def hub_words(minutes: int) -> str:
    return f"running in the hub since {minutes} min"


def cli_minutes(entry: dict, now: float | None = None) -> int | None:
    """Args:
        entry: a register row.
        now: epoch seconds, the clock when None.

    Returns:
        The minutes since a terminal started the row while its live CLI
        mark says running, None without one; a queued mark waits in
        queue.py hold and its granted step marks it running.
    """
    found = mark_of(entry)
    if found is None or source_of(found) != CLI or found.get("state") != "running" or not live(found):
        return None
    return minutes_since(found.get("started"), now)


def stamped(rasci: ModuleType, entry: dict, state: str, pid: int, source: str = CLI) -> None:
    entry[FIELD] = {"state": state, "pid": pid, "started": rasci.stamp(), "host": here(), "source": source}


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
        carries the mark, replacing any but a live HUB mark or another
        process's live running CLI mark, which keep the row.
    """
    with rasci.database() as tasks:
        entry = tasks.get(row["task"])
        if not entry or entry.get("status") in rasci.ENDED or (entry.get("title"), entry.get("workdir")) != (row["command"], row["directory"]):
            return False
        if hub_minutes(entry) is not None or (cli_minutes(entry) is not None and not ours(entry, pid)):
            return False
        stamped(rasci, entry, state, pid)
    return True


def run_marked(rasci: ModuleType, row: dict, argv: list[str], refused: int) -> int:
    """Args:
        row: as marked() takes it.
        argv: the command to run in the row's directory.
        refused: the exit code when marked() keeps the row.

    Returns:
        argv's exit code, run under this process's running mark, which goes
        whatever the outcome; refused, with one line on stderr naming the
        row, when the hub or another terminal runs it.
    """
    if not marked(rasci, row, "running", os.getpid()):
        print(f"operator: {row['task']} runs in the hub or another terminal; nothing ran", file=sys.stderr)
        return refused
    try:
        return subprocess.run(argv, cwd=row["directory"], check=False).returncode
    finally:
        unmarked(rasci, os.getpid())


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
    warned = []
    with rasci.database() as tasks:
        for task in found:
            entry = tasks.get(task)
            if not entry or entry.get("status") in rasci.ENDED or not matches(task, entry, command, args.directory):
                continue
            minutes = hub_minutes(entry)
            if minutes is not None:
                warned.append(f"climark: {task} is {hub_words(minutes)}; this pasted command runs it a second time")
            elif not held_elsewhere(entry, args.pid):
                stamped(rasci, entry, "running", args.pid)
                hits += 1
    for line in warned:
        print(line)
    return 0 if hits else UNMARKED


def barred(rasci: ModuleType, task: str, entry: dict, pid: int) -> str | None:
    """Args:
        entry: the operator row task the hub runner starts.
        pid: the runner's process id.

    Returns:
        Why the row must not run: it was stopped after the operator signed
        it, or a live mark of another source or process holds it; else None.
        A failed row is stopped too, but its next run is wanted.
    """
    if entry.get("status") == "stopped" and not isinstance(entry.get("failed"), dict):
        return f"{task} was stopped before it started"
    found = mark_of(entry)
    if entry.get("status") in rasci.ENDED or found is None or not live(found) or (source_of(found) == HUB and ours(entry, pid)):
        return None
    where = "in the hub" if source_of(found) == HUB else "in CLI"
    return f"{task} is {found['state']} {where} since {minutes_since(found.get('started'))} min"


def hub_marked(rasci: ModuleType, task: str, pid: int) -> str | None:
    """Args:
        task: the operator row the hub runner starts.
        pid: the runner's process id.

    Returns:
        What barred() says of the row; None once an open one carries the HUB
        mark, or when no row is named task.
    """
    with rasci.database() as tasks:
        entry = tasks.get(task)
        if not task.startswith(PREFIX) or not entry:
            return None
        why = barred(rasci, task, entry, pid)
        if why is None and entry.get("status") not in rasci.ENDED:
            stamped(rasci, entry, "running", pid, HUB)
    return why


def hub_reset(rasci: ModuleType) -> int:
    """Returns:
        How many HUB marks of this host went; the register is written only
        when it holds one.
    """
    def hub_here(entry: dict) -> bool:
        found = mark_of(entry)
        return found is not None and source_of(found) == HUB and found.get("host") == here()

    if not any(hub_here(entry) for entry in rasci.load().values()):
        return 0
    dropped = 0
    with rasci.database() as tasks:
        for entry in tasks.values():
            if hub_here(entry):
                entry.pop(FIELD)
                dropped += 1
    return dropped


def cmd_hub_mark(args: argparse.Namespace) -> int:
    why = hub_marked(script("kvb_climark_rasci", RASCI), args.task, args.pid)
    if why is None:
        return 0
    print(why)
    return HELD


def cmd_hub_drop(args: argparse.Namespace) -> int:
    rasci = script("kvb_climark_rasci", RASCI)
    entry = rasci.load().get(args.task) or {}
    if not ours(entry, args.pid) or source_of(mark_of(entry)) != HUB:
        return 0
    with rasci.database() as tasks:
        entry = tasks.get(args.task)
        if entry and ours(entry, args.pid) and source_of(mark_of(entry)) == HUB:
            entry.pop(FIELD)
    return 0


def cmd_hub_reset(_: argparse.Namespace) -> int:
    print(f"dropped {hub_reset(script('kvb_climark_rasci', RASCI))}")
    return 0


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
    for name, func in (("hub-mark", cmd_hub_mark), ("hub-drop", cmd_hub_drop)):
        p = sub.add_parser(name)
        p.add_argument("--task", required=True)
        p.add_argument("--pid", type=int, required=True)
        p.set_defaults(func=func)
    p = sub.add_parser("hub-reset")
    p.set_defaults(func=cmd_hub_reset)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
