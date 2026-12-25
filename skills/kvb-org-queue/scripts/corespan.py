from __future__ import annotations

import contextlib
import os
from pathlib import Path

FIELDS = ("cores_min", "cores_max")
OTHER = "*"
SPANS = {
    "quality-high": (12, 16), "gate": (12, 16), "swarm": (4, 12), "gui-dind": (4, 12), "iteration": (2, 8), "docker": (2, 8),
    "test": (1, 8), OTHER: (1, 4),
}
FLOOR = " budget cores are free"
PROC = Path("/proc")


def span(kind: str, cpus: int | None, values: tuple[int | None, int | None], size: int) -> tuple[int, int]:
    """Args:
        kind: the entry's kind; SPANS holds its default range, under OTHER
            for a kind it does not name (no kind name holds OTHER).
        cpus: the entry's declared --cpus, None without one: it caps the
            range's max and min.
        values: the cores_min and cores_max overrides in force, each None
            without one; they beat the default and the declared count.
        size: the budget's core count (cores.capped()).

    Returns:
        (min, max): min clamped to 1 up to size, so a floor above the budget
        never makes a job wait forever, max at least min and at most size.
    """
    low, high = SPANS[kind if kind in SPANS else OTHER]
    if cpus:
        low, high = min(low, cpus), cpus
    low, high = (low if values[0] is None else values[0]), (high if values[1] is None else values[1])
    low = max(1, min(low, size))
    return low, max(low, min(high, size))


def held_by_others(entries: list[dict], entry_id: str, field: str) -> set[int]:
    """Returns:
        The cores field names on every active entry other than entry_id.
    """
    return {core for e in entries if e["status"] == "active" and e["id"] != entry_id for core in e.get(field) or ()}


def widened(held: list[int], others: set[int], high: int, budget: list[int], reserve: int) -> list[int]:
    """Args:
        held: the cores the running job holds now.
        others: held_by_others() of it.
        high: the max of its span().
        budget: the budget cores (the first cores.capped() online cores).
        reserve: the free cores left for the highest floor of a waiting
            entry, so widening never starves a job that waits for its min.

    Returns:
        held plus the lowest free budget cores past reserve, up to high in
        all, sorted; held itself once it reaches high or nothing is spare.
    """
    free = [core for core in budget if core not in others and core not in held]
    return sorted([*held, *free[reserve:][:max(0, high - len(held))]])


def shrunk(running: list[tuple[str, list[int], int]], need: int) -> dict[str, list[int]]:
    """Args:
        running: (entry id, its cores, the min of its span()) of every
            running job that may give cores back.
        need: the cores the floor of the job first in line for cores lacks.

    Returns:
        {entry id: the cores it keeps} of the jobs that give cores back,
        the largest surplus over its min first, each keeping its lowest
        cores and never fewer than its min, until need cores are free; {}
        while every surplus together frees fewer, so nothing shrinks in vain.
    """
    if need <= 0 or sum(max(0, len(held) - low) for _, held, low in running) < need:
        return {}
    kept: dict[str, list[int]] = {}
    for entry_id, held, low in sorted(running, key=lambda job: len(job[1]) - job[2], reverse=True):
        give = min(max(0, len(held) - low), need)
        if give:
            kept[entry_id], need = sorted(held)[:len(held) - give], need - give
    return kept


def floor_reason(low: int, free: int, size: int) -> str:
    return f"needs {low} free cores, {free} of the {size}{FLOOR}"


def floored(entry: dict) -> bool:
    """Returns:
        Whether entry waits with a floor_reason() from its last poll, an
        escalation label before it included: on cores alone.
    """
    return entry["status"] == "waiting" and isinstance(entry.get("reason"), str) and FLOOR in entry["reason"]


def tasks(pid: int) -> list[int]:
    """Returns:
        The thread ids /proc lists for pid, [] once it is gone.
    """
    try:
        return [int(name) for name in os.listdir(PROC / str(pid) / "task") if name.isdigit()]
    except OSError:
        return []


def retarget(pids: list[int], previous: list[int], cores: list[int]) -> int:
    """Args:
        pids: the job's process tree (standstill.tree()).
        previous: the job's stored pin until now.
        cores: its stored pin now, widened, shrunk or unchanged; a thread
            on exactly previous or running on any core outside cores (a
            shrink or a pin that diverged from the store) runs on cores from
            now on, and so does every thread of a job that had given back
            its last core; a thread a member pinned inside cores (taskset,
            a cpuset) keeps its own pin otherwise; one that vanished or
            refuses is skipped.

    Returns:
        How many threads took the new pin.
    """
    done = 0
    for tid in (tid for pid in pids for tid in tasks(pid)):
        with contextlib.suppress(OSError):
            pinned = os.sched_getaffinity(tid)
            if pinned != set(cores) and (not previous or pinned == set(previous) or not pinned <= set(cores)):
                os.sched_setaffinity(tid, cores)
                done += 1
    return done
