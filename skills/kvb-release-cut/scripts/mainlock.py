"""
Returns:
    repository: the owner/name a remote has on github.com.
    closed: what keeps a commit pushed directly out of a branch there.
"""

import json
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

GITHUB = re.compile(
    r"(?:(?:https|ssh|git)://(?:[^@/]+@)?(?:ssh\.)?github\.com(?::\d+)?/|(?:[^@/:]+@)?github\.com:)"
    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?",
    re.IGNORECASE,
)
HARMLESS = frozenset({"creation", "deletion", "non_fast_forward"})
REASON_CHARS = 200


class Unanswered(Exception):
    pass


def repository(url: str) -> str | None:
    """
    Args:
        url: The URL of a remote.

    Returns:
        The owner/name it has on github.com, None for any other address.
    """
    found = GITHUB.fullmatch(url)
    return found.group(1) if found else None


def answer(gh: Path, path: str, seconds: int) -> dict | list:
    """
    Args:
        gh: The absolute GitHub CLI.
        path: A path of the REST API that only reads.
        seconds: How long it may take.

    Returns:
        The JSON GitHub answers; anything else is Unanswered.
    """
    try:
        done = subprocess.run([str(gh), "api", "--hostname", "github.com", path], cwd="/", capture_output=True, text=True, check=False, timeout=seconds)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unanswered(f"{path}: {error}") from None
    if done.returncode != 0:
        raise Unanswered(f"{path}: gh ended with {done.returncode} {done.stderr.strip()[:REASON_CHARS]}")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise Unanswered(f"{path}: gh printed no JSON") from None


def closed(gh: Path, slug: str, branch: str, seconds: int) -> str | None:
    """
    Args:
        gh: The absolute GitHub CLI.
        slug: owner/name on github.com.
        branch: The branch a release would push.
        seconds: How long each question may take.

    Returns:
        What keeps a direct push out: the protection of the branch, or the
        rules of a ruleset beyond HARMLESS. None once GitHub names neither.
        An answer of another shape is Unanswered, never open.
    """
    name = quote(branch, safe="")
    row = answer(gh, f"repos/{slug}/branches/{name}", seconds)
    protected = row.get("protected") if isinstance(row, dict) else None
    if not isinstance(protected, bool):
        raise Unanswered(f"{slug} does not say whether {branch} is protected")
    rules = answer(gh, f"repos/{slug}/rules/branches/{name}?per_page=100", seconds)
    if not isinstance(rules, list) or not all(isinstance(rule, dict) and isinstance(rule.get("type"), str) for rule in rules):
        raise Unanswered(f"{slug} does not list the rules of {branch}")
    held = sorted({rule["type"] for rule in rules} - HARMLESS)
    if held:
        return f"{slug} holds {branch} by {', '.join(held)}"
    return f"{slug} protects {branch}" if protected else None
