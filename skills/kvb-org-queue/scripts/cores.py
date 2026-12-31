from __future__ import annotations

import contextlib
import functools
import importlib.util
import json
import math
import os
import time
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

NOFOLLOW = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "nofollow.py"

CORES = "cores"
CPUS = "cpus"
HISTORY = "load-history.jsonl"
HISTORY_BYTES = 4 << 20
HISTORY_LOCK = "load-history.lock"
HISTORY_LOCK_SECONDS = 1.0
WINDOW = "job_window"
TAIL_BYTES = 1 << 16
WORKER_VARIABLES = ("INFINITO_WORKER_CPU", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "PYTEST_XDIST_AUTO_NUM_WORKERS")
JOB = "KVB_QUEUE_JOB"
ABOVE = "KVB_QUEUE_ABOVE"
SHARE = 85
FLOOR = 2


@functools.cache
def nofollow() -> ModuleType:
    """Returns:
        kvb-org-organize's nofollow.py, loaded at the first append(), so
        kvb-code-review reads the names of this file without it.
    """
    spec = importlib.util.spec_from_file_location("kvb_queue_cores_nofollow", NOFOLLOW)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


class Ask(NamedTuple):
    """Args:
        low: the min of the job's cores (corespan.span()).
        high: their max.
        light: whether its kind is light and reserves nothing.
        reserve: the free cores left to the waiting jobs ahead of it, the
            highest of their mins, so a job behind never starves their floor.
    """

    low: int
    high: int
    light: bool
    reserve: int


def allot(entries: list[dict], entry_id: str, ask: Ask, cores: list[int], size: int) -> list[int]:
    """Args:
        entries: every queue entry; active ones hold their `cores`.
        entry_id: the entry being granted.
        ask: what it asks for.
        cores: online().
        size: capped(), the budget's core count.

    Returns:
        The budget cores (the first size cores) no other active entry
        holds, past the first ask.reserve of them, lowest first, at most
        ask.high, once at least ask.low of them are free; [] while fewer
        are, so the job waits; a light job then gets the first ask.low
        budget cores, so it never waits for a core.
    """
    budget = cores[:size]
    held = {core for e in entries if e["status"] == "active" and e["id"] != entry_id for core in e.get(CORES) or ()}
    free = [core for core in budget if core not in held][ask.reserve:]
    if len(free) >= ask.low:
        return free[:ask.high]
    return budget[:ask.low] if ask.light else []


def committed(entries: list[dict], busy: dict[int, float], learned: dict[str, float | None]) -> float:
    """Args:
        entries: every queue entry; active ones hold their `cores`.
        busy: {core: busy percent} over the load window (watch.core_busy()).
        learned: {entry id: the job's learned share per held core in
            percent of one core (load.core_shares()), None while its
            signature has fewer than history.MIN_RUNS rows, booked at the
            measurement alone}; it holds every active entry's id.

    Returns:
        The host CPU in percent the pinned jobs and everything beside them
        take as one budget: every core as busy as it was, a held core of an
        active entry at the larger of that and the entry's learned share
        per core, at the measurement alone while its signature is
        unlearned; so the size of a pin, widened over idle cores, never
        inflates a job; 0 without a held core or a sample.
    """
    held = held_cores(entries)
    if not held or not busy:
        return 0.0
    own = {core: learned[held[core]] for core in busy if core in held and learned[held[core]] is not None}
    booked = {core: max(busy[core], own[core]) if core in own else busy[core] for core in busy}
    return sum(booked.values()) / len(booked)


def held_cores(entries: list[dict]) -> dict[int, str]:
    """Returns:
        {core: entry id} of every core an active entry holds.
    """
    return {core: e["id"] for e in entries if e["status"] == "active" for core in e.get(CORES) or ()}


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


def environment(workers: int, job: str) -> dict[str, str]:
    """Args:
        workers: the most cores the job may hold, the max of its span
            clamped to the pin budget, not the cores it starts on.
        job: the granted entry's id.

    Returns:
        The caller's environment with every WORKER_VARIABLES entry set to
        workers, replacing an inherited value, so worker pools size to the
        job's span and not to the host, and JOB set to job, so a command
        can tell it runs inside a hold.
    """
    return {**os.environ, **dict.fromkeys(WORKER_VARIABLES, str(workers)), JOB: job}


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
            cores it is pinned to now, None on its first line.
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
            running. Above HISTORY_BYTES the file keeps the newest lines of
            half that size.
    """
    path, files = root / HISTORY, nofollow()
    with contextlib.suppress(OSError), files.locked(root, root / HISTORY_LOCK, 0o600, HISTORY_LOCK_SECONDS):
        files.append(root, path, json.dumps(row) + "\n", 0o600)
        if path.lstat().st_size > HISTORY_BYTES:
            files.replace(root, path, files.read_tail(root, path, HISTORY_BYTES // 2), 0o600)
