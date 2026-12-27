"""Returns:
    The inotify use of one user against the kernel limits (requirement 418),
    which the host sampler (resources.py) writes into every sample, and the
    inotify stage kvb-org-organize's watch.py loads from the installed hub
    client: RESOURCE INOTIFY WARN once the watches or the instances reach
    80 percent of their limit, STOP at 95 percent, each alerted once per
    stage change like the memory stages and naming the top watch holders;
    stdlib only, every file read world-readable or the user's own.
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Callable
from pathlib import Path

LINK = "anon_inode:inotify"
WATCH = "inotify"
LIMITS = Path("sys") / "fs" / "inotify"
WATCHES_MAX = "max_user_watches"
INSTANCES_MAX = "max_user_instances"
HOLDERS = 3
STAGES = ("ok", "warn", "stop")
BOUNDS = (("stop", 95.0), ("warn", 80.0))
PAIRS = (("inotify_watches", "inotify_watches_max"), ("inotify_instances", "inotify_instances_max"))
KEY = "inotify_stage"


def limit(proc: Path, name: str) -> int | None:
    try:
        text = (proc / LIMITS / name).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return int(text) if text.isdigit() else None


def held(task: Path) -> tuple[int, int] | None:
    """Args:
        task: /proc/<pid> of one process.

    Returns:
        (watches, instances): the `inotify` lines of fdinfo/<fd> summed over
        every fd linked to anon_inode:inotify, and the count of those fds;
        an fd or fdinfo entry that cannot be read is skipped, None for a
        process whose fd folder cannot be read.
    """
    try:
        fds = list((task / "fd").iterdir())
    except OSError:
        return None
    watches = instances = 0
    for fd in fds:
        try:
            if os.readlink(fd) != LINK:
                continue
            text = (task / "fdinfo" / fd.name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        watches += sum(1 for line in text.splitlines() if line.startswith(WATCH))
        instances += 1
    return watches, instances


def name_of(task: Path) -> str:
    try:
        return (task / "comm").read_text(encoding="utf-8", errors="replace").strip() or task.name
    except OSError:
        return task.name


def usage(proc: Path, uid: int) -> dict:
    """Args:
        proc: where /proc is mounted.
        uid: the user whose processes count; the kernel limits are per user.

    Returns:
        {inotify_watches, inotify_watches_max, inotify_instances,
        inotify_instances_max, inotify_holders}: the watches and instances
        held() sums over the processes of uid, the two limits of
        /proc/sys/fs/inotify (None while unreadable) and the HOLDERS process
        names holding the most watches as [{name, watches}], most first.
    """
    by_name: Counter[str] = Counter()
    watches = instances = 0
    for task in proc.iterdir() if proc.is_dir() else ():
        try:
            if not task.name.isdigit() or task.stat().st_uid != uid:
                continue
        except OSError:
            continue
        found = held(task)
        if found is None or not found[1]:
            continue
        watches += found[0]
        instances += found[1]
        by_name[name_of(task)] += found[0]
    return {
        "inotify_watches": watches, "inotify_watches_max": limit(proc, WATCHES_MAX),
        "inotify_instances": instances, "inotify_instances_max": limit(proc, INSTANCES_MAX),
        "inotify_holders": [{"name": name, "watches": count} for name, count in by_name.most_common(HOLDERS) if count],
    }


def peak(found: dict) -> float:
    """Returns:
        The highest percent of watches and instances of their limits in
        found (usage()), 0 where a pair is unknown.
    """
    shares = [100 * found[used] / found[top] for used, top in PAIRS if isinstance(found[used], int) and isinstance(found[top], int) and found[top] > 0]
    return max(shares, default=0.0)


def stage_of(found: dict) -> str:
    share = peak(found)
    return next((stage for stage, bound in BOUNDS if share >= bound), "ok")


def text_of(stage: str, previous: str, found: dict) -> str:
    """Returns:
        The alert of a change from previous to stage: recovered for a lower
        stage, else WARN or STOP with the counts and the top holders.
    """
    head = f"inotify watches {found['inotify_watches']} of {found['inotify_watches_max']}, instances {found['inotify_instances']} of {found['inotify_instances_max']}"
    if STAGES.index(stage) < STAGES.index(previous):
        return f"RESOURCE INOTIFY {stage.upper()}: recovered, {head}."
    named = ", ".join(f"{one['name']} {one['watches']}" for one in found["inotify_holders"])
    holders = named if named else "none readable"
    if stage == "warn":
        return f"RESOURCE INOTIFY WARN: {head}. Top watch holders: {holders}. Raise the watch limit on Controls › Machine or close a holder."
    return f"RESOURCE INOTIFY STOP: {head}. Watchers such as the hub's path units fail now. Top watch holders: {holders}. Raise the watch limit on Controls › Machine."


def act(state: dict, proc: Path, alert: Callable[[str, str, bool], None]) -> None:
    """Args:
        state: watch.json, whose KEY holds the stage alerted last (ok
            without one) and takes the new one.
        proc: where /proc is mounted.
        alert: watch.alert(); called once when the stage changed, chair
            only for a recovery.
    """
    found = usage(proc, os.getuid())
    previous, stage = state[KEY] if state.get(KEY) in STAGES else "ok", stage_of(found)
    state[KEY] = stage
    if stage != previous:
        alert(stage, text_of(stage, previous, found), STAGES.index(stage) < STAGES.index(previous))
