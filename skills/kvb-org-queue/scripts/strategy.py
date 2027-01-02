"""Returns:
    presets: the shipped queue strategies (requirement 334 decision 2), each
        every value of PRESET_KEYS; their thermal steps and held_nice come
        from the thermal.json content the caller read (requirement 410
        decision 4).
    POLICY: the bounded policy keys of decision 4 with (default, low, high).
    label: the active strategy, `Custom (from <name>)` once a value differs.
    applied: the config with a strategy's values written in.
    policy / problem: the values and the config check of both.
    laid: a map with another laid over it, key by key.
"""

from __future__ import annotations

KEY = "strategy"
NAME = "name"
ORDER = "order"
BACKFILL = "backfill"
POLICY_KEY = "policy"
FIFO, LIFO, SHORTEST, FAIR, WSJF, SMALLEST_RAM = "fifo", "lifo", "shortest", "fair", "wsjf", "smallest_ram"
ORDER_RULES = (FIFO, LIFO, SHORTEST, FAIR, WSJF, SMALLEST_RAM)
DEFAULT = "balanced"
THERMAL, NICE, CAP = "load_limits.thermal", "load_limits.held_nice", "load_limits.temp_cap_c"
LEGACY_KEYS = ("temp_cap_c", "light_span_c")
SECOND, MAX = "second", "max"
BASE = {
    "strategy.order": FIFO,
    "strategy.backfill": 1,
    "load_limits.band_low": 70,
    "load_limits.band_high": 90,
    "load_limits.cpu_overbook_percent": 110,
}
TUNED = {
    "balanced": {},
    "throughput": {"strategy.order": SHORTEST, "load_limits.band_low": 80, "load_limits.band_high": 95, "load_limits.cpu_overbook_percent": 120},
    "fair": {"strategy.order": FAIR},
    "hotfix": {"strategy.backfill": 0},
    "cool": {"load_limits.band_low": 50, "load_limits.band_high": 75, "load_limits.cpu_overbook_percent": 100},
}
PRESET_NAMES = tuple(TUNED)
PRESET_KEYS = (*tuple(BASE)[:4], THERMAL, NICE, *tuple(BASE)[4:])
POLICY = {
    "drain_after_minutes": (60, 1, 1440),
    "idle_minutes": (30, 1, 1440),
    "ramp_seconds": (300, 10, 3600),
    "admit_seconds": (120, 10, 3600),
    "log_cap_mb": (20, 1, 1024),
    "log_age_hours": (24, 1, 720),
    "override_hours": (24, 1, 168),
    "warn_minutes": (60, 1, 10080),
}
POLICY_KEYS = tuple(f"{POLICY_KEY}.{name}" for name in POLICY)


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def laid(base: dict, over: dict) -> dict:
    """Returns:
        base with every value of over in place of its own, a map in both
        laid key by key the same way, so a config naming one value keeps
        every other one of base.
    """
    return {**base, **{key: laid(base[key], value) if isinstance(value, dict) and isinstance(base.get(key), dict) else value
                       for key, value in over.items()}}


def older(step: object) -> bool:
    """Returns:
        Whether step, one of load_limits.thermal, names max and no second,
        as a config written before requirement 554 does.
    """
    named = {metric for values in step.values() for metric in values} if isinstance(step, dict) else set()
    return MAX in named and SECOND not in named


def over_steps(base: dict, over: dict) -> dict:
    """Args:
        base: the polls and steps of thermal.json.
        over: load_limits.thermal of a config.

    Returns:
        over laid() over base, where the second of base stands as the max of
        every older() step, so that a config that sets its own max decides as
        it did before requirement 554.
    """
    def renamed(values: dict) -> dict:
        return values if MAX in values else {MAX if metric == SECOND else metric: value for metric, value in values.items()}

    return laid({**base, **{name: {side: renamed(values) for side, values in base[name].items()} for name, step in over.items() if older(step)}}, over)


def own(ship: dict, name: str) -> dict:
    return {name: {}, **ship["presets"]}[name]


def presets(ship: dict) -> dict[str, dict]:
    """Args:
        ship: thermal.json as the queue's one loader read it.

    Returns:
        {name: {PRESET_KEYS key: value}} of every strategy: BASE with its
        TUNED values, held_nice and the thermal steps of ship, a preset's
        own steps where ship gives them.
    """
    found = {}
    for name, tuned in TUNED.items():
        values = {**BASE, **tuned, THERMAL: ship["thermal"], NICE: ship["held_nice"], **{f"load_limits.{key}": value for key, value in own(ship, name).items() if key == "thermal"}}
        found[name] = {key: values[key] for key in PRESET_KEYS}
    return found


def legacy_cap(ship: dict, name: str) -> int:
    """Returns:
        The load_limits.temp_cap_c of the strategy name before requirement
        410: its own legacy cap of ship, else ship's.
    """
    return {**ship["legacy"], **own(ship, name).get("legacy", {})}["temp_cap_c"]


def stored(cfg: dict, key: str, balanced: dict) -> object:
    """Returns:
        The value of `<section>.<name>` key in cfg, balanced's where unset;
        a map laid over balanced's (laid()).
    """
    section, _, name = key.partition(".")
    held = cfg.get(section)
    found = held[name] if isinstance(held, dict) and name in held else balanced[key]
    return laid(balanced[key], found) if isinstance(found, dict) and isinstance(balanced[key], dict) else found


def name_of(cfg: dict) -> str:
    held = cfg.get(KEY)
    return held.get(NAME, DEFAULT) if isinstance(held, dict) else DEFAULT


def limits_of(cfg: dict) -> dict:
    return cfg["load_limits"] if isinstance(cfg.get("load_limits"), dict) else {}


def changed_keys(cfg: dict, ship: dict) -> list[str]:
    """Returns:
        The PRESET_KEYS whose value in cfg differs from the active
        strategy's preset, in PRESET_KEYS order; while the config still
        sets the gate through load_limits.temp_cap_c or light_span_c
        instead of load_limits.thermal, the cap stands for the thermal
        steps (legacy_cap()), as before requirement 410.
    """
    shown, name = presets(ship), name_of(cfg)
    preset = shown[name] if name in shown else shown[DEFAULT]
    limits = limits_of(cfg)
    old = "thermal" not in limits and any(key in limits for key in LEGACY_KEYS)
    found = [key for key in PRESET_KEYS if key != (THERMAL if old else None) and stored(cfg, key, shown[DEFAULT]) != preset[key]]
    return [*found, CAP] if old and {**ship["legacy"], **limits}["temp_cap_c"] != legacy_cap(ship, name) else found


def label(cfg: dict, ship: dict) -> str:
    """Returns:
        The active strategy's title, `Custom (from <title>)` once any of its
        values differs from the preset (decision 1).
    """
    title = name_of(cfg).capitalize()
    return f"Custom (from {title})" if changed_keys(cfg, ship) else title


def applied(cfg: dict, name: str, ship: dict) -> dict:
    """Returns:
        cfg with every value of presets()[name] written in and strategy.name
        set, every other key kept: picking a strategy resets every value to
        its preset.
    """
    changed = {**cfg, KEY: {**(cfg.get(KEY) if isinstance(cfg.get(KEY), dict) else {}), NAME: name}}
    for key, value in presets(ship)[name].items():
        section, _, field = key.partition(".")
        changed[section] = {**(changed.get(section) if isinstance(changed.get(section), dict) else {}), field: value}
    return changed


def backfill(cfg: dict) -> bool:
    return stored(cfg, "strategy.backfill", BASE) == 1


def policy(cfg: dict) -> dict[str, int]:
    """Returns:
        {name: value} of every POLICY key, its default where unset.
    """
    held = cfg.get(POLICY_KEY)
    held = held if isinstance(held, dict) else {}
    return {name: held.get(name, default) for name, (default, _, _) in POLICY.items()}


def bound(key: str) -> tuple[int, int] | None:
    section, _, name = key.partition(".")
    return POLICY[name][1:] if section == POLICY_KEY and name in POLICY else None


def problem(cfg: dict) -> str | None:
    """Returns:
        Why strategy.name is no key of PRESETS, strategy.backfill not 0 or
        1, a policy key unknown or no whole number within its bounds (the
        bound named), None when all fit or are unset.
    """
    if name_of(cfg) not in PRESET_NAMES:
        return f"{KEY}.{NAME} is one of {', '.join(PRESET_NAMES)}"
    if stored(cfg, "strategy.backfill", BASE) not in (0, 1) or not whole(stored(cfg, "strategy.backfill", BASE)):
        return f"{KEY}.{BACKFILL} is 1 (jobs start past a blocked one) or 0 (strict rank)"
    held = cfg.get(POLICY_KEY, {})
    if not isinstance(held, dict):
        return f"{POLICY_KEY} is no {{name: whole number}} map"
    for name, value in held.items():
        if name not in POLICY:
            return f"{POLICY_KEY}.{name} is no policy key; one of {', '.join(POLICY)}"
        _, low, high = POLICY[name]
        if not (whole(value) and low <= value <= high):
            return f"{POLICY_KEY}.{name} is a whole number from {low} to {high}"
    return None
