from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable

from kvbq_commands import ranked
from kvbq_common import AFTER, BACKFILLED, HANDOVER, failsafe, history, watch
from kvbq_lane import small_ids
from kvbq_learning import durations_of
from kvbq_reasons import silent
from kvbq_signatures import key_of
from kvbq_store import read_store

MEASURED = (history.ETA_OWN, history.ETA_FEW)


def foretold(cfg: dict, fields: dict) -> bool:
    """Args:
        cfg: the config.
        fields: the fields of the entry of a job about to be queued.

    Returns:
        Whether nothing is left to say: wait_line() stands on stderr, or a
        hold the installed code took over said it before; False for a job
        expected to start at once.
    """
    if str(os.getpid()) in read_store().get(HANDOVER, {}):
        return True
    return said(lambda: wait_line(cfg, fields, time.time()))


def told_held(cfg: dict, entry_id: str) -> None:
    """Args:
        cfg: the config.
        entry_id: a job foretold() expected to start at once and its first
            poll left waiting; its held_line() goes to stderr.
    """
    said(lambda: held_line(cfg, entry_id, time.time()))


def said(estimate: Callable[[], str | None]) -> bool:
    """Args:
        estimate: gives the line, None for none.

    Returns:
        Whether a line, or that the estimate failed, went to stderr.
    """
    try:
        line = estimate()
    except BaseException as error:
        if not isinstance(error, (Exception, SystemExit)):
            raise
        failsafe.told(error, "expected wait unknown: its estimate failed; the job is queued all the same")
        return True
    if line is not None:
        print(f"queue: {line}; see queue.py list", file=sys.stderr, flush=True)
    return line is not None


def ranking(cfg: dict, now: float, arriving: dict | None) -> dict:
    """Returns:
        ranked() of the queue with arriving; what it raised is raised again.
    """
    found = ranked(cfg, watch.disk(cfg)[0], now, {}, arriving)
    if found["failed"] is not None:
        raise found["failed"]
    return found


def wait_line(cfg: dict, fields: dict, now: float) -> str | None:
    """Args:
        cfg: the config.
        fields: the fields of the entry a hold is about to queue.
        now: epoch seconds.

    Returns:
        ahead_line() of it, None for a job the queue would start at once.
    """
    found = ranking(cfg, now, fields)
    own = found["entries"][-1]["id"]
    return None if found["verdicts"][own] in (None, BACKFILLED) else ahead_line(found, own, now)


def held_line(cfg: dict, entry_id: str, now: float) -> str | None:
    """Returns:
        ahead_line() of the waiting entry entry_id, None once it left the
        queue.
    """
    found = ranking(cfg, now, None)
    return ahead_line(found, entry_id, now) if entry_id in found["verdicts"] else None


def ahead_line(found: dict, own: str, now: float) -> str:
    """Args:
        found: ranking().
        own: the id of a waiting entry in it.
        now: epoch seconds.

    Returns:
        `expected wait <n> min`: what the running jobs have left and the
        waiting ones before own take by their own learned times
        (history.expected()), as if one ran after another; `unknown` with
        the jobs whose command was never measured, the pause or the `after`
        task it waits for, or without a job before it, whose reason follows
        in the hold's next line. A short command is told that the lane may
        start it sooner.
    """
    held = held_by(found, own)
    if held is not None:
        return f"expected wait unknown: {held}"
    running, ahead = before(found, own, now)
    if not running and not ahead:
        return "expected wait unknown: no job is before it"
    minutes, taken = learned_minutes(running, ahead, now)
    unknown = [e["id"] for e in running + ahead if e["id"] not in minutes]
    if unknown:
        others = f"; the other {len(minutes)} before it take {shown(taken)}" if minutes else ""
        return f"expected wait unknown: {', '.join(unknown)} never measured{others}"
    sooner = "; the lane for short jobs may start it sooner" if own in small_ids(found["entries"], (found["signatures"], found["kinds"]), now) else ""
    return f"expected wait {shown(taken)}: {len(running)} running and {len(ahead)} waiting before it, as if one ran after another{sooner}"


def held_by(found: dict, own: str) -> str | None:
    """Returns:
        The pause or the `after` task the entry own waits for, None for one
        that waits for its turn.
    """
    reason = found["verdicts"][own] or ""
    return reason.partition(",")[0] if reason and found["halt"] is not None or reason.startswith(AFTER) else None


def before(found: dict, own: str, now: float) -> tuple[list[dict], list[dict]]:
    """Returns:
        (the running jobs, the jobs that still poll and wait before own).
    """
    entries, order = {e["id"]: e for e in found["entries"]}, list(found["verdicts"])
    ahead = [entries[entry_id] for entry_id in order[: order.index(own)] if not silent(entries[entry_id], now)]
    return [e for e in found["entries"] if e["status"] == "active"], ahead


def learned_minutes(running: list[dict], ahead: list[dict], now: float) -> tuple[dict[str, float], float]:
    """Returns:
        ({entry id: the learned minutes of a run of its own command}, what
        those entries take one after another, less what the running ones
        did already).
    """
    times = durations_of(now)
    minutes = {e["id"]: learned for e in running + ahead for learned, source in [history.expected(times, *key_of(e))] if source in MEASURED}
    left = [(e["id"], e["granted"]) for e in running if e["id"] in minutes]
    return minutes, history.eta_by(minutes.get, left, [e["id"] for e in ahead if e["id"] in minutes], now)


def shown(minutes: float) -> str:
    return "less than 1 min" if minutes < 1 else f"{minutes:.0f} min"


def say(line: str | None) -> None:
    if line is not None:
        print("queue:", line, file=sys.stderr, flush=True)


def waits_said(entry_id: str, place: tuple[int | None, str | None], shown: tuple[int | None, str | None] | None) -> tuple[int | None, str | None]:
    """Args:
        entry_id: a waiting entry.
        place: (its position, None for one without; its reason) now.
        shown: the place its holder said last, None before the first.

    Returns:
        place, said on stderr when it changed.
    """
    position, reason = place
    where = "" if position is None else f" at position {position}"
    say(None if place == shown else f"{entry_id} waits{where}: {reason}")
    return place
