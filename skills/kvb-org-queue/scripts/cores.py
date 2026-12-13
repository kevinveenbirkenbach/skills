from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

CORES = "cores"
CPUS = "cpus"
HISTORY = "load-history.jsonl"
WINDOW = "job_window"
TAIL_BYTES = 1 << 16
WORKER_VARIABLES = ("INFINITO_WORKER_CPU", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "PYTEST_XDIST_AUTO_NUM_WORKERS")
JOB = "KVB_QUEUE_JOB"
SHARE = 85
FLOOR = 2


def online() -> list[int]:
    return sorted(os.sched_getaffinity(0))


def capped(count: int, ceiling: float, floor: int) -> int:
    """Args:
        count: the online cores.
        ceiling: the most a grant takes, in percent of count.
        floor: the fewest cores a grant takes.

    Returns:
        The cores the pin budget spans: ceiling percent of count rounded
        down, at least floor and 1, never above count.
    """
    return min(count, max(1, floor, math.floor(count * ceiling / 100)))


def sized(count: int, load: float, high: float, ceiling: float, floor: int) -> int:
    """Args:
        count: the online cores.
        load: the host CPU load at the grant, in percent.
        high: the band's upper CPU limit.
        ceiling: the most a grant takes, in percent of count.
        floor: the fewest cores a grant takes.

    Returns:
        The cores a grant may take: the band's free headroom, high less
        load as a share of count rounded down, at least floor, at most
        capped().
    """
    room = math.floor(max(high - load, 0.0) * count / 100)
    return min(capped(count, ceiling, floor), max(floor, room))


def need(entry: dict, booked: dict | None, count: int) -> int:
    """Args:
        entry: the granted queue entry; a declared `cpus` wins.
        booked: the footprint the grant booked, {ram, cpu} in percent of
            the host, or None while its kind is not learned yet.
        count: the online cores.

    Returns:
        The cores the job may use: the declared count, else its booked CPU
        share of count rounded up, at least 1.
    """
    if entry.get(CPUS):
        return entry[CPUS]
    return max(1, math.ceil((booked or {}).get("cpu", 0) * count / 100))


def allot(entries: list[dict], entry_id: str, wanted: int, cores: list[int], size: int) -> list[int]:
    """Args:
        entries: every queue entry; active ones hold their `cores`.
        entry_id: the entry being granted.
        wanted: need() of it, at most sized().
        cores: online().
        size: capped(), the budget's core count.

    Returns:
        Up to wanted of the budget cores (the first size cores) no other
        active entry holds, lowest first; the first wanted budget cores
        when every budget core is held, so a granted job never runs unpinned
        and its pin keeps its size.
    """
    budget = cores[:size]
    held = {core for e in entries if e["status"] == "active" and e["id"] != entry_id for core in e.get(CORES) or ()}
    free = [core for core in budget if core not in held]
    return free[:wanted] or budget[:wanted]


def committed(entries: list[dict], busy: dict[int, float]) -> float:
    """Args:
        entries: every queue entry; active ones hold their `cores`.
        busy: {core: busy percent} over the load window (watch.core_busy()).

    Returns:
        The host CPU in percent the pinned jobs and everything beside them
        take as one budget: a core an active entry holds counts as fully
        busy whatever its job uses right now, every other core as busy as
        it was; 0 without a held core or a sample.
    """
    held = {core for e in entries if e["status"] == "active" for core in e.get(CORES) or ()}
    if not held or not busy:
        return 0.0
    return sum(100.0 if core in held else value for core, value in busy.items()) / len(busy)


def budget_reason(taken: float, need: float, high: float) -> str | None:
    """Args:
        taken: committed() of the pass.
        need: the job's CPU share in percent of the host, 0 while unlearned.
        high: the band's upper CPU limit.

    Returns:
        None without a pinned job or while taken plus need stays at or below
        high, else why the job waits.
    """
    if taken == 0 or taken + need <= high:
        return None
    return f"pinned jobs and the rest take {taken:.0f} % CPU, {need:.0f} % more passes the {high:g} % band high"


def pin(cores: list[int]) -> None:
    """Args:
        cores: what allot() gave; the calling process and the job it starts
            next run on them only, while work a container daemon runs for
            the job is no child of it and escapes them.
    """
    os.sched_setaffinity(0, cores)


def environment(cores: list[int], job: str) -> dict[str, str]:
    """Args:
        cores: what allot() gave.
        job: the granted entry's id.

    Returns:
        The caller's environment with every WORKER_VARIABLES entry set to
        the core count, replacing an inherited value, so worker pools size
        to the share and not to the host, and JOB set to job, so a command
        can tell it runs inside a hold.
    """
    return {**os.environ, **dict.fromkeys(WORKER_VARIABLES, str(len(cores))), JOB: job}


def tree_seconds(ticks: int) -> float:
    return ticks / os.sysconf("SC_CLK_TCK")


def share(ticks: int, jiffies: int) -> float | None:
    """Args:
        ticks: the CPU clock ticks a job tree spent over a span.
        jiffies: the host's CPU jiffies over the same span, every core
            summed (/proc/stat counts both in USER_HZ).

    Returns:
        ticks in percent of jiffies, a negative count as 0; None when no
        jiffy passed.
    """
    return None if jiffies <= 0 else max(ticks, 0) / jiffies * 100


def line(entry_id: str, cores: list[int], cpu: float, mem: float, job_cpu: float | None, window: float | None) -> dict:
    """Args:
        entry_id: the running job.
        cores: the cores it is pinned to.
        cpu: host CPU busy in percent over the load window.
        mem: host RAM used in percent.
        job_cpu: the job tree's CPU since the last line, in percent of the
            host, None on its first line.
        window: the job tree's CPU over the same load window as cpu, in
            percent of the host, None on its last line.

    Returns:
        The load-history row: time, job, its core count, the 1-minute load
        average, host CPU and RAM, the job's own CPU and, as WINDOW, its CPU
        over the load window.
    """
    return {
        "ts": round(time.time(), 1), "job": entry_id, "cores": len(cores), "load1": round(os.getloadavg()[0], 2),
        "cpu": round(cpu, 1), "mem": round(mem, 1), "job_cpu": None if job_cpu is None else round(job_cpu, 1),
        WINDOW: None if window is None else round(window, 1),
    }


def row_of(text: str) -> dict | None:
    try:
        row = json.loads(text)
    except ValueError:
        return None
    return row if isinstance(row, dict) else None


def recent(root: Path, since: float) -> list[dict]:
    """Args:
        root: the shared state root.
        since: epoch seconds; older rows are left out.

    Returns:
        The rows of <root>/load-history.jsonl among its last TAIL_BYTES
        whose ts is a number at or after since, oldest first; [] when the
        file cannot be read, never through a symbolic link.
    """
    try:
        fd = os.open(root / HISTORY, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return []
    with os.fdopen(fd, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        fh.seek(max(0, size - TAIL_BYTES))
        lines = fh.read().decode("utf-8", errors="replace").splitlines()
    rows = [row_of(text) for text in lines[1 if size > TAIL_BYTES else 0:]]
    return [row for row in rows if row is not None and isinstance(row.get("ts"), int | float) and row["ts"] >= since]


def append(root: Path, row: dict) -> None:
    """Args:
        root: the shared state root.
        row: line(); appended to <root>/load-history.jsonl, never through a
            symbolic link, and dropped when the write fails, so the job keeps
            running.
    """
    try:
        fd = os.open(root / HISTORY, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a") as fh:
            fh.write(json.dumps(row) + "\n")
    except OSError:
        return
