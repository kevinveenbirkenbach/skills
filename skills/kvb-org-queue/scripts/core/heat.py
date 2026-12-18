from __future__ import annotations

from pathlib import Path

from kvbq_common import (
    FULL,
    HEAT,
    HELD_NICE,
    LIGHT_SPANS,
    NO_SENSOR,
    NONE,
    SMALL,
    STEP_HYSTERESIS,
    TEMP_CAPS,
    THERMAL,
    thermal,
)


def heat(cfg: dict) -> dict[str, int]:
    """Returns:
        {temp_cap_c, held_nice, light_span_c} of load_limits, HEAT where
        unset (requirements 308, 337).
    """
    limits = cfg.get("load_limits")
    return {key: limits.get(key, HEAT[key]) if isinstance(limits, dict) else HEAT[key] for key in HEAT}


def heat_problem(cfg: dict) -> str | None:
    """Returns:
        Why load_limits.temp_cap_c is no whole °C from TEMP_CAPS[0] to
        TEMP_CAPS[1], load_limits.held_nice not 0 or 1 or
        load_limits.light_span_c no whole °C from LIGHT_SPANS[0] to
        LIGHT_SPANS[1], None when all fit or are unset.
    """
    found = heat(cfg)
    whole = {key: isinstance(value, int) and not isinstance(value, bool) for key, value in found.items()}
    if not (whole["temp_cap_c"] and TEMP_CAPS[0] <= found["temp_cap_c"] <= TEMP_CAPS[1]):
        return f"load_limits.temp_cap_c is a whole °C from {TEMP_CAPS[0]} to {TEMP_CAPS[1]}"
    if not (whole["held_nice"] and found["held_nice"] in HELD_NICE):
        return "load_limits.held_nice is 1 (held jobs yield) or 0 (they do not)"
    if not (whole["light_span_c"] and LIGHT_SPANS[0] <= found["light_span_c"] <= LIGHT_SPANS[1]):
        return f"load_limits.light_span_c is a whole °C from {LIGHT_SPANS[0]} to {LIGHT_SPANS[1]} under the cap"
    return None


def package_heat(cfg: dict, sys_root: Path) -> tuple[float, int, int] | None:
    """Returns:
        (the package temperature thermal.package_temp() reads under
        sys_root, load_limits.temp_cap_c, load_limits.light_span_c), None
        without a coretemp sensor: the thermal gate is off and stderr gets
        NO_SENSOR once (thermal.told()).
    """
    reading = thermal.package_temp(sys_root)
    if reading is None:
        thermal.told(f"queue: {NO_SENSOR}")
        return None
    found = heat(cfg)
    return reading, found["temp_cap_c"], found["light_span_c"]


def thermal_state(cfg: dict, sys_root: Path) -> dict:
    """Returns:
        {temp_c, temp_cap_c, note}: the package temperature (None without a
        sensor), the cap, and NO_SENSOR while the gate is off, else None;
        `queue.py learned` shows it as thermal.
    """
    reading = thermal.package_temp(sys_root)
    return {"temp_c": reading, "temp_cap_c": heat(cfg)["temp_cap_c"], "note": NO_SENSOR if reading is None else None}


def thermal_step(temp: float, cap: int, span: int, prior: str) -> str:
    """Args:
        temp: the package temperature in °C.
        cap: load_limits.temp_cap_c, the hard bound.
        span: load_limits.light_span_c, how far under the cap the light
            step starts.
        prior: the step of the previous pass (FULL, SMALL or NONE).

    Returns:
        NONE from cap °C, SMALL from span °C under it, else FULL; a step
        already reached lasts until the temperature is STEP_HYSTERESIS °C
        under its bound, so NONE leaves above cap less the hysteresis and
        SMALL above cap less the span and the hysteresis (requirement 337,
        decision 5; span configurable since pick a3f4f02a).
    """
    light = cap - span
    if temp >= cap or prior == NONE and temp > cap - STEP_HYSTERESIS:
        return NONE
    if temp >= light or prior in (SMALL, NONE) and temp > light - STEP_HYSTERESIS:
        return SMALL
    return FULL


def heat_step(view: dict, hot: tuple[float, int, int] | None) -> str | None:
    """Args:
        view: the store data of the pass; THERMAL keeps the step between
            polls, and goes with the sensor.
        hot: package_heat() of the pass.

    Returns:
        thermal_step() of hot over the stored step, stored; None for no
        thermal gate.
    """
    if hot is None:
        view.pop(THERMAL, None)
        return None
    if THERMAL not in view:
        view[THERMAL] = FULL
    view[THERMAL] = thermal_step(*hot, view[THERMAL])
    return view[THERMAL]


def thermal_reason(hot: tuple[float, int, int] | None, step: str | None, light: bool) -> str | None:
    """Args:
        hot: package_heat() of the pass, None for no thermal gate.
        step: heat_step() of the pass; None counts the step the
            temperature alone gives.
        light: whether the entry's kind is light.

    Returns:
        While the step is NONE a reason that nothing starts (`package <t>
        °C reaches the cap <cap> °C`, or the cooling it waits for), while
        it is SMALL one that only light kinds start; else None.
    """
    if hot is None:
        return None
    temp, cap, span = hot
    found = thermal_step(temp, cap, span, FULL) if step is None else step
    if found == NONE:
        if temp >= cap:
            return f"package {temp:.0f} °C reaches the cap {cap} °C"
        return f"package {temp:.0f} °C stays held until it cools to {cap - STEP_HYSTERESIS} °C (cap {cap} °C)"
    if found == SMALL and not light:
        step_at = cap - span
        if temp >= step_at:
            return f"package {temp:.0f} °C is past the light step {step_at} °C: only light kinds start"
        return f"package {temp:.0f} °C stays on the light step until it cools to {step_at - STEP_HYSTERESIS} °C (light step {step_at} °C): only light kinds start"
    return None
