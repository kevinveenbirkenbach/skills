"""Returns:
    PRESETS: the shipped queue strategies (requirement 334 decision 2), each
        every value of PRESET_KEYS.
    POLICY: the bounded policy keys of decision 4 with (default, low, high).
    label: the active strategy, `Custom (from <name>)` once a value differs.
    applied: the config with a strategy's values written in.
    policy / problem: the values and the config check of both.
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
BALANCED = {
    "strategy.order": FIFO,
    "strategy.backfill": 1,
    "load_limits.band_low": 70,
    "load_limits.band_high": 90,
    "load_limits.temp_cap_c": 90,
    "load_limits.held_nice": 1,
    "load_limits.cpu_overbook_percent": 110,
}
PRESETS = {
    "balanced": BALANCED,
    "throughput": {**BALANCED, "strategy.order": SHORTEST, "load_limits.band_low": 80, "load_limits.band_high": 95,
                   "load_limits.cpu_overbook_percent": 120},
    "fair": {**BALANCED, "strategy.order": FAIR},
    "hotfix": {**BALANCED, "strategy.backfill": 0},
    "cool": {**BALANCED, "load_limits.band_low": 50, "load_limits.band_high": 75, "load_limits.temp_cap_c": 80,
             "load_limits.cpu_overbook_percent": 100},
}
PRESET_KEYS = tuple(BALANCED)
POLICY = {
    "drain_after_minutes": (60, 1, 1440),
    "idle_minutes": (30, 1, 1440),
    "ramp_seconds": (300, 10, 3600),
    "admit_seconds": (120, 10, 3600),
    "log_cap_mb": (20, 1, 1024),
    "log_age_hours": (24, 1, 720),
    "override_hours": (24, 1, 168),
}
POLICY_KEYS = tuple(f"{POLICY_KEY}.{name}" for name in POLICY)


def whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def stored(cfg: dict, key: str) -> object:
    """Returns:
        The value of `<section>.<name>` key in cfg, BALANCED's where unset.
    """
    section, _, name = key.partition(".")
    held = cfg.get(section)
    return held.get(name, BALANCED[key]) if isinstance(held, dict) else BALANCED[key]


def name_of(cfg: dict) -> str:
    held = cfg.get(KEY)
    return held.get(NAME, DEFAULT) if isinstance(held, dict) else DEFAULT


def changed_keys(cfg: dict) -> list[str]:
    """Returns:
        The PRESET_KEYS whose value in cfg differs from the active
        strategy's preset, in PRESET_KEYS order.
    """
    preset = PRESETS.get(name_of(cfg), BALANCED)
    return [key for key in PRESET_KEYS if stored(cfg, key) != preset[key]]


def label(cfg: dict) -> str:
    """Returns:
        The active strategy's title, `Custom (from <title>)` once any of its
        values differs from the preset (decision 1).
    """
    title = name_of(cfg).capitalize()
    return f"Custom (from {title})" if changed_keys(cfg) else title


def applied(cfg: dict, name: str) -> dict:
    """Returns:
        cfg with every value of PRESETS[name] written in and strategy.name
        set, every other key kept: picking a strategy resets every value to
        its preset.
    """
    changed = {**cfg, KEY: {**(cfg.get(KEY) if isinstance(cfg.get(KEY), dict) else {}), NAME: name}}
    for key, value in PRESETS[name].items():
        section, _, field = key.partition(".")
        changed[section] = {**(changed.get(section) if isinstance(changed.get(section), dict) else {}), field: value}
    return changed


def backfill(cfg: dict) -> bool:
    return stored(cfg, "strategy.backfill") == 1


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
    if name_of(cfg) not in PRESETS:
        return f"{KEY}.{NAME} is one of {', '.join(PRESETS)}"
    if stored(cfg, "strategy.backfill") not in (0, 1) or not whole(stored(cfg, "strategy.backfill")):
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
