from __future__ import annotations

from collections import Counter

from kvbq_common import DRAIN_AFTER_SECONDS, FITS_SINCE, IN_LINE, MINUTES, hubrows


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
        Whether entry, held back with reason, waits in line (`waits in line
        behind <id>`) behind anything but a running light run enqueued after
        it, which passed it while it waited for the machine (requirement 288).
    """
    ahead = next((e for e in active if reason == f"{IN_LINE}{e['id']}"), None)
    passed = ahead is not None and ahead["kind"] in light and (ahead["enqueued"], ahead["seq"]) > (entry["enqueued"], entry["seq"])
    return isinstance(reason, str) and reason.startswith(IN_LINE) and not passed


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
