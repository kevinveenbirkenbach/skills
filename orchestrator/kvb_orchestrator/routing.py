from __future__ import annotations

import json
import re

from .errors import ToolError
from .fields import NAME_LIMIT
from .records import write_atomic
from .reviewmodels import MODEL
from .skill_scripts import script_module

ROUTING = "routing.json"
ROUTE_MATRIX = "kvb-org-route/matrix.json"
ROUTE_SCRIPT = "kvb-org-route/scripts/route.py"
TIERS = ("fast", "balanced", "deep")
EFFORTS = ("low", "medium", "high")
MODES = ("serial", "parallel")
HARNESSES = ("claude-code", "codex", "hermes", "openclaw")
WEIGHTS = ("quality", "speed", "tokens")
LANES = (1, 16)
CLASS = re.compile(r"[a-z][a-z0-9-]{0,39}")
PACKAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/#-]{0,119}")
CLASSES_LIMIT = 40
AGENTS_LIMIT = 200
PACKAGES_LIMIT = 500
GENERAL = ("point", "mode", "lanes", "classes")
AGENT_KEYS = ("point", "mode", "lanes", "tiers", "pins")
PACKAGE_KEYS = ("mode", "lanes", "tier", "pin")
DEFAULTS = {"general": {"point": {"quality": 50, "speed": 20, "tokens": 30}, "mode": "serial", "lanes": 4, "classes": {}}, "agents": {}, "packages": {}}


def point_setting(raw: object, name: str) -> dict:
    """Args:
        raw: quality, speed and tokens in whole percent.
        name: where the point sits, named in a refusal.

    Returns:
        The point; ToolError unless each weight is a whole number from 0 to
        100 and the three sum to 100.
    """
    if not isinstance(raw, dict) or set(raw) != set(WEIGHTS) or not all(isinstance(raw[key], int) and not isinstance(raw[key], bool) and 0 <= raw[key] <= 100 for key in WEIGHTS):
        raise ToolError(f"{name} takes quality, speed and tokens as whole percent from 0 to 100")
    if sum(raw[key] for key in WEIGHTS) != 100:
        raise ToolError(f"{name}: quality, speed and tokens must sum to 100")
    return {key: raw[key] for key in WEIGHTS}


def pin_setting(raw: object, name: str) -> str | None:
    """Returns:
        None for no pin, else the pin harness:model; ToolError for a harness
        without adapter, naming the ones that have one, or a bad model.
    """
    if raw is None:
        return None
    if not isinstance(raw, str) or ":" not in raw:
        raise ToolError(f"{name} takes harness:model or null")
    harness, model = raw.split(":", 1)
    if harness not in HARNESSES:
        raise ToolError(f"{name}: {harness[:40]!r} has no adapter; pin one of {', '.join(HARNESSES)}")
    if not MODEL.fullmatch(model):
        raise ToolError(f"{name}: {model[:40]!r} is no model name")
    return raw


def chosen(raw: object, values: tuple, name: str) -> object:
    if raw not in values or isinstance(raw, bool):
        raise ToolError(f"{name} must be one of {', '.join(map(str, values))}")
    return raw


def lanes_setting(raw: object, name: str) -> int:
    low, high = LANES
    if not isinstance(raw, int) or isinstance(raw, bool) or not low <= raw <= high:
        raise ToolError(f"{name} takes a whole number of lanes from {low} to {high}")
    return raw


def keyed(raw: object, name: str, pattern: re.Pattern[str], limit: int) -> dict:
    if not isinstance(raw, dict) or len(raw) > limit or not all(isinstance(key, str) and pattern.fullmatch(key) for key in raw):
        raise ToolError(f"{name} maps at most {limit} names to their settings")
    return raw


def class_setting(raw: object, name: str) -> dict:
    if not isinstance(raw, dict) or set(raw) != {"tier", "effort", "pin"}:
        raise ToolError(f"{name} takes exactly tier, effort and pin")
    return {"tier": chosen(raw["tier"], TIERS, f"{name}.tier"), "effort": chosen(raw["effort"], EFFORTS, f"{name}.effort"), "pin": pin_setting(raw["pin"], f"{name}.pin")}


def agent_setting(raw: object, name: str) -> dict:
    if not isinstance(raw, dict) or not set(raw) <= set(AGENT_KEYS):
        raise ToolError(f"{name} takes only {', '.join(AGENT_KEYS)}")
    found = {}
    if "point" in raw:
        found["point"] = point_setting(raw["point"], f"{name}.point")
    if "mode" in raw:
        found["mode"] = chosen(raw["mode"], MODES, f"{name}.mode")
    if "lanes" in raw:
        found["lanes"] = lanes_setting(raw["lanes"], f"{name}.lanes")
    if "tiers" in raw:
        tiers = raw["tiers"]
        if not isinstance(tiers, list) or not tiers or len(set(tiers)) != len(tiers) or not all(tier in TIERS for tier in tiers):
            raise ToolError(f"{name}.tiers lists one or more distinct of {', '.join(TIERS)}")
        found["tiers"] = [tier for tier in TIERS if tier in tiers]
    if "pins" in raw:
        pins = keyed(raw["pins"], f"{name}.pins", CLASS, CLASSES_LIMIT)
        found["pins"] = {key: pin_setting(value, f"{name}.pins.{key}") for key, value in pins.items() if value is not None}
    return found


def package_setting(raw: object, name: str) -> dict:
    if not isinstance(raw, dict) or not set(raw) <= set(PACKAGE_KEYS):
        raise ToolError(f"{name} takes only {', '.join(PACKAGE_KEYS)}")
    found = {}
    if "mode" in raw:
        found["mode"] = chosen(raw["mode"], MODES, f"{name}.mode")
    if "lanes" in raw:
        found["lanes"] = lanes_setting(raw["lanes"], f"{name}.lanes")
    if "tier" in raw:
        found["tier"] = chosen(raw["tier"], TIERS, f"{name}.tier")
    if raw.get("pin") is not None:
        found["pin"] = pin_setting(raw["pin"], f"{name}.pin")
    return found


def routing_setting(raw: object) -> dict:
    """Args:
        raw: {general, agents, packages}: general holds the triangle point in
            whole percent, the default mode, the lane cap and per task class
            {tier, effort, pin}; agents maps a profile name to any of point,
            mode, lanes, allowed tiers and pins per class; packages maps a
            register task, queue job or card id to any of mode, lanes, tier
            and pin. A profile or package that sets nothing is dropped.
    """
    if not isinstance(raw, dict) or set(raw) != set(DEFAULTS):
        raise ToolError("routing must hold exactly general, agents and packages")
    general = raw["general"]
    if not isinstance(general, dict) or set(general) != set(GENERAL):
        raise ToolError(f"routing.general must hold exactly {', '.join(GENERAL)}")
    classes = keyed(general["classes"], "routing.general.classes", CLASS, CLASSES_LIMIT)
    agents = raw["agents"]
    if not isinstance(agents, dict) or len(agents) > AGENTS_LIMIT or not all(isinstance(key, str) and 0 < len(key) <= NAME_LIMIT for key in agents):
        raise ToolError(f"routing.agents maps at most {AGENTS_LIMIT} profile names of 1 to {NAME_LIMIT} characters")
    packages = keyed(raw["packages"], "routing.packages", PACKAGE, PACKAGES_LIMIT)
    return {
        "general": {
            "point": point_setting(general["point"], "routing.general.point"),
            "mode": chosen(general["mode"], MODES, "routing.general.mode"),
            "lanes": lanes_setting(general["lanes"], "routing.general.lanes"),
            "classes": {key: class_setting(value, f"routing.general.classes.{key}") for key, value in classes.items()},
        },
        "agents": {key: found for key, value in agents.items() if (found := agent_setting(value, f"routing.agents.{key}"))},
        "packages": {key: found for key, value in packages.items() if (found := package_setting(value, f"routing.packages.{key}"))},
    }


class RoutingMap:
    def route_matrix(self) -> dict:
        """Returns:
            The installed kvb-org-route matrix; {} while it is missing or
            does not parse.
        """
        try:
            return json.loads((self.scripts.skills / ROUTE_MATRIX).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def mirror_routing(self) -> None:
        self.council.mkdir(parents=True, exist_ok=True)
        write_atomic(self.council / ROUTING, json.dumps(self.settings.get()["routing"], sort_keys=True).encode())

    def routing_live(self, route: object, matrix: dict) -> dict:
        """Returns:
            Per task class of matrix its logged runs, ok share, minutes and
            tokens per task over every tier, None for a class without runs or
            without an installed router.
        """
        if route is None:
            return {name: None for name in matrix.get("classes", {})}
        log = route.perform("log")
        return {name: route.cells([{**task, "all": "all"} for task in log.tasks(name)], "all").get("all") for name in matrix.get("classes", {})}

    def routing_view(self) -> dict:
        """Returns:
            {setting, matrix, live, effective, harnesses, tiers, efforts,
            modes, lanes}: what Rules › Routing draws; effective holds, per
            agent profile and per package, each value the router resolves
            with its level, from the installed route.py.
        """
        setting = self.settings.get()["routing"]
        matrix = self.route_matrix()
        route = script_module(self.scripts.skills / ROUTE_SCRIPT)
        first = next(iter(matrix.get("classes", {})), None)
        effective = {}
        if route is not None and first is not None:
            effective = {
                "agents": {name: route.EFFECTIVE.effective(matrix, setting, first, name, None) for name in setting["agents"]},
                "packages": {name: route.EFFECTIVE.effective(matrix, setting, first, None, name) for name in setting["packages"]},
            }
        return {"setting": setting, "matrix": matrix, "live": self.routing_live(route, matrix), "effective": effective, "harnesses": list(HARNESSES), "tiers": list(TIERS),
                "efforts": list(EFFORTS), "modes": list(MODES), "lanes": list(LANES)}
