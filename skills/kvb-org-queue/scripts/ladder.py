"""Returns:
    STEPS: the twelve steps deciding which queued job starts next, in the
        order they take effect (requirement 335), each with its MEANINGS line.
    LOCKED / SOFT: the steps that never move and the ones the operator
        reorders and switches.
    soft: priority_ladder of a config, None while it is today's order.
    parsed / text: the `config set priority_ladder` value and back.
    deciding: the step that put each job of an order where it stands.
"""

from __future__ import annotations

import re

KEY = "priority_ladder"
GUARDS, START_NOW, BARRIER, JUMP, MOVE, HOTFIX, PROFILE, RANK, AGENT, ORDER, LINE, BACKFILL = (
    "guards", "start_now", "barrier", "jump", "move", "hotfix", "profile", "rank", "agent", "order", "line", "backfill")
STEPS = (GUARDS, START_NOW, BARRIER, JUMP, MOVE, HOTFIX, PROFILE, RANK, AGENT, ORDER, LINE, BACKFILL)
LOCKED = (GUARDS, START_NOW, BARRIER, LINE, BACKFILL)
SOFT = (JUMP, MOVE, HOTFIX, PROFILE, RANK, AGENT, ORDER)
MEANINGS = {
    GUARDS: "Safety guards: live load guard, memory stage, disk floor, radio silence, temperature cap.",
    START_NOW: "Start now: the operator's override.",
    BARRIER: "Barrier: nothing behind it starts first.",
    JUMP: "Jump: pinned ahead of every waiting job.",
    MOVE: "Move: pinned right before another job.",
    HOTFIX: "Hotfix: 🚑 jobs first.",
    PROFILE: "Profile: jobs whose profile leads.",
    RANK: "Operator rank: the manual order.",
    AGENT: "Agent order: the agents' order.",
    ORDER: "Order rule: FIFO, LIFO, shortest, fair, WSJF, smallest RAM.",
    LINE: "Line: FIFO within one worktree and task.",
    BACKFILL: "Backfill and drain: free room is filled, a blocked head drains.",
}
OFF = ":off"
VALUE = re.compile(r"[a-z_]{1,16}(?::off)?(?:,[a-z_]{1,16}(?::off)?){0,15}")


def default() -> list[dict]:
    return [{"step": step, "on": True} for step in SOFT]


def problem(raw: object) -> str | None:
    """Returns:
        Why raw is no list of {step, on} holding every SOFT step once and no
        locked or unknown step, on a bool; None when it is one or unset.
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or not all(isinstance(s, dict) and set(s) == {"step", "on"} and isinstance(s["on"], bool) for s in raw):
        return f"{KEY} is no list of {{step, on}}"
    steps = [s["step"] for s in raw]
    locked = [s for s in steps if s in LOCKED]
    if locked:
        return f"{KEY} names the locked step {locked[0]}; only {', '.join(SOFT)} move"
    unknown = [s for s in steps if s not in SOFT]
    if unknown:
        return f"{KEY} names the unknown step {unknown[0]!r}; one of {', '.join(SOFT)}"
    if len(set(steps)) != len(steps) or set(steps) != set(SOFT):
        return f"{KEY} lists each of {', '.join(SOFT)} exactly once"
    return None


def soft(cfg: dict) -> list[dict] | None:
    """Returns:
        priority_ladder of cfg, None while it is unset or today's order
        (default()), so the plain order runs unchanged.
    """
    held = cfg.get(KEY)
    return None if held is None or held == default() else held


def stored(cfg: dict) -> list[dict]:
    return soft(cfg) or default()


def parsed(text: str) -> list[dict] | str:
    """Returns:
        The ladder a `config set priority_ladder` value names, the soft
        steps comma-separated in their order, `<step>:off` for a switched-off
        one; problem()'s reason (or the syntax) when it names none.
    """
    if not VALUE.fullmatch(text):
        return f"{KEY} is the steps {','.join(SOFT)} in their order, comma-separated, `<step>{OFF}` for one switched off"
    ladder = [{"step": part.removesuffix(OFF), "on": not part.endswith(OFF)} for part in text.split(",")]
    return problem(ladder) or ladder


def text(ladder: list[dict]) -> str:
    return ",".join(s["step"] + ("" if s["on"] else OFF) for s in ladder)


def shown(cfg: dict) -> list[dict]:
    """Returns:
        All twelve STEPS in effect order, the soft ones in the config's
        order, each {step, on, locked, meaning}.
    """
    order = {s["step"]: s["on"] for s in stored(cfg)}
    soft_steps = iter(order)
    rows = []
    for step in STEPS:
        name = step if step in LOCKED else next(soft_steps)
        rows.append({"step": name, "on": True if name in LOCKED else order[name], "locked": name in LOCKED, "meaning": MEANINGS[name]})
    return rows


def deciding(order: list[dict], parts: dict[str, dict[str, tuple]], on: list[str]) -> dict[str, str]:
    """Args:
        order: the waiting entries in grant order.
        parts: {entry id: {soft step: its sort part}} of each entry.
        on: the soft steps switched on, in ladder order.

    Returns:
        {entry id: the step that put it where it stands}: the first step of
        on whose part differs from the entry's neighbour (the one before it,
        for the head the one after it); MOVE for a moved entry; LINE when
        no part differs but its line placed it; ORDER for a lone entry.
    """
    found = {}
    for at, entry in enumerate(order):
        if MOVE in on and entry.get("moved"):
            found[entry["id"]] = MOVE
            continue
        other = order[at - 1] if at else order[at + 1] if at + 1 < len(order) else None
        if other is None:
            found[entry["id"]] = ORDER
            continue
        mine, theirs = parts[entry["id"]], parts[other["id"]]
        step = next((s for s in on if s != MOVE and mine.get(s) != theirs.get(s)), None)
        ahead = (mine.get(step) or ()) < (theirs.get(step) or ()) if step else False
        found[entry["id"]] = step if step and (at == 0) == ahead else LINE if step else ORDER
    return found
