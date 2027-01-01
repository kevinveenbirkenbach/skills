from __future__ import annotations

import functools
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType

SMALL = "small"
MEDIUM = "medium"
FULL = "full"
TIERS = (SMALL, MEDIUM, FULL)
PUSH = "push"
MERGE = "merge"
RELEASE = "release"
OCCASIONS = (PUSH, MERGE, RELEASE)
EFFORT = {PUSH: "low", MERGE: "high", RELEASE: "max"}
EFFORTS = tuple(EFFORT.values())
TABLE = Path.home() / ".local" / "state" / "kvb-orchestrator" / "settings.json"
SECTION = "review"
RUNTIME = "claude-code"
DEFAULT_MODEL = "default"
FREE = "judgement"
CODE_REVIEW = "code-review"
SECURITY_REVIEW = "security-review"
RISKY = re.compile(
    r"(^|/)(hooks?/|\.github/workflows/)"
    r"|(^|/)\.claude/settings[^/]*\.json$"
    r"|(^|/)[^/]*(hook|permission|sandbox|signing|signed|approv|passkey|verifier|secret|keyring|credential)[^/]*$"
)
TAGS = ("--tags", "--follow-tags")
TAG = re.compile(r"refs/tags/.*|v\d+(\.\d+)+([-+.]\S*)?")
HEAD_REF = "refs/heads/"
LINES = 400
ROUTE = Path(__file__).resolve().parents[2] / "kvb-org-route" / "scripts" / "route.py"


def risky(paths: list[str]) -> bool:
    return any(RISKY.search(path) for path in paths)


def tier_of(lines: int, paths: list[str], occasion: str, limit: int, override: str | None) -> str:
    """Args:
        lines: added plus removed lines of the change.
        paths: the changed paths.
        occasion: PUSH, MERGE or RELEASE.
        limit: the line count above which a push review is MEDIUM.
        override: the operator's tier for this one review, or None.

    Returns:
        The override when given, else FULL for a merge or release, MEDIUM
        for more than limit lines or a risky path, else SMALL.
    """
    if override is not None:
        return override
    if occasion in (MERGE, RELEASE):
        return FULL
    return MEDIUM if lines > limit or risky(paths) else SMALL


def harness_lenses(tier: str, names: list[str], paths: list[str]) -> list[str]:
    if tier == FULL:
        return names
    if tier == MEDIUM:
        return [name for name in names if name == CODE_REVIEW or (name == SECURITY_REVIEW and risky(paths))]
    return []


def skeptic_roles(severity: str, tier: str, blocking: tuple[str, ...]) -> tuple[str, ...]:
    """Returns:
        The skeptic roles a finding needs: lens and blocker for a critical or
        high one, lens alone for any other in FULL, none below FULL.
    """
    if severity in blocking:
        return ("lens", "blocker")
    return ("lens",) if tier == FULL else ()


def limit_of(path: Path) -> int:
    """Args:
        path: the Orchestrator's settings.json, whose SECTION the hub's
            settings edit and a hand edit may change.

    Returns:
        The line count above which a push review is MEDIUM: that section's
        lines, LINES without a whole number above 0 there.
    """
    try:
        value = json.loads(path.read_text(encoding="utf-8"))[SECTION]["lines"]
    except (OSError, ValueError, KeyError, TypeError):
        return LINES
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else LINES


@functools.cache
def router() -> ModuleType:
    """Returns:
        The route.py of kvb-org-route, whose matrix is the one table of
        models (requirement 479).
    """
    spec = importlib.util.spec_from_file_location("kvb_review_route", ROUTE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def models(runtime: str) -> dict:
    """Args:
        runtime: the harness the review runs on.

    Returns:
        {"parts", "order"}: per part of a review its class of the routing
        matrix with the model route.py resolve names or the sentence why it
        has none, and the runtime's models from weakest to strongest.

    Raises:
        ValueError: the matrix or a file of the hub does not parse.
    """
    route = router()
    try:
        return {"parts": route.PARTS.review_parts(route, runtime), "order": route.PARTS.strength(route, runtime)}
    except LookupError as error:
        raise ValueError(str(error)) from error


def model(found: dict, part: str) -> str | None:
    """Args:
        found: models().
        part: a part of a review or a harness skill.

    Returns:
        The model it runs on: DEFAULT_MODEL, the harness's own, for a
        harness skill or where the matrix inherits, None where the matrix
        names none.
    """
    if part not in found["parts"]:
        return DEFAULT_MODEL
    picked = found["parts"][part]["model"]
    return DEFAULT_MODEL if picked == router().INHERIT else picked


def problem(found: dict, part: str) -> str | None:
    """Returns:
        Why the matrix names no model for part, None where it does.
    """
    return found["parts"].get(part, {}).get("problem")


def task_class(found: dict, part: str) -> str:
    """Returns:
        The class of the routing matrix part runs under, FREE for a harness
        skill, which has none of its own.
    """
    return found["parts"][part]["class"] if part in found["parts"] else FREE


def level(model_name: str | None, effort: str, tier: str) -> dict:
    return {"model": model_name, "effort": effort, "tier": tier}


def reaches(stored: dict | None, required: dict | None, order: list[str]) -> bool:
    """Args:
        stored: the level a record was made at; None for a record from before
            levels, which counts as a review at the lowest effort by any model.
        required: the level the review needs now; None for a script lens,
            whose result no model or effort changes.
        order: the order of models().

    Returns:
        Whether the record is as good as a new review: its effort at or above
        the required one and its model the same or ranked at or above it; a
        model outside the order only matches itself.
    """
    if required is None:
        return True
    if stored is None:
        return required["effort"] == EFFORTS[0]
    if stored.get("effort") not in EFFORTS or EFFORTS.index(stored["effort"]) < EFFORTS.index(required["effort"]):
        return False
    if stored.get("model") == required["model"]:
        return True
    return stored.get("model") in order and required["model"] in order and order.index(stored["model"]) >= order.index(required["model"])


def kept(record: dict | None, required: dict | None, order: list[str]) -> bool:
    """Returns:
        Whether the memory holds a record whose level reaches() the required
        one.
    """
    return record is not None and reaches(record["level"], required, order)


def destination(words: list[str], default: str | None) -> str:
    """Args:
        words: the shell words of a push command after `push`.
        default: the repository's default branch.

    Returns:
        RELEASE for a tag push, MERGE for a push to the default branch or to
        one a variable names, else PUSH.
    """
    refs = [word.rsplit(":", 1)[-1].lstrip("+") for word in words if not word.startswith("-")]
    if any(word in TAGS for word in words) or any(map(TAG.fullmatch, refs)):
        return RELEASE
    if any("$" in ref or (default and ref in (default, f"{HEAD_REF}{default}")) for ref in refs[1:]):
        return MERGE
    return PUSH


def asked(tiering: object, name: str, usual: str | None) -> str | None:
    """Returns:
        What the call says for name, usual when it says nothing.
    """
    given = getattr(tiering, name, None)
    return given if given else usual


def covers(entry: dict, occasion: str) -> bool:
    """Returns:
        Whether a stamp entry's tier and occasion suffice for a push on the
        occasion: FULL for MERGE and RELEASE, with RELEASE stamped for a
        release; an entry from before tiers counts as FULL for a PUSH.
    """
    tier = entry.get("tier", FULL)
    stamped = entry.get("occasion", PUSH)
    if occasion == RELEASE:
        return tier == FULL and stamped == RELEASE
    if occasion == MERGE:
        return tier == FULL and stamped in (MERGE, RELEASE)
    return tier in TIERS
