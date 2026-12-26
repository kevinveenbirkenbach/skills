from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .records import read_json
from .seen import hunk_hashes
from .signed import client_module

pr_refs = client_module("pr_refs", {})

DIFFS_FILE = "diffs.json"
VERSION = 1
STATUSES = ("A", "M", "D", "R")
PATH_LIMIT = 1024
ERROR_TEXT = 240
GITHUB_URL = "https://github.com/"


def counted(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def diff_file(raw: object) -> dict | None:
    """Returns:
        A stored diff file {path, status, additions, deletions, patch,
        capped, url} the host client wrote, checked; None when malformed.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("path"), str) or not 0 < len(raw["path"]) <= PATH_LIMIT or raw.get("status") not in STATUSES:
        return None
    if not counted(raw.get("additions")) or not counted(raw.get("deletions")) or not isinstance(raw.get("patch"), str) or not isinstance(raw.get("capped"), bool):
        return None
    url = raw.get("url")
    if not isinstance(url, str) or not url.startswith(GITHUB_URL):
        return None
    return {key: raw[key] for key in ("path", "status", "additions", "deletions", "patch", "capped", "url")}


def stored(folder: Path) -> dict:
    """Args:
        folder: the kept directory client/github.py writes github.json and
            DIFFS_FILE into on the host; the hub only reads it.

    Returns:
        {heads, diffs, errors, issues} of DIFFS_FILE, each {} while it is
        missing, unreadable or of another version.
    """
    data = read_json(folder / DIFFS_FILE)
    data = data if isinstance(data, dict) and data.get("version") == VERSION else {}
    return {name: data[name] if isinstance(data.get(name), dict) else {} for name in ("heads", "diffs", "errors", "issues")}


def card_refs(card: dict) -> list[tuple[dict, str]]:
    """Returns:
        (ref, pin) of every pull request an agent card names
        (pr_refs.refs() of its command and reason), pin the head its
        gh pr merge call pins, "" for none; none for a GitHub card.
    """
    if card.get("github"):
        return []
    pins = pr_refs.pinned(card.get("command"), card.get("directory"))
    found = pr_refs.refs([card.get("command"), card.get("reason")], card.get("directory"))
    return [(ref, pins.get(pr_refs.pr_key(ref["owner"], ref["repo"], ref["number"]), "")) for ref in found]


def wanted(cards: list[dict]) -> dict:
    """Returns:
        {refs}: one {repo, number, sha} per pull request and pin the cards
        name, sha "" to follow the PR's head, at most
        pr_refs.WANTED_LIMIT; a part GitHub cannot hold is left out.
    """
    seen: set[tuple[str, str]] = set()
    refs = []
    for ref, pin in (pair for card in cards for pair in card_refs(card)):
        key = (pr_refs.pr_key(ref["owner"], ref["repo"], ref["number"]), pin)
        if key not in seen and pr_refs.fetchable(ref["owner"], ref["repo"]) and len(refs) < pr_refs.WANTED_LIMIT:
            seen.add(key)
            refs.append({"repo": f"{ref['owner']}/{ref['repo']}", "number": int(ref["number"]), "sha": pin})
    return {"refs": refs}


def text(value: object) -> str:
    return value[:ERROR_TEXT] if isinstance(value, str) else ""


def pr_diff(ref: dict, pin: str, data: dict, budget: int) -> tuple[dict, int]:
    """Args:
        ref: a pr_refs.refs() entry of the card.
        pin: the head its gh pr merge call pins, "" for none.
        data: stored().
        budget: the patch lines the card still shows.

    Returns:
        ({slug, url, pinned, base, head, moved, state, error, files}, used):
        state ready with the stored diff of base...pin, or of the PR's
        head without a pin, capped by pr_refs.cap() to budget, each file
        with its key "slug/path", its name in pr_hunks apart from the other
        PRs' files (with_diffs()); error with
        the stored gh error while no diff is stored; loading while neither
        is. moved is whether the PR's head is no longer the pinned one.
    """
    pr = pr_refs.pr_key(ref["owner"], ref["repo"], ref["number"])
    head = data["heads"].get(pr)
    head = head if isinstance(head, dict) and isinstance(head.get("base"), str) and isinstance(head.get("sha"), str) else {"base": "", "sha": ""}
    target = pin or head["sha"]
    stored_diff = data["diffs"].get(pr_refs.diff_key(ref["owner"], ref["repo"], head["base"], target)) if head["base"] and target else None
    raw = stored_diff.get("files") if isinstance(stored_diff, dict) else None
    error = data["errors"].get(pr)
    entry = {"slug": ref["slug"], "url": ref["url"], "pinned": pin, "base": text(head["base"]), "head": text(head["sha"]), "moved": bool(pin and head["sha"] and not head["sha"].startswith(pin)), "error": "", "files": []}
    if isinstance(raw, list):
        files, used = pr_refs.cap([file for file in map(diff_file, raw) if file is not None], budget)
        return {**entry, "state": "ready", "files": [{**file, "key": f"{ref['slug']}/{file['path']}"} for file in files]}, used
    if isinstance(error, dict) and text(error.get("error")):
        return {**entry, "state": "error", "error": text(error["error"])}, 0
    return {**entry, "state": "loading"}, 0


def pr_hunks(diffs: list[dict]) -> dict[str, list[str]]:
    """Args:
        diffs: the pr_diff() entries of one card.

    Returns:
        Per file key (pr_diff()) the hunk_hashes() of the file over its path
        in the pull request; a file without a hunk (capped, or sent without
        a patch) gets unshown_hash() alone.
    """
    return {file["key"]: hunk_hashes(file["path"], file["patch"]) or [unshown_hash(diff, file)] for diff in diffs for file in diff["files"]}


def unshown_hash(diff: dict, file: dict) -> str:
    """Args:
        diff: a ready pr_diff() entry.
        file: one of its files the card cannot show.

    Returns:
        The sha256 hex over the PR's slug, the file's path and the head its
        diff shows (the pin, else the PR's head).
    """
    return hashlib.sha256(json.dumps([diff["slug"], file["path"], diff["pinned"] or diff["head"]]).encode("utf-8")).hexdigest()


def with_diffs(cards: list[dict], folder: Path) -> list[dict]:
    """Returns:
        The cards, each agent card that names a pull request with pr_diffs,
        one pr_diff() per reference in order, all sharing
        pr_refs.CARD_LINES patch lines, without the references the host
        found to be plain issues, and pr_hunks, the pr_hunks() of their
        files, apart from hunks, which keeps the card's own files alone; the
        other cards unchanged.
    """
    data = stored(folder)
    shown = []
    for card in cards:
        found = [(ref, pin) for ref, pin in card_refs(card) if pr_refs.pr_key(ref["owner"], ref["repo"], ref["number"]) not in data["issues"]]
        budget = pr_refs.CARD_LINES
        diffs = []
        for ref, pin in found:
            diff, used = pr_diff(ref, pin, data, budget)
            budget -= used
            diffs.append(diff)
        shown.append({**card, "pr_diffs": diffs, "pr_hunks": pr_hunks(diffs)} if diffs else card)
    return shown
