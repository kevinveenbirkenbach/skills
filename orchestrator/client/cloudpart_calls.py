"""Calls the line that owns a topic, once per event (requirements 464 and 480)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import cloud_agents
import cloudlines
import cloudpart_merged
import cloudset
from cloudpart_store import STORE

if TYPE_CHECKING:
    from cloudparts import Turn

LEDGER = "cloud-queue.json"
STARTING = "starting"
DAY = 86400
KEPT = 90 * DAY
HOUR = 3600
SLOW = 6 * HOUR
KNOWN = ["package", "question", "red", "slow", "merged"]


def withheld(package: dict) -> bool:
    """Returns:
        Whether something in the package looks like a secret and the operator
        did not lift its hold yet.
    """
    return bool(package["held"]) and package["fingerprint"] not in cloudlines.released()


class Look(NamedTuple):
    """Args:
        now: epoch seconds of this run.
        merged: the commit that brought a package into the default branch, by
            its fingerprint.
        calls: the events the operator lets call the line of this package.
    """

    now: float
    merged: dict[str, str]
    calls: list[str]


def events(topic: str, package: dict, look: Look) -> dict[str, str]:
    """Returns:
        The words of each event of requirement 464 that this version stands
        in now, by its name.
    """
    now, merged, _ = look
    version, tests, found = package["version"], package["tests"], {}
    if package["finished"]:
        found["package"] = f"The package of cloud agent {topic} is finished: version {version}, state {package['state']}. It lies in {package['file']}"
    if tests and tests["failed"] > tests["failed_before"]:
        found["red"] = f"Cloud agent {topic} reports {tests['failed'] - tests['failed_before']} tests of version {version} that are red and were not before."
    if package["fingerprint"] in merged:
        found["merged"] = f"The package of cloud agent {topic}, version {version}, is in the default branch with commit {merged[package['fingerprint']]}. Nothing waits for its agent any more unless an approved task names its session."
    elif package["finished"] and now - package["at"] >= SLOW and not cloudlines.standing(package):
        found["slow"] = f"The finished package of cloud agent {topic}, version {version}, waits for its line since {int((now - package['at']) // HOUR)} hours. Read it and say how it stands with the tool cloud_package."
    return found


def package_calls(topic: str, package: dict, told: dict[str, float], look: Look) -> tuple[list[str], str]:
    """Returns:
        (the keys of what is new, the text of the one call for all of it):
        each event and each question nobody was called for. The text
        repeats no word out of the package. Nobody is called for one that is
        withheld() until the operator lifts it.
    """
    if withheld(package):
        return [], ""
    questions = [key for digest in package["questions"] if "question" in look.calls and (key := f"question {topic} {package['order']} {digest}") not in told]
    new = {key: words for name, words in events(topic, package, look).items() if name in look.calls and (key := f"{name} {topic} {package['order']} {package['version']}") not in told}
    parts = [*new.values()]
    if questions:
        parts.append(f"Cloud agent {topic} has {len(questions)} new questions in version {package['version']}. They lie in {Path(package['file']).with_suffix('.questions.md')}")
    return [*new, *questions], " ".join(parts)


def task_call(row: dict) -> str:
    return f"The task {row['topic']} goes to the finished session {row['session']}. {row['why']} Its text lies in {row['folder']}/{row['topic']}.txt. Send it into that session now, word by word, if its sha256 is {row['sha256']}; with another one it is not the approved text: send nothing and tell the operator."


def held(turn: Turn, name: str, key: str) -> dict | list | None:
    """Returns:
        What the file name of the timer's directory holds under key.
    """
    found = turn.read(turn.out / name)
    return found.get(key) if isinstance(found, dict) else None


def commits(turn: Turn) -> dict[str, str]:
    found = held(turn, cloudpart_merged.FILE, "merged")
    return found if isinstance(found, dict) else {}


def look_at(turn: Turn, topic: str, package: dict) -> Look:
    return Look(turn.now, commits(turn), cloudset.of(turn, package["repository"], topic)["calls"])


def due(turn: Turn, packages: dict[str, dict], told: dict[str, float]) -> list[tuple[str, list[str], str]]:
    """Returns:
        (topic, keys, text) of every call that is still to make.
    """
    calls = [(topic, *package_calls(topic, package, told, look_at(turn, topic, package))) for topic, package in packages.items()]
    tasks = [row for row in held(turn, LEDGER, "tasks") or [] if row["session"] and row["state"] == STARTING]
    calls += [(row["topic"], [key], task_call(row)) for row in tasks if (key := f"task {row['topic']} {row['started']}") not in told]
    return [call for call in calls if call[1]]


def told_before(turn: Turn, packages: dict[str, dict]) -> dict[str, float]:
    """Returns:
        When each call went out, by its key, without those of more than KEPT
        ago whose topic has no package. The first run, and the first that
        knows more events than the one before, calls nobody for a package
        older than a DAY: it was handed in long before.
    """
    before = {"told": {}, "events": [], **turn.held()}
    told = {key: at for key, at in before["told"].items() if turn.now - at < KEPT or key.split()[1] in packages}
    if before["events"] == KNOWN:
        return told
    old = {topic: package for topic, package in packages.items() if turn.now - package["at"] > DAY}
    return told | {key: turn.now for topic, package in old.items() for key in package_calls(topic, package, {}, look_at(turn, topic, package))[0]}


def called(turn: Turn, topic: str, text: str, here: tuple[list[str], str]) -> str:
    """Args:
        here: the names of the agents on this laptop, and who holds the chair.

    Returns:
        Why the line that owns topic was not called, "" once it was.
    """
    owners = {lane["topic"]: lane["owner"] for lane in turn.listed.get("lanes") or []}
    owner = owners[topic] if topic in owners else topic.split("-")[0]
    return cloud_agents.posted(turn.scripts.parents[1] / cloud_agents.RADIO, turn.council, f"cloud/{topic}", (cloud_agents.receiver(owner, *here), text))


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
    here = cloud_agents.present(turn.council, turn.read)
    for topic, keys, text in due(turn, packages, told):
        if silenced(told, topic, keys, turn.now):
            continue
        if error := called(turn, topic, text, here):
            errors.append(f"{topic}: {error}")
            continue
        told |= dict.fromkeys(keys, turn.now)
        turn.save({"told": told, "events": KNOWN, "error": ""})
    turn.save({"told": told, "events": KNOWN, "error": "; ".join(errors)})
