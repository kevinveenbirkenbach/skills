from __future__ import annotations

import contextlib
import json
import math
import os
import stat

from kvbq_common import (
    BAND,
    BUDGET_KEYS,
    FIFO,
    ORDER,
    ORDER_RULES,
    OVERBOOK,
    OVERBOOK_KEY,
    OVERBOOKS,
    REVIEW_KIND,
    REVIEW_NEED_GB,
    SIZING,
    SLOT_LIMITS,
    STRATEGY,
    fail,
    history,
    ladders,
    limit_file,
    nofollow,
    pausing,
    priorities,
    strategies,
    watch,
)
from kvbq_heat import (
    BOUNDS,
    KEY,
    LEGACY_KEYS,
    MAPS,
    METRICS,
    PACKAGE,
    POLLS,
    SIDED,
    SIDES,
    STEPS,
    TEMP,
    gate_of,
    heat,
    kept_steps,
    limits_of,
    shipped,
    within,
)


def config() -> dict:
    cfg, _ = watch.announced_config()
    if cfg is None:
        fail(f"no config at {watch.CONFIG}; the queue reads the kvb-org-organize watch config")
    cfg = ported(cfg)
    problem = config_problem(cfg)
    if problem is not None:
        fail(problem)
    return cfg


def defaulted(cfg: dict) -> dict:
    """Returns:
        cfg with slot_need_gb.review at REVIEW_NEED_GB where the config
        names none, so the review kind needs no operator edit
        (requirement 337).
    """
    need = cfg.get("slot_need_gb")
    return cfg if not isinstance(need, dict) else {**cfg, "slot_need_gb": {REVIEW_KIND: REVIEW_NEED_GB, **need}}


def ported(cfg: dict) -> dict:
    """Returns:
        cfg defaulted(), with priority_agents ported into priority_rules
        (priorities.migrated()). The config file still holding
        priority_agents is rewritten so once, atomically in its mode
        (write_config()); a link or a file that cannot be read or written
        stays as it is.
    """
    cfg = defaulted(cfg)
    if priorities.LEGACY not in cfg:
        return cfg
    with contextlib.suppress(*watch.UNUSABLE):
        stored = None if watch.CONFIG.is_symlink() else watch.load_config()
        if isinstance(stored, dict) and priorities.LEGACY in stored:
            write_config(priorities.migrated(stored))
    return priorities.migrated(cfg)


def write_config(cfg: dict) -> None:
    mode = stat.S_IMODE(os.lstat(watch.CONFIG).st_mode)
    nofollow.rewrite(watch.CONFIG.parent, watch.CONFIG, json.dumps(cfg, indent=2) + "\n", mode)


def rules_of(cfg: dict) -> list[dict]:
    return cfg.get(priorities.KEY, [])


def config_problem(cfg: dict) -> str | None:
    return (watch.missing(cfg, (*BUDGET_KEYS, *watch.MEMORY_KEYS)) or cap_problem(cfg) or band_problem(cfg) or sizing_problem(cfg)
            or heat_problem(cfg) or overbook_problem(cfg) or order_problem(cfg) or strategies.problem(cfg) or learning_problem(cfg)
            or priorities.profile_problem(cfg.get(priorities.PROFILES)) or ladders.problem(cfg.get(ladders.KEY))
            or priorities.problem(rules_of(cfg), priorities.modes(cfg)) or pausing.problem(cfg))


def profile_knobs(cfg: dict) -> dict[str, dict]:
    """Returns:
        {profile name: its knobs} of the config, the presets included
        (priorities.profiles(), requirement 285 decision 11).
    """
    return priorities.by_name(cfg)


def order_rule(cfg: dict) -> str:
    """Returns:
        strategy.order of the config, FIFO where unset: how waiting jobs of
        equal priority line up (ordered(), decision 334/11).
    """
    held = cfg.get(STRATEGY)
    return held.get(ORDER, FIFO) if isinstance(held, dict) else FIFO


def order_problem(cfg: dict) -> str | None:
    return None if order_rule(cfg) in ORDER_RULES else f"{STRATEGY}.{ORDER} is one of {', '.join(ORDER_RULES)}"


def overbook(cfg: dict) -> int:
    limits = cfg.get("load_limits")
    return limits.get(OVERBOOK_KEY, OVERBOOK) if isinstance(limits, dict) else OVERBOOK


def overbook_problem(cfg: dict) -> str | None:
    found = overbook(cfg)
    if isinstance(found, int) and not isinstance(found, bool) and OVERBOOKS[0] <= found <= OVERBOOKS[1]:
        return None
    return f"load_limits.{OVERBOOK_KEY} is a whole percent from {OVERBOOKS[0]} to {OVERBOOKS[1]}"


def overbooked(band: dict[str, dict[str, float]], percent: int) -> dict[str, dict[str, float]]:
    """Returns:
        band with its CPU low, high and target times percent / 100: CPU
        booked past its limits only slows held jobs, which yield under
        held_nice, while RAM keeps its limits (decision 334/10, card
        6063ab7f).
    """
    return {level: {**limits, "cpu": limits["cpu"] * percent / 100} for level, limits in band.items()}


def learning_problem(cfg: dict) -> str | None:
    """Returns:
        Why history.WINDOW_KEY is no {kind: whole number of runs from 1 on}
        map, None when it fits or is unset.
    """
    windows = cfg.get(history.WINDOW_KEY, {})
    if isinstance(windows, dict) and all(isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in windows.values()):
        return None
    return f"{history.WINDOW_KEY} is no {{kind: whole number of runs from 1 on}} map"


def band_problem(cfg: dict) -> str | None:
    """Returns:
        Why load_limits.band_low and band_high (BAND where unset) are no
        finite numbers above 0 with band_low below band_high, None when
        they are.
    """
    limits = cfg.get("load_limits")
    values = [limits.get(key, BAND[key]) if isinstance(limits, dict) else None for key in BAND]
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 for v in values) and values[0] < values[1]:
        return None
    return "load_limits.band_low and load_limits.band_high are percentages above 0, band_low below band_high"


def band(cfg: dict) -> dict[str, dict[str, float]]:
    """Returns:
        {low: {ram, cpu}, high: {ram, cpu}}: the lower and upper limit of
        cpu and ram under the limits file in force (limit_file.KEY), else
        load_limits.band_low and band_high of the config, BAND where unset,
        for both resources.
    """
    held = cfg.get(limit_file.KEY)
    if held is not None:
        return {"low": {r: held[r]["lower"] for r in history.RESOURCES}, "high": {r: held[r]["upper"] for r in history.RESOURCES}}
    limits = cfg["load_limits"]
    low, high = (limits.get(key, BAND[key]) for key in BAND)
    return {"low": dict.fromkeys(history.RESOURCES, low), "high": dict.fromkeys(history.RESOURCES, high)}


def sizing(cfg: dict) -> tuple[float, int]:
    """Returns:
        (load_limits.core_ceiling, load_limits.core_floor), SIZING where
        unset: the most of the online cores in percent and the fewest cores
        the pin budget spans (cores.capped()).
    """
    limits = cfg["load_limits"]
    return limits.get("core_ceiling", SIZING["core_ceiling"]), limits.get("core_floor", SIZING["core_floor"])


def sizing_problem(cfg: dict) -> str | None:
    """Returns:
        Why load_limits.core_ceiling is no percentage above 0 up to 100 or
        load_limits.core_floor no whole number of cores from 1 on, None
        when both fit or are unset.
    """
    limits = cfg.get("load_limits")
    if not isinstance(limits, dict):
        return None
    ceiling, floor = sizing(cfg)
    if not (isinstance(ceiling, (int, float)) and not isinstance(ceiling, bool) and math.isfinite(ceiling) and 0 < ceiling <= 100):
        return "load_limits.core_ceiling is a percentage of the cores above 0 up to 100"
    if not (isinstance(floor, int) and not isinstance(floor, bool) and floor >= 1):
        return "load_limits.core_floor is a whole number of cores from 1 on"
    return None


def cap_problem(cfg: dict) -> str | None:
    """Returns:
        Why history.RAM_CAP is no {kind: percent above 0 up to 100} map, None
        when it is one or unset.
    """
    caps = cfg.get(history.RAM_CAP, {})
    if isinstance(caps, dict) and all(
        isinstance(cap, (int, float)) and not isinstance(cap, bool) and 0 < cap <= 100 for cap in caps.values()
    ):
        return None
    return f"{history.RAM_CAP} is no {{kind: percent above 0 up to 100}} map"


def fresh(cfg: dict) -> dict:
    """Returns:
        The config as it stands now under the limits file in force
        (watch.with_limits()), else cfg while the file is missing, unusable
        (watch.checked_config()) or incomplete, so a half-saved edit never
        ends a wait.
    """
    try:
        now = ported(watch.with_limits(watch.checked_config(watch.load_config()))[0])
    except watch.UNUSABLE:
        return cfg
    if config_problem(now) is not None:
        return cfg
    return now


def caps(cfg: dict) -> dict[str, int]:
    return cfg.get(SLOT_LIMITS, {})


def heat_problem(cfg: dict) -> str | None:
    """Returns:
        Why load_limits.temp_cap_c, held_nice or light_span_c is no whole
        number inside its bound of thermal.json, or thermal_problem() of
        load_limits.thermal; None when all fit or are unset.
    """
    ship, found = shipped(), heat(cfg)
    bounds = ship[BOUNDS]
    if not within(found["temp_cap_c"], bounds["temp_cap_c"]):
        return f"load_limits.temp_cap_c is a whole °C from {bounds['temp_cap_c'][0]} to {bounds['temp_cap_c'][1]}"
    if not within(found["held_nice"], bounds["held_nice"]):
        return "load_limits.held_nice is 1 (held jobs yield) or 0 (they do not)"
    if not within(found["light_span_c"], bounds["light_span_c"]):
        return f"load_limits.light_span_c is a whole °C from {bounds['light_span_c'][0]} to {bounds['light_span_c'][1]} under the cap"
    return thermal_problem(limits_of(cfg).get(KEY), ship)


def thermal_problem(given: object, ship: dict) -> str | None:
    """Args:
        given: load_limits.thermal of the config, None while unset.
        ship: shipped().

    Returns:
        Why given is no map of polls and the hold and light steps, names a
        bound or an unknown setting (key_problem()), holds a value outside
        its bound (value_problem()), or, laid over thermal.json's steps,
        holds steps that cannot work (steps_problem()); None when it fits
        or is unset.
    """
    if given is None:
        return None
    if not isinstance(given, dict):
        return f"load_limits.{KEY} is no {{{POLLS}, hold, light}} map"
    bounds = {**ship[BOUNDS], PACKAGE: package_bound(ship)}
    problems = (part_problem([name], value, bounds) for name, value in given.items())
    return next((problem for problem in problems if problem is not None), None) or steps_problem(kept_steps(strategies.over_steps(ship[KEY], given)))


def package_bound(ship: dict) -> list[int]:
    """Returns:
        The bound of a package value: temp_c, its low end widened to the
        lowest light lower the legacy keys allow (lowest cap, widest span,
        hysteresis), so every legacy gate stays settable once migrated().
    """
    bounds = ship[BOUNDS]
    floor = bounds["temp_cap_c"][0] - bounds["light_span_c"][1] - ship["legacy"]["hysteresis_c"]
    return [min(bounds[TEMP][0], floor), bounds[TEMP][1]]


def setting(path: list[str]) -> str:
    return ".".join(["load_limits", KEY, *path])


def key_problem(path: list[str]) -> str | None:
    """Args:
        path: the names under load_limits.thermal.

    Returns:
        Why path names no setting: a bound, which only thermal.json holds,
        an unknown metric, or no step, side or polls; None for polls, a
        step, a side of one or a metric of a side.
    """
    if path[0] == BOUNDS:
        return f"{setting(path)} is a bound: the bounds stand in thermal.json and no config sets one"
    if path == [POLLS] or path in MAPS:
        return None
    if len(path) != len(SIDED[0]) + 1 or path[:-1] not in SIDED:
        shapes = ["|".join(STEPS), "|".join(SIDES), "|".join(METRICS)]
        return f"{setting(path)} is no thermal setting; one of {setting([POLLS])} and {setting([f'<{shape}>' for shape in shapes])}"
    return None if path[-1] in METRICS else f"{setting(path)}: {path[-1]} is no metric; one of {', '.join(METRICS)}"


def value_problem(path: list[str], value: object, bounds: dict) -> str | None:
    """Returns:
        Why value does not fit path: polls a whole number inside the polls
        bound, a step or side a map, a metric a whole °C inside the temp_c
        bound (the package one inside package_bound()) or None, which
        switches it off (migrated()); None when it fits.
    """
    if path == [POLLS]:
        return None if within(value, bounds[POLLS]) else f"{setting(path)} is a whole number of polls from {bounds[POLLS][0]} to {bounds[POLLS][1]}"
    if path in MAPS:
        return None if isinstance(value, dict) else f"{setting(path)} is no map"
    bound = bounds[PACKAGE if path[-1] == PACKAGE else TEMP]
    return None if value is None or within(value, bound) else f"{setting(path)} is a whole °C from {bound[0]} to {bound[1]}"


def part_problem(path: list[str], value: object, bounds: dict) -> str | None:
    problem = key_problem(path) or value_problem(path, value, bounds)
    if problem is not None or not isinstance(value, dict):
        return problem
    problems = (part_problem([*path, name], inner, bounds) for name, inner in value.items())
    return next((found for found in problems if found is not None), None)


def steps_problem(steps: dict) -> str | None:
    """Returns:
        Why a step has no metric left, which would leave it no way to
        start, else the first pair_problem() of steps over every step and
        metric; None while every one fits.
    """
    empty = [step for step in STEPS if not steps[step][SIDES[0]] and not steps[step][SIDES[1]]]
    if empty:
        return f"{setting([empty[0]])} has no metric left: keep at least one upper and lower in it"
    problems = (pair_problem(steps, step, metric) for step in STEPS for metric in METRICS)
    return next((problem for problem in problems if problem is not None), None)


def ceiling(hold: dict, metric: str) -> int | None:
    """Returns:
        The upper of the hold step no light upper of metric may exceed: its
        own, that of max for a second without one, None without either.
    """
    bound = strategies.MAX if metric == strategies.SECOND and metric not in hold else metric
    return hold.get(bound)


def pair_problem(steps: dict, step: str, metric: str) -> str | None:
    """Returns:
        Why metric cannot work in step: an upper without a lower or the
        other way round, which flips the step on every poll; a lower at or
        over its upper (decision 3); a light upper over the hold upper,
        of a second without one over that of max, which no second exceeds,
        which leaves the light step no room; None when it fits.
    """
    upper, lower, hold = steps[step]["upper"], steps[step]["lower"], steps[STEPS[0]]["upper"]
    if (metric in upper) != (metric in lower):
        given, missing = SIDES if metric in upper else SIDES[::-1]
        both = " ".join(f"{setting([step, side, metric])} <°C>" for side in SIDES)
        return f"{setting([step, given, metric])} has no {missing}, so the step would flip on every poll: set both in one `config set {both}`"
    if metric in upper and lower[metric] >= upper[metric]:
        return f"{setting([step, 'lower', metric])} {lower[metric]} °C lies not below its upper {upper[metric]} °C"
    top = ceiling(hold, metric)
    if step == STEPS[1] and metric in upper and top is not None and upper[metric] > top:
        return f"{setting([step, 'upper', metric])} {upper[metric]} °C lies over the hold upper {top} °C"
    return None


def migrated(cfg: dict) -> dict:
    """Returns:
        cfg while it sets load_limits.thermal or neither old key; else cfg
        with load_limits.temp_cap_c and light_span_c replaced by the
        load_limits.thermal of the same gate: their package steps with
        polls 1 and every core metric switched off (None), so the first
        change of a thermal value changes nothing else (requirement 410
        decision 6).
    """
    gate = gate_of(cfg)
    if not gate.legacy:
        return cfg
    off = dict.fromkeys(METRICS[1:])
    thermal = {POLLS: 1, **{step: {side: {**off, **gate.steps[step][side]} for side in SIDES} for step in STEPS}}
    kept = {key: value for key, value in limits_of(cfg).items() if key not in LEGACY_KEYS}
    return {**cfg, "load_limits": {**kept, KEY: thermal}}
