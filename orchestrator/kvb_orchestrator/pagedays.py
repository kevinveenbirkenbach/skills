from __future__ import annotations

from .errors import ToolError
from .fields import expect

DEFAULTS = {"days": 30}
RANGE = (1, 3650)


def pages_setting(raw: object) -> dict:
    """Args:
        raw: {"days"}: how many whole days the page and the diff of an
            answered card stay after the answer (477), within RANGE.
    """
    if not isinstance(raw, dict):
        raise ToolError("pages must be an object")
    expect(raw, tuple(DEFAULTS))
    low, high = RANGE
    days = raw["days"]
    if isinstance(days, bool) or not isinstance(days, int) or not low <= days <= high:
        raise ToolError(f"pages.days must be whole days from {low} to {high}")
    return {"days": days}
