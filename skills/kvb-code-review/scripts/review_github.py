from __future__ import annotations

import json
import re
from pathlib import Path

import review_scope
import review_tiers

PINS = Path(__file__).resolve().parent / "review_github.json"
SILENCED = re.compile(r"\[(?:skip ci|ci skip|no ci|skip actions|actions skip)\]|^skip-checks:\s*true", re.IGNORECASE | re.MULTILINE)


def silent(repo: Path, commit: str) -> bool:
    """Returns:
        Whether the message of the commit tells GitHub to run nothing.
    """
    return SILENCED.search(review_scope.git(repo, "log", "-1", "--format=%B", "--end-of-options", commit)) is not None


def pins(url: str) -> dict[str, str]:
    """Returns:
        Path to blob of each workflow of the repository at url that somebody
        read and found to run Quality on every pull request; empty for any
        other place.
    """
    listed = json.loads(PINS.read_text(encoding="utf-8"))
    return {path: blob for place, held in listed.items() if place == review_scope.address(url) for path, blob in held.items()}


def pinned(repo: Path) -> dict[str, str]:
    """Returns:
        The pins() of the place HEAD's branch is pushed to.
    """
    name = review_scope.remote(repo)
    return pins(review_scope.git(repo, "remote", "get-url", "--push", name)) if name else {}


def skipped(repo: Path, scope: review_scope.Scope) -> bool:
    """Returns:
        Whether GitHub runs nothing for the change: a merge target, or a last
        commit that says so.
    """
    return scope.kind == review_scope.MERGE or (scope.head is not None and silent(repo, scope.head))


def quality_left(repo: Path, scope: review_scope.Scope, occasion: str) -> str | None:
    """Args:
        occasion: the review_tiers occasion of the review.

    Returns:
        The workflow that runs the quality check on the pull request of the
        change, so a push leaves that lens to GitHub: a pinned() one that the
        change and the default branch both hold as it was read. None for a
        merge, a release and a skipped() change, whose review runs the lens
        itself.
    """
    if occasion != review_tiers.PUSH or skipped(repo, scope):
        return None
    known, default = pinned(repo), review_scope.default_ref(repo)
    if not known or default is None:
        return None
    own = ["ls-files", "-s"] if scope.head is None else ["ls-tree", scope.head]
    for path, blob in known.items():
        held = [review_scope.git(repo, *words, "--", path).split() for words in (own, ["ls-tree", default])]
        if all(blob in found for found in held):
            return path
    return None


def left_aside(found: dict) -> list[str]:
    """Returns:
        One line per lens and per file this review does not look at, and why.
    """
    github = [f"left to GitHub: quality: {found['github']} checks every pull request"] if found["github"] else []
    names = {item["lens"].name for item in found["lenses"]}
    scan = [f"left to GitHub: security: {found['scan']} scans the pushed branch; take its answer with review_answer.py before the merge"] if found["scan"] and "security" not in names else []
    accepted = [f"accepted: {len(found['accepted'])} finding(s) the operator accepted; review.py findings names them"] if found["accepted"] else []
    skipped = [f"skipped: {item['lens'].name}: {item['skipped']}" for item in found["lenses"] if item["skipped"]]
    return [*skipped, *github, *scan, *accepted, *(f"left out: {path}: {reason}" for path, reason in sorted(found["left_out"].items()))]
