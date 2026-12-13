from __future__ import annotations

LEVELS = ("package", "agent", "general")
WEIGHTS = ("quality", "speed", "tokens")
NONE = "-"


def fraction(point: dict) -> dict:
    """Args:
        point: the hub's weights in percent, summing to 100.

    Returns:
        The same weights as fractions summing to 1.
    """
    return {name: point[name] / 100 for name in WEIGHTS}


def first(key: str, levels: list[tuple[str, dict]], fallback: object) -> tuple[object, str]:
    """Returns:
        The value of key at the first level that sets it, with that level;
        fallback from the shipped matrix as general otherwise.
    """
    for level, values in levels:
        if key in values:
            return values[key], level
    return fallback, "general"


def effective(matrix: dict, routing: dict | None, name: str, agent: str | None, package: str | None) -> dict[str, tuple[object, str]]:
    """Args:
        matrix: the shipped routing matrix.
        routing: the hub's routing setting (requirement 332) as routing.json
            mirrors it, None without a hub: general (point in percent, mode,
            lanes, classes to {tier, effort, pin}), agents to {point, mode,
            lanes, tiers, pins} and packages to {mode, lanes, tier, pin},
            each field optional.
        name: the task class.
        agent: the spawning agent's profile name, None for none.
        package: the work package id, None for none.

    Returns:
        Per setting (point as fractions, mode, lanes, tiers allowed, tier,
        effort, pin) its effective value and the level it comes from: the
        most specific of package, agent and general; general also covers the
        shipped matrix under the hub's general setting.
    """
    routing = routing or {}
    general = routing.get("general") or {}
    cell = {**matrix["classes"][name], **(general.get("classes") or {}).get(name, {})}
    profile = (routing.get("agents") or {}).get(agent or "") or {}
    pack = (routing.get("packages") or {}).get(package or "") or {}
    if "point" in profile:
        point = (fraction(profile["point"]), "agent")
    elif "point" in general:
        point = (fraction(general["point"]), "general")
    else:
        point = (dict(matrix["point"]), "general")
    pins = {"pin": (profile.get("pins") or {})[name]} if name in (profile.get("pins") or {}) else {}
    return {
        "point": point,
        "mode": first("mode", [("package", pack), ("agent", profile), ("general", general)], matrix["mode"]),
        "lanes": first("lanes", [("package", pack), ("agent", profile), ("general", general)], matrix["lanes"]),
        "tiers": first("tiers", [("agent", profile)], list(matrix["tiers"])),
        "tier": first("tier", [("package", pack)], cell["tier"]),
        "effort": (cell["effort"], "general"),
        "pin": first("pin", [("package", pack), ("agent", pins)], cell.get("pin") or None),
    }


def described(found: dict[str, tuple[object, str]]) -> str:
    """Returns:
        One line naming each effective value with its source level.
    """
    point, mode, lanes, tiers, tier, effort, pin = (found[key] for key in ("point", "mode", "lanes", "tiers", "tier", "effort", "pin"))
    weights = " ".join(f"{name[0]}={round(point[0][name], 3)}" for name in WEIGHTS)
    return (f"effective: point {weights} ({point[1]}), mode {mode[0]} ({mode[1]}), lanes {lanes[0]} ({lanes[1]}), tiers {','.join(tiers[0])} ({tiers[1]}), "
            f"tier {tier[0]} ({tier[1]}), effort {effort[0]} ({effort[1]}), pin {pin[0] or NONE} ({pin[1]})")


def allowed_tier(base: str, tiers: list[str], allowed: list[str]) -> str:
    """Returns:
        base when allowed, else the cheapest allowed tier above it, else the
        dearest allowed tier below it.
    """
    if base in allowed:
        return base
    above = [tier for tier in tiers[tiers.index(base):] if tier in allowed]
    return above[0] if above else [tier for tier in tiers if tier in allowed][-1]
