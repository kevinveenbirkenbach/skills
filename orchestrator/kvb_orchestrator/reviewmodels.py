from __future__ import annotations

import re

from .errors import ToolError

KEYS = {"lines"}
LEGACY = {"queued", "harnesses"}
LINES = (1, 100_000)
HARNESS = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,79}")
DEFAULTS = {"lines": 400}


def review_setting(raw: object) -> dict:
    """Args:
        raw: {"lines"} of requirement 159: the size above which a push
            review is MEDIUM. The models of a review stand in the routing
            matrix (requirement 479); a "queued" list or a "harnesses" table
            saved before is dropped, so a file still holding one keeps every
            other setting.

    Returns:
        The section kvb-code-review's review_tiers.limit_of() reads from
        this file.
    """
    if not isinstance(raw, dict) or not KEYS <= set(raw) <= KEYS | LEGACY:
        raise ToolError("review must hold exactly lines")
    lines = raw["lines"]
    if isinstance(lines, bool) or not isinstance(lines, int) or not LINES[0] <= lines <= LINES[1]:
        raise ToolError(f"review.lines must be a whole number from {LINES[0]} to {LINES[1]}")
    return {"lines": lines}
