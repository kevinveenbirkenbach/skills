from __future__ import annotations

import threading
from collections.abc import Callable

BIND_WAIT = 600
WAITERS_LIMIT = 32
ALIVE_EVERY = 5
SUPERSEDED = "a newer call asking to act as {0} took this call's place in the wait for the binding; nothing ran"
CROWDED = f"{WAITERS_LIMIT} newer calls wait for their bindings, so this one stopped waiting; nothing ran, call again once bound"
LEFT = "the caller hung up or cancelled while this call waited for its binding; nothing ran"


def unbound_waited(fingerprint: str, name: str) -> str:
    return (f"no binding signed within {BIND_WAIT // 60} minutes: session key {fingerprint} asks to act as {name}; "
            "the operator accepts its Bind card on Match or signs it under Agent sessions, then call again")


def condition_wait(condition: threading.Condition, seconds: float) -> None:
    condition.wait(seconds)


def enlist(desk: object, key: str, request: object, name: str, asked: str) -> dict:
    """Args:
        desk: the CallerDesk, whose lock the caller holds.
        key: the session key of the waiting call.
        request: its JSON-RPC id.
        name: the alike() form of the name the key asked for.
        asked: that name as the key wrote it.

    Returns:
        The ticket of the call, now last in desk.waiters: a waiting call of
        the same name, and past WAITERS_LIMIT the oldest ones, got their
        "gone" set first.
    """
    ticket = {"key": key, "request": request, "name": name, "gone": ""}
    for other in desk.waiters:
        if other["name"] == name and not other["gone"]:
            other["gone"] = SUPERSEDED.format(asked)
    waiting = [other for other in desk.waiters if not other["gone"]]
    for other in waiting[: max(0, len(waiting) + 1 - WAITERS_LIMIT)]:
        other["gone"] = CROWDED
    desk.waiters.append(ticket)
    desk.changed.notify_all()
    return ticket


def hold(desk: object, ticket: dict, deadline: float, alive: Callable[[], bool] | None) -> dict | None:
    """Args:
        desk: the CallerDesk, whose lock the caller holds.
        ticket: what enlist() returned.
        deadline: the epoch second the wait ends.
        alive: whether the caller still holds its connection; None for one
            that cannot hang up.

    Returns:
        The key's record as the wait last saw it, None when the key left the
        desk; the ticket leaves desk.waiters either way.
    """
    key = ticket["key"]
    try:
        while (record := desk.keys.get(key)) is not None and not record["agent"] and not ticket["gone"] and (left := deadline - desk.clock()) > 0:
            if alive is not None and not alive():
                ticket["gone"] = LEFT
                break
            desk.pause(desk.changed, left if alive is None else min(left, ALIVE_EVERY))
    finally:
        desk.waiters.remove(ticket)
        desk.changed.notify_all()
    return record


def verdict(record: dict | None, ticket: dict, alive: Callable[[], bool] | None, unbound: str) -> tuple[str, str]:
    """Args:
        unbound: unbound_waited() of the call, the reason when no binding came.

    Returns:
        (the bound name, "") when the wait ended in a binding the caller
        still waits for, else ("", why the call must not run).
    """
    if record is not None and record["agent"] and not ticket["gone"] and (alive is None or alive()):
        return record["agent"], ""
    return "", ticket["gone"] or (LEFT if record is not None and record["agent"] else unbound)


def cancel(desk: object, key: str, request: object) -> None:
    """Args:
        desk: the CallerDesk, whose lock the caller holds.
        key: the session key a signed notifications/cancelled came with.
        request: the id it cancels; only a waiting call of that key and id
            ends, as never run.
    """
    for ticket in desk.waiters:
        if ticket["key"] == key and ticket["request"] == request and not ticket["gone"]:
            ticket["gone"] = LEFT
    desk.changed.notify_all()
