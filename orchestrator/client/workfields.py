"""What of a register task stands in its OpenProject work package (requirement 453)."""

from __future__ import annotations

import datetime
import hashlib
import re
import statistics
from collections.abc import Callable
from typing import NamedTuple

import source_items

LARGE = ("requirement", "release")
GUARDED = ("security", "audit")
RECORDS = ("operator/", "hotfix/")
ENDED = ("done", "stopped")
LAPTOP = re.compile(r"(?:(?<![\w.])|(?<=\.\.))(?:/(?:home|root|Users|tmp|etc|var|srv|mnt|run|opt|usr|media|data)/\S+|(?<!/)~(?:[A-Za-z_][\w-]*)?/\S+|\$\{?HOME\}?/\S+|[A-Za-z]:\\\S+)")
LETTERS = (("R", "does it"), ("A", "answers for it"), ("S", "helps"), ("C", "is asked"), ("I", "is informed"))
LEFT_OUT = "Something of this task was left out here. It stands in the register."
NO_REASON = "Its agent wrote no reason."
SHORT = 4
DIGITS = 16


class Guard(NamedTuple):
    """Args:
        leaks: names each secret in a text.
        private: owner/name of the repositories nobody may read about.
    """

    leaks: Callable[[str], list[str]]
    private: frozenset[str]

    def why(self, text: str) -> str:
        """Returns:
            What of text may not leave the laptop, "" when all of it may.
        """
        if self.leaks(text):
            return "it holds something like a secret"
        if LAPTOP.search(text):
            return "it holds a path of the laptop"
        names = {name for full in self.private for name in (full, full.split("/")[-1]) if len(name) >= SHORT}
        return "it names a private repository" if any(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text, re.IGNORECASE) for name in names) else ""


def filled(row: dict, name: str) -> str:
    """Returns:
        The text a register row holds under name, "" without one.
    """
    value = row.get(name)
    return value.strip() if isinstance(value, str) else ""


def points(row: dict) -> float | None:
    """Returns:
        The median complexity of the estimates, as rasci.py reads them.
    """
    estimates = row.get("estimates")
    known = [entry["complexity"] for entry in estimates.values() if isinstance(entry.get("complexity"), int)] if isinstance(estimates, dict) else []
    return statistics.median(known) if known else None


def large(task: str, row: dict, size: int) -> bool:
    if task.startswith(RECORDS):
        return False
    found = points(row)
    return row.get("kind") in LARGE or found is not None and found >= size


def day(value: object) -> str:
    """Returns:
        The day of a register time, "" for none.
    """
    try:
        return datetime.datetime.fromisoformat(value).date().isoformat() if isinstance(value, str) else ""
    except ValueError:
        return ""


def refused(task: str, row: dict, guard: Guard) -> str:
    """Returns:
        Why the task may not stand in OpenProject at all, "" when it may: its
        title or its name would say what must stay on the laptop.
    """
    if row.get("kind") in GUARDED:
        return "a finding about security stays in the register"
    held = [(words, why) for words, text in (("title", headline(task, row)), ("name", task)) if (why := guard.why(text))]
    return f"its {held[0][0]} stays in the register: {held[0][1]}" if held else ""


def headline(task: str, row: dict) -> str:
    title = filled(row, "title")
    return (title if title else task)[: source_items.TITLE_LIMIT]


def roles(row: dict) -> dict[str, str]:
    held = row.get("roles")
    return held if isinstance(held, dict) else {}


def holders(row: dict, letter: str) -> list[str]:
    return sorted(party for party, letters in roles(row).items() if letter in letters)


def results(row: dict) -> list[str]:
    held = row.get("key_results")
    return [f"- [{'x' if one.get('met') else ' '}] {one['text']}" for one in held if isinstance(one.get("text"), str)] if isinstance(held, list) else []


def own(task: str, row: dict) -> dict[str, str]:
    """Returns:
        A digest of what the agent itself wrote into the title and into the
        text, by the field of the work package they go to.
    """
    texts = {"subject": headline(task, row), "description": "\n".join((filled(row, "objective"), filled(row, "description")))}
    return {name: hashlib.sha256(text.encode()).hexdigest()[:DIGITS] for name, text in texts.items()}


def described(task: str, row: dict, guard: Guard) -> str:
    """Returns:
        The description: objective, results as a checklist, who holds which
        letter and the name of the task in the register. A part that may not
        leave the laptop is left out and the text says so.
    """
    people = [f"- {letter}, {words}: {', '.join(names)}" for letter, words in LETTERS if (names := holders(row, letter))]
    parts = [part for part in (filled(row, "objective"), filled(row, "description"), "\n".join(kept_of(results(row), guard)), "\n".join(kept_of(people, guard))) if part]
    kept = kept_of(parts, guard)
    whole = len(kept) == len(parts) and len(kept_of([*results(row), *people], guard)) == len([*results(row), *people])
    end = "\n\n".join([*([] if whole else [LEFT_OUT]), marked(task)])
    return "\n\n".join(["\n\n".join(kept)[: source_items.BODY_LIMIT - len(end) - 2], end]) if kept else end


def kept_of(parts: list[str], guard: Guard) -> list[str]:
    return [part for part in parts if not guard.why(part)]


def marked(task: str) -> str:
    """Returns:
        The line by which a work package is known as that of this task.
    """
    return f"Task in the register: {task}"


def ending(row: dict, guard: Guard) -> str:
    """Returns:
        What is written below a stopped task: its reason in the register.
    """
    said = filled(row, "description")
    return f"Stopped by its agent. {said if said and not guard.why(said) else NO_REASON}"


def wanted(task: str, row: dict, guard: Guard) -> dict:
    """Returns:
        {subject, description, start, due, points, state, R, A, watchers}:
        how the work package of this task looks, in the words of the
        register; watchers are those who help, are asked or are informed.
    """
    watching = {party for letter in "SCI" for party in holders(row, letter)}
    return {
        "subject": headline(task, row), "description": described(task, row, guard), "start": day(row.get("start")), "due": day(row.get("end")), "points": points(row),
        "state": row["status"], "R": holders(row, "R"), "A": holders(row, "A"), "watchers": sorted(watching),
    }
