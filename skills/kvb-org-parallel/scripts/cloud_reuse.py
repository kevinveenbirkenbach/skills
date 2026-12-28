"""Which finished session knows a new task best, by repository, files and topic (requirement 480)."""

from __future__ import annotations

import re
from pathlib import Path

import cloudlanes

DONE = frozenset({"done", "handed over", "merged", "closed"})
FILE = re.compile(r"(?<![\w/.-])(?:[\w.-]+/)+[\w-]+\.[a-z0-9]{1,8}(?![\w/])")
NAMED = 3


def words_of(topic: str) -> set[str]:
    """Returns:
        The words of a topic without the first, which names its line.
    """
    return {word for word in re.split(r"[._-]", topic)[1:] if not word.isdigit()}


def files_in(text: str) -> set[str]:
    return set(FILE.findall(text))


def ended_in(listed: dict, packages: dict) -> set[str]:
    """Returns:
        The topics that ended: by their state, their end or their last package.
    """
    states = {agent["topic"] for agent in listed["lanes"] if agent["state"] in DONE}
    return states | set(listed["over"]) | {topic for topic, package in packages.items() if package["finished"]}


def files_of(topic: str, packages: dict) -> set[str]:
    return set(packages[topic]["paths"]) if topic in packages else set()


def finished_sessions(rounds: list[Path], listed: dict, packages: dict) -> list[dict]:
    """Args:
        rounds: the folders of every round, whose start logs name the sessions.
        listed: the list of the host's timer.
        packages: the newest package of each topic.

    Returns:
        [{topic, repository, session, start, files}] of every session that
        ended, the one that started last at the end.
    """
    ended = ended_in(listed, packages)
    lanes = [lane for lane in map(cloudlanes.lane_of, cloudlanes.briefs_in(rounds)) if lane["url"] and lane["topic"] in ended]
    lanes.sort(key=lambda lane: (lane["start"] is not None, lane["start"]))
    return [{"topic": lane["topic"], "repository": lane["repository"], "session": lane["url"], "files": files_of(lane["topic"], packages)} for lane in lanes]


def nearness(topic: str, files: set[str], session: dict) -> tuple[int, int, int]:
    """Returns:
        (shared files, shared folders, shared words of the topic).
    """
    folders = {str(Path(file).parent) for file in files} & {str(Path(file).parent) for file in session["files"]}
    return len(files & session["files"]), len(folders), len(words_of(topic) & words_of(session["topic"]))


def reason_for(topic: str, files: set[str], session: dict) -> str:
    shared, words = sorted(files & session["files"]), sorted(words_of(topic) & words_of(session["topic"]))
    if shared:
        return f"The session of {session['topic']} worked in {session['repository']} on {', '.join(shared[:NAMED])}."
    if words:
        return f"The session of {session['topic']} worked in {session['repository']} on the same topic: {', '.join(words)}."
    return f"The session of {session['topic']} worked in {session['repository']} in the same folders."


def nearest(lane: dict, files: set[str], sessions: list[dict]) -> tuple[str, str]:
    """Args:
        lane: a lane of a round.
        files: the files its brief names.

    Returns:
        (address of the finished session that knows the task best, of equal
        ones the last, "" for a new one; the reason in one sentence).
    """
    topic, repository = lane["topic"], lane["repository"]
    fits = [session for session in sessions if session["repository"].lower() == repository.lower() and any(nearness(topic, files, session))]
    if not fits:
        return "", f"No finished session of {repository} shares a file, a folder or a word of the topic."
    best = max(reversed(fits), key=lambda session: nearness(topic, files, session))
    return best["session"], reason_for(topic, files, best)
