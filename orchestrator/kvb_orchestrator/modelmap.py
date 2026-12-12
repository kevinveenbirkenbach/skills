from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from .errors import ToolError
from .records import write_atomic
from .reviewmodels import MODEL
from .routing import RoutingMap
from .speechservice import HEARING_MODEL, SPEECH_MODEL

if TYPE_CHECKING:
    from .engines import Engines

MODELS = "models.json"
PRICES = Path(__file__).with_name("prices.json")
PERFORM_SKILL = "kvb-org-route/matrix.json"
PERFORM_LABEL = "kvb-org-route matrix"
TIERS = ("fast", "standard", "deep", "local")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
HARNESSES = ("claude-code", "codex", "hermes", "openclaw", "n8n")
GATEWAY = "litellm"
VIA_GATEWAY = ("hermes", "openclaw", "n8n")
ALIAS = "kvb-{tier}"
PURPOSES = ("lookup", "mechanical-edit", "judgement", "review-small", "review-full", "score-fill", "language", "speech")
DEFAULTS = {
    "purposes": {
        "lookup": {"tier": "fast", "effort": "low"}, "mechanical-edit": {"tier": "fast", "effort": "low"}, "judgement": {"tier": "deep", "effort": "high"},
        "review-small": {"tier": "fast", "effort": "low"}, "review-full": {"tier": "standard", "effort": "medium"}, "score-fill": {"tier": "fast", "effort": "low"},
        "language": {"tier": "standard", "effort": "low"}, "speech": {"tier": "local", "effort": "low"},
    },
    "tiers": {
        "claude-code": {"standard": "sonnet", "deep": "opus", "local": ""},
        "codex": {"fast": "", "standard": "", "deep": "", "local": ""},
        GATEWAY: {"fast": "", "standard": "", "deep": "", "local": ""},
    },
}


def cheapest(prices: dict) -> str:
    """Returns:
        The family of prices.json with the lowest input plus output price,
        the fast tier of the Anthropic harness.
    """
    families = prices.get("families", {})
    return min(families, key=lambda name: families[name]["input"] + families[name]["output"]) if families else ""


def model_setting(raw: object) -> dict:
    """Args:
        raw: {"purposes", "tiers"}: each purpose of PURPOSES to {tier,
            effort}; tiers per claude-code, codex and the litellm gateway to
            tier to model name ("" for none); claude-code's fast tier comes
            from prices.json and is not set.
    """
    if not isinstance(raw, dict) or set(raw) != {"purposes", "tiers"}:
        raise ToolError("models must hold exactly purposes and tiers")
    purposes, tiers = raw["purposes"], raw["tiers"]
    if not isinstance(purposes, dict) or set(purposes) != set(PURPOSES):
        raise ToolError(f"models.purposes must hold exactly {', '.join(PURPOSES)}")
    for name, entry in purposes.items():
        if not isinstance(entry, dict) or set(entry) != {"tier", "effort"} or entry["tier"] not in TIERS or entry["effort"] not in EFFORTS:
            raise ToolError(f"models.purposes.{name} takes a tier of {', '.join(TIERS)} and an effort of {', '.join(EFFORTS)}")
    if not isinstance(tiers, dict) or set(tiers) != set(DEFAULTS["tiers"]):
        raise ToolError(f"models.tiers must hold exactly {', '.join(DEFAULTS['tiers'])}")
    for owner, mapping in tiers.items():
        wanted = set(DEFAULTS["tiers"][owner])
        if not isinstance(mapping, dict) or set(mapping) != wanted or not all(isinstance(model, str) and (model == "" or MODEL.fullmatch(model)) for model in mapping.values()):
            raise ToolError(f"models.tiers.{owner} maps {', '.join(sorted(wanted))} to model names")
    return {"purposes": {name: dict(purposes[name]) for name in PURPOSES}, "tiers": {owner: dict(mapping) for owner, mapping in tiers.items()}}


def model_of(config: dict, prices: dict, harness: str, tier: str) -> str:
    if harness == "claude-code":
        return cheapest(prices) if tier == "fast" else config["tiers"]["claude-code"][tier]
    if harness in VIA_GATEWAY:
        return ALIAS.format(tier=tier) if config["tiers"][GATEWAY][tier] else ""
    return config["tiers"][harness][tier]


def resolved(config: dict, prices: dict) -> dict:
    """Returns:
        Per purpose and harness of HARNESSES {tier, model, effort}; model ""
        where no model is set for that tier.
    """
    return {purpose: {harness: {"tier": entry["tier"], "effort": entry["effort"], "model": model_of(config, prices, harness, entry["tier"])} for harness in HARNESSES}
            for purpose, entry in config["purposes"].items()}


def litellm_aliases(config: dict) -> list[dict]:
    return [{"model_name": ALIAS.format(tier=tier), "litellm_params": {"model": model}} for tier, model in config["tiers"][GATEWAY].items() if model]


def codex_profiles(table: dict) -> str:
    lines = []
    for purpose, harnesses in table.items():
        entry = harnesses["codex"]
        if entry["model"]:
            lines += [f"[profiles.kvb-{purpose}]", f'model = "{entry["model"]}"', f'model_reasoning_effort = "{entry["effort"]}"', ""]
    return "\n".join(lines)


def perform_source(matrix: Path) -> dict[str, dict]:
    """Returns:
        Per task class of the kvb-org-route matrix its claude-code {model,
        effort}: the class's pin, else its tier's adapter model; "default"
        for inherit or none; {} for a missing or unreadable matrix.
    """
    try:
        data = json.loads(matrix.read_text(encoding="utf-8"))
        adapter = data["adapters"]["claude-code"]
        found = {}
        for name, entry in data["classes"].items():
            model = entry.get("pin") or adapter["tiers"].get(entry["tier"], "")
            effort = adapter["efforts"].get(entry["effort"], "")
            found[name] = {"model": model if model not in ("", "inherit") else "default", "effort": effort if effort not in ("", "inherit") else "default"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    return found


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

    def model_table(self) -> dict:
        return resolved(self.settings.get()["models"], self.prices())

    def mirror_models(self) -> None:
        config = self.settings.get()["models"]
        table = resolved(config, self.prices())
        self.council.mkdir(parents=True, exist_ok=True)
        write_atomic(self.council / MODELS, json.dumps({"resolved": table, "litellm": litellm_aliases(config), "codex": codex_profiles(table)}, sort_keys=True).encode())
        self.mirror_routing()

    def discovered(self) -> list[dict]:
        """Returns:
            One row per source the tab compares: source, purpose, its value
            today, the resolved one, whether they differ, and whether an
            adopt maps it onto a claude-code tier.
        """
        table = self.model_table()
        rows = []
        for purpose, found in perform_source(self.scripts.skills / PERFORM_SKILL).items():
            if purpose in table:
                want = table[purpose]["claude-code"]
                value = f"{found['model']} {found['effort']}"
                rows.append({"source": PERFORM_LABEL, "purpose": purpose, "value": value, "resolved": f"{want['model']} {want['effort']}",
                             "deviates": found["model"] != "default" and value != f"{want['model']} {want['effort']}", "model": found["model"], "effort": found["effort"], "adoptable": True})
        lenses = self.settings.get()["review"]["harnesses"].get("claude-code", {}).get("lenses", {})
        for purpose, tier, lens in (("review-small", "small", "reviewer"), ("review-full", "full", "standards")):
            model = lenses.get(tier, {}).get(lens, "")
            if model:
                want = table[purpose]["claude-code"]["model"]
                rows.append({"source": f"review lenses {tier}.{lens}", "purpose": purpose, "value": model, "resolved": want, "deviates": model != want, "model": model, "effort": "", "adoptable": True})
        if self.model.model:
            want = table["language"]["hermes"]["model"]
            rows.append({"source": "hub language model", "purpose": "language", "value": self.model.model, "resolved": want, "deviates": self.model.model != want, "model": self.model.model, "effort": "",
                         "adoptable": False})
        for source, model in speech_sources(self.speech.engines):
            rows.append({"source": source, "purpose": "speech", "value": model, "resolved": "", "deviates": False, "model": model, "effort": "", "adoptable": False})
        return rows

    def models_view(self) -> dict:
        """Returns:
            {config, resolved, discovered, claude_tiers, tiers, efforts,
            harnesses}: what Controls → Models draws; claude_tiers maps each
            tier to its claude-code model, which an adopt picks the tier by.
        """
        config = self.settings.get()["models"]
        prices = self.prices()
        return {"config": config, "resolved": resolved(config, prices), "discovered": self.discovered(), "claude_tiers": {tier: model_of(config, prices, "claude-code", tier) for tier in TIERS},
                "tiers": list(TIERS), "efforts": list(EFFORTS), "harnesses": list(HARNESSES)}
