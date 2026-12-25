from __future__ import annotations

import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .errors import Held
from .phrasing import PROCEDURE_LINES
from .records import READ_FLAGS, epoch, parse_line

FRESH = 120
TAIL = 1 << 16
ALWAYS = 100
CGROUP = Path("/sys/fs/cgroup")


def tail_lines(path: Path, size: int) -> list[str]:
    """Args:
        path: a file the host sampler appends to; a link, FIFO or other
            non-regular file reads as empty without blocking.
        size: the most bytes to read from its end.

    Returns:
        The complete lines within the last size bytes, oldest first; [] when
        the file cannot be read.
    """
    try:
        with open(os.open(path, READ_FLAGS), "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                return []
            start = max(info.st_size - size, 0)
            handle.seek(start)
            data = handle.read(size)
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[1:] if start else lines


def latest_cpu(path: Path, now: float) -> float | None:
    """Args:
        path: samples.jsonl of the W4 resource feed.
        now: the current time in epoch seconds.

    Returns:
        The cpu percent of the newest timed row, when that row lies at most
        FRESH seconds from now and carries a number from 0 to 100; else None.
    """
    for row in map(parse_line, reversed(tail_lines(path, TAIL))):
        t = None if row is None else epoch(row.get("t"))
        if t is None:
            continue
        cpu = row.get("cpu")
        fresh = abs(now - t) <= FRESH
        return float(cpu) if fresh and not isinstance(cpu, bool) and isinstance(cpu, int | float) and 0 <= cpu <= 100 else None
    return None


def memory_room(group: Path) -> int | None:
    """Args:
        group: a control group folder as the kernel lists it (cgroup v2).

    Returns:
        The bytes left below its memory limit, file pages the kernel drops
        first counted as free; None without a limit or a readable file.
    """
    try:
        limit, used = (int((group / name).read_text(encoding="ascii")) for name in ("memory.max", "memory.current"))
        rows = dict(line.split() for line in (group / "memory.stat").read_text(encoding="ascii").splitlines())
        return limit - used + int(rows["inactive_file"])
    except (OSError, ValueError, KeyError):
        return None


@dataclass(frozen=True)
class CpuGate:
    samples: Path
    threshold: Callable[[], int]
    clock: Callable[[], float]
    late: Callable[[], bool]

    def state(self) -> dict:
        """Returns:
            {"threshold", "cpu", "open"}: open while the latest fresh sample
            lies below the threshold, and at a threshold of ALWAYS even
            without one, so a threshold of 0 never opens; cpu None without a
            fresh sample.
        """
        cpu = latest_cpu(self.samples, self.clock())
        limit = self.threshold()
        return {"threshold": limit, "cpu": cpu, "open": limit >= ALWAYS or (cpu is not None and cpu < limit)}

    def admit(self, line: str) -> None:
        """Args:
            line: the uncached line about to be rendered in a voice the hub
                hands out; a procedure word line renders whatever the CPU,
                it is the same few lines per voice and outlives the cache
                trim.

        Returns:
            None when the line may render; otherwise it raises Held busy for
            every line while readers wait for the hub (late), and while the
            gate is shut Held unknown without a fresh sample and Held busy
            with one.
        """
        if self.late():
            raise Held("busy")
        if line in PROCEDURE_LINES:
            return
        gate = self.state()
        if not gate["open"]:
            raise Held("unknown" if gate["cpu"] is None else "busy")
