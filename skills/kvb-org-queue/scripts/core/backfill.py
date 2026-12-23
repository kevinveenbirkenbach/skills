from __future__ import annotations

from collections import Counter

from kvbq_common import (
    DRAIN_AFTER_SECONDS,
    FITS_SINCE,
    FULL_RAM,
    HELD_RAM,
    IN_LINE,
    LATCH_SLACK,
    MINUTES,
    OVERRIDE,
    REVIEW_FLOOR,
    REVIEW_KIND,
    Outside,
    Slot,
    failsafe,
    hubrows,
)
from kvbq_heat import thermal_reason
from kvbq_reasons import Pass, ceiling, unstartable


def banded(used: dict[str, float], head: bool, counts: Counter, light: set[str]) -> dict[str, float]:
    """Args:
        used: the load per resource of the pass so far.
        head: whether the entry is the drain head.
        counts: the running jobs per kind.
        light: the light kinds.

    Returns:
        For a drain head, where a job of hubrows.OPERATOR_KIND counts as no
        job (a hub row waits on a human, so draining never ends it): no
        resource once no job runs, as a job alone always fits; used without
        CPU once no job but a light one runs: CPU the queue cannot drain
        only slows a held job, which yields under held_nice, while RAM
        still binds (decision 8b1b1b8a); else used.
    """
    running = {kind for kind, count in counts.items() if count and kind != hubrows.OPERATOR_KIND}
    if head and not running:
        return {}
    if head and not running - light:
        return {resource: value for resource, value in used.items() if resource != "cpu"}
    return used


def resting(entry: dict, reason: str | None, active: list[dict], light: set[str]) -> bool:
    """Returns:
        Whether entry, held back with reason, waits for a running job that no
        free capacity replaces: a Slot, which one of its own kind holds
        (requirement 428), or in line (`waits in line behind <id>`) behind
        anything but a running light run enqueued after it, which passed it
        while it waited for the machine (requirement 288).
    """
    ahead = next((e for e in active if reason == f"{IN_LINE}{e['id']}"), None)
    passed = ahead is not None and ahead["kind"] in light and (ahead["enqueued"], ahead["seq"]) > (entry["enqueued"], entry["seq"])
    return isinstance(reason, Slot) or isinstance(reason, str) and reason.startswith(IN_LINE) and not passed


def lonely_reason(entry_id: str, mode: tuple[str, str | None]) -> str:
    """Returns:
        `waits behind <profile> <id> (<rule>)`: why a job without a profile
        waits while entry_id, under a profile whose others is alone, runs
        (requirement 285 decision 11).
    """
    return f"waits behind {mode[0]} {entry_id} ({mode[1]})"


def backfills(entry: dict, head: dict, active: list[dict], now: float, after: float = DRAIN_AFTER_SECONDS) -> str | None:
    """
    Args:
        entry: a waiting entry that fits on its own but takes band room the
            head lacks (takes() named RAM or CPU, never disk or a slot).
        head: the drained head's entry; its FITS_SINCE is when the queue
            first drained for it (wait()).
        active: the running entries, each with its learned MINUTES or None
            (decide()).
        now: epoch seconds.
        after: policy.drain_after_minutes in seconds.

    Returns:
        `ends before it can fit` while entry's learned minutes end before
        the first running job's do, the soonest the head could fit; None
        otherwise, once the head waited after since FITS_SINCE, so every
        backfill spends the head's one bounded wait, and without
        FITS_SINCE. Band room the head lacks, CPU included, is never lent
        (decision 8b1b1b8a).
    """
    since = head.get(FITS_SINCE)
    if since is None or now - since >= after:
        return None
    left =[None if e.get(MINUTES) is None else e[MINUTES] - (now - (e.get("granted") or now)) / 60 for e in active]
    if entry.get(MINUTES) is not None and left and None not in left and entry[MINUTES] <= min(left):
        return "ends before it can fit"
    return None


def machine_reason(view: Pass, entry: dict, ram: float, used: float) -> str | None:
    """Args:
        view: the pass.
        entry: the waiting entry.
        ram: its RAM footprint in percent of the host's.
        used: the RAM load with the grants of the pass (Ledger.used).

    Returns:
        floored() of the entry now, else thermal_reason() for an entry
        without OVERRIDE, a job alone included (requirement 337).
    """
    if (reason := floored(view, entry, ram, promised(view, used))) is not None or OVERRIDE in entry:
        return reason
    return thermal_reason(view.hot, view.step, entry["kind"] in view.light)


def floored(view: Pass, entry: dict, ram: float, change: float) -> str | None:
    """Args:
        view: the pass.
        entry: the waiting entry.
        ram: its RAM footprint in percent of the host's.
        change: the percent MemAvailable moves by before it starts:
            promised() for a start now, freed() for one once every running
            job ended.

    Returns:
        review_reason() of the entry with change on Pass.available, at
        FULL_RAM while its margin eases.
    """
    full = entry[FULL_RAM] if FULL_RAM in entry else ram
    return review_reason(entry["kind"], None if view.available is None else view.available + change, full)


def promised(view: Pass, used: float) -> float:
    """Args:
        view: the pass.
        used: as machine_reason() takes it.

    Returns:
        What young jobs and the grants of the pass still take of
        Pass.available, at most 0: used holds their bookings before
        MemAvailable shows them, so two reviews never start on the same
        free memory.
    """
    return 0.0 if view.available is None else min(0.0, 100.0 - used - view.available)


def freed(active: list[dict], footprints: dict[str, dict[str, float]]) -> float:
    """Args:
        active: the running entries.
        footprints: Pass.footprints.

    Returns:
        The RAM in percent of the host's that they give back once they end:
        HELD_RAM of a settled one, which may hold far less than it booked,
        else its booking, while it ramps or a daemon holds its RAM.
    """
    return sum(footprints[e["id"]]["ram"] if e.get(HELD_RAM) is None else e[HELD_RAM] for e in active)


def lasting_reason(view: Pass, entry: dict, returned: float) -> str | None:
    """Args:
        view: the pass.
        entry: a waiting entry.
        returned: freed() of the active jobs.

    Returns:
        Why no active job's end lets it start: unstartable(), else what
        floored() still says once they gave their RAM back; None when their
        end lets it start. The drain gets LATCH_SLACK on top, so a reading
        that moves around the floor never costs it its place.
    """
    slack = LATCH_SLACK if entry["id"] == view.drain else 0.0
    return unstartable(entry, view.free_gb, view.floor, view.slot_limits) or floored(view, entry, view.footprints[entry["id"]]["ram"], returned + slack)


def startable(active: list[dict], order: list[dict], view: Pass,
              halted: dict[str, str]) -> tuple[dict[str, str | None], set[str]]:
    """Returns:
        ({entry id of order: lasting_reason() of it}, the entries of order
        that could start with no queue job running: those without such a
        reason, not marked failsafe.UNGRANTED nor halted, and no load holds
        them that no queue job causes).
    """
    returned = freed(active, view.footprints)
    never = {e["id"]: lasting_reason(view, e, returned) for e in order}
    could = {
        e["id"] for e in order if not never[e["id"]] and failsafe.UNGRANTED not in e and e["id"] not in halted
        and not (e["id"] in view.loaded and (not active or isinstance(view.loaded[e["id"]], Outside)))
    }
    return never, could


def reserved(view: Pass, entry: dict, share: dict[str, float]) -> dict[str, float]:
    """Args:
        view: the pass.
        entry: the head.
        share: its footprint.

    Returns:
        The footprint takes() keeps free for the head: share, for a review
        at FULL_RAM plus what the floor keeps free beyond ceiling() of the
        band, so no longer job takes the memory floored() waits for.
    """
    if entry["kind"] != REVIEW_KIND or view.available is None:
        return share
    full = entry[FULL_RAM] if FULL_RAM in entry else share["ram"]
    return {**share, "ram": full + max(0.0, ceiling(view.band)["ram"] - (100.0 - REVIEW_FLOOR))}


def review_reason(kind: str, available: float | None, booking: float) -> str | None:
    """Args:
        kind: the entry's kind.
        available: Pass.available.
        booking: the entry's RAM footprint in percent of the host's RAM.

    Returns:
        `review RAM floor 20 %: books <n> % of <m> % available` for a review
        run whose booking would leave MemAvailable under REVIEW_FLOOR percent
        of the host's RAM, else None.
    """
    if kind != REVIEW_KIND or available is None or available - booking >= REVIEW_FLOOR:
        return None
    return f"review RAM floor {REVIEW_FLOOR:g} %: books {booking:.0f} % of {available:.0f} % available"
