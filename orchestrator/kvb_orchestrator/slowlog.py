from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from .records import read_jsonl, write_atomic
from .timing import Phases

SLOW_ROUTE = "/api/slow"
SLOW_FILE = "slow-requests.jsonl"
SLOW_SECONDS = 2.0
SLOW_KEPT = 500
HELD = re.compile(r"/mcp|/api/(?:asks|decisions)/[0-9a-f]{16}")
LOCK = threading.Lock()


def held(path: str) -> bool:
    """Returns:
        Whether path is a route that holds its request open on purpose (the
        MCP session and the wait of an ask or decision), which is never a
        slow request.
    """
    return HELD.fullmatch(path) is not None


def entry_of(method: str, path: str, status: int, phases: Phases, now: float) -> dict:
    """Args:
        method: the HTTP method.
        path: the route without its query, so no secret reaches the file.
        status: the status the hub answered.
        phases: the request's clock and named phases.
        now: the wall-clock moment, epoch seconds.

    Returns:
        {ts, method, route, status, ms, phases}, ms the total in milliseconds.
    """
    return {"ts": int(now), "method": method, "route": path, "status": status, "ms": round(phases.elapsed() * 1000, 1), "phases": phases.rows()}


def record(folder: Path, method: str, path: str, status: int, phases: Phases) -> bool:
    """Args:
        folder: the hub's state directory, the one it may write.
        method: the HTTP method.
        path: the route without its query.
        status: the status the hub answered.
        phases: the request's clock and named phases.

    Returns:
        Whether the request took SLOW_SECONDS or more and was added to
        SLOW_FILE, which keeps its last SLOW_KEPT lines; a held route or a
        file that cannot be written is not recorded.
    """
    if phases.elapsed() < SLOW_SECONDS or held(path):
        return False
    entry = entry_of(method, path, status, phases, time.time())
    with LOCK:
        rows = [*read_jsonl(folder / SLOW_FILE), entry][-SLOW_KEPT:]
        try:
            write_atomic(folder / SLOW_FILE, "".join(f"{json.dumps(row, separators=(',', ':'))}\n" for row in rows).encode())
        except OSError:
            return False
    return True


def read(handler: object) -> dict:
    return view(handler.server.hub.own_state)


def view(folder: Path) -> dict:
    """Returns:
        {threshold, kept, requests}: SLOW_SECONDS, SLOW_KEPT and the
        recorded requests, newest first.
    """
    with LOCK:
        rows = read_jsonl(folder / SLOW_FILE)
    return {"threshold": SLOW_SECONDS, "kept": SLOW_KEPT, "requests": rows[::-1]}
