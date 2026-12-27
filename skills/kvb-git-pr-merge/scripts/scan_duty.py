"""The scan a review on this host left to GitHub, still open at the merge (requirement 465)."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path
from types import ModuleType

import cloud_duty

HOME = "kevinveenbirkenbach/skills"
BOT, BOT_MAIL = "dependabot", "49699333+dependabot[bot]@users.noreply.github.com"
STORE = Path(__file__).resolve().parents[2] / "kvb-code-review" / "scripts" / "review_store.py"
LENS = "security"
BLOCKED, WAIVED = "blocked", "waived"


def store() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_merge_review_store", STORE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def stamp(tree: str) -> object:
    held = store()
    with held.opened() as connection:
        record = held.fetched(connection, "stamps", [tree]).get(tree)
    return None if record is None else record["value"]


def from_bot(pull: dict, commit: dict) -> bool:
    """Returns:
        Whether BOT opened the pull request and GitHub signed the commit for
        it: anybody who may write can push another one onto its branch.
    """
    signed, writer = commit.get("signature"), commit.get("author")
    if cloud_duty.author(pull) != BOT or not signed or not writer:
        return False
    return signed["isValid"] is True and signed["wasSignedByGitHub"] is True and writer["email"] == BOT_MAIL


def open_in(entry: object, bot: bool) -> str | None:
    """Args:
        entry: the stamp of the head commit's tree, None without one.
        bot: whether the commit is from_bot().

    Returns:
        Why the merge has to wait for the scan, None when it need not: it
        ran here, the operator waived a review that left none open, or
        nobody reviewed a commit of BOT.
    """
    if entry is None:
        return None if bot else "open nobody on this host reviewed this commit"
    if not isinstance(entry, dict):
        return "unread the stamp of this commit has another shape"
    if entry.get("verdict") == BLOCKED:
        return "blocked a finding of the review is confirmed"
    lenses = entry.get("lenses")
    ran = entry.get("verdict") == WAIVED or isinstance(lenses, dict) and lenses.get(LENS) is not None
    return None if ran and entry.get("scan") is not True else "open the answer of GitHub was not judged here: review_answer.py, review.py run --here, its findings, stamp"


def owed(repo: str, pull: dict) -> list[str]:
    """Returns:
        What open_in() says of the head commit, as one item of the merge
        gate; none for another repository.
    """
    if repo.lower() != HOME:
        return []
    try:
        told = [open_in(stamp(node["commit"]["tree"]["oid"]), from_bot(pull, node["commit"])) for node in pull["commits"]["nodes"]]
    except (sqlite3.Error, OSError) as error:
        return [f"scan unread the review store gives no stamp ({error}) -"]
    return [f"scan {reason} -" for reason in told if reason]
