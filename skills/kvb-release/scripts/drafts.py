#!/usr/bin/env python3
"""Check the drafts of a release before they are handed over.

Args:
    --repo DIR: the repository the release is cut from.
    --drafts DIR: the folder with brief.yml, listen.yml and every draft.
    [CHANNEL/LANGUAGE:]FILE=MIN-MAXUNIT: one per draft: its path below
        --drafts and the bounds of its channel. UNIT is w (words), c
        (characters) or c23 (characters, each link counted as 23, as Mastodon
        does). A FILE that is not CHANNEL/LANGUAGE.EXT says both in front.

Checks:
    listen.yml: holds tag, languages, audience, highlights, leave_out,
        channels and assumptions; a draft is named for each channel but the
        changelog in each language, and none for another one.
    brief.yml: each line with a number or a link ends with its place,
        ` # PATH:LINE`, ` # PATH:FIRST-LAST` or ` # COMMIT-OR-TAG`, several
        split by spaces. The place, read from HEAD and never from the working
        tree, holds that number, and that link or one it goes on from; for a
        commit or tag its date and message count, for a tag its name too. The
        version line may take its number from the tag of listen.yml.
    each draft: is named and exists, stays inside its bounds, holds no em
        dash, no placeholder (TODO, XXX, FIXME, TBD, <...>), no number and no
        link that brief.yml lacks. Of an .html draft only the text a reader
        sees counts, and the links in its tags.
    brief.yml, each draft and, for the channel changelog, what CHANGELOG.md
        holds in HEAD above its newest version: hold no `fact:` that
        listen.yml lists as open.
    --drafts: lies outside --repo.
    A number written as a word and what a number means stay unchecked.

Output:
    A table with the words and characters of each draft, else one line per
    finding. An open fact is named by its line in listen.yml, never shown.

Exit codes:
    0 clean, 1 findings, 2 a usage error, or a folder, file or git call that
    cannot be read.
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import NamedTuple

BRIEF = "brief.yml"
LISTEN = "listen.yml"
CHANGELOG = "changelog"
ENTRIES = "CHANGELOG.md"
KEYS = ("tag", "languages", "audience", "highlights", "leave_out", "channels", "assumptions")
MARKUP = (".html", ".htm")
UNSEEN = re.compile(r"<(style|script)\b.*?</\1\s*>|<!--.*?-->|<[^<>]*>", re.DOTALL | re.IGNORECASE)
LINK_LENGTH = 23
THOUSANDS = 3
EM_DASH = "\u2014"
BOUNDS = re.compile(r"(?:([^:]+/[^:/]+):)?(.+)=(\d+)-(\d+)(w|c23|c)")
VERSION = re.compile(r"^## \[?v?\d", re.MULTILINE)
NUMBER = re.compile(r"\d+(?:[.,'\u2019\u00a0\u202f]\d+)*")
LIST_MARKER = re.compile(r"^[\s>]*\d[.)]\s")
LINK = re.compile(r"https?://[^\s<>\"'`\])]+")
PLACE = re.compile(r"(.+):(\d+)(?:-(\d+))?")
FACT = re.compile(r"\s*(?:-\s+)?fact:\s*(.+?)\s*")
TAG = re.compile(r"^tag:(.*)$", re.MULTILINE)
WORD_LEFT = re.compile(r"\b(?:TODO|XXX|FIXME|TBD)\b")
SLOT = re.compile(r"<(?!https?://)[^\s<>/!][^<>]*>")


Fact = tuple[int, re.Pattern[str]]


class Draft(NamedTuple):
    """Args:
        slot: the channel and language it is for, as CHANNEL/LANGUAGE.
    """

    slot: str
    name: str
    low: int
    high: int
    unit: str


class Known(NamedTuple):
    """Args:
        numbers: the numbers brief.yml holds, as numbers() keys them.
        links: its links without query and fragment.
        facts: each open fact with its line in listen.yml.
    """

    numbers: set[tuple[int, ...]]
    links: set[str]
    facts: list[Fact]


def draft(text: str) -> Draft:
    found = BOUNDS.fullmatch(text)
    if not found or int(found[3]) > int(found[4]):
        raise argparse.ArgumentTypeError(f"{text!r} is not FILE=MIN-MAX with w, c or c23")
    return Draft(found[1] or PurePosixPath(found[2]).with_suffix("").as_posix(), found[2], int(found[3]), int(found[4]), found[5])


def numbers(text: str) -> dict[tuple[int, ...], str]:
    """Returns:
        Each number of the text outside links, keyed by its digit groups so
        that 1.5 equals 1,5 and 1,000 equals 1000, with the way it is written.
    """
    found = {}
    for match in NUMBER.finditer(LINK.sub(" ", text)):
        groups = re.split(r"\D", match[0])
        grouped = len(groups) > 1 and all(len(group) == THOUSANDS for group in groups[1:])
        found[(int("".join(groups)),) if grouped else tuple(map(int, groups))] = match[0]
    return found


def links(text: str) -> dict[str, str]:
    """Returns:
        Each link without query and fragment, with the way it is written.
    """
    written = [link.rstrip(".,;:!?") for link in LINK.findall(text)]
    return {re.split(r"[?#]", link)[0].rstrip("/"): link for link in written}


def git(repo: Path, *words: str) -> str:
    """Raises:
        LookupError: git refused the call.
    """
    done = subprocess.run(["git", "-C", str(repo), *words], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode:
        raise LookupError(done.stderr.strip())
    return done.stdout


def standing(repo: Path, place: str) -> str:
    """Returns:
        The committed text at a place of the brief.

    Raises:
        LookupError: nothing stands there.
    """
    line = PLACE.fullmatch(place)
    if line:
        first, last = int(line[2]), int(line[3] or line[2])
        rows = git(repo, "show", f"HEAD:{line[1]}").removesuffix("\n").split("\n")
        if not 1 <= first <= last <= len(rows):
            raise LookupError(f"no such line in {line[1]}")
        return "\n".join(rows[first - 1:last])
    git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{place}^{{commit}}")
    tagged = git(repo, "for-each-ref", "--format=%(refname:short) %(creatordate:short) %(contents)", f"refs/tags/{place}")
    return tagged or git(repo, "show", "-s", "--format=%cs%n%B", "--end-of-options", place)


def claimed(line: str) -> tuple[str, list[str]]:
    """Returns:
        What a line of the brief says, and the places beside it.
    """
    claim, mark, places = line.rpartition(" # ")
    return (claim, places.split()) if mark else (line, [])


def lacking(claim: str, proof: str) -> list[str]:
    """Returns:
        The numbers and links of the claim the proof does not hold; a link
        also counts as held when it goes on from one there.
    """
    wanted, linked, known = numbers(claim), links(claim), links(proof)
    return [
        *(wanted[number] for number in sorted(wanted.keys() - numbers(proof).keys())),
        *(written for link, written in linked.items() if not any(f"{link}/".startswith(f"{one}/") for one in known)),
    ]


def unproven(repo: Path, text: str, tag: str) -> Iterator[str]:
    """Args:
        text: brief.yml.
        tag: the tag line of listen.yml, which no file can prove before the
            release.
    """
    for row, line in enumerate(text.split("\n"), 1):
        claim, places = claimed(line)
        proof = [tag] if claim.startswith("version:") else []
        for place in places:
            try:
                proof.append(standing(repo, place))
            except LookupError:
                yield f"{BRIEF}:{row}: nothing stands at {place} in HEAD"
        reason = "does not stand at the place beside it" if places else "has no place beside it"
        yield from (f"{BRIEF}:{row}: {what} {reason}" for what in lacking(claim, "\n".join(proof)))


def line_of(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def told(text: str, facts: list[Fact], name: str) -> Iterator[str]:
    for source, fact in facts:
        for found in fact.finditer(text):
            yield f"{name}:{line_of(text, found.start())}: holds the open fact of {LISTEN}:{source}"


def blanked(pattern: re.Pattern[str], text: str) -> str:
    """Returns:
        The text without what the pattern finds; every line keeps its number.
    """
    return pattern.sub(lambda found: "\n" * found[0].count("\n") + " ", text)


def masked(text: str, facts: list[Fact]) -> str:
    """Returns:
        The text without the open facts, so that no other finding shows a
        part of one.
    """
    for _, fact in facts:
        text = blanked(fact, text)
    return text


def seen(one: Draft, text: str) -> str:
    """Returns:
        What a reader sees of the draft, line by line.
    """
    if not one.name.endswith(MARKUP):
        return text
    return "\n".join(html.unescape(line).replace("\n", " ") for line in blanked(UNSEEN, text).split("\n"))


def open_facts(text: str) -> list[Fact]:
    """Returns:
        Each `fact:` of listen.yml with its line; it matches in any letter
        case and across a line break.
    """
    rows = [(row, FACT.fullmatch(line)) for row, line in enumerate(text.split("\n"), 1)]
    facts = [(row, found[1].strip("\"'").split()) for row, found in rows if found]
    return [(row, re.compile(rf"(?<!\w){r'\s+'.join(map(re.escape, words))}(?!\w)", re.IGNORECASE)) for row, words in facts if words]


def listed(text: str, key: str) -> list[str]:
    """Returns:
        The entries of a key of listen.yml, written as `[a, b]`, as one `- a`
        a line or as one plain word.
    """
    found = re.search(rf"^{key}:[ \t]*(?:\[([^\]]*)\]|((?:\n[ \t]*- .*)+)|(.*))", text, re.MULTILINE)
    if not found:
        return []
    body = next(part for part in found.groups() if part is not None)
    entries = re.findall(r"- (.*)", body) if body.startswith("\n") else body.split(",")
    return [entry.strip(" \t\"'") for entry in entries if entry.strip()]


def slots(listen: str) -> set[str]:
    """Returns:
        CHANNEL/LANGUAGE of each draft listen.yml asks for.
    """
    languages = listed(listen, "languages")
    return {f"{channel}/{language}" for channel in listed(listen, "channels") if channel != CHANGELOG for language in languages}


def unasked(listen: str, drafts: list[Draft]) -> Iterator[str]:
    yield from (f"{LISTEN}: {key} names nothing" for key in ("languages", "channels") if not listed(listen, key))
    wanted = slots(listen)
    yield from (f"{LISTEN}: asks for {slot}, no draft is named for it" for slot in sorted(wanted - {one.slot for one in drafts}))
    yield from (f"{one.name}: {LISTEN} asks for no {one.slot}" for one in drafts if one.slot not in wanted)


def published(repo: Path, listen: str, facts: list[Fact]) -> Iterator[str]:
    if CHANGELOG not in listed(listen, "channels"):
        return
    try:
        text = git(repo, "show", f"HEAD:{ENTRIES}")
    except LookupError:
        yield f"{LISTEN}: asks for the {CHANGELOG}, HEAD holds no {ENTRIES}"
        return
    yield from told(VERSION.split(text, maxsplit=1)[0], facts, ENTRIES)


def length(text: str, unit: str) -> int:
    if unit == "w":
        return len(text.split())
    return len((LINK.sub("x" * LINK_LENGTH, text) if unit == "c23" else text).strip())


def wording(one: Draft, text: str, known: Known) -> Iterator[str]:
    """Returns:
        What a line of the draft may not hold, open facts left out.
    """
    rows = zip(text.split("\n"), seen(one, text).split("\n"), strict=True)
    for row, (written, line) in enumerate(rows, 1):
        at = f"{one.name}:{row}:"
        if EM_DASH in line:
            yield f"{at} em dash"
        yield from (f"{at} placeholder {found[0]}" for slot in (WORD_LEFT, SLOT) for found in slot.finditer(line))
        held = numbers(LIST_MARKER.sub("", line))
        yield from (f"{at} {held[number]} is not in {BRIEF}" for number in sorted(held.keys() - known.numbers))
        linked = links(written)
        yield from (f"{at} {linked[link]} is not in {BRIEF}" for link in sorted(linked.keys() - known.links))


def checked(folder: Path, drafts: list[Draft], known: Known) -> Iterator[str]:
    there = {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()} - {BRIEF, LISTEN}
    yield from (f"{name}: not named, so nothing checks it" for name in sorted(there - {one.name for one in drafts}))
    for one in drafts:
        if one.name not in there:
            yield f"{one.name}: missing"
            continue
        text = (folder / one.name).read_text(encoding="utf-8")
        size = length(seen(one, text), one.unit)
        if not one.low <= size <= one.high:
            yield f"{one.name}: {size}{one.unit}, allowed {one.low}-{one.high}{one.unit}"
        yield from told(text, known.facts, one.name)
        yield from wording(one, masked(text, known.facts), known)


def findings(repo: Path, folder: Path, drafts: list[Draft]) -> list[str]:
    brief, listen = ((folder / name).read_text(encoding="utf-8") for name in (BRIEF, LISTEN))
    git(repo, "rev-parse", "--verify", "HEAD")
    facts = open_facts(listen)
    tag = TAG.search(listen)
    claims = "\n".join(claimed(line)[0] for line in brief.split("\n"))
    known = Known(set(numbers(claims)), set(links(claims)), facts)
    inside = folder.resolve().is_relative_to(repo.resolve())
    return [
        *([f"{folder}: lies inside the repository, where a commit would publish it"] if inside else []),
        *(f"{LISTEN}: no {key}" for key in KEYS if not re.search(rf"^{key}:", listen, re.MULTILINE)),
        *unasked(listen, drafts),
        *published(repo, listen, facts),
        *told(brief, facts, BRIEF),
        *unproven(repo, masked(brief, facts), tag[1] if tag else ""),
        *checked(folder, drafts, known),
    ]


def table(folder: Path, drafts: list[Draft]) -> str:
    rows = ["| Draft | Words | Characters | Allowed |", "| --- | --- | --- | --- |"]
    for one in drafts:
        text = seen(one, (folder / one.name).read_text(encoding="utf-8"))
        rows.append(f"| {one.name} | {length(text, 'w')} | {length(text, 'c23' if one.unit == 'c23' else 'c')} | {one.low}-{one.high}{one.unit} |")
    return "\n".join(rows)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Check the drafts of a release before they are handed over.")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--drafts", required=True, type=Path)
    parser.add_argument("files", nargs="+", type=draft, metavar="[CHANNEL/LANGUAGE:]FILE=MIN-MAXUNIT")
    args = parser.parse_args(argv)
    try:
        found = findings(args.repo, args.drafts, args.files)
        print("\n".join(found) if found else table(args.drafts, args.files))
    except (OSError, ValueError, LookupError) as error:
        print(f"drafts: {error}", file=sys.stderr)
        return 2
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
