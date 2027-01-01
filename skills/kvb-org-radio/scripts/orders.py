"""Which mail belongs to an order the operator signed, and so arrives during the turn."""

from __future__ import annotations

import re
from collections.abc import Callable
from types import ModuleType

KEY = "order"
ID = re.compile(r"[0-9A-Za-z_-]{1,64}")
JUDGED = "ordered"
PURPOSE = "order"
EVERYONE = "*"
ASKED = 3
SECONDS = 1.5


def refused(order: str | None, to: list[str]) -> str | None:
    """Returns:
        Why a post does not take order as the id of a signed order.
    """
    if order is None:
        return None
    if not ID.fullmatch(order):
        return "--order takes the id of a message the operator signed, as in [kvb-orchestrator msg <id>]"
    return None if to else "--order goes with --to: an order belongs to named agents"


def asker(sessiondoor: ModuleType, name: str) -> Callable[[str], dict]:
    """Args:
        sessiondoor: kvb-org-organize's parts/sessiondoor.py.
        name: the name the asking session is bound to.

    Returns:
        What the hub answers for the id of an order, asked through the MCP
        proxy of this session; nothing without a proxy, an answer in time or
        a signed message of that id.
    """

    def ask(order: str) -> dict:
        door = sessiondoor.door()
        if door is None:
            return {}
        try:
            data = sessiondoor.checked(door, {"id": order, "text": "", "to": name, "purpose": PURPOSE}, SECONDS)
        except (OSError, ValueError):
            return {}
        result = data.get("result") if isinstance(data, dict) else None
        answer = result.get("structuredContent") if isinstance(result, dict) and not result.get("isError") else None
        return answer if isinstance(answer, dict) and answer.get("match") is True else {}

    return ask


def judged(state: dict) -> list[float]:
    marks = state.get(JUDGED)
    return [mark for mark in marks if isinstance(mark, float | int)] if isinstance(marks, list) else []


def named(row: dict) -> bool:
    return isinstance(row.get(KEY), str) and bool(ID.fullmatch(row[KEY]))


def unjudged(state: dict, rows: list[dict], room: int) -> list[dict]:
    """Returns:
        The first of rows with an order nobody asked about yet, ASKED and
        room at most; state notes them as judged and forgets those that wait
        no longer.
    """
    before = judged(state)
    fresh = [row for row in rows if named(row) and row["ts"] not in before][:min(ASKED, room)]
    if fresh:
        waiting = {row["ts"] for row in rows}
        state[JUDGED] = [mark for mark in (*before, *(row["ts"] for row in fresh)) if mark in waiting]
    return fresh


def concerns(to: object, people: list[object], alike: Callable[[object, list[object]], object]) -> bool:
    """Args:
        to: whom the operator signed the order for, None for no such order.
    """
    return to == EVERYONE or (to is not None and alike(to, people) is not None)


def urgent(state: dict, rows: list[dict], room: int, ask: Callable[[str], dict], mine: Callable[[object, dict], bool]) -> list[dict]:
    """Args:
        state: the session's radio-seen state; it keeps which rows were
            judged, so that each is asked about once.
        rows: the pending mail of the session.
        room: how many rows the delivery still has room for; one behind it
            stays unjudged.
        ask: asker().
        mine: whether an order signed for whom concerns() a row's sender or
            the session.

    Returns:
        The rows whose signed order is mine(), at most ASKED judged at a
        time.
    """
    fresh = unjudged(state, rows, room)
    signed = {order: ask(order).get("to") for order in dict.fromkeys(row[KEY] for row in fresh)}
    return [row for row in fresh if mine(signed[row[KEY]], row)]
