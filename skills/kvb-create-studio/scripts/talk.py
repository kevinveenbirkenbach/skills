"""Check that every interaction of an episode really leads somewhere."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlsplit

from fields import Refused, need, number, only, text

KINDS = {
    "choice": ("kind", "at", "question", "chapter"),
    "question": ("kind", "at", "from", "question", "answer_at"),
    "link": ("kind", "at", "url", "verified"),
}


def chapters(source: dict, seconds: float) -> dict[str, float]:
    found: dict[str, float] = {}
    before = -1.0
    for entry in need(source, "chapters", list, "manifest"):
        title, at = text(entry, "title", "chapter"), number(entry, "at", "chapter")
        if title in found or not before < at < seconds:
            raise Refused(f"chapter {title}: used twice, out of order or outside the episode")
        found[title] = before = at
    return found


def choice(entry: dict, titles: dict[str, float], where: str) -> None:
    text(entry, "question", where)
    chapter = text(entry, "chapter", where)
    if chapter not in titles or titles[chapter] <= entry["at"]:
        raise Refused(f"{where}: the answer needs a chapter after the question")


def question(entry: dict, seconds: float, where: str) -> None:
    text(entry, "from", where)
    text(entry, "question", where)
    if not entry["at"] < number(entry, "answer_at", where) < seconds:
        raise Refused(f"{where}: the question gets no answer later in the dialogue")


def link(entry: dict, where: str) -> None:
    address = urlsplit(text(entry, "url", where))
    if address.scheme != "https" or not address.hostname or address.username is not None:
        raise Refused(f"{where}: a link needs a plain https address")
    try:
        date.fromisoformat(text(entry, "verified", where))
    except ValueError as error:
        raise Refused(f"{where}: 'verified' is the day somebody opened the link, as YYYY-MM-DD") from error


def check(source: dict, seconds: float) -> int:
    """Args:
        source: the raw manifest.
        seconds: length of the episode.

    Returns:
        How many interactions it holds.
    """
    titles = chapters(source, seconds)
    entries = need(source, "interactions", list, "manifest")
    for place, entry in enumerate(entries, 1):
        where = f"interaction {place}"
        kind = text(entry, "kind", where)
        if kind not in KINDS:
            raise Refused(f"{where}: kind is one of {', '.join(KINDS)}")
        only(entry, KINDS[kind], where)
        if number(entry, "at", where) >= seconds:
            raise Refused(f"{where}: it lies outside the episode")
        if kind == "choice":
            choice(entry, titles, where)
        elif kind == "question":
            question(entry, seconds, where)
        else:
            link(entry, where)
    return len(entries)
