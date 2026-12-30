from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from .errors import ToolError
from .records import write_atomic
from .reviewmodels import MODEL
from .routing import (
    EFFORTS,
    LOCAL,
    OCCASION,
    REVIEW_PURPOSES,
    ROUTE_SCRIPT,
    RoutingMap,
    class_cells,
    work_purposes,
)
from .skill_scripts import script_module
from .speechservice import HEARING_MODEL, SPEECH_MODEL

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

    from .engines import Engines

MODELS = "models.json"
PRICES = Path(__file__).with_name("prices.json")
PERFORM_SKILL = "kvb-org-route/matrix.json"
PERFORM_LABEL = "kvb-org-route matrix"
TIERS = ("fast", "standard", "deep", "local")
HARNESSES = ("claude-code", "codex", "hermes", "openclaw", "gemini-cli", "n8n")
GATEWAY = "litellm"
MATRIX_ALONE = ("gemini-cli",)
INHERIT = "inherit"
VIA_GATEWAY = ("hermes", "openclaw", "n8n")
ALIAS = "kvb-{tier}"
ROUTER_NEEDS = ("routed_tier", "Ask")
RULES_NEED = ("effective", "spawned_model", "INHERIT", "UNSET")
STALE_ROUTER = "The installed route.py predates the work classes (requirement 350): every model below comes from the tier table alone until the skills are installed again."
NO_MATRIX = "No kvb-org-route matrix is installed: the work classes and their models show once the skills are installed."
FILLED_IN = {
    "claude-code": {("standard", "sonnet"), ("standard", "opus"), ("deep", "opus")},
    "codex": {("fast", "gpt-6.3-astra"), ("standard", "gpt-6.3-astra"), ("deep", "gpt-6.3-astra")},
}
DEFAULTS = {
    "tiers": {
        "claude-code": {"standard": "", "deep": "", "local": ""},
        "codex": {"fast": "", "standard": "", "deep": "", "local": ""},
        GATEWAY: {"fast": "", "standard": "", "deep": "", "local": ""},
    },
}


def unfilled(owner: str, models: object) -> object:
    """Returns:
        The tiers of a harness with "" for each model FILLED_IN names there.
    """
    if owner not in FILLED_IN or not isinstance(models, dict):
        return models
    return {tier: "" if isinstance(model, str) and (tier, model) in FILLED_IN[owner] else model for tier, model in models.items()}


def defaults_dropped(stored: object) -> object:
    """Returns:
        The stored settings with "" for every model the hub itself filled in
        before the matrix was the one table (479): only a file from then
        still holds the review table, and there FILLED_IN stood for a tier
        nobody had set. A model the operator chose stays.
    """
    if not isinstance(stored, dict) or not isinstance(stored.get("review"), dict) or "harnesses" not in stored["review"]:
        return stored
    models = stored.get("models")
    if not isinstance(models, dict) or not isinstance(models.get("tiers"), dict):
        return stored
    return {**stored, "models": {**models, "tiers": {owner: unfilled(owner, tiers) for owner, tiers in models["tiers"].items()}}}


def cheapest(prices: dict) -> str:
    """Returns:
        The family of prices.json with the lowest input plus output price,
        the fast tier of the Anthropic harness.
    """
    families = prices.get("families", {})
    return min(families, key=lambda name: families[name]["input"] + families[name]["output"]) if families else ""


def model_setting(raw: object) -> dict:
    """Args:
        raw: {"tiers"}: per claude-code, codex and the litellm gateway tier
            to model name, "" for the one the installed matrix names (479);
            claude-code's fast tier comes from prices.json and is not set. Tier and effort
            per purpose come from the routing work classes (requirement 350).
    """
    if isinstance(raw, dict) and "purposes" in raw:
        raise ToolError("models.purposes moved into the work classes: set tier and effort per class under Rules › Routing")
    if not isinstance(raw, dict) or set(raw) != {"tiers"}:
        raise ToolError("models must hold exactly tiers")
    tiers = raw["tiers"]
    if not isinstance(tiers, dict) or set(tiers) != set(DEFAULTS["tiers"]):
        raise ToolError(f"models.tiers must hold exactly {', '.join(DEFAULTS['tiers'])}")
    for owner, mapping in tiers.items():
        wanted = set(DEFAULTS["tiers"][owner])
        if not isinstance(mapping, dict) or set(mapping) != wanted or not all(isinstance(model, str) and (model == "" or MODEL.fullmatch(model)) for model in mapping.values()):
            raise ToolError(f"models.tiers.{owner} maps {', '.join(sorted(wanted))} to model names")
    return {"tiers": {owner: dict(mapping) for owner, mapping in tiers.items()}}


def model_of(config: dict, prices: dict, harness: str, tier: str) -> str:
    """Returns:
        The model the hub's setting names for tier on harness, "" where it
        names none; a harness of MATRIX_ALONE has its models in the matrix.
    """
    if harness in MATRIX_ALONE:
        return ""
    if harness == "claude-code":
        return cheapest(prices) if tier == "fast" else config["tiers"]["claude-code"][tier]
    if harness in VIA_GATEWAY:
        return ALIAS.format(tier=tier) if config["tiers"][GATEWAY][tier] else ""
    return config["tiers"][harness][tier]


def tier_table(config: dict, prices: dict) -> dict[str, dict[str, str]]:
    """Returns:
        Per harness of HARNESSES and tier of TIERS its model_of(), "" where
        none is set: the one tier table models.json carries for route.py
        and the Models page shows.
    """
    return {harness: {tier: model_of(config, prices, harness, tier) for tier in TIERS} for harness in HARNESSES}


def matrix_tiers(matrix: dict, harness: str) -> dict[str, str]:
    """Returns:
        Model tier to the model the installed matrix names for harness; {}
        for a harness without a column, no tier it leaves to the caller.
    """
    if "hub_tiers" not in matrix or harness not in matrix["adapters"]:
        return {}
    tiers = matrix["adapters"][harness]["tiers"]
    return {hub: tiers[tier] for tier, hub in matrix["hub_tiers"].items() if tier in tiers and tiers[tier] != INHERIT}


def filled(table: dict, matrix: dict) -> dict[str, dict[str, str]]:
    """Args:
        table: tier_table().
        matrix: the installed route matrix, {} without one.

    Returns:
        table with each tier it names no model for on matrix_tiers()'s, so
        an edit of the matrix is the only one a model needs (479).
    """
    return {harness: {**models, **{tier: model for tier, model in matrix_tiers(matrix, harness).items() if not models[tier]}} for harness, models in table.items()}


def spawn_entry(models: dict, matrix: dict, adapter: dict | None, route: ModuleType | None, tier: str) -> dict:
    """Args:
        models: tier_table()'s models of one harness.
        matrix: the installed route matrix, whose hub_tiers maps a routing
            tier to its model tier.
        adapter: the matrix's adapter of that harness, None for a harness
            without one or a purpose route.py does not spawn.
        route: the installed route.py, None for one that predates 350.
        tier: the routing tier, local only for a class of INTERNAL.

    Returns:
        {tier, model}: the model tier and the model route.py sets through
        EFFECTIVE.spawned_model(), "" where it sets none for want of a
        model (UNSET); the tier table's model alone without an adapter.
    """
    model_tier = LOCAL if tier == LOCAL else matrix["hub_tiers"][tier]
    if adapter is None or route is None:
        return {"tier": model_tier, "model": models[model_tier]}
    model, source = route.EFFECTIVE.spawned_model(adapter["tiers"][tier], models[model_tier])
    return {"tier": model_tier, "model": "" if source == route.EFFECTIVE.UNSET else model}


def no_runs(_name: str) -> list[dict]:
    """Returns:
        No task of any class: a spawn log without evidence.
    """
    return []


def routed(route: ModuleType, matrix: dict, routing: dict, name: str, tasks: Callable[[str], list[dict]]) -> tuple[str, str, str | None]:
    """Returns:
        The tier route.py resolve spawns the matrix class name on, from its
        own routed_tier() over tasks with the hub's routing; the tier with
        --red for a checked class (330), the same tier for another; and the
        class's pin harness:model, None without one.
    """
    found = route.EFFECTIVE.effective(matrix, routing, name, None, None)
    plain = route.routed_tier(matrix, name, found, route.Ask(), tasks)[0]
    red = route.routed_tier(matrix, name, found, route.Ask(red=True), tasks)[0] if matrix["classes"][name]["checked"] else plain
    return plain, red, found["pin"][0]


def purpose_entries(table: dict, matrix: dict, route: ModuleType | None, spawn: tuple[str, str, str | None], effort: str) -> dict:
    """Args:
        table: tier_table().
        matrix: the installed route matrix.
        route: the installed route.py, None for a purpose that takes the
            tier table alone.
        spawn: routed()'s tier, red tier and pin of the purpose's class.
        effort: the class's effort.

    Returns:
        Per harness of HARNESSES the effort and spawn_entry() of the tier,
        red holding the red tier's where it differs; the pin's model on the
        pin's own harness instead, every other harness keeping its routed
        model.
    """
    tier, red, pin = spawn
    pinned, model = pin.split(":", 1) if pin else (None, None)
    found = {}
    for harness in HARNESSES:
        adapter = matrix["adapters"].get(harness) if route is not None else None
        entry = {**spawn_entry(table[harness], matrix, adapter, route, tier), "effort": effort}
        if harness == pinned:
            entry["model"] = model
        elif red != tier:
            entry["red"] = {**spawn_entry(table[harness], matrix, adapter, route, red), "effort": effort}
        found[harness] = entry
    return found


def resolved(table: dict, routing: dict, matrix: dict, route: ModuleType | None, tasks: Callable[[str], list[dict]]) -> dict:
    """Args:
        table: tier_table() of the models setting.
        routing: the routing setting.
        matrix: the installed route matrix.
        route: the installed route.py, None for one that predates 350.
        tasks: log.py tasks() of the spawn log routed() reads.

    Returns:
        Per purpose of work_purposes() its purpose_entries(): a matrix class
        on routed()'s tiers and pin, review-small on its small cell's tier;
        a class of INTERNAL, or any class without route, on its own tier
        with the tier table's model.
    """
    found = {}
    for purpose, (name, cell) in work_purposes(class_cells(matrix, routing["general"]["classes"])).items():
        spawned = route is not None and name in matrix["classes"]
        spawn = routed(route, matrix, routing, name, tasks) if spawned and purpose != REVIEW_PURPOSES[0] else (cell["tier"], cell["tier"], None)
        found[purpose] = purpose_entries(table, matrix, route if spawned else None, spawn, cell["effort"])
    return found


def litellm_aliases(config: dict) -> list[dict]:
    return [{"model_name": ALIAS.format(tier=tier), "litellm_params": {"model": model}} for tier, model in config["tiers"][GATEWAY].items() if model]


def codex_profiles(table: dict, inherit: str) -> str:
    """Args:
        table: resolved().
        inherit: the router's inherit (EFFECTIVE.INHERIT), a model no
            profile names.

    Returns:
        One Codex profile per purpose whose codex entry names a model, a
        part of a review without an effort of its own.
    """
    lines = []
    for purpose, harnesses in table.items():
        entry = harnesses["codex"]
        if entry["model"] not in ("", inherit):
            effort = [] if entry["effort"] == OCCASION else [f'model_reasoning_effort = "{entry["effort"]}"']
            lines += [f"[profiles.kvb-{purpose}]", f'model = "{entry["model"]}"', *effort, ""]
    return "\n".join(lines)


def perform_source(matrix: Path) -> dict[str, dict]:
    """Returns:
        Per task class of the kvb-org-route matrix its claude-code {model,
        effort}: the class's pin, else its tier's adapter model; "default"
        for inherit or none, OCCASION for a part of a review; {} for a
        missing or unreadable matrix.
    """
    try:
        data = json.loads(matrix.read_text(encoding="utf-8"))
        adapter = data["adapters"]["claude-code"]
        found = {}
        for name, entry in data["classes"].items():
            model = entry.get("pin") or adapter["tiers"].get(entry["tier"], "")
            effort = OCCASION if entry["effort"] == OCCASION else adapter["efforts"].get(entry["effort"], "")
            found[name] = {"model": model if model not in ("", INHERIT) else "default", "effort": effort if effort not in ("", "inherit") else "default"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    return found


def source_rows(sources: dict[str, dict], table: dict) -> list[dict]:
    """Args:
        sources: perform_source() of the installed matrix.
        table: resolved() without runs (no_runs()).

    Returns:
        One adoptable row per matrix class of table: its claude-code model
        and effort in the matrix against the resolved entry on the tier its
        work class sets, a checked class's red.
    """
    rows = []
    for purpose, found in sources.items():
        if purpose in table:
            entry = table[purpose]["claude-code"]
            want = entry.get("red") or entry
            value, wanted = f"{found['model']} {found['effort']}", f"{want['model']} {want['effort']}"
            rows.append({"source": PERFORM_LABEL, "purpose": purpose, "value": value, "resolved": wanted, "deviates": found["model"] != "default" and value != wanted, "model": found["model"],
                         "effort": found["effort"], "adoptable": True})
    return rows


def speech_sources(engines: Engines) -> list[tuple[str, str]]:
    """Args:
        engines: the hub's speech engines.

    Returns:
        (source naming the engine, model) for speech output and speech
        input: the speech service's models while it is set up, else the
        operator voice's Piper model and whisper.cpp's model file.
    """
    if engines.service.enabled():
        return [("speech service output (TTS)", SPEECH_MODEL), ("speech service input (STT)", HEARING_MODEL)]
    return [("piper speech output (TTS)", engines.operator_voice.split(":", 1)[0]), ("whisper.cpp speech input (STT)", engines.whisper_model.name)]


class ModelMap(RoutingMap):
    def prices(self) -> dict:
        return json.loads(PRICES.read_text(encoding="utf-8"))

    def router(self) -> tuple[ModuleType | None, str]:
        """Returns:
            The installed route.py and "", or None with STALE_ROUTER for one
            without what resolved() calls, or None and "" without one.
        """
        route = script_module(self.scripts.skills / ROUTE_SCRIPT)
        if route is None:
            return None, ""
        rules = getattr(route, "EFFECTIVE", None)
        fresh = all(hasattr(route, name) for name in ROUTER_NEEDS) and all(hasattr(rules, name) for name in RULES_NEED)
        return (route, "") if fresh else (None, STALE_ROUTER)

    def class_table(self, route: ModuleType | None, tasks: Callable[[str], list[dict]]) -> dict:
        """Args:
            route: router()'s route.py.
            tasks: log.py tasks() of the spawn log the evidence reads.

        Returns:
            resolved() of the saved tier table and routing over the
            installed route matrix, {} without one.
        """
        settings = self.settings.get()
        matrix = self.route_matrix()
        return resolved(filled(tier_table(settings["models"], self.prices()), matrix), settings["routing"], matrix, route, tasks) if matrix else {}

    def harness_models(self) -> dict[str, list[str]]:
        """Returns:
            Per harness with a column in the installed matrix the models it
            can run, weakest first: the column's strength, then what
            tier_table() names besides; {} without a matrix.
        """
        table = tier_table(self.settings.get()["models"], self.prices())
        return {name: list(dict.fromkeys([*column.get("strength", []), *(model for tier, model in table.get(name, {}).items() if model and tier != LOCAL)]))
                for name, column in self.route_matrix().get("adapters", {}).items()}

    def model_table(self) -> tuple[dict, str]:
        """Returns:
            class_table() over the hub's spawn log (spawn_log()), what
            route.py resolve spawns, and a note for the Models page:
            NO_MATRIX with {} without a matrix, STALE_ROUTER with the tier
            table alone for a route.py that predates 350.
        """
        route, note = self.router()
        table = self.class_table(route, self.spawn_log(route).tasks if route is not None else no_runs)
        return (table, note) if table else (table, NO_MATRIX)

    def mirror_models(self) -> None:
        config = self.settings.get()["models"]
        table = self.model_table()[0]
        route = self.router()[0]
        self.council.mkdir(parents=True, exist_ok=True)
        write_atomic(self.council / MODELS, json.dumps({"resolved": table, "tiers": tier_table(config, self.prices()), "litellm": litellm_aliases(config),
                                                        "codex": codex_profiles(table, route.EFFECTIVE.INHERIT if route else "")}, sort_keys=True).encode())
        self.mirror_routing()

    def discovered(self) -> list[dict]:
        """Returns:
            One row per source the tab compares: source, purpose, its value
            today, the resolved one, whether they differ, the model and
            effort it names, and whether Adopt can move its work class there;
            a matrix class as source_rows() over class_table() without runs,
            so no evidence moves its resolved value.
        """
        table = self.class_table(self.router()[0], no_runs)
        rows = source_rows(perform_source(self.scripts.skills / PERFORM_SKILL), table)
        if self.model.model and "language" in table:
            want = table["language"]["hermes"]["model"]
            rows.append({"source": "hub language model", "purpose": "language", "value": self.model.model, "resolved": want, "deviates": self.model.model != want, "model": self.model.model, "effort": "",
                         "adoptable": False})
        for source, model in speech_sources(self.speech.engines):
            rows.append({"source": source, "purpose": "speech", "value": model, "resolved": "", "deviates": False, "model": model, "effort": "", "adoptable": False})
        return rows

    def models_view(self) -> dict:
        """Returns:
            {config, resolved, note, discovered, claude_tiers, shipped,
            hub_tiers, defaults, tiers, efforts, harnesses}: what Controls → Models
            draws, the tier table editable and every purpose's tier, effort
            and models derived from the work classes of Rules › Routing, note
            naming why they are missing or from the tier table alone;
            claude_tiers is filled()'s claude-code row, shipped the matrix's
            model per tier where the table names none, and hub_tiers the
            matrix's routing tier to model tier, which Adopt maps a model back
            through, and defaults class_cells() with nothing set, the cell
            Adopt leaves a key to where it adopts its default.
        """
        config = self.settings.get()["models"]
        table, note = self.model_table()
        matrix = self.route_matrix()
        return {"config": config, "resolved": table, "note": note, "discovered": self.discovered(), "claude_tiers": filled(tier_table(config, self.prices()), matrix)["claude-code"], "shipped": {owner: matrix_tiers(matrix, owner) for owner in config["tiers"]},
                "hub_tiers": matrix.get("hub_tiers", {}), "defaults": class_cells(matrix, {}) if matrix else {}, "tiers": list(TIERS), "efforts": list(EFFORTS), "harnesses": list(HARNESSES)}
