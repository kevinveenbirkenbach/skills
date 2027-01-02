"""Returns:
    SENSOR: the hwmon name of the CPU package sensor.
    package_temp: the CPU package temperature under a /sys root, the one
        reading the queue's thermal gate (queue.py) and the host sampler
        (orchestrator/client/resources.py) share (requirement 308).
    core_temps / readings: every `Core N` input beside it and the package
        with the min, median, second hottest and max over those cores
        (requirements 410, 554).
    told: a line on stderr once per process.
"""

from __future__ import annotations

import contextlib
import functools
import statistics
import sys
from pathlib import Path

SENSOR = "coretemp"
HWMON = Path("class") / "hwmon"
NAME = "name"
READING = "temp1_input"
LABELS = "temp*_label"
LABEL_END = "_label"
INPUT_END = "_input"
CORE = "Core "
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


def sensors(sys_root: Path) -> list[Path]:
    """Returns:
        Every <sys_root>/class/hwmon/* whose name file reads SENSOR, found by
        that name and never by a fixed hwmonN index, which changes between
        boots; [] without a readable hwmon folder.
    """
    try:
        folders = sorted((sys_root / HWMON).iterdir())
    except OSError:
        return []
    return [folder for folder in folders if read_text(folder / NAME) == SENSOR]


def package_temp(sys_root: Path) -> float | None:
    """Args:
        sys_root: where /sys is mounted.

    Returns:
        The highest temp1_input in °C of every sensors() folder; None
        without one or while none of them can be read.
    """
    found = [milli(read_text(folder / READING)) for folder in sensors(sys_root)]
    readings = [value for value in found if value is not None]
    return max(readings) if readings else None


def core_temps(sys_root: Path) -> list[float | None]:
    """Returns:
        The tempN_input in °C of every sensors() folder whose tempN_label
        starts with `Core `, all sensors combined; None for each input that
        cannot be read and for each label that cannot be read, since it may
        name a core: a hot core never hides behind an unreadable label.
    """
    labels = [(label, read_text(label)) for folder in sensors(sys_root) for label in sorted(folder.glob(LABELS))]
    return [None if text is None else milli(read_text(label.with_name(label.name.removesuffix(LABEL_END) + INPUT_END)))
            for label, text in labels if text is None or text.startswith(CORE)]


def readings(sys_root: Path) -> dict[str, float] | None:
    """Returns:
        {package, min, median, second, max} in °C: package_temp() and the
        min, median, second hottest (the only one of a single core) and max
        of core_temps(); the core values only while
        there is a `Core ` input and every one of them reads, so an
        unreadable hot core never hides behind cooler ones and the gate
        falls back to the package (requirement 410); None without a
        package reading, which turns the thermal gate off.
    """
    package = package_temp(sys_root)
    if package is None:
        return None
    cores = core_temps(sys_root)
    whole = bool(cores) and None not in cores
    spread = {"min": min(cores), "median": statistics.median(cores), "second": sorted(cores)[-2:][0], "max": max(cores)} if whole else {}
    return {"package": package, **spread}
