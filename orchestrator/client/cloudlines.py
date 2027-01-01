"""What the hub keeps for the host about the packages of the cloud agents (requirement 464)."""

from __future__ import annotations

import json
import os
from pathlib import Path

STATE = "KVB_ORCHESTRATOR_STATE"
LINES = "cloud-lines.json"
NOTHING = {"stopped": False, "released": {}, "standing": {}, "answers": []}


def told() -> dict:
    """Returns:
        {stopped, released, standing, answers} as the hub wrote them, NOTHING
        before it wrote any: whether the answers of the lines are stopped,
        the fingerprint of each package whose hold the operator lifted, how
        each package stands with its line, and what the lines answer.

    Raises:
        ValueError: the file is there and does not read, so nobody knows
            whether the operator stopped the answers.
    """
    if STATE not in os.environ:
        return NOTHING
    try:
        found = json.loads((Path(os.environ[STATE]) / LINES).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return NOTHING
    if not isinstance(found, dict) or any(not isinstance(found.get(name), type(empty)) for name, empty in NOTHING.items()):
        raise ValueError(f"{LINES} of the hub does not read")
    return found


def said(package: dict) -> dict | None:
    """Returns:
        {fingerprint, version, stands, by, at, reason} of what its line says
        about this very package, None while it says nothing.
    """
    return next((row for row in told()["standing"].values() if row["fingerprint"] == package["fingerprint"]), None)


def standing(package: dict) -> str:
    found = said(package)
    return found["stands"] if found else ""


def released() -> dict[str, str]:
    """Returns:
        The decision that lifted the hold, by the fingerprint of the package.
    """
    return told()["released"]
