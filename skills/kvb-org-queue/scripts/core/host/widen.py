from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from typing import NamedTuple

from kvbq_common import OVERRIDES, cores, corespan, hubrows, standstill, watch
from kvbq_overrides import core_span, live_overrides
from kvbq_settings import sizing
from kvbq_store import read_store, store


class Budget(NamedTuple):
    """Args:
        online: the cores the hold of the entry sees at the grant.
        size: cores.capped() of them under sizing().
        span: core_span() of an entry under the pass's overrides.
    """

    online: list[int]
    size: int
    span: Callable[[dict], tuple[int, int]]


def budget_of(cfg: dict, kinds: dict[str, dict], online: list[int]) -> Budget:
    """Args:
        online: seen_by() of the entry the grant is for.

    Returns:
        The Budget of a grant under cfg, each entry's span from the
        OVERRIDES steered() put on its kind.
    """
    size = cores.capped(len(online), *sizing(cfg))
    return Budget(online, size, lambda e: core_span(kinds.get(e["kind"], {}).get(OVERRIDES, []), e, size))


def lacks_cores(entry: dict, ahead: dict[str, str | None]) -> bool:
    """Args:
        ahead: as granted_cores() takes it.

    Returns:
        Whether entry waits ahead and lacks only cores, by this pass or by its
        own last poll.
    """
    return entry["id"] in ahead and entry["status"] == "waiting" and (ahead[entry["id"]] is None or corespan.floored(entry))


def granted_cores(cfg: dict, entries: list[dict], entry: dict, ahead: dict[str, str | None], budget: Budget) -> tuple[list[int], str | None, int]:
    """Args:
        cfg: the config of the granting poll.
        entries: every queue entry.
        entry: the entry being granted.
        ahead: per id before it in the grant order why it waits in this
            pass, None for one that may start once it has its cores.
        budget: budget_of() the pass.

    Returns:
        (cores.allot() of its span, None, 0) once at least its min cores are
        free past the reserve: the highest min of a job ahead of no light
        kind that lacks_cores(), at most the budget less its own min; else
        ([], why it waits, the cores it lacks for reclaim(), or 0 behind such
        a job).
    """
    light = hubrows.light_kinds(cfg, watch.LIGHT_KIND)
    low, high = budget.span(entry)
    before = [e for e in entries if lacks_cores(e, ahead) and e["kind"] not in light]
    reserve = min(max((budget.span(e)[0] for e in before), default=0), budget.size - low)
    given = cores.allot(entries, entry["id"], cores.Ask(low, high, entry["kind"] in light, reserve), budget.online, budget.size)
    if given:
        return given, None, 0
    reason, lacking = short_of(entries, entry, budget, low, reserve)
    return [], reason, 0 if before else lacking


def short_of(entries: list[dict], entry: dict, budget: Budget, low: int, reserve: int) -> tuple[str, int]:
    """Args:
        entries: every queue entry.
        entry: the entry granted_cores() found no cores for.
        budget: budget_of() the pass.
        low: its min cores.
        reserve: the cores kept for the floor of a job ahead.

    Returns:
        (why it waits, the cores it lacks).
    """
    held = corespan.held_by_others(entries, entry["id"], cores.CORES)
    free = sum(core not in held for core in budget.online[:budget.size])
    kept = f", {reserve} kept for the floor of a job ahead" if reserve else ""
    return corespan.floor_reason(low, free, budget.size) + kept, low - free


def claimed(cfg: dict, entries: list[dict], entry: dict, ahead: dict[str, str | None], budget: Budget) -> tuple[list[int], str | None, list]:
    """Returns:
        granted_cores() of entry with its shortfall dropped; first in line
        for cores, entries are reclaim()ed for that shortfall and it is
        granted anew, with reclaim()'s shrunk jobs third ([] when
        none shrank).
    """
    given, reason, short = granted_cores(cfg, entries, entry, ahead, budget)
    shrunk = reclaim(entries, short, budget.span) if short > 0 else []
    if not shrunk:
        return given, reason, []
    given, reason, _ = granted_cores(cfg, entries, entry, ahead, budget)
    return given, reason, shrunk


def reserve_of(cfg: dict, entries: list[dict], records: list[dict], size: int) -> int:
    """Returns:
        The highest min core_span() of an entry of no light kind that waits
        on cores alone (corespan.floored()), 0 without one: the free cores a
        widening leaves; one held by RAM, disk or a barrier reserves
        nothing until it waits on cores. reclaim() then frees them, unless
        a job behind it took what the running ones can spare.
    """
    light = hubrows.light_kinds(cfg, watch.LIGHT_KIND)
    return max((core_span(records, e, size)[0] for e in entries if corespan.floored(e) and e["kind"] not in light), default=0)


def reclaim(entries: list[dict], need: int, span: Callable[[dict], tuple[int, int]]) -> list[tuple[int, list[int], list[int]]]:
    """Args:
        entries: every queue entry; the running ones that give cores back
            keep corespan.shrunk() of theirs, changed in place.
        need: the cores the floor of the job first in line for cores lacks.
        span: core_span() of an entry; a job of hubrows.OPERATOR_KIND gives
            its last core back too, as it pushes, merges or waits for GitHub
            and holds what is heavy itself. Its threads then share the cores
            they ran on until it widens again.

    Returns:
        (its command's pid, its cores until now, the cores it keeps) of
        every shrunk entry whose command runs, for retarget_tree() once the
        store holds them.
    """
    running = [(e["id"], list(e.get(cores.CORES) or ()), 0 if e["kind"] == hubrows.OPERATOR_KIND else span(e)[0])
               for e in entries if e["status"] == "active" and e.get("child")]
    kept = corespan.shrunk(running, need)
    shrunk = []
    for e in (e for e in entries if e["id"] in kept):
        shrunk.append((e["child"], e[cores.CORES], kept[e["id"]]))
        e[cores.CORES] = kept[e["id"]]
    return shrunk


def widening(cfg: dict, data: dict, entry_id: str, host: list[int]) -> tuple[dict, list[int], list[int]] | None:
    """Args:
        cfg: the config.
        data: the store data.
        entry_id: the running entry.
        host: the online cores before the holder pinned itself.

    Returns:
        (the entry, the cores it holds, corespan.widened() of them up to the
        max of its core_span() past reserve_of()) while it is active; None
        once it is not.
    """
    size = cores.capped(len(host), *sizing(cfg))
    found = [e for e in data["entries"] if e["id"] == entry_id and e["status"] == "active"]
    if not found:
        return None
    own, records = found[0], live_overrides(data.get(OVERRIDES), time.time(), {e["id"] for e in data["entries"]})
    held = list(own.get(cores.CORES) or ())
    others = corespan.held_by_others(data["entries"], entry_id, cores.CORES)
    return own, held, corespan.widened(held, others, core_span(records, own, size)[1], host[:size], reserve_of(cfg, data["entries"], records, size))


def ceiling(cfg: dict, entry: dict, host: list[int]) -> int:
    """Args:
        cfg: the config.
        entry: the granted entry.
        host: the online cores before the holder pinned itself.

    Returns:
        The max of its core_span() under the live overrides of the store and
        the pin budget of host: the most cores widen() gives it.
    """
    data = read_store()
    records = live_overrides(data.get(OVERRIDES), time.time(), {e["id"] for e in data["entries"]})
    return core_span(records, entry, cores.capped(len(host), *sizing(cfg)))[1]


def retarget_tree(pid: int, previous: list[int], given: list[int]) -> None:
    processes = standstill.table()
    corespan.retarget([p.pid for p in standstill.tree(processes, pid)] if processes and pid in processes else [pid], previous, given)


def widen(cfg: dict, entry_id: str, pid: int, host: list[int] | None, pinned: list[int]) -> list[int]:
    """Args:
        cfg: the config.
        entry_id: the running entry.
        pid: its command, the root of its process tree.
        host: the online cores before the holder pinned itself, None for a
            fixed pin.
        pinned: the cores it ran on at the last measurement.

    Returns:
        The widened pin of widening(): read without the lock first, so
        queue.json is written only when the entry's cores change, then
        stored under the lock, so no grant takes them, and set on every
        thread of its tree (retarget_tree()); the stored cores while
        nothing widens, a shrink (reclaim()) included, set again on every
        thread that left them, so a tree that diverged from the store heals
        at the next tick; pinned without host or entry or while the store
        cannot be read.
    """
    if host is None:
        return pinned
    with contextlib.suppress(OSError, ValueError, KeyError):
        seen = widening(cfg, read_store(), entry_id, host)
        if seen is None:
            return pinned
        if seen[1] == seen[2]:
            retarget_tree(pid, seen[1], seen[1])
            return seen[1]
        with store() as data:
            found = widening(cfg, data, entry_id, host)
            if found is not None:
                found[0][cores.CORES] = found[2]
        if found is not None:
            retarget_tree(pid, found[1], found[2])
            return found[2]
    return pinned
