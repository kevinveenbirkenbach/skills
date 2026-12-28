from __future__ import annotations

from kvbq_common import (
    BARRIER,
    FROZEN,
    GRANTED,
    GRANTED_CPU,
    GRANTED_MEM,
    JUMP,
    MOVED,
    OVERRIDE,
    STALL,
    cores,
    failsafe,
    shortlane,
    unmark,
)
from kvbq_lane import lane_share, longer_waits
from kvbq_load import Live
from kvbq_order import unparked
from kvbq_store import read_store


def mark_granted(data: dict, entry: dict, reason: str | None, live: Live,
                 grant: tuple[dict | None, list[int]]) -> tuple[None, int, bool, dict | None, list[int]]:
    """Args:
        data: the store data the grant lands in.
        entry: the granted entry; its MOVED, JUMP and BARRIER pins go.
        reason: its labelled() reason.
        live: the poll's sample.
        grant: (the footprint the grant booked, the cores it gave).

    Returns:
        wait()'s result once entry is marked active on live and booked.
    """
    booked, given = grant
    concurrent = activate(data, entry, reason, live, grant)
    data[GRANTED] = live.now
    data.pop(STALL, None)
    return None, concurrent, OVERRIDE in entry, booked, given


def activate(data: dict, entry: dict, reason: str | None, live: Live, grant: tuple[dict | None, list[int]]) -> int:
    """Args:
        As mark_granted() takes them.

    Returns:
        How many other jobs were active before entry is.
    """
    booked, given = grant
    concurrent = sum(e["status"] == "active" for e in data["entries"])
    for pin in (MOVED, JUMP, BARRIER):
        entry.pop(pin, None)
    unparked(entry, live.now)
    entry.update(status="active", granted=live.now, reason=reason,
                 **{GRANTED_MEM: live.mem, GRANTED_CPU: live.cpu, FROZEN: booked, cores.CORES: given})
    return concurrent


def lane_granted(data: dict, entry: dict, live: Live, learned: tuple[dict, dict], budget: list[int]) -> tuple[None, int, bool, None, list[int]]:
    """Args:
        data: the store data the grant lands in.
        entry: the entry the pass lets into the lane for short jobs; it
            names its core under shortlane.LANE and holds none.
        live: the poll's sample.
        learned: the signature and the kind map of the pass.
        budget: the cores the queue may pin jobs to.

    Returns:
        wait()'s result once entry is marked active, booked at
        lane_share(), and shortlane.SINCE stands when a longer job waits. It names no footprint, so the run teaches no margin,
        and leaves GRANTED and STALL as they are: a start in the lane
        neither opens a settle window nor ends the stall of the jobs it
        passed.
    """
    unmark(entry)
    if longer_waits(data["entries"], learned, live.now):
        data.setdefault(shortlane.SINCE, live.now)
    held = set(cores.held_cores(data["entries"]))
    entry[shortlane.LANE] = shortlane.core_of(data["entries"], budget, held)
    concurrent = activate(data, entry, "short lane", live, (lane_share(), []))
    return None, concurrent, OVERRIDE in entry, None, [entry[shortlane.LANE]]


def grant_marks(entry_id: str) -> dict[str, int]:
    """Returns:
        What the entry's wait left in the store: shortlane.LANE, its core,
        when the lane for short jobs let it start, and shortlane.PARKED_SECONDS when
        it was parked; an entry that left the store is told.
    """
    found = next((e for e in read_store()["entries"] if e["id"] == entry_id), None)
    if found is None:
        failsafe.told(LookupError(f"{entry_id} is no entry of the queue any more"), "its history row will not say how it started")
        return {}
    return {key: found[key] for key in (shortlane.LANE, shortlane.PARKED_SECONDS) if key in found}
