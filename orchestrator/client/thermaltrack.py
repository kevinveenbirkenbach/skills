"""Returns:
    The thermal track of a resources sample row (requirement 411): the core
    min, median, second and max beside the package, the queue's step, limits and
    counters, and the fan guard's stage and limits while its state file exists.
"""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Callable
from pathlib import Path

THERMAL = "thermal.py"
STORE = "queue.json"
CORES = {"temp_min_c": "min", "temp_median_c": "median", "temp_second_c": "second", "temp_max_c": "max"}
STEP, LIMITS, COUNTS = "thermal_step", "thermal_limits", "thermal_counts"
FAN = {"fan_stage": "stage", "fan_limits": "limits"}
LAST = (STEP, LIMITS, COUNTS, *FAN)
DIGITS = 1


def read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None


def readings_of(queue: Path) -> Callable[[Path], dict | None]:
    """Returns:
        readings() of the thermal.py beside the installed queue.py; a stand-in
        returning None while it is missing or cannot load, so an older
        install records no core values.
    """
    path = queue.with_name(THERMAL)
    spec = importlib.util.spec_from_file_location("kvb_track_thermal", path) if path.is_file() else None
    found = None
    if spec is not None and spec.loader is not None:
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
            found = getattr(module, "readings", None)
        except (OSError, SyntaxError, ImportError):
            found = None
    return found if callable(found) else lambda _sys_root: None


def cores(found: dict | None) -> dict:
    values = found if isinstance(found, dict) else {}
    return {key: round(values[name], DIGITS) if isinstance(values.get(name), (int, float)) else None for key, name in CORES.items()}


def fan(path: Path) -> dict:
    """Returns:
        {fan_stage, fan_limits} of the fan guard's state file; {} without
        the file, so the row then carries neither (decision 4).
    """
    found = read_json(path)
    if not isinstance(found, dict):
        return {}
    return {key: found.get(name) for key, name in FAN.items()}


def track(sys_root: Path, council: Path, queue: Path, fan_state: Path) -> dict:
    """Args:
        sys_root: where /sys is mounted.
        council: the council directory holding queue.json, where every poll
            and `queue.py config set` leave the step, the limits in force and
            the counters, so the sampler starts no queue.py for them.
        queue: the installed queue.py.
        fan_state: the fan guard's state file, the unit's --fan-state.

    Returns:
        The track fields of one sample row.
    """
    store = read_json(council / STORE)
    data = store if isinstance(store, dict) else {}
    return {**cores(readings_of(queue)(sys_root)), **{key: data.get(key) for key in (STEP, LIMITS, COUNTS)}, **fan(fan_state)}


def last(rows: list[dict]) -> dict:
    """Returns:
        The track fields of the last of rows that carries them, which a
        folded row keeps: counters and limits are states, not means.
    """
    return {key: rows[-1][key] for key in LAST if rows and key in rows[-1]}
