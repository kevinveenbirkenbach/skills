from __future__ import annotations

from pathlib import Path

from .crons import outcome_of, queue_entries
from .github import GITHUB
from .livechecks import merged_pulls
from .needsyou import NEEDS_YOU
from .records import read_json
from .running import RUNNING
from .signed import client_module

pr_refs = client_module("pr_refs", {})

CHECKS_FILE = "checks.json"
VERSION = 1
CHECK_STALE = 900
ACTIVE = "active"


def open_checks(folder: Path, now: float) -> set[str]:
    """Args:
        folder: the kept directory client/github.py writes CHECKS_FILE into
            on the host; the hub only reads it.
        now: epoch seconds.

    Returns:
        The pr_refs.check_key() of each head whose check run was queued or
        in progress when the host asked within CHECK_STALE seconds; none
        while GitHub did not answer, so a card then runs by the hub's own
        jobs only.
    """
    data = read_json(folder / CHECKS_FILE)
    checks = data.get("checks") if isinstance(data, dict) and data.get("version") == VERSION else None
    if not isinstance(checks, dict):
        return set()
    return {key for key, found in checks.items() if isinstance(found, dict) and found.get("open") is True and isinstance(found.get("t"), int | float) and now - found["t"] < CHECK_STALE}


def branch_of(card: dict) -> tuple[str, str] | None:
    """Returns:
        ("owner/repo", branch) of a card whose repository lies below
        github.com/owner/repo and whose branch may go into a gh api path;
        None for any other card.
    """
    home, branch = pr_refs.home_of(card.get("repo")), card.get("branch")
    if home is None or not pr_refs.fetchable(*home) or not isinstance(branch, str) or not pr_refs.BASE.fullmatch(branch):
        return None
    return "/".join(home), branch


def check_keys(card: dict) -> set[str]:
    """Returns:
        The pr_refs.check_key() of the card's branch and of the head of
        each pull request it names (prdiffs.with_diffs()).
    """
    place = branch_of(card)
    keys = {pr_refs.check_key(place[0], f"heads/{place[1]}")} if place else set()
    return keys | {pr_refs.check_key(diff["slug"].rpartition("#")[0], diff["head"]) for diff in card.get("pr_diffs", []) if diff["head"]}


class CardWork:
    def queue_running(self) -> set[str]:
        """Returns:
            The register tasks a queue job runs under now.
        """
        return {entry["task"] for entry, _ in queue_entries(self.council, self.history.rows) if isinstance(entry.get("task"), str) and entry.get("status") == ACTIVE and outcome_of(entry) is None}

    def with_work(self, cards: list[dict], now: float) -> list[dict]:
        """Args:
            cards: the cards of prdiffs.with_diffs().
            now: epoch seconds.

        Returns:
            Each card with running (387): whether its own operator row runs,
            waiting for typed input included, a queue job holds under its
            task, or a check of its branch or pull request head is open;
            never for another card's or its agent's other work. One that
            merges carries merges, its merged_pulls().
        """
        tasks, checks = self.queue_running(), open_checks(self.kept / GITHUB, now)
        merging = {card["id"]: pulls for card in cards if (pulls := merged_pulls(card))}
        return [{**card, **({"merges": merging[card["id"]]} if card["id"] in merging else {}), "running": card.get("blocked_kind") in (RUNNING, NEEDS_YOU) or card.get("ref") in tasks or not checks.isdisjoint(check_keys(card))} for card in cards]

    def heads_wanted(self) -> dict:
        """Returns:
            {heads}: one {repo, branch} per branch of the open Match cards,
            at most pr_refs.WANTED_LIMIT, for the host GitHub client to ask
            for their check runs.
        """
        found = dict.fromkeys(place for place in map(branch_of, self.match_served(False)["cards"]) if place is not None)
        return {"heads": [{"repo": slug, "branch": branch} for slug, branch in found][: pr_refs.WANTED_LIMIT]}
