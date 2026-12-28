from __future__ import annotations

from typing import TYPE_CHECKING

from kvbq_backfill import machine_reason
from kvbq_common import POLL_SECONDS, corespan, failsafe, shortlane, watch
from kvbq_disk import disk_reason, disk_room
from kvbq_load import host_ram
from kvbq_overrides import OVERRIDES, override_for, ridden
from kvbq_reasons import (
    Pass,
    ceiling,
    host_reason,
    plus,
    settle_reason,
)
from kvbq_settings import band
from kvbq_signatures import aliases_of

if TYPE_CHECKING:
    from kvbq_decision import Poll
    from kvbq_grant import Ledger, Turn


CORES_MIN = corespan.FIELDS[0]


def command_of(entry: dict) -> tuple[str, str | None]:
    return entry["kind"], entry.get(shortlane.COMMAND)


def proven(entry: dict, signatures: dict[tuple[str, str], dict]) -> bool:
    """Returns:
        Whether the whole command line of entry, not only its signature, is
        learned as shortlane.SMALL; one queued by older code never is.
    """
    learned = signatures.get((entry["kind"], next(iter(aliases_of(entry)), None)), {})
    return shortlane.COMMAND in entry and entry[shortlane.COMMAND] in learned.get(shortlane.SMALL, ())


def raised(entry: dict, kinds: dict[str, dict]) -> bool:
    """Returns:
        Whether the operator books more RAM or CPU for entry than the lane
        does (ridden()), or a core span that starts above its one core.
    """
    share = lane_share()
    least = override_for(kinds.get(entry["kind"], {}).get(OVERRIDES, []), entry, CORES_MIN)
    return any(booked > share[field] for field, booked in ridden(share, entry, kinds).items()) or least is not None and least["value"] > shortlane.CORES


def small_ids(entries: list[dict], learned: tuple[dict, dict], now: float) -> frozenset[str]:
    """Args:
        entries: the queue's entries.
        learned: the signature map of history.learn() and its kind map,
            steered().
        now: epoch seconds.

    Returns:
        The waiting entries whose own command is proven(), without those
        the operator raised() and those whose command runs right now for
        longer than shortlane.SECONDS and one poll: it loses the lane before
        its row says so.
    """
    signatures, kinds = learned
    late = {command_of(e) for e in entries if e["status"] == "active" and now - (e.get("granted") or now) > shortlane.SECONDS + POLL_SECONDS}
    return frozenset(e["id"] for e in entries if e["status"] == "waiting" and command_of(e) not in late and proven(e, signatures) and not raised(e, kinds))


def in_lane(entries: list[dict]) -> list[dict]:
    return [e for e in entries if e["status"] == "active" and shortlane.LANE in e]


def lane_share() -> dict[str, float]:
    return shortlane.share_of(max(1, len(watch.core_times())), host_ram())


def longer_waits(entries: list[dict], learned: tuple[dict, dict], now: float) -> bool:
    small = small_ids(entries, learned, now)
    return any(e["status"] == "waiting" and e["id"] not in small for e in entries)


def lane_of(cfg: dict, entries: list[dict], small: frozenset[str], ahead: str | None, poll: Poll) -> shortlane.Lane:
    """Args:
        cfg: the config; its band() is the lane's upper edge, not overbooked.
        entries: the queue's entries.
        small: small_ids() of them.
        ahead: the longer job only the lane keeps waiting, else None.
        poll: the pass's Poll: since when the lane passes longer jobs, and
            the lanes the pass fills (shortlane.Lane).
    """
    return shortlane.Lane(small=small, share=lane_share(), high=band(cfg)["high"], running=len(in_lane(entries)),
                          rests=shortlane.resting(poll.since, poll.now), ahead=ahead, taken=poll.lanes)


def closed(ledger: Ledger, lane: shortlane.Lane) -> bool:
    """Returns:
        Whether the lane takes no job in this pass: its places are taken, a
        longer job waits for the running ones alone, or it rests while a job
        that is not short waits, one that can never start aside.
    """
    full = lane.running + len(lane.taken) >= shortlane.PLACES
    return full or lane.ahead is not None or lane.rests and any(why is None and entry_id not in lane.small for entry_id, why in ledger.never.items())


def through(ledger: Ledger, turn: Turn) -> str | None:
    """Args:
        ledger: the pass so far.
        turn: the turn of an entry the usual way leaves waiting.

    Returns:
        The trace step of its start through the lane, kept in Lane.taken;
        None while its command is not short, the lane is closed(), it waits
        in the line of its worktree, stack or slot, a hotfix that could
        start waits before it, or the host holds it: disk, memory stage,
        radio silence, its kind's slots, an exclusive job, the review floor,
        heat, the settle window, the live guard, swap or a failed grant, or
        its share would pass the upper edge of the band or the RAM target.
    """
    view, entry, lane = ledger.view, turn.entry, ledger.view.lane
    if lane is None or entry["id"] not in lane.small or closed(ledger, lane) or turn.owners or any(e["hotfix"] for e in ledger.able):
        return None
    if host_holds(view, turn, ledger) or over(view, lane, ledger.used):
        return None
    lane.taken[entry["id"]] = (f"short lane: its last {shortlane.RUNS} runs stayed below {shortlane.SECONDS:g} s, one core and 1 GB; "
                               f"place {lane.running + len(lane.taken) + 1} of {shortlane.PLACES}")
    return lane.taken[entry["id"]]


def host_holds(view: Pass, turn: Turn, ledger: Ledger) -> str | None:
    """Returns:
        The first limit of the host or the config that holds the turn's
        entry at the lane's share, band aside; None when none does.
    """
    entry, ram = turn.entry, view.lane.share["ram"]
    return (disk_reason(view.stage, entry) or host_reason(view.memory, view.silenced, view.memory_why) or turn.slot or turn.alone
            or machine_reason(view, entry, ram, ledger.used["ram"]) or settle_reason(view.settle, view.now)
            or next(filter(None, disk_room(view, entry, ledger.available)), None)
            or view.loaded.get(entry["id"]) or entry.get(failsafe.UNGRANTED))


def over(view: Pass, lane: shortlane.Lane, used: dict[str, float]) -> bool:
    after = plus(used, lane.share)
    return after["cpu"] > lane.high["cpu"] or after["ram"] > min(lane.high["ram"], ceiling(view.band)["ram"])
