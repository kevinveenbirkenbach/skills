from __future__ import annotations

import datetime
import json
import time
from pathlib import Path

RATE_LIMITS = "rate-limits.json"
CI_RUNNERS = "ci-runners.json"
FIVE_HOUR_STOP = 80
WEEK_SECONDS = 7 * 86400
LANE_JOBS = 8
TOTAL_JOBS = 16


def read(path: Path) -> dict | None:
    """Returns:
        The JSON object in path, None when it is missing or holds no object.
    """
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def window(rates: dict, name: str) -> tuple[float, float] | None:
    """Returns:
        (used_percentage, resets_at) of the rate_limits window name as the
        status line JSON of Claude Code carries it; None when it is missing
        or not numbers.
    """
    one = rates.get(name)
    if not isinstance(one, dict):
        return None
    used, reset = one.get("used_percentage"), one.get("resets_at")
    numbers = all(isinstance(value, int | float) and not isinstance(value, bool) for value in (used, reset))
    return (float(used), float(reset)) if numbers else None


def until(reset: float) -> str:
    return datetime.datetime.fromtimestamp(reset, datetime.UTC).isoformat(timespec="seconds")


def usage_refusal(hub: Path, now: float) -> dict | None:
    """Args:
        hub: the hub folder holding RATE_LIMITS, the rate_limits object the
            hub captured from Claude Code's status line.
        now: the time in seconds.

    Returns:
        {rule: usage:no-data} without readable data for both windows,
        {rule: usage:five_hour, retry} while the 5-hour window is at or
        above FIVE_HOUR_STOP percent, {rule: usage:seven_day, retry} while
        the weekly pace would pass 100 percent before its reset (retry is
        the reset time); None when neither holds.
    """
    rates = read(hub / RATE_LIMITS) or {}
    five, week = window(rates, "five_hour"), window(rates, "seven_day")
    if five is None or week is None:
        return {"rule": "usage:no-data"}
    if five[0] >= FIVE_HOUR_STOP:
        return {"rule": "usage:five_hour", "retry": until(five[1])}
    elapsed = 1 - (week[1] - now) / WEEK_SECONDS
    if 0 < elapsed and week[0] / elapsed > 100:
        return {"rule": "usage:seven_day", "retry": until(week[1])}
    return None


def ci_refusal(hub: Path, jobs: int | None) -> dict | None:
    """Args:
        hub: the hub folder holding CI_RUNNERS, {running: n}, the runners the
            CI ledger counts as busy.
        jobs: the CI jobs the lane would start, None when not named.

    Returns:
        {rule: ci:no-jobs} without a job count, {rule: ci:no-data} without a
        readable runner count, {rule: ci:lane-cap} above LANE_JOBS jobs,
        {rule: ci:total-cap} when the running runners and these jobs pass
        TOTAL_JOBS; None otherwise.
    """
    if jobs is None:
        return {"rule": "ci:no-jobs"}
    running = (read(hub / CI_RUNNERS) or {}).get("running")
    if not isinstance(running, int) or isinstance(running, bool) or running < 0:
        return {"rule": "ci:no-data"}
    if jobs > LANE_JOBS:
        return {"rule": "ci:lane-cap"}
    return {"rule": "ci:total-cap"} if running + jobs > TOTAL_JOBS else None


def refusal(hub: Path, jobs: int | None) -> dict | None:
    """Returns:
        usage_refusal() else ci_refusal() for a lane of jobs CI jobs.
    """
    return usage_refusal(hub, time.time()) or ci_refusal(hub, jobs)
