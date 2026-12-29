from __future__ import annotations

from typing import TYPE_CHECKING

from kvbq_common import hubrows

if TYPE_CHECKING:
    from kvbq_reasons import Pass


def floor_reason(need: float, floor: float) -> str:
    return f"{need:g} GB would cut into the {floor:g} GB floor"


def room_reason(need: float, floor: float, free: float, left: float) -> str | None:
    """Args:
        need: the entry's disk need in GB.
        floor: GB every grant must leave free.
        free: free disk in GB.
        left: free less the need of the active and granted jobs.

    Returns:
        None while need leaves floor of left; floor_reason() when it cuts
        into floor of free itself; else that need fits once running jobs
        give back the disk they booked, at most all of free, which an
        override may book more than once: it waits for them, and no operator
        has to clean up (blocking()).
    """
    if left - need >= floor:
        return None
    return floor_reason(need, floor) if free - need < floor else f"{need:g} GB fit once running jobs give back {min(free - left, free):g} GB of {free:.0f} GB free"


def diskless(entry: dict) -> bool:
    """Returns:
        Whether entry is a hub row whose approval names a disk need of 0
        (hubrows.STATED, from the runner's --need-gb) and no override books
        it another: neither a disk stage nor the floor holds it, so what
        frees disk starts on a full one (requirement 476).
    """
    return entry.get(hubrows.STATED) == 0 and entry["need_gb"] == 0


def disk_room(view: Pass, entry: dict, left: float) -> tuple[str | None, str | None]:
    """Args:
        view: the pass.
        entry: a waiting entry.
        left: as room_reason() takes it.

    Returns:
        room_reason() as (why the free disk itself is too small, why what
        running jobs booked of it is), each None while it is not and for
        a diskless() entry.
    """
    if diskless(entry):
        return None, None
    need = entry["need_gb"]
    why = room_reason(need, view.floor, view.free_gb, left)
    return (why, None) if view.free_gb - need < view.floor else (None, why)


def disk_reason(stage: str, entry: dict) -> str | None:
    if diskless(entry):
        return None
    if stage in ("stop", "critical"):
        return f"disk stage {stage}"
    if stage == "warn" and entry["need_gb"] > 0:
        return "disk stage warn admits only jobs that need no disk"
    return None
