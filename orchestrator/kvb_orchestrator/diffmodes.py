from __future__ import annotations

from .errors import ToolError
from .fields import expect

KINDS = ("commit", "commit-tree", "review", "ask", "command")
MODES = ("new", "risk", "open", "folded", "files")
THRESHOLD = 400
THRESHOLD_RANGE = (1, 100000)
DEFAULTS = {**dict.fromkeys(KINDS, "new"), "threshold": THRESHOLD}


def diffs_setting(raw: object) -> dict:
    """Args:
        raw: settings.diffs as the page sends it, requirements 182 and 231.

    Returns:
        One mode of MODES per card kind of KINDS and the line threshold above
        which a diff starts folded; raises ToolError on an unknown kind, an
        unknown mode or a threshold outside THRESHOLD_RANGE.
    """
    if not isinstance(raw, dict):
        raise ToolError("diffs must be an object")
    try:
        expect(raw, tuple(DEFAULTS))
    except ToolError as error:
        raise ToolError(f"diffs: {error}") from None
    for kind in KINDS:
        if raw[kind] not in MODES:
            raise ToolError(f"diffs.{kind} must be one of {', '.join(MODES)}")
    low, high = THRESHOLD_RANGE
    threshold = raw["threshold"]
    if isinstance(threshold, bool) or not isinstance(threshold, int) or not low <= threshold <= high:
        raise ToolError(f"diffs.threshold must be whole lines from {low} to {high}")
    return {**{kind: raw[kind] for kind in KINDS}, "threshold": threshold}
