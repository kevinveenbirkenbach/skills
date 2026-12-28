"""Calls the line that owns a topic, once per event (requirements 464 and 480)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import cloud_agents
from cloudpart_store import STORE

if TYPE_CHECKING:
    from cloudparts import Turn

LEDGER = "cloud-queue.json"
STARTING = "starting"
DAY = 86400
KEPT = 90 * DAY


def package_calls(topic: str, package: dict, told: dict[str, float]) -> tuple[list[str], str]:
    """Returns:
        (the keys of what is new, the text of the one call for all of it):
        a finished version and each question nobody was called for. The text
        repeats no word out of the package.
    """
    finished = f"package {topic} {package['order']} {package['version']}"
    asked = [key for digest in package["questions"] if (key := f"question {topic} {package['order']} {digest}") not in told]
    parts = []
    if package["finished"] and finished not in told:
        parts.append(f"The package of cloud agent {topic} is finished: version {package['version']}, state {package['state']}. It lies in {package['file']}")
        asked = [finished, *asked]
    questions = [key for key in asked if key != finished]
    if questions:
        parts.append(f"Cloud agent {topic} has {len(questions)} new questions in version {package['version']}. They lie in {Path(package['file']).with_suffix('.questions.md')}")
    return asked, " ".join(parts)


def task_call(row: dict) -> str:
    return f"The task {row['topic']} goes to the finished session {row['session']}. {row['why']} Its text lies in {row['folder']}/{row['topic']}.txt. Send it into that session now, word by word, if its sha256 is {row['sha256']}; with another one it is not the approved text: send nothing and tell the operator."


def held(turn: Turn, name: str, key: str) -> dict | list | None:
    """Returns:
        What the file name of the timer's directory holds under key.
    """
    found = turn.read(turn.out / name)
    return found.get(key) if isinstance(found, dict) else None


def due(turn: Turn, packages: dict[str, dict], told: dict[str, float]) -> list[tuple[str, list[str], str]]:
    """Returns:
        (topic, keys, text) of every call that is still to make.
    """
    calls = [(topic, *package_calls(topic, package, told)) for topic, package in packages.items()]
    tasks = [row for row in held(turn, LEDGER, "tasks") or [] if row["session"] and row["state"] == STARTING]
    calls += [(row["topic"], [key], task_call(row)) for row in tasks if (key := f"task {row['topic']} {row['started']}") not in told]
    return [call for call in calls if call[1]]


def told_before(turn: Turn, packages: dict[str, dict]) -> dict[str, float]:
    """Returns:
        When each call went out, by its key, without those of more than KEPT
        ago whose topic has no package. The first run calls nobody for a
        package older than a DAY: it was handed in long before.
    """
    before = turn.held()
    if "told" in before:
        return {key: at for key, at in before["told"].items() if turn.now - at < KEPT or key.split()[1] in packages}
    old = {topic: package for topic, package in packages.items() if turn.now - package["at"] > DAY}
    return {key: turn.now for topic, package in old.items() for key in package_calls(topic, package, {})[0]}


def called(turn: Turn, topic: str, text: str, agents: list[str]) -> str:
    """Args:
        agents: the names of the agents on this laptop.

    Returns:
        Why the line that owns topic was not called, "" once it was.
    """
    owners = {lane["topic"]: lane["owner"] for lane in turn.listed.get("lanes") or []}
    owner = owners[topic] if topic in owners else topic.split("-")[0]
    return cloud_agents.posted(turn.scripts.parents[1] / cloud_agents.RADIO, turn.council, f"cloud/{topic}", (cloud_agents.receiver(owner, agents), text))


def silenced(told: dict[str, float], topic: str, keys: list[str], now: float) -> bool:
    """Returns:
        Whether topic made cloud_agents.POSTS_A_DAY calls within a day, so
        that its questions are heard on the page alone; a finished package or
        a task may still call as often again.
    """
    calls = {at for key, at in told.items() if key.split()[1] == topic and now - at < DAY}
    asks = all(key.startswith("question ") for key in keys)
    return len(calls) >= cloud_agents.POSTS_A_DAY * (1 if asks else 2)


def run(turn: Turn) -> None:
    """Returns:
        Nothing; what was called for is written after each call, and one the
        radio refused goes out with the next run.
    """
    packages = held(turn, STORE, "packages") or {}
    told, errors = told_before(turn, packages), []
    agents = cloud_agents.names(turn.council, turn.read)
    for topic, keys, text in due(turn, packages, told):
        if silenced(told, topic, keys, turn.now):
            continue
        if error := called(turn, topic, text, agents):
            errors.append(f"{topic}: {error}")
            continue
        told |= dict.fromkeys(keys, turn.now)
        turn.save({"told": told, "error": ""})
    turn.save({"told": told, "error": "; ".join(errors)})
