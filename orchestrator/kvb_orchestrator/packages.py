"""What the page Packages gets of the packages the cloud agents handed in (requirement 464)."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from .cloudagents import (
    FORMS,
    LANES_LIMIT,
    amount,
    epoch,
    formed,
    line,
    object_in,
    one_of,
    rows,
    trouble,
)

SHELF_FILE, TEXT_FOLDER, ANSWERS_FILE, MERGED_FILE = "cloud-shelf.json", "cloud-shelf", "cloud-answers.json", "cloud-merged.json"
STATES = ("working", "ready", "proposal", "abandoned")
JOINED = "joined"
STANDS = ("reviewing", JOINED, "declined")
MERGED = "merged"
TESTS = ("passed", "failed", "failed_before", "skipped")
CHECKS = ("static", "quality", "medusa", "lenses")
SAID = ("sent", "failed", "waits")
FINGERPRINT, DIGEST, COMMIT = re.compile(r"[0-9a-f]{64}"), re.compile(r"[0-9a-f]{16}"), re.compile(r"[0-9a-f]{40}")
BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")
NAME = re.compile(r"[a-z0-9][A-Za-z0-9._-]{0,120}")
WORD_CHARS, PLACE_CHARS, PATH_CHARS, TEXT_CHARS = 40, 300, 400, 200_000
PLACES_LIMIT, QUESTIONS_LIMIT, FILES_LIMIT, REFUSED_LIMIT, ANSWERS_LIMIT = 20, 100, 200, 100, 200
KEPT = "\n\t"


def visible(text: str) -> str:
    """Returns:
        The text with every character nobody sees, or that turns or wipes
        text, written as its code point, so the page shows what is there.
    """
    plain = text.replace("\r\n", "\n")
    return "".join(f"‹U+{ord(char):04X}›" if char not in KEPT and unicodedata.category(char)[0] == "C" else char for char in plain)


def words(value: object, limit: int) -> str:
    return visible(value[:limit]) if isinstance(value, str) else ""


def tests_of(raw: object) -> dict | None:
    found = {name: raw.get(name) for name in TESTS} if isinstance(raw, dict) else {}
    return found if found and all(type(value) is int and value >= 0 for value in found.values()) else None


def checks_of(raw: object) -> dict[str, str]:
    return {name: line(raw.get(name), WORD_CHARS) for name in CHECKS if line(raw.get(name), WORD_CHARS)} if isinstance(raw, dict) else {}


def places_of(raw: object) -> list[str]:
    return [words(place, PLACE_CHARS) for place in raw[:PLACES_LIMIT] if isinstance(place, str)] if isinstance(raw, list) else []


def package_row(topic: str, raw: dict) -> dict | None:
    """Returns:
        The served fields of one row of the shelf, a field of another form
        empty; None without a topic, a state, a version or a fingerprint.
    """
    state, mark = one_of(raw.get("state"), STATES), formed(raw.get("fingerprint"), FINGERPRINT)
    if not formed(topic, FORMS["topic"]) or not state or not mark or not amount(raw.get("version")):
        return None
    return {
        "topic": topic, "state": state, "version": raw["version"], "fingerprint": mark, "order": formed(raw.get("order"), DIGEST), "finished": raw.get("finished") is True, "at": epoch(raw.get("at")),
        "owner": line(raw.get("owner"), WORD_CHARS * 2), "repository": formed(raw.get("repository"), FORMS["repository"]), "branch": formed(raw.get("branch"), BRANCH), "file": line(raw.get("file"), PATH_CHARS),
        "tests": tests_of(raw.get("tests")), "checks": checks_of(raw.get("checks")), "e2e": line(raw.get("e2e"), WORD_CHARS), "private": raw.get("private") is True,
        "held": places_of(raw.get("held")), "lifted": raw.get("lifted") is True, "kept": raw.get("kept") is not False,
    }


def withheld(row: dict) -> bool:
    return bool(row["held"]) and not row["lifted"]


def refused_row(raw: dict) -> dict | None:
    name = formed(raw.get("name"), NAME)
    return {"name": name, "topic": formed(raw.get("topic"), FORMS["topic"]), "at": epoch(raw.get("at")), "reason": trouble(raw.get("reason")), "old": raw.get("old") is True} if name else None


def shelf_in(folder: Path) -> dict:
    """Args:
        folder: the kept directory the host's timer writes SHELF_FILE into.

    Returns:
        {at, error, packages, refused}: when the host looked last, None
        before the first look, its trouble, package_row() of each topic, the
        newest first, and refused_row() of what counts as no package.
    """
    data = object_in(folder / SHELF_FILE)
    named = data.get("packages")
    found = [package_row(topic, raw) for topic, raw in list(named.items())[:LANES_LIMIT] if isinstance(raw, dict)] if isinstance(named, dict) else []
    return {
        "at": epoch(data.get("at")), "error": trouble(data.get("error")), "packages": sorted((row for row in found if row), key=lambda row: (row["at"] is None, -row["at"] if row["at"] else 0)),
        "refused": [row for raw in rows(data.get("refused"), REFUSED_LIMIT) if (row := refused_row(raw))],
    }


def question_of(raw: dict) -> dict:
    return {"title": " ".join(words(raw.get("title"), TEXT_CHARS).split()), "text": words(raw.get("text"), TEXT_CHARS)}


def texts_in(folder: Path, topic: str) -> dict:
    """Args:
        topic: that of a package_row() that is not withheld().

    Returns:
        {handover, questions, files, patch, more}: its texts for the page,
        each as visible() writes it.
    """
    data = object_in(folder / TEXT_FOLDER / f"{topic}.json")
    files = [{"path": path, "added": amount(row.get("added")), "removed": amount(row.get("removed"))} for row in rows(data.get("files"), FILES_LIMIT) if (path := words(row.get("path"), PATH_CHARS))]
    more = data.get("more")
    return {
        "handover": words(data.get("handover"), TEXT_CHARS), "questions": [question_of(row) for row in rows(data.get("questions"), QUESTIONS_LIMIT)],
        "files": files, "patch": words(data.get("patch"), TEXT_CHARS), "more": [name for name in more if line(name, WORD_CHARS)] if isinstance(more, list) else [],
    }


def answers_in(folder: Path) -> dict[str, dict]:
    """Returns:
        {state, reason, at} by the id of each answer the host looked at:
        sent, failed for good, or waits and why.
    """
    data = object_in(folder / ANSWERS_FILE).get("answers")
    named = list(data.items())[:ANSWERS_LIMIT] if isinstance(data, dict) else []
    return {key: {"state": state, "reason": trouble(row.get("reason")), "at": epoch(row.get("at"))} for key, row in named if isinstance(row, dict) and (state := one_of(row.get("state"), SAID))}


def merged_in(folder: Path) -> dict[str, str]:
    """Returns:
        The commit that brought the package of a topic into the default
        branch, by the fingerprint of the package.
    """
    data = object_in(folder / MERGED_FILE).get("merged")
    return {mark: commit for mark, commit in data.items() if formed(mark, FINGERPRINT) and formed(commit, COMMIT)} if isinstance(data, dict) else {}
