from __future__ import annotations

import functools
import json
import re
from typing import TYPE_CHECKING

from .council import agent
from .errors import ToolError
from .fields import NAME_LIMIT
from .frozen import Rows, derived
from .records import write_atomic
from .reviewmodels import MODEL
from .skill_scripts import script_module

if TYPE_CHECKING:
    from types import ModuleType

ROUTING = "routing.json"
SPAWN_LOG = "subagent-model.jsonl"
ROUTE_MATRIX = "kvb-org-route/matrix.json"
ROUTE_SCRIPT = "kvb-org-route/scripts/route.py"
TIERS = ("fast", "balanced", "deep")
LOCAL = "local"
EFFORTS = ("low", "medium", "high")
OCCASION = "occasion"
AGENT_PLACES = ("auto", LOCAL, "cloud")
JOB_PLACES = ("auto", "queue", "vm", "ci")
JOB = "auto"
CELL_KEYS = ("tier", "effort", "pin", "agent", "job")
SIZE_KEYS = ("tier", "effort")
REVIEW, SMALL = "review-lens", "small"
REVIEW_PURPOSES = ("review-small", "review-full")
REVIEW_SMALL = {"tier": "fast", "effort": "low"}
INTERNAL = {"score-fill": {"tier": "fast", "effort": "low"}, "language": {"tier": "balanced", "effort": "low"}, "speech": {"tier": LOCAL, "effort": "low"}}
MODES = ("serial", "parallel")
HARNESSES = ("claude-code", "codex", "hermes", "openclaw", "gemini-cli")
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
STARTS = ("operator-row", "hub")
RETIRED_START = "agent"
CLOUD_KEYS = ("start", "repos", "confirmed", "secrets")
CONFIRMS = ("ruleset", "app", "card146")
REPOS_LIMIT = 100
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
SECRETS_LIMIT = 100
SECRET_LIMIT = 200
SECRET = re.compile(r"[^\x00-\x1f\x7f]+")
SECRET_RULES = ["inventories/**", "**/vault*.yml", "**/vault*.yaml", "**/*.vault", "**/.env*", "**/*.pem", "**/*.key", "**/.git-credentials", "**/.netrc", "**/.docker/config.json",
                "**/.aws/**", "**/credentials.json", "~/.ssh/**", "**/*.kdbx", "**/*.kdb"]
DEFAULTS = {"general": {"point": {"quality": 50, "speed": 20, "tokens": 30}, "mode": "serial", "lanes": 4, "classes": {}}, "agents": {}, "packages": {},
            "cloud": {"start": STARTS[0], "repos": [], "confirmed": {}, "secrets": SECRET_RULES}}
DECISIONS = "routing.jsonl"
DECISIONS_TAIL = 2_000_000
AUDIT_SHOWN = 1000
AUDIT_KEYS = ("time", "task", "harness", "class", "where", "rule", "retry", "scan", "file", "start", "row", "session")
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


def size_setting(raw: object, name: str, tiers: tuple[str, ...]) -> dict:
    """Args:
        raw: any of tier and effort.
        name: where the values sit, named in a refusal.
        tiers: the tiers allowed.

    Returns:
        The keys set; ToolError naming the key for another key or value.
    """
    if not isinstance(raw, dict) or not set(raw) <= set(SIZE_KEYS):
        raise ToolError(f"{name} takes only {', '.join(SIZE_KEYS)}")
    return {**({"tier": chosen(raw["tier"], tiers, f"{name}.tier")} if "tier" in raw else {}), **({"effort": chosen(raw["effort"], EFFORTS, f"{name}.effort")} if "effort" in raw else {})}


def class_setting(raw: object, name: str) -> dict:
    """Args:
        raw: the keys of one work class the operator set, every other key
            following its default (class_cells()): any of tier, effort, pin,
            agent place and job place; review-lens also small, any of the
            small review's tier and effort. A class of INTERNAL runs in the
            hub and takes only tier, local among them, and effort.
        name: the class.

    Returns:
        The keys set, an empty small dropped; ToolError naming the key for
        another key or a value outside TIERS, EFFORTS, AGENT_PLACES or
        JOB_PLACES.
    """
    key = f"routing.general.classes.{name}"
    if name in INTERNAL:
        return size_setting(raw, f"{key} ({name} runs in the hub)", (*TIERS, LOCAL))
    keys = (*CELL_KEYS, SMALL) if name == REVIEW else CELL_KEYS
    if not isinstance(raw, dict) or not set(raw) <= set(keys):
        raise ToolError(f"{key} takes only {', '.join(keys)}")
    checks = {"tier": lambda value: chosen(value, TIERS, f"{key}.tier"), "effort": lambda value: chosen(value, EFFORTS, f"{key}.effort"), "pin": lambda value: pin_setting(value, f"{key}.pin"),
              "agent": lambda value: chosen(value, AGENT_PLACES, f"{key}.agent"), "job": lambda value: chosen(value, JOB_PLACES, f"{key}.job"),
              SMALL: lambda value: size_setting(value, f"{key}.{SMALL}", TIERS)}
    return {field: found for field in keys if field in raw and (found := checks[field](raw[field])) != {}}


def class_cells(matrix: dict, classes: dict) -> dict[str, dict]:
    """Args:
        matrix: the installed kvb-org-route matrix.
        classes: the routing setting's work classes, the keys the operator
            set.

    Returns:
        Per class of matrix, then of INTERNAL, its cell: tier, effort, pin,
        agent place and job place, the matrix's or INTERNAL's under the keys
        set (requirement 350), a class of INTERNAL placed local without pin;
        review-lens also small, REVIEW_SMALL under the small set. A part of
        a review keeps the effort OCCASION (requirement 479). A class of
        a matrix older than 350, which names no agent place, has agent None
        until the skills are installed again.
    """
    found = {}
    for name, shipped in matrix["classes"].items():
        saved = classes.get(name, {})
        cell = {"tier": shipped["tier"], "effort": shipped["effort"], "pin": shipped.get("pin"), "agent": shipped.get("agent"), "job": shipped.get("job"), **saved, **({"effort": OCCASION} if shipped["effort"] == OCCASION else {})}
        found[name] = {**cell, SMALL: {**REVIEW_SMALL, **saved.get(SMALL, {})}} if name == REVIEW else cell
    for name, default in INTERNAL.items():
        found[name] = {**default, **classes.get(name, {}), "pin": None, "agent": LOCAL, "job": JOB}
    return found


def work_purposes(cells: dict) -> dict[str, tuple[str, dict]]:
    """Args:
        cells: class_cells().

    Returns:
        Per purpose models.json derives, in class order, its class and the
        cell holding its tier and effort: each class under its own name,
        review-lens as review-small (its small cell) and review-full (its
        own cell).
    """
    found: dict[str, tuple[str, dict]] = {}
    for name, cell in cells.items():
        found.update(dict(zip(REVIEW_PURPOSES, ((name, cell[SMALL]), (name, cell)), strict=True)) if name == REVIEW else {name: (name, cell)})
    return found


def purposes_dropped(stored: object) -> object:
    """Args:
        stored: the hub's settings as read from its file.

    Returns:
        stored without models.purposes, which requirement 350 replaced by
        the work classes of Rules › Routing; they never fold into the
        routing, which only a passkey-signed save changes (332).
    """
    models = stored.get("models") if isinstance(stored, dict) else None
    if not isinstance(models, dict) or "purposes" not in models:
        return stored
    return {**stored, "models": {key: value for key, value in models.items() if key != "purposes"}}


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
        raw: {start, repos, confirmed, secrets}: confirmed holds the
            operator's ruleset, GitHub App and card 146 confirmations per
            repository (none in a setting saved before them); who starts a
            cloud session, one
            operator row per swarm round or the hub (348 decision 2; agent,
            saved before, reads as operator-row), the repositories opted in
            to the cloud as owner/name (348 decision 1), none in a setting
            saved before them, and the secret rules, globs whose match keeps
            a task's file and so the task local (341).

    Returns:
        The setting; ToolError for another start, more than REPOS_LIMIT
        repositories, one repeated or not owner/name, more than
        SECRETS_LIMIT rules, a rule repeated, empty, longer than
        SECRET_LIMIT or holding a control character.
    """
    if isinstance(raw, dict):
        raw = {"repos": [], "confirmed": {}, **raw}
    if not isinstance(raw, dict) or set(raw) != set(CLOUD_KEYS):
        raise ToolError(f"routing.cloud must hold exactly {', '.join(CLOUD_KEYS)}")
    repos, confirmed, secrets = cloud_repos(raw["repos"]), cloud_confirmed(raw["confirmed"]), cloud_secrets(raw["secrets"])
    start = STARTS[0] if raw["start"] == RETIRED_START else raw["start"]
    return {"start": chosen(start, STARTS, "routing.cloud.start"), "repos": repos, "confirmed": confirmed, "secrets": secrets}


def cloud_confirmed(confirmed: object) -> dict[str, dict[str, bool]]:
    """Returns:
        The operator's confirmations per repository, owner/name to {ruleset,
        app, card146} booleans (348 decision 3); ToolError for more than
        REPOS_LIMIT repositories, a name not owner/name, or a map holding
        anything but booleans of those keys; card146 matters for
        infinito-nexus/core only.
    """
    if not isinstance(confirmed, dict) or len(confirmed) > REPOS_LIMIT or not repo_names(confirmed):
        raise ToolError(f"routing.cloud.confirmed maps at most {REPOS_LIMIT} repositories as owner/name")
    if not all(confirms_ok(one) for one in confirmed.values()):
        raise ToolError(f"routing.cloud.confirmed holds per repository only {', '.join(CONFIRMS)}, each true or false")
    return {repo: {key: one[key] for key in CONFIRMS if key in one} for repo, one in confirmed.items()}


def confirms_ok(one: object) -> bool:
    return isinstance(one, dict) and set(one) <= set(CONFIRMS) and all(isinstance(value, bool) for value in one.values())


def repo_names(names: object) -> bool:
    return all(isinstance(name, str) and REPO.fullmatch(name) for name in names)


def cloud_repos(repos: object) -> list[str]:
    """Returns:
        The repositories as owner/name; ToolError for more than REPOS_LIMIT,
        one repeated or not owner/name.
    """
    if not isinstance(repos, list) or len(repos) > REPOS_LIMIT or not repo_names(repos) or len(set(repos)) != len(repos):
        raise ToolError(f"routing.cloud.repos lists at most {REPOS_LIMIT} distinct repositories as owner/name")
    return list(repos)


def cloud_secrets(secrets: object) -> list[str]:
    """Returns:
        The secret rules; ToolError for more than SECRETS_LIMIT, one
        repeated, empty, longer than SECRET_LIMIT or holding a control
        character.
    """
    if not isinstance(secrets, list) or len(secrets) > SECRETS_LIMIT or len(set(map(str, secrets))) != len(secrets):
        raise ToolError(f"routing.cloud.secrets lists at most {SECRETS_LIMIT} distinct rules")
    if not all(isinstance(rule, str) and len(rule) <= SECRET_LIMIT and SECRET.fullmatch(rule) and rule.strip() == rule for rule in secrets):
        raise ToolError(f"routing.cloud.secrets takes globs of 1 to {SECRET_LIMIT} printable characters without surrounding blanks")
    return list(secrets)


def general_setting(raw: object) -> dict:
    """Args:
        raw: {point, mode, lanes, classes}: the triangle point in whole
            percent, the default mode, the lane cap and per work class the
            keys the operator set as class_setting() takes them, a class
            setting none dropped (requirement 350).
    """
    if not isinstance(raw, dict) or set(raw) != set(GENERAL):
        raise ToolError(f"routing.general must hold exactly {', '.join(GENERAL)}")
    classes = keyed(raw["classes"], "routing.general.classes", CLASS, CLASSES_LIMIT)
    return {
        "point": point_setting(raw["point"], "routing.general.point"),
        "mode": chosen(raw["mode"], MODES, "routing.general.mode"),
        "lanes": lanes_setting(raw["lanes"], "routing.general.lanes"),
        "classes": {name: found for name, value in classes.items() if (found := class_setting(value, name))},
    }


def agents_setting(raw: object) -> dict:
    """Args:
        raw: a profile name to any of point, mode, lanes, allowed tiers and
            pins per class (agent_setting()), a profile setting none dropped.
    """
    if not isinstance(raw, dict) or len(raw) > AGENTS_LIMIT or not all(isinstance(key, str) and 0 < len(key) <= NAME_LIMIT for key in raw):
        raise ToolError(f"routing.agents maps at most {AGENTS_LIMIT} profile names of 1 to {NAME_LIMIT} characters")
    return {key: found for key, value in raw.items() if (found := agent_setting(value, f"routing.agents.{key}"))}


def routing_setting(raw: object) -> dict:
    """Args:
        raw: {general, agents, packages, cloud}: general as general_setting()
            takes it; agents as agents_setting() takes them; packages maps a
            register task, queue job or card id to any of mode, lanes, tier
            and pin, a package that sets nothing dropped; cloud is
            cloud_setting()'s, its default where a setting saved before it
            names none.
    """
    if isinstance(raw, dict) and "cloud" not in raw:
        raw = {**raw, "cloud": DEFAULTS["cloud"]}
    if not isinstance(raw, dict) or set(raw) != set(DEFAULTS):
        raise ToolError("routing must hold exactly general, agents, packages and cloud")
    packages = keyed(raw["packages"], "routing.packages", PACKAGE, PACKAGES_LIMIT)
    return {
        "general": general_setting(raw["general"]),
        "agents": agents_setting(raw["agents"]),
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


@functools.lru_cache(maxsize=1)
def tail_rows(tail: bytes) -> Rows:
    """Args:
        tail: the last bytes of routing.jsonl.

    Returns:
        Its routing_lines(), the very same list as long as the bytes stay.
    """
    return Rows(routing_lines(tail.decode("utf-8", "replace")))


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

    def spawn_log(self, route: ModuleType) -> ModuleType:
        """Args:
            route: the installed route.py.

        Returns:
            Its log.py reading the spawn log in the hub's durable root
            (kept), the folder log.py writes it to on the host (councilroot.py
            durable), never one under the hub's own HOME.
        """
        log = route.perform("log")
        log.LOG = self.kept / SPAWN_LOG
        return log

    def routing_live(self, route: ModuleType | None, matrix: dict) -> dict:
        """Returns:
            Per task class of matrix its logged runs, ok share, minutes and
            tokens per task over every tier from spawn_log(), None for a
            class without runs or without an installed router.
        """
        if route is None:
            return {name: None for name in matrix.get("classes", {})}
        log = self.spawn_log(route)
        return {name: route.cells([{**task, "all": "all"} for task in log.tasks(name)], "all").get("all") for name in matrix.get("classes", {})}

    def routing_decisions(self) -> list[dict]:
        """Returns:
            The lines of the last DECISIONS_TAIL bytes of the routing.jsonl
            route.py writes, [] without it, shared between callers.
        """
        try:
            with (self.council / DECISIONS).open("rb") as handle:
                handle.seek(max(0, handle.seek(0, 2) - DECISIONS_TAIL))
                return tail_rows(handle.read())
        except OSError:
            return []

    def cloud_view(self) -> dict[str, str]:
        """Returns:
            cloud_sessions() of routing.jsonl: per agent its open cloud
            session's URL, which its avatar links to beside the cloud plate.
        """
        return derived(self.routing_decisions(), cloud_sessions)

    def routing_view(self) -> dict:
        """Returns:
            {setting, matrix, defaults, live, effective, harnesses, tiers,
            local, efforts, places, jobs, modes, lanes, starts, audit}: what
            Rules › Routing draws; defaults is class_cells() with nothing
            set, every work class's cell a save leaves unset; effective
            holds, per agent profile and per package, each value the router
            resolves with its level, from the installed route.py; audit
            holds audit_rows() of routing.jsonl.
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
        return {"setting": setting, "matrix": matrix, "defaults": class_cells(matrix, {}) if first is not None else {}, "live": self.routing_live(route, matrix), "effective": effective,
                "harnesses": list(HARNESSES), "tiers": list(TIERS), "local": LOCAL, "efforts": list(EFFORTS), "places": list(AGENT_PLACES), "jobs": list(JOB_PLACES), "modes": list(MODES),
                "lanes": list(LANES), "starts": list(STARTS), "audit": audit_rows(self.routing_decisions())}
