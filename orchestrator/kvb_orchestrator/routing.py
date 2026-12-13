from __future__ import annotations

import json
import re

from .council import agent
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
STARTS = ("agent", "operator-row")
CLOUD_KEYS = ("start", "secrets")
SECRETS_LIMIT = 100
SECRET_LIMIT = 200
SECRET = re.compile(r"[^\x00-\x1f\x7f]+")
SECRET_RULES = ["inventories/**", "**/vault*.yml", "**/vault*.yaml", "**/*.vault", "**/.env*", "**/*.pem", "**/*.key", "**/.git-credentials", "**/.netrc", "**/.docker/config.json",
                "**/.aws/credentials", "**/credentials.json", "~/.ssh/**", "**/*.kdbx", "**/*.kdb"]
DEFAULTS = {"general": {"point": {"quality": 50, "speed": 20, "tokens": 30}, "mode": "serial", "lanes": 4, "classes": {}}, "agents": {}, "packages": {},
            "cloud": {"start": "agent", "secrets": SECRET_RULES}}
DECISIONS = "routing.jsonl"
DECISIONS_TAIL = 2_000_000
AUDIT_SHOWN = 1000
AUDIT_KEYS = ("time", "task", "harness", "class", "where", "rule", "scan", "file", "start", "row", "session")
SESSION_URL = re.compile(r"https://claude\.ai/code/[A-Za-z0-9_/-]{1,200}")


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


def cloud_setting(raw: object) -> dict:
    """Args:
        raw: {start, secrets}: who starts a cloud session, the agent itself
            or one operator row per swarm round, and the secret rules, globs
            whose match keeps a task's file and so the task local (341).

    Returns:
        The setting; ToolError for another start, more than SECRETS_LIMIT
        rules, a rule repeated, empty, longer than SECRET_LIMIT or holding a
        control character.
    """
    if not isinstance(raw, dict) or set(raw) != set(CLOUD_KEYS):
        raise ToolError(f"routing.cloud must hold exactly {', '.join(CLOUD_KEYS)}")
    secrets = raw["secrets"]
    if not isinstance(secrets, list) or len(secrets) > SECRETS_LIMIT or len(set(map(str, secrets))) != len(secrets):
        raise ToolError(f"routing.cloud.secrets lists at most {SECRETS_LIMIT} distinct rules")
    if not all(isinstance(rule, str) and len(rule) <= SECRET_LIMIT and SECRET.fullmatch(rule) and rule.strip() == rule for rule in secrets):
        raise ToolError(f"routing.cloud.secrets takes globs of 1 to {SECRET_LIMIT} printable characters without surrounding blanks")
    return {"start": chosen(raw["start"], STARTS, "routing.cloud.start"), "secrets": list(secrets)}


def routing_setting(raw: object) -> dict:
    """Args:
        raw: {general, agents, packages, cloud}: general holds the triangle
            point in whole percent, the default mode, the lane cap and per
            task class {tier, effort, pin}; agents maps a profile name to any
            of point, mode, lanes, allowed tiers and pins per class; packages
            maps a register task, queue job or card id to any of mode, lanes,
            tier and pin; cloud is cloud_setting()'s, its default where a
            setting saved before it names none. A profile or package that
            sets nothing is dropped.
    """
    if isinstance(raw, dict) and "cloud" not in raw:
        raw = {**raw, "cloud": DEFAULTS["cloud"]}
    if not isinstance(raw, dict) or set(raw) != set(DEFAULTS):
        raise ToolError("routing must hold exactly general, agents, packages and cloud")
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
        "cloud": cloud_setting(raw["cloud"]),
    }


def routing_lines(text: str) -> list[dict]:
    """Returns:
        The JSON object lines of a routing.jsonl text, a broken line skipped.
    """
    found = []
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            found.append(item)
    return found


def audit_rows(lines: list[dict]) -> list[dict]:
    """Returns:
        The last AUDIT_SHOWN decision lines, each cut to AUDIT_KEYS: names,
        never values, since route.py writes no value.
    """
    return [{key: line[key] for key in AUDIT_KEYS if key in line} for line in lines if line.get("kind") == "decision"][-AUDIT_SHOWN:]


def cloud_sessions(lines: list[dict]) -> dict[str, str]:
    """Returns:
        Per agent, named as the hub names it (council.agent(), "Skills
        session" is Skills), the claude.ai/code URL of its open cloud
        session, from the newest session line naming it; a closed session or
        another URL is dropped.
    """
    newest = {agent(line["agent"]): line for line in lines if line.get("kind") == "session" and isinstance(line.get("agent"), str) and agent(line["agent"])}
    return {name: line["url"] for name, line in newest.items() if line.get("open") is True and isinstance(line.get("url"), str) and SESSION_URL.fullmatch(line["url"])}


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

    def routing_decisions(self) -> list[dict]:
        """Returns:
            The lines of the last DECISIONS_TAIL bytes of the routing.jsonl
            route.py writes, [] without it.
        """
        try:
            with (self.council / DECISIONS).open("rb") as handle:
                handle.seek(max(0, handle.seek(0, 2) - DECISIONS_TAIL))
                return routing_lines(handle.read().decode("utf-8", "replace"))
        except OSError:
            return []

    def cloud_view(self) -> dict[str, str]:
        """Returns:
            cloud_sessions() of routing.jsonl: per agent its open cloud
            session's URL, which its avatar links to beside the cloud plate.
        """
        return cloud_sessions(self.routing_decisions())

    def routing_view(self) -> dict:
        """Returns:
            {setting, matrix, live, effective, harnesses, tiers, efforts,
            modes, lanes, starts, audit}: what Rules › Routing draws;
            effective holds, per agent profile and per package, each value
            the router resolves with its level, from the installed route.py;
            audit holds audit_rows() of routing.jsonl.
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
                "efforts": list(EFFORTS), "modes": list(MODES), "lanes": list(LANES), "starts": list(STARTS), "audit": audit_rows(self.routing_decisions())}
