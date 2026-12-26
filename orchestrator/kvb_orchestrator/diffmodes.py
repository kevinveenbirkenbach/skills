from __future__ import annotations

from .errors import ToolError
from .fields import expect
from .signed import limits

KINDS = ("commit", "commit-tree", "review", "ask", "command")
MODES = ("new", "risk", "open", "folded", "files")
THRESHOLD = 400
THRESHOLD_RANGE = (1, 100000)
DEFAULTS = {**dict.fromkeys(KINDS, "new"), "threshold": THRESHOLD, "never": list(limits.NEVER_DIFF)}


def diffs_setting(raw: object) -> dict:
    """Args:
        raw: settings.diffs as the page sends it, requirements 182 and 231;
            one saved before the never-diff list existed takes
            limits.NEVER_DIFF as its never.

    Returns:
        One mode of MODES per card kind of KINDS, the line threshold above
        which a diff starts folded and the never-diff list (never, the
        globs of the files that ship without a patch, limits.never_listed());
        raises ToolError on an unknown kind, an unknown mode, a threshold
        outside THRESHOLD_RANGE or a never limits.never_problem() refuses.
    """
    if not isinstance(raw, dict):
        raise ToolError("diffs must be an object")
    raw = {"never": DEFAULTS["never"], **raw}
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
    problem = limits.never_problem(raw["never"])
    if problem is not None:
        raise ToolError(f"diffs.never: {problem}")
    return {**{kind: raw[kind] for kind in KINDS}, "threshold": threshold, "never": list(raw["never"])}
