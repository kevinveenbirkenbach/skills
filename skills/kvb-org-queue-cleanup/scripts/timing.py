from __future__ import annotations

DEAD_SECONDS = 180
SPACING_SECONDS = 1800
ENDED = ("done", "stopped")


def busy(state: dict, now: float) -> bool:
    return "beat" in state and state["phase"] not in ENDED and now - state["beat"] <= DEAD_SECONDS


def earliest_delete(state: dict, now: float) -> float | None:
    """Args:
        state: the host state, as cleanup.py host_state() reads it.
        now: epoch seconds.

    Returns:
        When the running round deletes its dead jobs at the earliest: the
        end of the security window, which starts once the pan-pan window
        ends, so a round still in its pan-pan adds one more window; None
        while no round runs.
    """
    if not busy(state, now):
        return None
    return state["deadline"] + (state["window"] if state["phase"] == "need" else 0)


def next_request(state: dict, now: float) -> float | None:
    """Args:
        state: the host state.
        now: epoch seconds.

    Returns:
        The earliest time request is accepted: None while a round runs, else
        now or SPACING_SECONDS after the last round's end.
    """
    if busy(state, now):
        return None
    ended = state.get("end")
    return max(now, ended + SPACING_SECONDS) if isinstance(ended, (int, float)) else now


def status(state: dict, now: float) -> dict:
    """Returns:
        {"phase", "delete", "request"} as `cleanup.py status --json` prints it.
    """
    return {"phase": state.get("phase"), "delete": earliest_delete(state, now), "request": next_request(state, now)}
