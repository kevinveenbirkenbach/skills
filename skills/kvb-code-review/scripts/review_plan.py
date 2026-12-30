from __future__ import annotations

from typing import TYPE_CHECKING

import review_lenses
import review_tiers

if TYPE_CHECKING:
    from collections.abc import Callable

FINDING = ("key", "lens", "severity", "path", "line", "message")


def part_of(role: str) -> str:
    return "blocker" if role == "blocker" else "skeptic"


def model_of(found: dict, part: str) -> str | None:
    return review_tiers.model(found["models"], part)


def without_model(found: dict, parts: list[str]) -> dict[str, str]:
    """Returns:
        {"problem": the sentences why parts have no model}, {} when each has
        one.
    """
    problems = [problem for part in parts if (problem := review_tiers.problem(found["models"], part))]
    return {"problem": "; ".join(problems)} if problems else {}


def runnable(found: dict, parts: list[str]) -> None:
    """Args:
        parts: the parts of the review about to run or to be recorded.

    Raises:
        ValueError: the routing matrix names no model for one of them, with
            the sentence that says so.
    """
    if missing := without_model(found, parts):
        raise ValueError(f"the review stops: {missing['problem']}")


def needed(entry: dict, verdicts: dict, tier: str) -> list[str]:
    roles = review_tiers.skeptic_roles(entry["severity"], tier, review_lenses.BLOCKING)
    return [role for role in roles if f"{entry['key']}:{role}" not in verdicts]


def status_of(item: dict) -> str:
    if item["missing"]:
        return "run"
    return "skipped" if item["skipped"] else "cached"


def lens_row(found: dict, item: dict, told: Callable[[list[str]], object]) -> dict:
    """Args:
        found: the state of the review.
        item: the state of one lens in it.
        told: what the row says of the files the lens lacks, their number or
            their names.
    """
    lens = item["lens"]
    row = {"lens": lens.name, "script": lens.script, "version": item["version"], "status": status_of(item), "missing": told(item["missing"])}
    if item["skipped"]:
        row["reason"] = item["skipped"]
    return row if lens.script else {**row, "model": model_of(found, lens.name), "effort": found["effort"], **without_model(found, [lens.name])}


def skeptic_rows(found: dict) -> list[dict]:
    """Returns:
        Per finding that still needs a skeptic its roles and their models.
    """
    waiting = [(entry, needed(entry, found["verdicts"], found["tier"])) for entry in found["findings"]]
    return [{
        **{key: entry[key] for key in FINDING}, "roles": roles, "models": {role: model_of(found, part_of(role)) for role in roles},
        **without_model(found, [part_of(role) for role in roles]),
    } for entry, roles in waiting if roles]
