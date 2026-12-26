from __future__ import annotations

import re

from .errors import ToolError

TIERS = ("small", "medium", "full")
LENSES = ("reviewer", "standards", "legal", "autonomy", "skeptic", "blocker")
KEYS = {"lines", "harnesses"}
LEGACY = {"queued"}
LINES = (1, 100_000)
HARNESS_LIMIT = 12
MODELS_LIMIT = 20
HARNESS = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,79}")
DEFAULTS = {
    "lines": 400,
    "harnesses": {
        "claude-code": {
            "models": ["haiku", "sonnet", "opus"],
            "lenses": {
                "small": {"reviewer": "haiku", "skeptic": "opus", "blocker": "opus"},
                "medium": {"standards": "opus", "legal": "haiku", "autonomy": "sonnet", "skeptic": "opus", "blocker": "opus"},
                "full": {"standards": "opus", "legal": "haiku", "autonomy": "sonnet", "skeptic": "opus", "blocker": "opus"},
            },
        },
        "codex": {"models": [], "lenses": {}},
        "gemini-cli": {"models": [], "lenses": {}},
    },
}


def models_of(raw: object, name: str) -> list[str]:
    if not isinstance(raw, list) or len(raw) > MODELS_LIMIT or not all(isinstance(model, str) and MODEL.fullmatch(model) for model in raw) or len(set(raw)) != len(raw):
        raise ToolError(f"review.harnesses.{name}.models must list at most {MODELS_LIMIT} distinct model names")
    return list(raw)


def lenses_of(raw: object, name: str, models: list[str]) -> dict:
    if not isinstance(raw, dict) or not set(raw) <= set(TIERS):
        raise ToolError(f"review.harnesses.{name}.lenses must map tiers of {', '.join(TIERS)}")
    out = {}
    for tier, picked in raw.items():
        if not isinstance(picked, dict) or not set(picked) <= set(LENSES) or not all(model in models for model in picked.values()):
            raise ToolError(f"review.harnesses.{name}.lenses.{tier} must map lenses of {', '.join(LENSES)} to models of its list")
        out[tier] = {lens: picked[lens] for lens in LENSES if lens in picked}
    return out


def review_setting(raw: object) -> dict:
    """Args:
        raw: {"lines", "harnesses"} of requirement 159: lines the size above
            which a push review is MEDIUM; harnesses per harness name its
            selectable models and per tier and lens the model it runs, every
            one of them from its models. A "queued" list that requirement
            257 saved is dropped, so a file still holding it keeps every
            other setting.

    Returns:
        The table kvb-code-review's review_tiers.table() reads from this
        file; it holds model and lens names only, never a secret.
    """
    if not isinstance(raw, dict) or not KEYS <= set(raw) <= KEYS | LEGACY:
        raise ToolError("review must hold exactly lines and harnesses")
    lines = raw["lines"]
    if isinstance(lines, bool) or not isinstance(lines, int) or not LINES[0] <= lines <= LINES[1]:
        raise ToolError(f"review.lines must be a whole number from {LINES[0]} to {LINES[1]}")
    harnesses = raw["harnesses"]
    if not isinstance(harnesses, dict) or len(harnesses) > HARNESS_LIMIT or not all(isinstance(name, str) and HARNESS.fullmatch(name) for name in harnesses):
        raise ToolError(f"review.harnesses must name at most {HARNESS_LIMIT} harnesses in lower case")
    out = {}
    for name, entry in harnesses.items():
        if not isinstance(entry, dict) or set(entry) != {"models", "lenses"}:
            raise ToolError(f"review.harnesses.{name} must hold exactly models and lenses")
        models = models_of(entry["models"], name)
        out[name] = {"models": models, "lenses": lenses_of(entry["lenses"], name, models)}
    return {"lines": lines, "harnesses": out}
