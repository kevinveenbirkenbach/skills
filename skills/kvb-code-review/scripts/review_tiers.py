from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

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
CODE_REVIEW = "code-review"
SECURITY_REVIEW = "security-review"
RISKY = re.compile(
    r"(^|/)(hooks?/|\.github/workflows/)"
    r"|(^|/)\.claude/settings[^/]*\.json$"
    r"|(^|/)[^/]*(hook|permission|sandbox|signing|signed|approv|passkey|verifier|secret|keyring|credential)[^/]*$"
)
TAGS = ("--tags", "--follow-tags")
TAG_REF = "refs/tags/"
HEAD_REF = "refs/heads/"
DEFAULTS = {
    "lines": 400,
    "harnesses": {
        "claude-code": {
            "models": ["haiku", "sonnet", "opus"],
            "lenses": {
                SMALL: {"reviewer": "haiku", "skeptic": "opus", "blocker": "opus"},
                MEDIUM: {"standards": "opus", "legal": "haiku", "skeptic": "opus", "blocker": "opus"},
                FULL: {"standards": "opus", "legal": "haiku", "skeptic": "opus", "blocker": "opus"},
            },
        },
        "codex": {"models": [], "lenses": {}},
        "gemini-cli": {"models": [], "lenses": {}},
    },
}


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


def merged(base: dict, given: object) -> dict:
    if not isinstance(given, dict):
        return base
    out = dict(base)
    for key, value in given.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            out[key] = merged(base[key], value)
        elif isinstance(value, (str, int, list, dict)) and not isinstance(value, bool):
            out[key] = value
    return out


def table(path: Path = TABLE) -> dict:
    """Args:
        path: the Orchestrator's settings.json, whose SECTION the hub's
            settings edit and a hand edit may change.

    Returns:
        DEFAULTS with that section's values laid over them; a missing or
        unreadable file or section leaves the defaults.
    """
    try:
        given = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        given = None
    return merged(DEFAULTS, given.get(SECTION) if isinstance(given, dict) else None)


def limit_of(found: dict) -> int:
    value = found.get("lines")
    return value if isinstance(value, int) and value > 0 else DEFAULTS["lines"]


def model(found: dict, runtime: str, tier: str, lens: str) -> str:
    harness = found.get("harnesses", {}).get(runtime, {})
    picked = harness.get("lenses", {}).get(tier, {}).get(lens) if isinstance(harness, dict) else None
    return picked if isinstance(picked, str) and picked else DEFAULT_MODEL


def ranks(found: dict, runtime: str) -> list[str]:
    """Returns:
        The runtime's models from weakest to strongest, as its `models`
        list in the table names them; empty for a runtime without one.
    """
    harness = found.get("harnesses", {}).get(runtime, {})
    listed = harness.get("models") if isinstance(harness, dict) else None
    return [name for name in listed if isinstance(name, str)] if isinstance(listed, list) else []


def level(model_name: str, effort: str, tier: str) -> dict:
    return {"model": model_name, "effort": effort, "tier": tier}


def reaches(stored: dict | None, required: dict | None, order: list[str]) -> bool:
    """Args:
        stored: the level a record was made at; None for a record from before
            levels, which counts as a review at the lowest effort by any model.
        required: the level the review needs now; None for a script lens,
            whose result no model or effort changes.
        order: ranks() of the runtime.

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


def destination(words: list[str], default: str | None) -> str:
    """Args:
        words: the shell words of a push command after `push`.
        default: the repository's default branch.

    Returns:
        RELEASE for a tag push, MERGE for a push to the default branch, else
        PUSH.
    """
    refs = [word.rsplit(":", 1)[-1] for word in words if not word.startswith("-")]
    if any(word in TAGS for word in words) or any(ref.startswith(TAG_REF) for ref in refs):
        return RELEASE
    if default and any(ref in (default, f"{HEAD_REF}{default}") for ref in refs[1:]):
        return MERGE
    return PUSH


def asked(tiering: object, name: str, usual: str | None) -> str | None:
    """Returns:
        What the call says for name, usual when it says nothing.
    """
    given = getattr(tiering, name, None)
    return given if given else usual


def after_push(words: list[str]) -> list[str]:
    """Returns:
        The words after push, --flag=value as two of them; [] without push.
    """
    rest = words[words.index("push") + 1:] if "push" in words else []
    return [part for word in rest for part in (word.split("=", 1) if word.startswith("--") else [word])]


def occasion_of(command: str, branch: str | None, default: str | None) -> str:
    """Args:
        command: the push row's --command, empty for a `--check pushed:` row.
        branch: the checked out branch of the row's --dir.
        default: that repository's default branch.

    Returns:
        The occasion the push needs a review for: the destination of an
        explicit `git push`, else MERGE when the checked out branch is the
        default branch, else PUSH.
    """
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    rest = after_push(words)
    if any(word in TAGS for word in rest) or len([word for word in rest if not word.startswith("-")]) > 1:
        return destination(rest, default)
    return MERGE if branch and branch == default else PUSH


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
