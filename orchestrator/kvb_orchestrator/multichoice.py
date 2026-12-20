from __future__ import annotations

from .errors import ToolError
from .signed import signing

PICKED = signing.PICKED
NOT_BOOLEAN = "multi must be true or false"
SINGLE_RECOMMENDED = "recommended must be one of the option labels or an empty string"
MULTI_RECOMMENDED = "recommended of a multi decision must be option labels in option order, one per line, or an empty string"
SHARED_SLUG = "the bound rows of a multi decision must name distinct slugs"
PICK_PROPERTIES = {
    "recommended": {"type": "string", "description": "The label of the option you recommend, or an empty string; with multi, the labels you recommend in option order, one per line."},
    "multi": {"type": "boolean", "description": "Optional, false by default: true for independent yes/no items of one kind, which the card shows as checkboxes; the operator "
              "ticks several under one passkey signature, the pick is the ticked labels in option order, one per line, and every ticked option's row runs in that order."},
}


def multi_of(arguments: dict) -> bool:
    """Args:
        arguments: a decision's arguments, with or without multi.

    Returns:
        multi, False when absent.

    Raises:
        ToolError NOT_BOOLEAN for any multi but true or false.
    """
    if "multi" not in arguments:
        return False
    if not isinstance(arguments["multi"], bool):
        raise ToolError(NOT_BOOLEAN)
    return arguments["multi"]


def in_order(labels: list[str], parts: list[str]) -> bool:
    return [label for label in labels if label in parts] == parts


def recommended_of(raw: object, options: list[dict], multi: bool) -> str:
    """Args:
        raw: the recommended argument of decision_request.
        options: the parsed options.
        multi: multi_of() the decision.

    Returns:
        raw stripped, one option label or ""; for a multi decision raw as
        given, one or more labels in option order joined by PICKED, or "".

    Raises:
        ToolError for any other.
    """
    labels = [option["label"] for option in options]
    if not multi:
        wanted = raw.strip() if isinstance(raw, str) else None
        if wanted not in ["", *labels]:
            raise ToolError(SINGLE_RECOMMENDED)
        return wanted
    if not isinstance(raw, str) or (raw and not in_order(labels, raw.split(PICKED))):
        raise ToolError(MULTI_RECOMMENDED)
    return raw


def distinct_rows(options: list[dict], multi: bool) -> None:
    """Raises:
        ToolError SHARED_SLUG when two options of a multi decision bind rows
        of one slug, which one release could not hand over side by side.
    """
    slugs = [option["row"]["slug"] for option in options if option.get("row")]
    if multi and len(set(slugs)) != len(slugs):
        raise ToolError(SHARED_SLUG)


def picked_labels(decision: dict, label: str) -> list[str]:
    """Returns:
        The option labels the answer label picks, in option order: label
        itself on a single decision, its PICKED parts on a multi one; empty
        for an Other answer.
    """
    labels = [option["label"] for option in decision["options"]]
    parts = label.split(PICKED) if decision.get("multi") else [label]
    return parts if in_order(labels, parts) else []


def bound_rows(decision: dict | None, label: str) -> list[dict]:
    """Returns:
        The row_spec() of every picked option that binds one (383), in
        option order; empty for none, an Other answer or no decision.
    """
    if decision is None:
        return []
    picked = picked_labels(decision, label)
    return [option["row"] for option in decision["options"] if option["label"] in picked and option.get("row")]
