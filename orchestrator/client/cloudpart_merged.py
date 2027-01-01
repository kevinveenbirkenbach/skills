"""Finds the packages whose commits reached the default branch (requirement 464)."""

from __future__ import annotations

import json
import re
import time
from typing import TYPE_CHECKING

import cloudlines
import cloudpart_full
from cloudpart_store import STORE

if TYPE_CHECKING:
    from cloudparts import Turn

FILE = "cloud-merged.json"
JOINED = "joined"
DAY = 86400
KEPT = 90 * DAY
MARK = 12


def trailer(topic: str, mark: str) -> re.Pattern[str]:
    """Returns:
        What the line writes into the commit when it joins a package; the
        start of its fingerprint stands in the group mark, None without one.
    """
    return re.compile(rf"^Package:[ \t]*{re.escape(topic)}(?:[ \t]+(?P<mark>{mark[:MARK]}[0-9a-f]*))?[ \t]*$", re.MULTILINE)


def stamp_of(moment: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(moment))


def brings(row: dict, named: re.Pattern[str], used: list[str], came: str) -> bool:
    """Args:
        row: a commit as GitHub tells it.
        named, used: as trailer() and commit_of() take them.
        came: when the package came.

    Returns:
        Whether the commit brought the package.
    """
    found = named.search(row["commit"]["message"])
    if found is None or found["mark"]:
        return found is not None
    return row["sha"] not in used and row["commit"]["committer"]["date"] >= came


def commit_of(package: dict, topic: str, used: list[str]) -> str:
    """Args:
        used: the commits that brought other packages.

    Returns:
        The newest commit of the default branch that names the package, ""
        for none. One that names the topic alone counts only when it is made
        after the package came and brought no other one.

    Raises:
        ValueError: GitHub gave no answer.
    """
    repository, came = package["repository"], package["at"]
    stamp = stamp_of(came - DAY)
    code, out, said = cloudpart_full.tools().gh(["api", f"repos/{repository}/commits?since={stamp}&per_page=100"], None)
    if code != 0:
        raise ValueError(f"GitHub gave no commits of {repository}: {' '.join(said.split())[:200]}")
    named = trailer(topic, package["fingerprint"])
    return next((row["sha"] for row in json.loads(out) if brings(row, named, used, stamp_of(came))), "")


def joined(packages: dict[str, dict], seen: dict[str, str]) -> dict[str, dict]:
    """Args:
        packages: the newest package of each topic.
        seen: the commits found already, by fingerprint.

    Returns:
        The packages their line joined and no commit names yet, by topic.
    """
    return {topic: package for topic, package in packages.items() if package["fingerprint"] not in seen and package["repository"] and cloudlines.standing(package) == JOINED}


def found_now(asked: dict[str, dict], state: dict, now: float) -> list[str]:
    """Args:
        asked: joined() packages, by topic.
        state: {merged, at}; a commit found is written into both.
        now: epoch seconds.

    Returns:
        Why a package's commit is not known, one line for each such topic.
    """
    errors = []
    for topic, package in asked.items():
        try:
            found = commit_of(package, topic, [*state["merged"].values()])
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append(f"{topic}: {error}")
            continue
        if found:
            state["merged"][package["fingerprint"]], state["at"][package["fingerprint"]] = found, now
    return errors


def run(turn: Turn) -> None:
    """Returns:
        Nothing; GitHub is asked only for a package its line joined, until its
        commit is there, and the merge of one that still lies here is not
        forgotten, as its file goes some days after it.
    """
    state = {"merged": {}, "at": {}, **turn.held(), "error": ""}
    store = turn.read(turn.out / STORE)
    packages = store["packages"] if isinstance(store, dict) and "packages" in store else {}
    errors = found_now(joined(packages, state["merged"]), state, turn.now)
    here = {package["fingerprint"] for package in packages.values()}
    state["at"] = {mark: at for mark, at in state["at"].items() if turn.now - at < KEPT or mark in here}
    state["merged"] = {mark: commit for mark, commit in state["merged"].items() if mark in state["at"]}
    turn.save({**state, "error": "; ".join(errors)})
