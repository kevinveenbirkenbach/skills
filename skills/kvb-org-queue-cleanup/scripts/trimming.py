"""What a round of cleanup.py drops for its age: rows of both queue histories and logs of jobs that left the queue."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import ModuleType


def ended_before(line: str, cutoff: float) -> bool:
    try:
        row = json.loads(line)
    except (ValueError, RecursionError):
        return False
    return isinstance(row, dict) and isinstance(row.get("end"), (int, float)) and row["end"] < cutoff


def trim_history(nofollow: ModuleType, base: Path, path: Path, cutoff: float) -> int:
    """Args:
        nofollow: nofollow.py of kvb-org-organize.
        base: the trusted directory holding path.
        path: a queue history; every line but a row that ended before cutoff
            stays byte for byte, and lines appended while it is rewritten
            follow into the new file.
        cutoff: epoch seconds.

    Returns:
        The rows dropped; 0 for a missing or unreadable file.
    """
    try:
        with open(nofollow.open_below(base, path, os.O_RDONLY, 0), "rb") as old:
            lines = old.read(nofollow.READ_LIMIT).decode("utf-8", errors="replace").splitlines()
            kept = [line for line in lines if not ended_before(line, cutoff)]
            if len(kept) == len(lines):
                return 0
            nofollow.replace(base, path, "".join(f"{line}\n" for line in kept), 0o600)
            late = old.read(nofollow.READ_LIMIT)
        if late:
            nofollow.append(base, path, late.decode("utf-8", errors="replace"), 0o600)
    except OSError:
        return 0
    return len(lines) - len(kept)


def trim_histories(queue: ModuleType, now: float) -> None:
    watch, cutoff = queue.watch, now - queue.history.WINDOW_SECONDS
    dropped = sum(trim_history(queue.nofollow, base, path, cutoff) for base, path in ((watch.ROOT, watch.HISTORY), (watch.KEPT, watch.KEPT_HISTORY)))
    if dropped:
        print(f"queue-cleanup: dropped {dropped} queue history rows that ended over {queue.history.WINDOW_SECONDS // 86400} days ago")


def trim_logs(queue: ModuleType, now: float) -> None:
    cfg, _ = queue.watch.announced_config()
    hours = queue.strategies.policy(cfg if isinstance(cfg, dict) else {})["log_age_hours"]
    dropped = queue.sweep_logs(queue.read_store()["entries"], now, hours * 3600)
    if dropped:
        print(f"queue-cleanup: dropped {dropped} job logs of jobs that left the queue over {hours} hours ago")
