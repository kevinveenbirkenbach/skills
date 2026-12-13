"""Returns:
    MEMORY_ROUTE: the page's read-only view of the hub process's memory.
    TOP: how many allocation sites view() lists while tracemalloc traces;
        the container traces only with PYTHONTRACEMALLOC=1 set.
"""

from __future__ import annotations

import tracemalloc
from pathlib import Path

MEMORY_ROUTE = "/api/memory"
TOP = 25
STATUS = Path("/proc/self/status")
FIELDS = ("VmRSS", "VmHWM", "RssAnon", "RssFile")


def resident(status: Path = STATUS) -> dict[str, int]:
    """Args:
        status: a /proc/<pid>/status file.

    Returns:
        {field: kibibytes} for each of FIELDS the file lists.
    """
    found = {}
    for line in status.read_text(encoding="ascii", errors="replace").splitlines():
        name, _, value = line.partition(":")
        if name in FIELDS:
            found[name] = int(value.split()[0])
    return found


def view(status: Path = STATUS) -> dict:
    """Args:
        status: a /proc/<pid>/status file.

    Returns:
        {"rss_kib", "tracing", "traced_kib", "peak_kib", "top"}: top lists
        the TOP allocation sites by size as {"site", "kib", "count"} and is
        empty, like the traced figures, while tracemalloc is off.
    """
    if not tracemalloc.is_tracing():
        return {"rss_kib": resident(status), "tracing": False, "traced_kib": 0, "peak_kib": 0, "top": []}
    current, peak = tracemalloc.get_traced_memory()
    stats = tracemalloc.take_snapshot().filter_traces((tracemalloc.Filter(False, tracemalloc.__file__),)).statistics("lineno")[:TOP]
    top = [{"site": f"{stat.traceback[0].filename}:{stat.traceback[0].lineno}", "kib": stat.size // 1024, "count": stat.count} for stat in stats]
    return {"rss_kib": resident(status), "tracing": True, "traced_kib": current // 1024, "peak_kib": peak // 1024, "top": top}
