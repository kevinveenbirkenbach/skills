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
from kvbq_heat import heat_problem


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
