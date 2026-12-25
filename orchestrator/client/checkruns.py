"""Args:
    The checks of a pull request's head commit (requirement 395 decision
    5): the first SHOWN contexts of its statusCheckRollup in GitHub's order
    and the count of all its contexts by state, asked as fields of the PR
    fragment's head commit, so they cost no request of their own.

Returns:
    FIELDS, the fields the rollup adds; rollup(), the rollup's state;
    runs(), the commit's checks as the hub reads them.
"""

from __future__ import annotations

from collections import Counter

SHOWN = 12
FIELDS = (
    f"contexts(first: {SHOWN}) {{ checkRunCountsByState {{ state count }} statusContextCountsByState {{ state count }} "
    "nodes { __typename ... on CheckRun { status conclusion } ... on StatusContext { state } } }"
)
TEXT = 300
CHECK_RUN = "CheckRun"
COMPLETED = "COMPLETED"
PASSED = "SUCCESS"
FAILED = "FAILURE"
WAITING = "PENDING"
KNOWN = (PASSED, FAILED, WAITING)
STATES = {
    **dict.fromkeys(("SUCCESS", "NEUTRAL", "SKIPPED"), PASSED),
    **dict.fromkeys(("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE"), FAILED),
}
COUNTS = ("checkRunCountsByState", "statusContextCountsByState")


def rollup(commit: dict) -> str:
    """Returns:
        The state of the head commit's statusCheckRollup, "" without one.
    """
    found = commit.get("statusCheckRollup")
    state = found.get("state") if isinstance(found, dict) else None
    return state[:TEXT] if isinstance(state, str) else ""


def state_of(raw: object) -> str:
    """Returns:
        PASSED, FAILED or WAITING for a CheckRunState or StatusState of
        GitHub: a running, queued or unknown state waits.
    """
    return STATES[raw] if isinstance(raw, str) and raw in STATES else WAITING


def context_state(node: dict) -> str:
    """Returns:
        state_of() one listed context: a CheckRun's conclusion once it is
        COMPLETED with one, else its status; a StatusContext's state.
    """
    raw = node.get("state")
    if node.get("__typename") == CHECK_RUN:
        raw = node.get("conclusion") if node.get("status") == COMPLETED and node.get("conclusion") else node.get("status")
    return state_of(raw)


def counted(contexts: dict) -> Counter:
    """Returns:
        How many of the rollup's contexts hold each state of state_of(), from
        GitHub's counts by state of its check runs and of its status
        contexts; a malformed count is left out.
    """
    found: Counter = Counter()
    for name in COUNTS:
        rows = contexts.get(name)
        for row in rows if isinstance(rows, list) else []:
            count = row.get("count") if isinstance(row, dict) else None
            if isinstance(count, int) and not isinstance(count, bool) and count > 0:
                found[state_of(row.get("state"))] += count
    return found


def runs(commit: dict) -> dict:
    """Args:
        commit: the PR's head commit, its rollup asked with FIELDS.

    Returns:
        {first, counts}: first the state_of() of its first SHOWN contexts in
        GitHub's order, counts how many of all its contexts hold each state,
        never fewer than first lists; both empty without a rollup.
    """
    found = commit.get("statusCheckRollup")
    contexts = found.get("contexts") if isinstance(found, dict) else None
    if not isinstance(contexts, dict):
        return {"first": [], "counts": {}}
    listed = contexts.get("nodes") if isinstance(contexts.get("nodes"), list) else []
    first = [context_state(node) for node in listed if isinstance(node, dict)][:SHOWN]
    return {"first": first, "counts": dict(counted(contexts) | Counter(first))}
