from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

MIN_RUNS = 20
MIN_OK = 0.8
DOWNGRADE_OK = 0.9
MODES = ("serial", "parallel")


def cells(items: list[dict], key: str = "tier") -> dict[str, dict]:
    """Args:
        items: log.py tasks() of one class, or log.py packages().
        key: the field the cells group by, tier or mode.

    Returns:
        Per value of key: runs, ok share, minutes per item, and tokens per
        item over the items with a count (None when no item has one).
    """
    grouped: dict[str, list[dict]] = {}
    for item in items:
        grouped.setdefault(item[key], []).append(item)
    found = {}
    for value, group in grouped.items():
        counted = [item["tokens"] for item in group if item["tokens"] is not None]
        found[value] = {
            "runs": len(group),
            "ok": sum(item["ok"] for item in group) / len(group),
            "minutes": sum(item["minutes"] for item in group) / len(group),
            "tokens": sum(counted) / len(counted) if counted else None,
        }
    return found


def scores(found: dict[str, dict], point: dict, names: list[str]) -> dict[str, float]:
    """Args:
        found: cells() of one class or of the packages.
        point: the weights quality, speed and tokens, summing to 1.
        names: the tiers or modes in order.

    Returns:
        q * ok - s * minutes_norm - t * tokens_norm per name with at least
        MIN_RUNS runs and MIN_OK ok, minutes and tokens divided by their
        maximum over those names; the tokens term is left out while one of
        them has no token count.
    """
    eligible = {name: found[name] for name in names if name in found and found[name]["runs"] >= MIN_RUNS and found[name]["ok"] >= MIN_OK}
    if not eligible:
        return {}
    minutes = max(cell["minutes"] for cell in eligible.values()) or 1.0
    counted = all(cell["tokens"] is not None for cell in eligible.values())
    tokens = (max(cell["tokens"] for cell in eligible.values()) or 1.0) if counted else 1.0
    return {
        name: point["quality"] * cell["ok"] - point["speed"] * cell["minutes"] / minutes - (point["tokens"] * cell["tokens"] / tokens if counted else 0.0)
        for name, cell in eligible.items()
    }


def ranked_text(ranked: dict[str, float]) -> str:
    return ", ".join(f"{name} {value:.3f}" for name, value in ranked.items())


def choose(base: str, found: dict[str, dict], point: dict, tiers: list[str]) -> tuple[str, str]:
    """Args:
        base: the tier the class starts on.
        found: cells() of the class.
        point: the weights quality, speed and tokens.
        tiers: the allowed tiers in matrix order.

    Returns:
        The tier and the reason: base while its cell holds fewer than
        MIN_RUNS runs, else the best score; the top tier when no tier
        qualifies.
    """
    runs = found.get(base, {"runs": 0})["runs"]
    if runs < MIN_RUNS:
        return base, f"{base}: matrix tier, {runs} runs < {MIN_RUNS}"
    ranked = scores(found, point, tiers)
    if not ranked:
        return tiers[-1], f"{tiers[-1]}: no tier holds {MIN_RUNS} runs at {MIN_OK:.0%} ok"
    best = max(ranked, key=ranked.get)
    return best, f"{best}: best score {ranked[best]:.3f} of {ranked_text(ranked)}"


def choose_mode(base: str, forced: bool, files: list[str], busy: list[str], found: dict[str, dict], point: dict) -> tuple[str, str]:
    """Args:
        base: the effective mode setting.
        forced: whether the package itself sets the mode.
        files: the files this package declares.
        busy: the files the packages running beside it touch.
        found: cells(packages, "mode").
        point: the weights quality, speed and tokens.

    Returns:
        The mode and its reason: serial for a package without declared files
        or one sharing a file with a running package, whatever else is set;
        then a package's own mode; then base while it holds fewer than
        MIN_RUNS packages or no mode qualifies; else the best score.
    """
    if not files:
        return "serial", "serial: the package declares no files"
    shared = sorted(set(files) & set(busy))
    if shared:
        return "serial", f"serial: {shared[0]} is touched by a running package"
    if forced:
        return base, f"{base}: set by the package"
    runs = found.get(base, {"runs": 0})["runs"]
    if runs < MIN_RUNS:
        return base, f"{base}: set mode, {runs} packages < {MIN_RUNS}"
    ranked = scores(found, point, list(MODES))
    if not ranked:
        return base, f"{base}: no mode holds {MIN_RUNS} packages at {MIN_OK:.0%} without conflict or rerun"
    best = max(ranked, key=ranked.get)
    return best, f"{best}: best score {ranked[best]:.3f} of {ranked_text(ranked)}"


def downgrades(matrix: dict, tasks_of: object) -> list[dict]:
    """Args:
        matrix: the routing matrix.
        tasks_of: log.py tasks, the logged tasks of one class.

    Returns:
        One proposal {class, tier, to, runs, ok} per unpinned class whose
        next cheaper tier holds at least MIN_RUNS tasks at DOWNGRADE_OK ok.
    """
    tiers = matrix["tiers"]
    found = []
    for name, cell in matrix["classes"].items():
        place = tiers.index(cell["tier"])
        if cell.get("pin") or place == 0:
            continue
        cheaper = tiers[place - 1]
        evidence = cells(tasks_of(name)).get(cheaper)
        if evidence and evidence["runs"] >= MIN_RUNS and evidence["ok"] >= DOWNGRADE_OK:
            found.append({"class": name, "tier": cell["tier"], "to": cheaper, "runs": evidence["runs"], "ok": round(evidence["ok"], 3)})
    return found


def raised_keys(state: Path) -> set[str]:
    """Args:
        state: the file of the hub that keeps what was raised already.

    Returns:
        The keys it records, none without the file.

    Raises:
        LookupError: the file exists but does not parse.
    """
    try:
        return set(json.loads(state.read_text(encoding="utf-8"))) if state.exists() else set()
    except (ValueError, TypeError) as error:
        raise LookupError(f"{state}: {error}") from error


def keep_raised(state: Path, keys: set[str]) -> None:
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(sorted(keys)), encoding="utf-8")


def downgraded_text(text: str, name: str, old: str, new: str) -> str:
    """Returns:
        text with the tier of class name moved from old to new, the rest
        byte for byte.

    Raises:
        LookupError: the class or its tier is not found.
    """
    start = text.find(json.dumps(name) + ": {")
    found = re.compile(r'"tier":\s*"' + re.escape(old) + '"').search(text, start) if start >= 0 else None
    if found is None:
        raise LookupError(f"class {name!r} with tier {old!r} not found in the matrix")
    return text[:found.start()] + f'"tier": "{new}"' + text[found.end():]
