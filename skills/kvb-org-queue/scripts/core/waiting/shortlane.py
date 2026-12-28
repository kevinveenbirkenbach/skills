from __future__ import annotations

import hashlib
import json
import math
import re
from typing import NamedTuple

RUNS = 3
SECONDS = 60.0
CORES = 1.0
RAM_BYTES = 1024**3
PLACES = 2
OPEN_SECONDS = 600
REST_SECONDS = 120
SMALL = "small"
COMMAND = "command_id"
LANE = "lane"
SINCE = "lane_since"
LATE_SECONDS = 600
DAY = 86400
WINDOW = 30 * DAY
HUNG = "hung"
CAPPED = "capped"
TREE_RSS = "tree_rss_max"
TREE_CPU_S = "tree_cpu_s"
TREE_SHARES = ("tree_ram", "tree_cpu")
PARKED_SECONDS = "parked_s"


class Lane(NamedTuple):
    """Args:
        small: the ids of the waiting entries whose command is proven().
        share: share_of() the host, what a job in the lane books.
        high: {ram, cpu}: the upper edge of the band, without overbooking.
        running: how many jobs run in the lane.
        rests: whether resting() holds now.
        ahead: the longer job that would start were the lane empty, None
            without one; the lane stays closed until it has started.
        taken: filled by a pass with {id of an entry it lets into the lane:
            the trace step}.
    """

    small: frozenset[str]
    share: dict[str, float]
    high: dict[str, float]
    running: int
    rests: bool
    ahead: str | None
    taken: dict[str, str]


def emptied(lane: Lane | None) -> None:
    if lane is not None:
        lane.taken.clear()


def number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def seconds(row: dict) -> float:
    return row["end"] - row["start"]


def command_id(name: str | None, command: str, cwd: str, workdir: str) -> str:
    """Args:
        name: the signature of the command, which names its repository.
        command: the whole command line, for a row of the hub the row's.
        cwd: the directory it runs in.
        workdir: its worktree.

    Returns:
        What tells this command line from every other one of its signature;
        the same command in another worktree of the repository has it too.
    """
    inside = re.compile(re.escape(workdir) + r"(?![\w.-])")
    return hashlib.sha256(json.dumps([name, *(inside.sub(".", text) for text in (command, cwd))]).encode()).hexdigest()[:16]


def parked_seconds(row: dict) -> float:
    """Returns:
        How long the job of an entry or a history row stood parked, 0 for
        one nobody parked: only a parking writes PARKED_SECONDS.
    """
    if PARKED_SECONDS not in row:
        return 0
    return row[PARKED_SECONDS]


def overran(row: dict) -> bool:
    """Args:
        row: a history row, whatever its exit code.

    Returns:
        Whether the run was longer or larger than a short job: SECONDS or
        more, ended for standing still or for its memory cap, or more than
        CORES or RAM_BYTES in its own process tree; so does one that ended
        before it started, as a clock set back hides how long it took.
    """
    if not 0 <= seconds(row) < SECONDS or HUNG in row or CAPPED in row:
        return True
    return (number(row.get(TREE_RSS)) and row[TREE_RSS] > RAM_BYTES
            or number(row.get(TREE_CPU_S)) and row[TREE_CPU_S] > CORES * max(seconds(row), 1.0))


def proves(row: dict) -> bool:
    """Returns:
        Whether the run shows that its command is short: it succeeded,
        overran() nothing, and its own process tree was measured whole
        (TREE_SHARES; a tree that handed work to a daemon has none).
    """
    return row["exit"] == 0 and not overran(row) and all(number(row.get(key)) for key in (TREE_RSS, TREE_CPU_S, *TREE_SHARES))


def proven(rows: list[dict]) -> bool:
    """Args:
        rows: the history rows of one kind and command_id().

    Returns:
        Whether the newest RUNS runs that say something, by end, all
        proves(); a failed or unmeasured run that did not overran() says
        nothing and is skipped.
    """
    telling = sorted((row for row in rows if overran(row) or proves(row)), key=lambda row: row["end"])[-RUNS:]
    return len(telling) == RUNS and all(proves(row) for row in telling)


def proven_ids(rows: list[dict]) -> list[str]:
    """Args:
        rows: the history rows of one kind and signature.

    Returns:
        The command_id() of each command among them that is proven(); a row
        without one, written by older code, proves nothing.
    """
    runs: dict[str, list[dict]] = {}
    for row in rows:
        if isinstance(row.get(COMMAND), str):
            runs.setdefault(row[COMMAND], []).append(row)
    return sorted(name for name, own in runs.items() if proven(own))


def share_of(cores: int, ram_bytes: int) -> dict[str, float]:
    """Returns:
        {ram, cpu}: RAM_BYTES and CORES in percent of a host with
        ram_bytes and cores.
    """
    return {"ram": 100 * RAM_BYTES / ram_bytes, "cpu": 100 * CORES / cores}


def share_late(rows: list[dict]) -> dict[str, float | int] | None:
    """Args:
        rows: history rows that name when they were enqueued.

    Returns:
        {jobs, late, percent}: how many waited more than LATE_SECONDS, the
        time they were parked aside; None without rows.
    """
    if not rows:
        return None
    late = sum(row["start"] - row["enqueued"] - parked_seconds(row) > LATE_SECONDS for row in rows)
    return {"jobs": len(rows), "late": late, "percent": round(100 * late / len(rows), 1)}


def late_waits(rows: list[dict], now: float) -> dict:
    """Args:
        rows: every history row kept.
        now: epoch seconds.

    Returns:
        {minutes, since, before, after}: LATE_SECONDS in minutes, when the
        first job started in the lane (None before one did), share_late() of
        the jobs started in the WINDOW before that and of those started
        since, at most WINDOW back; after is None until a DAY has passed.
        Rows that name no enqueue time, or a time that is no number, count
        nowhere.
    """
    timed = [row for row in rows if all(number(value) for value in (row.get("enqueued"), row["start"], parked_seconds(row)))]
    since = min((row["start"] for row in timed if row.get(LANE) is True), default=None)
    edge = now if since is None else since
    return {"minutes": LATE_SECONDS // 60, "since": since, "before": share_late([row for row in timed if edge - WINDOW <= row["start"] < edge]),
            "after": share_late([row for row in timed if row["start"] >= max(edge, now - WINDOW)]) if now - edge >= DAY else None}


def resting(since: float | None, now: float) -> bool:
    """Args:
        since: when a job in the lane first passed one of the longer jobs
            that wait, None while none did.
        now: epoch seconds.
    """
    return since is not None and (now - since) % (OPEN_SECONDS + REST_SECONDS) >= OPEN_SECONDS


def core_of(entries: list[dict], budget: list[int], held: set[int]) -> int:
    """Args:
        entries: every queue entry; an active one in the lane names its core
            under LANE.
        budget: the cores the queue may pin jobs to.
        held: the cores the other active entries hold.

    Returns:
        The core a job in the lane runs on: the highest one of budget that
        neither held nor another job in the lane takes, else the highest one
        no other job in the lane takes, else the highest one. It shares
        that core and holds it for nobody, so no job waits for it.
    """
    lanes = {entry[LANE] for entry in entries if entry["status"] == "active" and LANE in entry}
    for free in ([core for core in budget if core not in held | lanes], [core for core in budget if core not in lanes], budget):
        if free:
            return free[-1]
    raise ValueError("no core to pin a job to")
