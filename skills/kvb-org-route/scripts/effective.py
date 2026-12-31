from __future__ import annotations

LEVELS = ("package", "agent", "general")
WEIGHTS = ("quality", "speed", "tokens")
NONE = "-"
INHERIT = "inherit"
UNSET = "no hub model"
OCCASION = "occasion"


def with_set(shipped: dict, saved: dict) -> dict:
    """Args:
        shipped: a class of the matrix.
        saved: the keys the hub's general setting sets for it.

    Returns:
        The class with those keys, but never another effort for a part of a
        review (OCCASION): the occasion of the review sets that one.
    """
    return {**shipped, **saved, **({"effort": OCCASION} if shipped["effort"] == OCCASION else {})}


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
            lanes, classes to {tier, effort, pin, agent, job}), agents to
            {point, mode, lanes, tiers, pins} and packages to {mode, lanes,
            tier, pin}, each field optional.
        name: the task class.
        agent: the spawning agent's profile name, None for none.
        package: the work package id, None for none.

    Returns:
        Per setting (point as fractions, mode, lanes, tiers allowed, tier,
        effort, pin, agent place, job place) its effective value and the level it comes
        from: the most specific of package, agent and general; general also
        covers the shipped matrix under the hub's general setting.
    """
    routing = routing or {}
    general = routing.get("general") or {}
    cell = with_set(matrix["classes"][name], (general.get("classes") or {}).get(name, {}))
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
        "agent": (cell["agent"], "general"),
        "job": (cell["job"], "general"),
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


def start_tier(tiers: list[str], tier: str, checked: bool, red: bool) -> str:
    """Args:
        tiers: the matrix tiers, cheapest first.
        tier: the class's own tier.
        checked: the class is checked (330 decision 4).
        red: its check came back red.

    Returns:
        The tier a spawn starts on: one lower for a checked class until its
        check comes back red, else its own.
    """
    return tiers[max(0, tiers.index(tier) - 1)] if checked and not red else tier


def spawned_model(shipped: str, hub: str) -> tuple[str, str]:
    """Args:
        shipped: the harness adapter's model of the tier, inherit or "".
        hub: the hub tier table's model of that tier, "" for none or
            without a hub.

    Returns:
        The model a spawn sets and its source: inherit where the adapter
        maps the tier to inherit (330), else the hub's, else the adapter's,
        else inherit with source UNSET, no model set for the tier.
    """
    if shipped == INHERIT:
        return INHERIT, "adapter"
    if hub:
        return hub, "hub"
    return (shipped, "shipped") if shipped else (INHERIT, UNSET)
