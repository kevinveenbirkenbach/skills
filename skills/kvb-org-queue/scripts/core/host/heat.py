from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

from kvbq_common import (
    COUNTS,
    FULL,
    NO_SENSOR,
    NONE,
    POLL_SECONDS,
    READINGS,
    SMALL,
    THERMAL,
    THERMAL_FILE,
    THERMAL_LIMITS,
    fail,
    strategies,
    thermal,
)

KEY = "thermal"
HEAT_KEYS = ("temp_cap_c", "held_nice", "light_span_c")
LEGACY_KEYS = ("temp_cap_c", "light_span_c")
METRICS = ("package", "min", "median", "second", "max")
PACKAGE = METRICS[0]
STEPS = ("hold", "light")
RANKED = (FULL, SMALL, NONE)
NAMED = {SMALL: STEPS[1], NONE: STEPS[0]}
SIDES = ("upper", "lower")
BOUNDS = "bounds"
POLLS = "polls"
TEMP = "temp_c"
AT = "at"
FALLBACK = " (core inputs missing or unreadable: the package decides)"
SIDED = [[step, side] for step in STEPS for side in SIDES]
MAPS = [*([step] for step in STEPS), *SIDED]


@dataclass(frozen=True)
class Gate:
    """Args:
        steps: {hold: {upper, lower}, light: {upper, lower}}, each a {metric:
            whole °C} map; a metric missing from a map plays no part in it.
        polls: how many readings the median of each metric spans.
        legacy: whether the steps are the package-only ones of
            load_limits.temp_cap_c and light_span_c (requirement 410
            decision 6), whose hold step reads as the cap.
        fallback: whether the steps are fallback_gate()'s, the package
            alone while core readings are missing.
    """

    steps: dict
    polls: int
    legacy: bool
    fallback: bool = False


@dataclass(frozen=True)
class Heat:
    """Args:
        values: {metric: °C} the gate decides on, each the median of the
            metric's last polls readings; a metric without one is missing.
        gate: gate_of() of the config.
    """

    values: dict[str, float]
    gate: Gate


def shipped() -> dict:
    """Returns:
        THERMAL_FILE, read at every call: the steps, polls, held_nice, the
        legacy values and the bounds every value is checked against
        (requirement 410 decision 4); fail() while it cannot be read.
    """
    try:
        return json.loads(THERMAL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        fail(f"{THERMAL_FILE} is unreadable ({error}); reinstall kvb-org-queue")


def limits_of(cfg: dict) -> dict:
    limits = cfg.get("load_limits")
    return limits if isinstance(limits, dict) else {}


def heat(cfg: dict) -> dict[str, int]:
    """Returns:
        {temp_cap_c, held_nice, light_span_c} of load_limits, thermal.json's
        legacy values and held_nice where unset (requirements 308, 337,
        410).
    """
    ship, limits = shipped(), limits_of(cfg)
    found = {"temp_cap_c": ship["legacy"]["temp_cap_c"], "held_nice": ship["held_nice"], "light_span_c": ship["legacy"]["light_span_c"]}
    return {**found, **{key: limits[key] for key in found if key in limits}}


def in_force(cfg: dict) -> dict:
    """Returns:
        load_limits of cfg with held_nice of heat(), without the legacy
        keys while load_limits.thermal replaces them (gate_of()).
    """
    legacy = gate_of(cfg).legacy
    return {**{key: value for key, value in limits_of(cfg).items() if legacy or key not in LEGACY_KEYS}, "held_nice": heat(cfg)["held_nice"]}


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def within(value: object, bound: list[int]) -> bool:
    return whole(value) and bound[0] <= value <= bound[1]


def kept_steps(steps: dict) -> dict:
    """Returns:
        The hold and light steps of steps without the metrics a config
        switched off with None (migrated()).
    """
    return {step: {side: {metric: value for metric, value in steps[step][side].items() if value is not None} for side in SIDES} for step in STEPS}


def legacy_steps(cap: int, span: int, ship: dict) -> dict:
    """Returns:
        The package-only steps of the gate before requirement 410: hold from
        cap, light from span under it, each lasting until the package is
        thermal.json's hysteresis_c under its start.
    """
    gap = ship["legacy"]["hysteresis_c"]
    return {"hold": {"upper": {"package": cap}, "lower": {"package": cap - gap}},
            "light": {"upper": {"package": cap - span}, "lower": {"package": cap - span - gap}}}


def gate_of(cfg: dict) -> Gate:
    """Returns:
        The steps in force: load_limits.thermal laid over thermal.json's;
        without it, while the config sets load_limits.temp_cap_c or
        light_span_c, their package-only legacy_steps() with polls 1; else
        thermal.json's (requirement 410 decisions 3 to 6).
    """
    ship, limits = shipped(), limits_of(cfg)
    if KEY not in limits and any(key in limits for key in LEGACY_KEYS):
        found = heat(cfg)
        return Gate(legacy_steps(found["temp_cap_c"], found["light_span_c"], ship), 1, True)
    steps = strategies.over_steps(ship[KEY], limits[KEY]) if KEY in limits else ship[KEY]
    return Gate(kept_steps(steps), steps[POLLS], False)


def fallback_gate(cfg: dict, gate: Gate) -> Gate:
    """Returns:
        gate on the package alone, for a reading without its core values
        (thermal.readings()): per step the package upper and lower of gate,
        else those of legacy_steps() from heat(), so missing core inputs
        never lower the protection under the gate before requirement 410.
    """
    found = heat(cfg)
    legacy = legacy_steps(found["temp_cap_c"], found["light_span_c"], shipped())
    steps = {step: gate.steps[step] if METRICS[0] in gate.steps[step][SIDES[0]] else legacy[step] for step in STEPS}
    return Gate({step: {side: {METRICS[0]: steps[step][side][METRICS[0]]} for side in SIDES} for step in STEPS}, gate.polls, False, True)


def as_heat(hot: Heat | tuple[float, int, int]) -> Heat:
    """Returns:
        hot, or for a (package °C, temp_cap_c, light_span_c) of package_heat()
        that package reading under its legacy_steps().
    """
    if isinstance(hot, Heat):
        return hot
    temp, cap, span = hot
    return Heat({"package": temp}, Gate(legacy_steps(cap, span, shipped()), 1, True))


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
        sensor), the cap only while the legacy keys decide (gate_of()), and
        NO_SENSOR while the gate is off, else None; `queue.py learned`
        shows it as thermal.
    """
    reading = thermal.package_temp(sys_root)
    cap = {"temp_cap_c": heat(cfg)["temp_cap_c"]} if gate_of(cfg).legacy else {}
    return {"temp_c": reading, **cap, "note": NO_SENSOR if reading is None else None}


def sensed(sys_root: Path) -> dict[str, float] | None:
    """Returns:
        thermal.readings() under sys_root; None without a coretemp sensor,
        when stderr gets NO_SENSOR once (thermal.told()).
    """
    found = thermal.readings(sys_root)
    if found is None:
        thermal.told(f"queue: {NO_SENSOR}")
    return found


def smoothed(readings: list[dict]) -> dict[str, float]:
    """Returns:
        {metric: the median of its values in readings} for every metric some
        reading carries (requirement 410 decision 2).
    """
    return {metric: statistics.median(found) for metric in METRICS if (found := [reading[metric] for reading in readings if metric in reading])}


def gate_heat(cfg: dict, kept: list[dict], sys_root: Path, now: float | None = None) -> tuple[Heat | None, list[dict]]:
    """Args:
        cfg: the config.
        kept: the readings the store keeps (READINGS), oldest first, each
            with the time AT its poll interval began.
        sys_root: where /sys is mounted.
        now: the time of the pass, time.time() while None.

    Returns:
        (the Heat over the last polls readings with one taken now, those
        readings); a reading inside the POLL_SECONDS of the newest kept one
        takes its place, so every waiting hold may poll and the median still
        spans polls intervals (requirement 410 decision 2); a reading
        without core values decides on the package alone (fallback_gate());
        (None, []) without a coretemp sensor (sensed()), which turns the
        gate off.
    """
    reading = sensed(sys_root)
    if reading is None:
        return None, []
    gate, now = gate_of(cfg), time.time() if now is None else now
    fresh = not kept or now - kept[-1][AT] >= POLL_SECONDS
    readings = [*(kept if fresh else kept[:-1]), {**reading, AT: now if fresh else kept[-1][AT]}][-gate.polls:]
    if gate.legacy or all(metric in reading for metric in METRICS[1:]):
        return Heat(smoothed(readings), gate), readings
    return Heat({METRICS[0]: smoothed(readings)[METRICS[0]]}, fallback_gate(cfg, gate)), readings


def pass_heat(cfg: dict, view: dict, sys_root: Path, now: float | None = None) -> Heat | None:
    """Returns:
        gate_heat() of the pass at now; view, the store data of the pass,
        keeps its readings under READINGS beside the step (THERMAL) and
        drops them with the sensor.
    """
    hot, view[READINGS] = gate_heat(cfg, view.get(READINGS, []), sys_root, now)
    if not view[READINGS]:
        view.pop(READINGS)
    return hot


def reaching(values: dict[str, float], bounds: dict[str, int]) -> list[str]:
    return [metric for metric in METRICS if metric in bounds and metric in values and values[metric] >= bounds[metric]]


def above(values: dict[str, float], bounds: dict[str, int]) -> list[str]:
    return [metric for metric in METRICS if metric in bounds and metric in values and values[metric] > bounds[metric]]


def step_of(values: dict[str, float], steps: dict, prior: str) -> str:
    """Args:
        values: {metric: °C}.
        steps: Gate.steps.
        prior: the step of the previous pass (FULL, SMALL or NONE).

    Returns:
        NONE while the hold step holds, SMALL while the light step does,
        else FULL: a step starts once any value reaches its upper and lasts
        until every value is at or under its lower; a held step counts as
        past the light step (requirement 410 decision 3).
    """
    hold, light = steps["hold"], steps["light"]
    if reaching(values, hold["upper"]) or prior == NONE and above(values, hold["lower"]):
        return NONE
    if reaching(values, light["upper"]) or prior in (SMALL, NONE) and above(values, light["lower"]):
        return SMALL
    return FULL


def thermal_step(temp: float, cap: int, span: int, prior: str) -> str:
    """Args:
        temp: the package temperature in °C.
        cap: load_limits.temp_cap_c, the hard bound.
        span: load_limits.light_span_c, how far under the cap the light
            step starts.
        prior: the step of the previous pass (FULL, SMALL or NONE).

    Returns:
        step_of() the package under legacy_steps(): NONE from cap °C, SMALL
        from span °C under it, else FULL; a step already reached lasts until
        the temperature is thermal.json's hysteresis_c under its bound
        (requirement 337 decision 5, requirement 410 decision 6).
    """
    return step_of({"package": temp}, legacy_steps(cap, span, shipped()), prior)


def bump(table: dict, key: str, amount: float) -> None:
    table[key] = round(table[key] + amount, 1) if key in table else round(amount, 1)


def counted(view: dict, prior: str, found: Heat, now: float) -> None:
    """Args:
        view: the store data of the pass; COUNTS keeps {at, starts, seconds,
            by} across passes and restarts (requirement 411 decision 3),
            THERMAL_LIMITS the steps in force for the host sampler.
        prior: the step before this pass.
        found: the Heat this pass decided on; view[THERMAL] is its step.
        now: the pass's epoch seconds.
    """
    if COUNTS not in view:
        view[COUNTS] = {"starts": {}, "seconds": {}, "by": {}}
    counts = view[COUNTS]
    if prior in NAMED and AT in counts:
        bump(counts["seconds"], NAMED[prior], max(0.0, now - counts[AT]))
    step = view[THERMAL]
    if RANKED.index(step) > RANKED.index(prior):
        name = NAMED[step]
        bump(counts["starts"], name, 1)
        if name not in counts["by"]:
            counts["by"][name] = {}
        for metric in reaching(found.values, found.gate.steps[name]["upper"]):
            bump(counts["by"][name], metric, 1)
    counts[AT] = now
    view[THERMAL_LIMITS] = found.gate.steps


def heat_step(view: dict, hot: Heat | tuple[float, int, int] | None, now: float | None = None) -> str | None:
    """Args:
        view: the store data of the pass; THERMAL keeps the step between
            polls, and goes with the sensor.
        hot: pass_heat() of the pass, or package_heat()'s tuple.
        now: the poll's epoch seconds; given, counted() records the pass.

    Returns:
        step_of() of hot over the stored step, stored; None for no thermal
        gate.
    """
    if hot is None:
        view.pop(THERMAL, None)
        return None
    found = as_heat(hot)
    if THERMAL not in view:
        view[THERMAL] = FULL
    prior = view[THERMAL]
    view[THERMAL] = step_of(found.values, found.gate.steps, prior)
    if now is not None:
        counted(view, prior, found, now)
    return view[THERMAL]


def named(metric: str) -> str:
    return metric if metric == METRICS[0] else f"core {metric}"


def title(gate: Gate, step: str) -> str:
    if step == STEPS[1]:
        return "light step"
    return "cap" if gate.legacy else "hold step"


def thermal_reason(hot: Heat | tuple[float, int, int] | None, step: str | None, light: bool) -> str | None:
    """Args:
        hot: pass_heat() of the pass or package_heat()'s tuple, None for no
            thermal gate.
        step: heat_step() of the pass; None counts the step the values
            alone give.
        light: whether the entry's kind is light.

    Returns:
        While the step is NONE a reason that nothing starts, while it is
        SMALL one that only light kinds start, each naming the metric that
        holds and its value (step_reason()) and, at its end, FALLBACK while the package
        alone decides (fallback_gate()); else None.
    """
    if hot is None:
        return None
    found = as_heat(hot)
    held = step_of(found.values, found.gate.steps, FULL) if step is None else step
    note = FALLBACK if found.gate.fallback else ""
    if held == NONE:
        return step_reason(found, STEPS[0], note)
    if held == SMALL and not light:
        return step_reason(found, STEPS[1], f": only light kinds start{note}")
    return None


def step_reason(found: Heat, step: str, tail: str) -> str:
    """Returns:
        Why step holds, followed by tail: the first metric that reaches its
        upper (`core median 91 °C reaches the hold step 90 °C`, `... is past
        the light step ...`), else the first one above its lower, which the
        step waits to cool to (cooled_reason()); the hold step of legacy
        steps reads as `the cap`.
    """
    bounds, name = found.gate.steps[step], title(found.gate, step)
    started = reaching(found.values, bounds["upper"])
    if not started:
        return cooled_reason(found, step, tail)
    metric = started[0]
    verb = "reaches" if step == STEPS[0] else "is past"
    return f"{named(metric)} {found.values[metric]:.0f} °C {verb} the {name} {bounds['upper'][metric]} °C{tail}"


def cooled_reason(found: Heat, step: str, tail: str) -> str:
    bounds, name = found.gate.steps[step], title(found.gate, step)
    waiting = above(found.values, bounds["lower"])
    if not waiting:
        waiting = [metric for metric in METRICS if metric in bounds["lower"] and metric in found.values]
    if not waiting:
        return f"the {name} holds until every metric is at or under its lower{tail}"
    metric = waiting[0]
    stays = "stays held" if step == STEPS[0] else "stays on the light step"
    upper = f" ({name} {bounds['upper'][metric]} °C)" if metric in bounds["upper"] else ""
    return f"{named(metric)} {found.values[metric]:.0f} °C {stays} until it cools to {bounds['lower'][metric]} °C{upper}{tail}"


def heat_line(hot: Heat | None, step: str | None) -> str:
    """Returns:
        `; heat <step>: package <t> °C, core min <t> °C, ... over <n> polls`
        for the list header: the values the gate decides on and the stored
        step (the step they alone give before the first poll); empty
        without a thermal gate.
    """
    if hot is None:
        return ""
    shown = ", ".join(f"{named(metric)} {hot.values[metric]:.0f} °C" for metric in METRICS if metric in hot.values)
    held = step_of(hot.values, hot.gate.steps, FULL) if step is None else step
    return f"; heat {held}: {shown} over {hot.gate.polls} polls"


def gate_state(cfg: dict, data: dict, sys_root: Path, now: float) -> dict:
    """Args:
        cfg: the config.
        data: the store data; its READINGS and THERMAL.
        sys_root: where /sys is mounted.
        now: the time of the reading.

    Returns:
        {reading, values, step, reason, steps, polls, legacy, fallback,
        bounds, note}: the reading taken now ({package, min, median,
        second, max}, None without a sensor), the values the next pass decides on
        (gate_heat()), the step it takes from the stored one and the reason
        a heavy kind would wait with, the steps in force (gate_of()),
        whether the package alone decides for missing core readings
        (fallback_gate()), thermal.json's bounds and NO_SENSOR while the
        gate is off; `queue.py learned` shows it as thermal_gate, the
        Machine panel reads it (requirement 410 decision 7).
    """
    hot, readings = gate_heat(cfg, data.get(READINGS, []), sys_root, now)
    gate = gate_of(cfg)
    step = heat_step(dict(data), hot)
    return {"reading": {key: value for key, value in readings[-1].items() if key != AT} if readings else None,
            "values": {} if hot is None else hot.values, "step": step, "reason": thermal_reason(hot, step, False), "steps": gate.steps,
            "polls": gate.polls, "legacy": gate.legacy, "fallback": hot is not None and hot.gate.fallback, "bounds": shipped()[BOUNDS],
            "note": NO_SENSOR if hot is None else None}
