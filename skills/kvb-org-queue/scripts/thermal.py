"""Returns:
    SENSOR: the hwmon name of the CPU package sensor.
    package_temp: the CPU package temperature under a /sys root, the one
        reading the queue's thermal gate (queue.py) and the host sampler
        (orchestrator/client/resources.py) share (requirement 308).
    told: a line on stderr once per process.
"""

from __future__ import annotations

import contextlib
import functools
import sys
from pathlib import Path

SENSOR = "coretemp"
HWMON = Path("class") / "hwmon"
NAME = "name"
READING = "temp1_input"
MILLI = 1000


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


def milli(text: str | None) -> float | None:
    return int(text) / MILLI if text is not None and text.lstrip("-").isdigit() else None


@functools.cache
def told(line: str) -> None:
    """Args:
        line: printed on stderr the first time this process passes it and
            never again; a stderr that refuses it stays silent.
    """
    with contextlib.suppress(OSError):
        print(line, file=sys.stderr, flush=True)


def package_temp(sys_root: Path) -> float | None:
    """Args:
        sys_root: where /sys is mounted.

    Returns:
        The highest temp1_input in °C of every <sys_root>/class/hwmon/*
        whose name file reads SENSOR, found by that name and never by a
        fixed hwmonN index, which changes between boots; None without one
        or while none of them can be read.
    """
    try:
        folders = sorted((sys_root / HWMON).iterdir())
    except OSError:
        return None
    found = [milli(read_text(folder / READING)) for folder in folders if read_text(folder / NAME) == SENSOR]
    readings = [value for value in found if value is not None]
    return max(readings) if readings else None
