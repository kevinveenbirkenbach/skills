from __future__ import annotations

from pathlib import Path

from kvbq_common import HEAT, HELD_NICE, NO_SENSOR, TEMP_CAPS, thermal


def heat(cfg: dict) -> dict[str, int]:
    """Returns:
        {temp_cap_c, held_nice} of load_limits, HEAT where unset
        (requirement 308).
    """
    limits = cfg.get("load_limits")
    return {key: limits.get(key, HEAT[key]) if isinstance(limits, dict) else HEAT[key] for key in HEAT}


def heat_problem(cfg: dict) -> str | None:
    """Returns:
        Why load_limits.temp_cap_c is no whole °C from TEMP_CAPS[0] to
        TEMP_CAPS[1] or load_limits.held_nice not 0 or 1, None when both fit
        or are unset.
    """
    found = heat(cfg)
    whole = {key: isinstance(value, int) and not isinstance(value, bool) for key, value in found.items()}
    if not (whole["temp_cap_c"] and TEMP_CAPS[0] <= found["temp_cap_c"] <= TEMP_CAPS[1]):
        return f"load_limits.temp_cap_c is a whole °C from {TEMP_CAPS[0]} to {TEMP_CAPS[1]}"
    if not (whole["held_nice"] and found["held_nice"] in HELD_NICE):
        return "load_limits.held_nice is 1 (held jobs yield) or 0 (they do not)"
    return None


def package_heat(cfg: dict, sys_root: Path) -> tuple[float, int] | None:
    """Returns:
        (the package temperature thermal.package_temp() reads under
        sys_root, load_limits.temp_cap_c), None without a coretemp sensor:
        the thermal gate is off and stderr gets NO_SENSOR once (thermal.told()).
    """
    reading = thermal.package_temp(sys_root)
    if reading is None:
        thermal.told(f"queue: {NO_SENSOR}")
    return None if reading is None else (reading, heat(cfg)["temp_cap_c"])


def thermal_state(cfg: dict, sys_root: Path) -> dict:
    """Returns:
        {temp_c, temp_cap_c, note}: the package temperature (None without a
        sensor), the cap, and NO_SENSOR while the gate is off, else None;
        `queue.py learned` shows it as thermal.
    """
    reading = thermal.package_temp(sys_root)
    return {"temp_c": reading, "temp_cap_c": heat(cfg)["temp_cap_c"], "note": NO_SENSOR if reading is None else None}


def thermal_reason(hot: tuple[float, int] | None) -> str | None:
    """Args:
        hot: package_heat() of the pass, None for no thermal gate.

    Returns:
        `package <t> °C reaches the cap <cap> °C` while the package is at or
        above the cap, else None.
    """
    if hot is None or hot[0] < hot[1]:
        return None
    return f"package {hot[0]:.0f} °C reaches the cap {hot[1]} °C"
