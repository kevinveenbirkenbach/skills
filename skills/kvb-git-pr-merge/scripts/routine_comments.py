"""How much every open comment of a pull request weighs (requirement 433)."""

from __future__ import annotations

import re
from typing import NamedTuple

import merge_gate as gate
import routine_github as github
from routine_text import plain

MAJOR, MINOR, NOTE = "major", "minor", "note"
LIGHT = ("minor", "trivial", "nitpick", "low", "note", "info", "warning", "recommendation")
WORD = r"(Critical|Major|Minor|Trivial|Info)"
HEADER = re.compile(rf"^(?:_(?:🔴|🟠|🟡|🔵) {WORD}_|\*\*<picture>.*?</picture> {WORD}\*\*|.*\| _(?:🔴|🟠|🟡|🔵) {WORD}_)")
SECTION = re.compile(rf"<!-- severity:(\w+) -->|alt=\"{WORD}\"|_(?:🔴|🟠|🟡|🔵) {WORD}_")
INLINE = re.compile(r"^#### Inline Comments$.*?(?=^#### |^---$|\Z)", re.MULTILINE | re.DOTALL)
THREADED = re.compile(r"^#### Inline Comments$|^\*\*Actionable comments posted: [0-9]+\*\*", re.MULTILINE)
SEVERITY = re.compile(r"^\W*severity\W{1,6}(\w+)", re.IGNORECASE | re.MULTILINE)
TAG = re.compile(r"<!--.*?-->|<[^>]*>", re.DOTALL)
CODERABBIT = "coderabbitai"
SCANNER = "github-advanced-security"
READ = 4000


class Talk(NamedTuple):
    """Args:
        thread: the review thread's node id, "" for a comment or review body.
        url: its address, one of GitHub's own.
        who: the login that wrote it.
        weight: major or minor.
        text: its first telling line, plain().
    """

    thread: str
    url: str
    who: str
    weight: str
    text: str


def person(node: dict) -> bool:
    return ((node.get("author") or {}).get("__typename")) != "Bot"


def worst(words: list[str]) -> str:
    return MINOR if words and all(word.lower() in LIGHT for word in words) else MAJOR


def picked(found: re.Match) -> str:
    return next(group for group in found.groups() if group)


def headed(body: str) -> str | None:
    """Returns:
        The severity a CodeRabbit finding carries in its first line, None for
        a body that starts otherwise.
    """
    line = next((line.strip() for line in body.splitlines() if TAG.sub("", line).strip()), "")
    found = HEADER.match(line)
    return picked(found) if found else None


def coderabbit(body: str, review: bool) -> str:
    """Args:
        body: what CodeRabbit wrote.
        review: whether it is a review body, which repeats its inline findings
            (each of them is a thread of its own) and adds others.
    """
    if not review:
        word = headed(body)
        return worst([word] if word else [])
    words = [picked(found) for found in SECTION.finditer(INLINE.sub("", body))]
    return NOTE if not words and THREADED.search(body) else worst(words)


def scanned(repo: str, body: str) -> str:
    numbers = {int(number) for number in re.findall(rf"https://github\.com/{re.escape(repo)}/security/code-scanning/([0-9]+)", body)}
    try:
        return worst([github.alert(repo, number) for number in sorted(numbers)])
    except gate.Unanswered:
        return MAJOR


def weight(repo: str, node: dict, review: bool, notes: list[dict]) -> str:
    """Args:
        repo: owner/repo.
        node: the comment.
        review: whether it is a review body.
        notes: the entries of proof-rules.json for posts of a tool that hold
            no finding.

    Returns:
        major for a person, for a severity worse than LIGHT and for one that
        cannot be read; note for a post that asks nothing.
    """
    body, who = (node.get("body") or "").replace("\r\n", "\n"), gate.login(node)
    if person(node):
        return MAJOR
    if any(note["login"] == who and re.search(note["match"], body) for note in notes):
        return NOTE
    if who == CODERABBIT:
        return coderabbit(body, review)
    if who == SCANNER:
        return scanned(repo, body)
    return worst(SEVERITY.findall(body))


def headline(body: str) -> str:
    lines = [plain(TAG.sub("", line)) for line in body[:READ].splitlines() if not HEADER.match(line.strip())]
    return next((line for line in lines if line), "-")


def open_talks(repo: str, pull: dict, sides: list[str], notes: list[dict]) -> list[Talk]:
    """Returns:
        Every open review thread and every unanswered comment or review body
        from outside the pull request's side, without the notes. A thread a
        second person joined weighs major whatever its first comment says.
    """
    side, talks = {gate.login(pull), *sides}, []
    for thread in pull["reviewThreads"]["nodes"]:
        said = thread["comments"]["nodes"]
        if thread["isResolved"] or not said:
            continue
        joined = any(person(node) and gate.login(node) not in side for node in said)
        level = MAJOR if joined else weight(repo, said[0], False, [])
        talks.append(Talk(thread["id"], said[0]["url"], gate.login(said[0]), level, headline(said[0]["body"])))
    for kind, node in gate.open_posts(pull, side):
        level = weight(repo, node, kind == "review", notes)
        if level != NOTE:
            talks.append(Talk("", node["url"], gate.login(node), level, headline(node["body"])))
    return talks
