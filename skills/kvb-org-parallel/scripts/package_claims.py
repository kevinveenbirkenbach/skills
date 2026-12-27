"""What a change says in the name of the operator, and which criterion it rewrites."""

from __future__ import annotations

import re
from collections.abc import Iterator

REQUIREMENT = re.compile(r"(?:^|/)requirements?/", re.IGNORECASE)
NAMED = re.compile(r"^(?:---|\+\+\+) \"?[ab]/(?P<path>[^\n]+)$", re.MULTILINE)
WHO = r"(?:operator|owner)"
DECIDED = r"(?:confirmed|decided|chose|chosen|picked|approved|wanted|ordered|answered|said)"
CLAIM = tuple(re.compile(rf"\b{words}\b", re.IGNORECASE) for words in (WHO, DECIDED))
SOURCE = re.compile(r"\b\d{3}\.\d+\b|\bdecisions? \d+\b|\b[0-9a-f]{16}\b", re.IGNORECASE)
CRITERION = re.compile(r"\s*[-*] \[[ xX]\]\s+(?P<text>.*)")
SHOWN = 120


def excerpt(line: str) -> str:
    text = " ".join(line.split())
    return repr(text if len(text) <= SHOWN else f"{text[:SHOWN]}…")


def marked(lines: list[str], sign: str) -> list[str]:
    return [line[1:] for line in lines if line.startswith(sign)]


def unfounded(line: str) -> bool:
    return all(words.search(line) for words in CLAIM) and not SOURCE.search(line)


def criteria(lines: list[str]) -> list[str]:
    """Returns:
        The words of each criterion in the lines, without its tick.
    """
    return [found["text"].strip() for found in map(CRITERION.match, lines) if found]


def page_of(head: str) -> str | None:
    """Returns:
        The requirement a change is about by its header, None for any other file.
    """
    paths = [path for path in NAMED.findall(head) if path.rstrip('"').lower().endswith(".md") and REQUIREMENT.search(path)]
    return paths[-1] if paths else None


def claimed(section: str) -> Iterator[str]:
    """Args:
        section: what a change does to one file, from its header on.

    Returns:
        For a requirement each added line that speaks of a decision of the
        operator without naming where it stands, and each criterion whose
        words are gone, as a tick alone changes none.
    """
    head, _, body = section.partition("\n@@ ")
    page = page_of(head)
    if page is None:
        return
    lines = body.split("\n")[1:]
    added = marked(lines, "+")
    kept = set(criteria(added))
    gone = [text for text in criteria(marked(lines, "-")) if text not in kept]
    yield from (f"{page!r} speaks of a decision without its number: {excerpt(line)}" for line in added if unfounded(line))
    yield from (f"{page!r} changes the words of a criterion: {excerpt(text)}" for text in gone)
