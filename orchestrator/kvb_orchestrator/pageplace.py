"""The page holds no place of the operator, and its browser asks for none (requirement 445)."""

from __future__ import annotations

PLACE = ("latitude", "longitude")
HEADERS = {"Permissions-Policy": "geolocation=()"}


def placeless(state: dict) -> dict:
    """Args:
        state: the state as the hub serves it.

    Returns:
        A copy whose settings hold None for the operator's place.
    """
    return {**state, "settings": {**state["settings"], **dict.fromkeys(PLACE)}}
