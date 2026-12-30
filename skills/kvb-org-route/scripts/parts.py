from __future__ import annotations

from types import ModuleType


def review_parts(route: ModuleType, harness: str) -> dict[str, dict]:
    """Args:
        route: the running route.py, whose MATRIX names the part of a review
            each review class is for.
        harness: the harness the review runs on.

    Returns:
        Per part of a review {class, model, problem}: the model resolve
        names for its class, None with the sentence that says why there is
        none.

    Raises:
        LookupError: the matrix or a file of the hub does not parse.
    """
    matrix = route.load_matrix(route.MATRIX)
    names = {cell["part"]: name for name, cell in matrix["classes"].items() if cell.get("part")}
    if harness not in matrix["adapters"]:
        return {part: {"class": name, "model": None, "problem": f"{harness} has no column in the routing matrix, so {name} has no model"} for part, name in names.items()}
    routing, ask, found = route.hub_routing(), route.Ask(), {}
    for part, name in names.items():
        target, tier, model, source, _ = route.picked(matrix, name, harness, ask, route.EFFECTIVE.effective(matrix, routing, name, None, None))
        problem = None
        if target != harness:
            problem = f"{name} is pinned to {target}, which a review on {harness} cannot run"
        elif source == route.EFFECTIVE.UNSET:
            problem = f"{harness} has no model for the tier {tier} of {name} in the routing matrix"
        found[part] = {"class": name, "model": None if problem else model, "problem": problem}
    return found


def strength(route: ModuleType, harness: str) -> list[str]:
    """Returns:
        The models of harness from weakest to strongest as the matrix lists
        them, none for a harness without a column.
    """
    return list(route.load_matrix(route.MATRIX)["adapters"].get(harness, {}).get("strength", []))
