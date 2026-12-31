"""What briefs and packages name already, and which packages need a second reader (requirement 497)."""

from __future__ import annotations

import json
import math
import re
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import cloudpart_store
import cloudunpack

BRIEFS = "rows/cloud-*/*.txt"
OVER = frozenset({"merged", "closed", "failed", "broken", "wrong user"})
FINISHED = ("ready", "proposal")
PASSED = "passed"
PULL = "PULL_REQUEST.md"
TEXT_BYTES = 1 << 20
TITLE = 200
REPOSITORY = r"[\w.-]+/[\w.-]+"
LINK = re.compile(rf"github\.com/({REPOSITORY})/issues/([0-9]+)")
REFERENCE = re.compile(rf"(?<![\w/.&-])({REPOSITORY})?#([0-9]+)\b")
CLOSES = re.compile(rf"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?[ \t]+(?:https://github\.com/)?({REPOSITORY})?(?:#|/issues/)([0-9]+)\b", re.IGNORECASE)
DOCUMENT = re.compile(r"docs/requirements/([0-9]+)")
ORDERED = re.compile(r"^Requirement:(.*)$", re.MULTILINE)
NUMBER = re.compile(r"\b[0-9]{1,5}\b")


class Agents(NamedTuple):
    """Args:
        lanes: the list of cloud agents, by topic.
        over: the end of each agent that left the list, by topic.
    """

    lanes: dict[str, dict]
    over: dict[str, float]


class Brief(NamedTuple):
    topic: str
    repository: str
    text: str


class Work(NamedTuple):
    """Args:
        lanes: the list of cloud agents, by topic.
        packages: the newest package of each topic of the store.
        briefs: briefs_in() the council root.
    """

    lanes: dict[str, dict]
    packages: dict[str, dict]
    briefs: list[Brief]


def at_work(lane: dict) -> bool:
    return lane.get("state") not in OVER


def stamp_in(stamps: dict, name: str) -> float:
    """Returns:
        The epoch kept under a name, 0 for one nobody has reached.
    """
    held = stamps.get(name)
    return 0 if held is None else held


def done_with(written: list[float], lane: dict | None, over: float) -> float:
    """Args:
        written: the epochs of every brief of one topic.
        lane: its agent on the list, None without one.
        over: the end of its agent that left the list, 0 without one.

    Returns:
        The epoch up to which its briefs are through: the end of its last
        agent, or the start of one that never ended. An agent at work has
        the newest brief from before its start; those before that one are
        through, those after its start wait for the next.
    """
    if lane is None:
        return over
    start = stamp_in(lane, "start")
    if at_work(lane):
        return max([date for date in written if date <= start][:-1], default=0)
    return max(start, stamp_in(lane, "ended")) or math.inf


def text_in(value: object, name: str) -> str:
    found = value.get(name) if isinstance(value, dict) else None
    return found if isinstance(found, str) else ""


def files_in(council: Path) -> list[tuple[float, Path]]:
    """Returns:
        (epoch it was written, file) of each brief below the council root,
        the oldest first; none that is a link or longer than TEXT_BYTES.
    """
    return sorted((file.stat().st_mtime, file) for file in council.glob(BRIEFS) if not file.is_symlink() and file.stat().st_size <= TEXT_BYTES)


def briefs_in(council: Path, agents: Agents, read: Callable[[Path], object]) -> list[Brief]:
    """Args:
        read: reads a JSON file, None for a missing or broken one.

    Returns:
        Each brief below the council root that nobody is done_with(), the
        oldest first; its repository stands in the order beside it or on
        the list, "" where neither names one.
    """
    dated = files_in(council)
    ends = {topic: done_with([date for date, file in dated if file.stem == topic], agents.lanes.get(topic), stamp_in(agents.over, topic)) for topic in {file.stem for _, file in dated}}
    return [
        Brief(file.stem, text_in(read(file.with_suffix(".json")), "repository") or text_in(agents.lanes.get(file.stem), "repository"), file.read_text(encoding="utf-8", errors="replace"))
        for date, file in dated if date > ends[file.stem]
    ]


def home_of(topic: str, work: Work) -> str:
    """Returns:
        The repository the agent of a topic works in, "" while neither the
        list nor its order names one.
    """
    named = [text_in(work.lanes.get(topic), "repository"), *(brief.repository for brief in work.briefs if brief.topic == topic)]
    return next(filter(None, named), "")


def issue(repository: str, number: str) -> tuple[str, str, int]:
    return "issue", repository.lower(), int(number)


def document(repository: str, number: str) -> tuple[str, str, int]:
    return "document", repository.lower(), int(number)


def named_in(repository: str, text: str) -> set[tuple[str, str, int]]:
    """Args:
        repository: the one a brief works in: a number without a repository
            is one of it.
        text: a brief.

    Returns:
        The issues it names by link or by #number, and the documents it names
        by path or by number in its Requirement: line.
    """
    found = {issue(where, number) for where, number in LINK.findall(text)}
    found |= {issue(where or repository, number) for where, number in REFERENCE.findall(text)}
    lines = [*DOCUMENT.findall(text), *(number for line in ORDERED.findall(text) for number in NUMBER.findall(line))]
    return found | {document(repository, number) for number in lines}


def parts_of(package: dict, names: tuple[str, ...]) -> list[str]:
    """Returns:
        The texts of a kept package, "" for each it lacks, and for all of
        them where the file is gone or does not read.
    """
    try:
        with zipfile.ZipFile(package["file"]) as held:
            return [cloudpart_store.part(held, name).decode("utf-8", "replace") for name in names]
    except (*cloudunpack.UNREADABLE, OSError, cloudunpack.Refused):
        return ["" for _ in names]


def named_by(package: dict, repository: str) -> set[tuple[str, str, int]]:
    """Returns:
        The issues a package closes by its pull request text, and the
        documents its commits change.
    """
    (text,) = parts_of(package, (PULL,))
    return {issue(where or repository, number) for where, number in CLOSES.findall(text)} | {document(repository, number) for path in package["paths"] for number in DOCUMENT.findall(path)}


def taken(work: Work) -> set[tuple[str, str, int]]:
    """Returns:
        Everything a brief or a package names whose agent is not through.
    """
    found = {name for brief in work.briefs for name in named_in(brief.repository, brief.text)}
    for topic, package in work.packages.items():
        lane = work.lanes.get(topic)
        if lane is not None and at_work(lane):
            found |= named_by(package, home_of(topic, work))
    return found


def read_again(topic: str, work: Work) -> bool:
    """Returns:
        Whether a brief of another agent names the package already.
    """
    word = re.compile(rf"(?<![\w-]){re.escape(topic)}(?![\w-])")
    return any(brief.topic != topic and word.search(brief.text) for brief in work.briefs)


def waits(topic: str, package: dict, work: Work) -> bool:
    """Returns:
        Whether the package is finished, its agent is not through, and no
        brief of another agent names it.
    """
    lane = work.lanes.get(topic)
    return lane is not None and at_work(lane) and package["state"] in FINISHED and not read_again(topic, work)


def passed(raw: str) -> bool:
    """Args:
        raw: the package.json of a package, "" for one nobody can read.
    """
    try:
        profile = json.loads(raw)
    except ValueError:
        return False
    return isinstance(profile, dict) and text_in(profile.get("checks"), "lenses") == PASSED


def title_of(text: str, topic: str) -> str:
    lines = [line.strip("# ").strip() for line in text.splitlines()]
    return next(filter(None, lines), topic)[:TITLE]


def unread(work: Work) -> list[dict]:
    """Returns:
        {topic, repository, title, url, at} of each finished package that no
        fresh reader passed, longest waiting first: its package.json says so
        under checks.lenses. repository is that of home_of().
    """
    found = []
    for topic, package in work.packages.items():
        if not waits(topic, package, work):
            continue
        raw, text = parts_of(package, (cloudpart_store.PROFILE, PULL))
        if passed(raw):
            continue
        lane = work.lanes[topic]
        url = text_in(lane.get("pull"), "url") or text_in(lane, "url")
        found.append({"topic": topic, "repository": home_of(topic, work), "title": title_of(text, topic), "url": url, "at": package["at"]})
    return sorted(found, key=lambda row: row["at"])
