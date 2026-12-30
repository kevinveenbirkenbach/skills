from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from itertools import combinations

MOST = 10
SHINGLE = 4
SAME = 0.5
FEWEST = 5
CROWD = 20
WORD = re.compile(r"[^\W_]+")


def shingles(text: str) -> frozenset[tuple[str, ...]]:
    words = [word.lower() for word in WORD.findall(text)]
    return frozenset(tuple(words[at:at + SHINGLE]) for at in range(len(words) - SHINGLE + 1))


def shared_runs(runs: Mapping[str, frozenset], authors: Mapping[str, str]) -> Counter:
    """Args:
        runs: per note its shingles().
        authors: per note who wrote it, folded.

    Returns:
        Per pair of notes of two authors how many runs both hold; a run more
        than CROWD notes hold is a set phrase and counts for none.
    """
    holders = defaultdict(list)
    for note, found in runs.items():
        for run in found:
            holders[run].append(note)
    pairs = (pair for notes in holders.values() if len(notes) <= CROWD for pair in combinations(notes, 2))
    return Counter((one, other) for one, other in pairs if authors[one] != authors[other])


def twins(texts: Mapping[str, str], authors: Mapping[str, str]) -> list[tuple[str, str]]:
    """Args:
        texts: per note its body.
        authors: per note who wrote it, folded; a note without a known author
            has no row.

    Returns:
        The pairs of notes of two authors that say the same: they share at
        least SAME of the shorter one's runs of SHINGLE words, one of at
        least FEWEST runs.
    """
    runs = {note: found for note in sorted(texts) if note in authors and len(found := shingles(texts[note])) >= FEWEST}
    return sorted(pair for pair, count in shared_runs(runs, authors).items() if count >= SAME * min(len(runs[note]) for note in pair))


def user_reason(users: Iterable[dict], blob: str, circles_of: Callable[[str], Iterable[str]], names: Mapping[str, str]) -> str:
    """Args:
        users: per agent that used a note {"name", "blob"}.
        blob: the text the note holds now; a use of another one counts for
            nothing.
        circles_of: the circles an agent is in.
        names: per circle its name.

    Returns:
        Who used it in which circles once these are two, "" before.
    """
    held = [(user["name"], circle) for user in sorted(users, key=lambda user: user["name"]) if user["blob"] == blob for circle in sorted(circles_of(user["name"]))]
    pair = next((pair for pair in combinations(held, 2) if pair[0][0] != pair[1][0] and pair[0][1] != pair[1][1]), None)
    return f"used by {' and '.join(f'{agent} ({names[circle]})' for agent, circle in pair)}" if pair else ""


def doubled(notes: Mapping[str, dict]) -> list[tuple[str, str]]:
    """Args:
        notes: as proposals() takes them.

    Returns:
        twins() of the notes with a known author.
    """
    known = {note: row for note, row in notes.items() if row["author"]}
    return twins({note: row["text"] for note, row in known.items()}, {note: row["author"] for note, row in known.items()})


def proposals(notes: Mapping[str, dict], uses: Mapping[str, dict], asked: Mapping[str, str], circles_of: Callable[[str], Iterable[str]], names: Mapping[str, str]) -> list[dict]:
    """Args:
        notes: per note that is not released {"blob", "author", "text"}, the
            author folded and "" for nobody known.
        uses: per note per agent {"name", "at", "blob"} (hand.py used).
        asked: per note the blob of the text a card asked for before; that
            text is not asked for again.
        circles_of, names: as user_reason() takes them.

    Returns:
        At most MOST of {"note", "why"}, those used in two circles first.
    """
    open_notes = {note: row for note, row in notes.items() if asked.get(note) != row["blob"]}
    reasons = {note: user_reason(uses.get(note, {}).values(), row["blob"], circles_of, names) for note, row in open_notes.items()}
    found = [{"note": note, "why": why} for note, why in sorted(reasons.items()) if why]
    told = {row["note"] for row in found}
    for one, other in doubled(notes):
        if one in open_notes and told.isdisjoint((one, other)):
            found.append({"note": one, "why": f"{notes[one]['author']} and {notes[other]['author']} wrote down the same, the other one in {other}"})
            told |= {one, other}
    return found[:MOST]
