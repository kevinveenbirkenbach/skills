#!/usr/bin/env python3
"""Args:
    --repo DIR: the repository the release is cut from.
    --drafts DIR: the folder with brief.yml, listen.yml and every draft.
    [CHANNEL/LANGUAGE:]FILE=MIN-MAXUNIT: one per draft: its path below
        --drafts and the bounds of its channel. UNIT is w (words), c
        (characters) or c23 (characters, each link counted as 23, as Mastodon
        does). A FILE that is not CHANNEL/LANGUAGE.EXT says both in front.

Checks:
    listen.yml: holds tag, languages, audience, highlights, leave_out,
        channels, assumptions and open; a draft is named for each channel but
        the changelog in each language, for a channel written
        CHANNEL/LANGUAGE in that one alone, and none for another one. A list
        is `[a, b]` on one line or one `- a` a line, an entry of open starts
        with `- fact: "words"` on one line; another way is a finding.
    brief.yml: each line with a number or a link ends with its place,
        ` # PATH:LINE`, ` # PATH:FIRST-LAST` or ` # COMMIT-OR-TAG`, several
        split by spaces; ` # COMMIT-OR-TAG:PATH:LINE` is how it was then. The
        place, read from HEAD and never from the working tree, holds that
        number, and that link or one it goes on from; for a commit or tag its
        date and message count, for a tag its name too. What a commit brought
        that no remote has yet proves nothing: the agent wrote it. The version
        line may take its number from the tag of listen.yml.
    each draft: is named and exists, stays inside its bounds, holds no em
        dash, no placeholder (TODO, XXX, FIXME, TBD, <...>), no number and no
        link that brief.yml lacks. A link starts with http, www. or //; what
        only tracks a reader (utm_, mtm_, pk_, ref, source) is no part of it.
        Of an .html draft the text a reader sees counts, alt and title
        included, and the links in its tags; `<...>` is a tag there.
    brief.yml, each draft and its name, what CHANGELOG.md holds in HEAD above
        its newest version, and each commit no remote has yet: hold no `fact:`
        that listen.yml lists as open, in any letter case, over line breaks,
        hyphens and Markdown marks, with an s behind it, a number with any
        thousands separator. The channel changelog needs that file.
    --drafts: lies outside --repo.
    A number written as a word, what a number means and the number of a list
    item, 1 or one more than the last, stay unchecked.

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
import unicodedata
from collections import Counter
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import NamedTuple

BRIEF = "brief.yml"
LISTEN = "listen.yml"
CHANGELOG = "changelog"
ENTRIES = "CHANGELOG.md"
KEYS = ("tag", "languages", "audience", "highlights", "leave_out", "channels", "assumptions", "open")
MARKUP = (".html", ".htm")
UNPUSHED = ("--not", "--remotes")
UNSEEN = re.compile(r"<(style|script)\b.*?</\1\s*>|<!--.*?-->|<[^<>]*>", re.DOTALL | re.IGNORECASE)
INLINE = re.compile(r"<(?:!--|/?(?:a|abbr|b|code|em|font|i|mark|s|small|span|strong|u|wbr)\b)", re.IGNORECASE)
LINK_LENGTH = 23
ENDS = ".,;:!?*_~"
EM_DASH = "\u2014"
BOUNDS = re.compile(r"(.+)=(\d+)-(\d+)(w|c23|c)")
VERSION = re.compile(r"^## \[?v?\d", re.MULTILINE)
NUMBER = re.compile(r"\d+(?:[.,'\u2019\u00a0\u2009\u202f]\d+)*")
GROUPED = re.compile(r"([1-9]\d{0,2}(?:[.,'\u2019\u00a0\u2009\u202f]\d{3})+)(?:[.,](\d+))?")
DAY = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
LIST_MARKER = re.compile(r"([\s>]*)(\d{1,2})[.)]\s")
LINK = re.compile(r"(?:https?://|\bwww\.|(?<=[\"'])//)[^\s<>\"'`\])|]+", re.IGNORECASE)
SCHEME = re.compile(r"(?:https?://|//)?(?:www\.)?", re.IGNORECASE)
TRACKING = re.compile(r"(?:(?:utm|mtm|pk)_\w+|ref|source)=")
NAMESPACE = re.compile(r"<!doctype[^>]*>|\bxmlns(?::\w+)?\s*=\s*(?:\"[^\"]*\"|'[^']*')", re.IGNORECASE)
READ_ALOUD = re.compile(r"\s(?:alt|title)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", re.IGNORECASE)
PLACE = re.compile(r"(?:([^:]+):)?([^:]+):(\d+)(?:-(\d+))?")
COMMIT = re.compile(r"[0-9a-f]{7,64}")
BLAMED = re.compile(r"^([0-9a-f]{40,64}) \d", re.MULTILINE)
OPEN = re.compile(r"^open:.*(?:\n(?![^\s#-]).*)*", re.MULTILINE)
CLOSED = re.compile(r"open:\s*(?:\[\s*\]\s*)?(?:#.*)?")
DASH = re.compile(r"\s*-(?:\s|$)")
FACT_KEY = re.compile(r"\bfact[\"']?\s*:")
FACT = re.compile(r"""\s*(?:-\s+)?fact:\s+(?:"([^"\\]+)"|'([^']+)'|([^\s"'>|&*!{\[](?:(?!\s#).)*))(?:\s+#.*|\s*)""")
NEXT_KEY = re.compile(r"\s*(?:$|#|-\s|[\w-]+:(?:\s|$))")
COMMENT = re.compile(r"(?:^|\s)#.*")
TAG = re.compile(r"^tag:(.*)$", re.MULTILINE)
WORD_LEFT = re.compile(r"\b(?:TODO|XXX|FIXME|TBD)\b")
MARKS = "(?:[\\s>*_+`~\\\\\\[\u2010\u2011-]|<[^<>]*>)*"
BETWEEN = rf"{MARKS}(?:\](?:\([^()\s]*\)|\[[^\]]*\])?{MARKS})?"
GROUPS = "[\\s>*_+`~.,'\u2019\u2010\u2011-]*"
GAPS = re.compile("[\\s_\u2010\u2011-]+")
SLOT = re.compile(r"<(?!https?://)[^\s<>/!][^<>]*>")


Fact = tuple[int, re.Pattern[str]]
Number = tuple[int | str, ...]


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
        links: the address() of each of its links.
        facts: each open fact with its line in listen.yml.
    """

    numbers: set[Number]
    links: set[str]
    facts: list[Fact]


def draft(text: str) -> Draft:
    found = BOUNDS.fullmatch(text)
    if not found or int(found[2]) > int(found[3]):
        raise argparse.ArgumentTypeError(f"{text!r} is not FILE=MIN-MAX with w, c or c23")
    slot, _, name = found[1].rpartition(":")
    return Draft(slot or PurePosixPath(name).with_suffix("").as_posix(), name, int(found[2]), int(found[3]), found[4])


def valued(written: str) -> Number:
    """Returns:
        The number without the way it is written: 1.5 equals 1,5 but not 1.05,
        and 1,200.50 equals 1.200,50.
    """
    grouped = GROUPED.fullmatch(written)
    if grouped:
        return (int(re.sub(r"\D", "", grouped[1])), *([grouped[2]] if grouped[2] else []))
    first, *rest = re.split(r"\D", written)
    return (int(first), *rest)


def numbers(text: str) -> dict[Number, str]:
    """Returns:
        Each number of the text outside links with the way it is written. The
        date 9.3.2026 counts as three, as 2026-03-09 does.
    """
    return {valued(match[0]): match[0] for match in NUMBER.finditer(DAY.sub(r"\1 \2 \3", LINK.sub(" ", text)))}


def address(link: str) -> str:
    """Returns:
        The link without scheme, www., fragment and what tracks a reader.
    """
    way, _, query = html.unescape(link).partition("#")[0].partition("?")
    kept = "&".join(part for part in query.split("&") if part and not TRACKING.match(part))
    return SCHEME.sub("", way, count=1).rstrip("/") + (f"?{kept}" if kept else "")


def links(text: str) -> dict[str, str]:
    """Returns:
        The address of each link with the way it is written.
    """
    return {address(link): link for link in (found.rstrip(ENDS) for found in LINK.findall(text))}


def git(repo: Path, *words: str) -> str:
    """Raises:
        LookupError: git refused the call.
    """
    done = subprocess.run(["git", "-C", str(repo), *words], capture_output=True, check=False)
    said = (done.stderr if done.returncode else done.stdout).decode("utf-8", "replace")
    if done.returncode:
        raise LookupError(said.strip())
    return said


def located(repo: Path, name: str) -> tuple[str, str]:
    """Returns:
        The commit a place names, and what its tag says.

    Raises:
        LookupError: it is no commit or tag HEAD goes back to.
    """
    ref = f"refs/tags/{name}"
    tagged = git(repo, "for-each-ref", "--format=%(refname:short) %(creatordate:short) %(contents:subject)%0a%(contents:body)", ref)
    if not tagged and not COMMIT.fullmatch(name):
        raise LookupError(f"{name} is no commit or tag")
    commit = git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref if tagged else name}^{{commit}}").strip()
    git(repo, "merge-base", "--is-ancestor", commit, "HEAD")
    return commit, tagged


def standing(repo: Path, place: str) -> tuple[str, set[str]]:
    """Returns:
        The committed text at a place of the brief, and the commits it is from.

    Raises:
        LookupError: nothing stands there.
    """
    line = PLACE.fullmatch(place)
    if not line:
        commit, tagged = located(repo, place)
        return tagged or git(repo, "show", "-s", "--format=%cs%n%B", commit), {commit}
    when = located(repo, line[1])[0] if line[1] else "HEAD"
    first, last = int(line[3]), int(line[4] or line[3])
    rows = git(repo, "cat-file", "blob", f"{when}:{line[2]}").removesuffix("\n").split("\n")
    if not 1 <= first <= last <= len(rows):
        raise LookupError(f"no such line in {line[2]}")
    blame = git(repo, "blame", "--porcelain", f"-L{first},{last}", when, "--", line[2])
    return "\n".join(rows[first - 1:last]), set(BLAMED.findall(blame))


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
    fresh = set(git(repo, "rev-list", "HEAD", *UNPUSHED).split())
    for row, line in enumerate(text.split("\n"), 1):
        claim, places = claimed(line)
        proof = [tag] if claim.startswith("version:") else []
        for place in places:
            try:
                held, commits = standing(repo, place)
            except LookupError:
                yield f"{BRIEF}:{row}: nothing stands at {place} in HEAD"
                continue
            if commits & fresh:
                yield f"{BRIEF}:{row}: {place} is a line you wrote, name the file or commit you took it from"
            else:
                proof.append(plain(held))
        reason = "does not stand at the place beside it" if places else "has no place beside it"
        yield from (f"{BRIEF}:{row}: {what} {reason}" for what in lacking(claim, "\n".join(proof)))


def line_of(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def plain(text: str) -> str:
    """Returns:
        The text without entities and characters nobody sees, line by line.
    """
    rows = (html.unescape(line).replace("\n", " ") for line in text.split("\n"))
    return unicodedata.normalize("NFC", "".join(char for char in "\n".join(rows) if char.isprintable() or char.isspace()))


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


def visible(tag: re.Match[str]) -> str:
    """Returns:
        What a reader gets of a tag: its alt and title, else a gap between words.
    """
    told_of = [] if tag[0].startswith("<!") else READ_ALOUD.findall(tag[0])
    words = " ".join(" ".join(pair).strip().replace("\n", " ") for pair in told_of)
    return "\n" * tag[0].count("\n") + (f" {words} " if words else "" if INLINE.match(tag[0]) else " ")


def seen(one: Draft, text: str) -> str:
    """Returns:
        What a reader sees of the draft, line by line.
    """
    if not one.name.endswith(MARKUP):
        return text
    return plain(UNSEEN.sub(visible, text))


def unlisted(text: str) -> Iterator[str]:
    """Returns:
        Each line without the number that only counts it in a list from 1 on,
        a list for each indentation or one over all of them.
    """
    last, before = Counter(), 0
    for line in text.split("\n"):
        marker = LIST_MARKER.match(line)
        if marker and int(marker[2]) in (1, last[marker[1]] + 1, before + 1):
            last[marker[1]] = before = int(marker[2])
            yield line[marker.end():]
        else:
            yield line


def pattern(words: str) -> re.Pattern[str]:
    whole = re.sub(r"(?<=\d)[\s.,'\u2019](?=\d{3}(?!\d))", "", plain(words))
    parts = [re.sub("['\u2019]", "['\u2019]", re.escape(word)) for word in GAPS.split(whole) if word]
    parts = [re.sub(r"\d(?=(?:\d{3})+(?!\d))", lambda digit: digit[0] + GROUPS, part) for part in parts]
    return re.compile(rf"(?<![^\W_]){BETWEEN.join(parts)}s?(?![^\W_])", re.IGNORECASE)


def open_facts(text: str) -> list[Fact]:
    rows = [(row, FACT.fullmatch(line)) for row, line in enumerate(text.split("\n"), 1)]
    return [(row, pattern(next(filter(None, found.groups())))) for row, found in rows if found]


def due(text: str) -> set[int]:
    """Returns:
        The rows of listen.yml that must be readable facts: the first below
        open, each with a dash there, each with the key fact anywhere.
    """
    found, rows = OPEN.search(text), [COMMENT.sub("", line) for line in text.split("\n")]
    below = range(line_of(text, found.start()) + 1, line_of(text, found.end()) + 1) if found else ()
    filled = [row for row in below if rows[row - 1].strip()]
    return {*filled[:1], *(row for row in filled if DASH.match(rows[row - 1])), *(row for row, line in enumerate(rows, 1) if FACT_KEY.search(line))}


def unread(text: str) -> Iterator[str]:
    rows = [*text.split("\n"), ""]
    yield from (f'{LISTEN}:{row}: open is written as [] or as one - fact: "words" a line' for row, line in enumerate(rows, 1) if line.startswith("open:") and not CLOSED.fullmatch(line))
    for row in sorted(due(text)):
        if not (FACT.fullmatch(rows[row - 1]) and NEXT_KEY.match(rows[row])):
            yield f'{LISTEN}:{row}: an entry of open starts with - fact: "words" on one line'


def listed(text: str, key: str) -> list[str]:
    found = re.search(rf"^{key}:(.*)((?:\n[ \t]*(?:-[ \t].*|#.*)?(?=\n|$))*)", text, re.MULTILINE)
    if not found:
        return []
    value = COMMENT.sub("", found[1]).strip()
    flow = re.fullmatch(r"\[(.*)\]", value)
    entries = flow[1].split(",") if flow else [value] if value else re.findall(r"^[ \t]*-[ \t]+(.*)", found[2], re.MULTILINE)
    return [entry for entry in (COMMENT.sub("", entry).strip(" \t\"'") for entry in entries) if entry and "[" not in entry]


def slots(listen: str) -> set[str]:
    """Returns:
        CHANNEL/LANGUAGE of each draft listen.yml asks for.
    """
    languages = listed(listen, "languages")
    channels = [channel for channel in listed(listen, "channels") if channel.partition("/")[0] != CHANGELOG]
    return {channel if "/" in channel else f"{channel}/{language}" for channel in channels for language in languages}


def unasked(listen: str, drafts: list[Draft]) -> Iterator[str]:
    yield from (f"{LISTEN}: {key} names nothing as [a, b] or as one - a a line" for key in ("languages", "channels") if not listed(listen, key))
    wanted = slots(listen)
    yield from (f"{LISTEN}: asks for {slot}, no draft is named for it" for slot in sorted(wanted - {one.slot for one in drafts}))
    yield from (f"{one.name}: {LISTEN} asks for no {one.slot}" for one in drafts if one.slot not in wanted)


def published(repo: Path, listen: str, facts: list[Fact]) -> Iterator[str]:
    if git(repo, "ls-tree", "--name-only", "HEAD", ENTRIES):
        yield from told(plain(VERSION.split(git(repo, "show", f"HEAD:{ENTRIES}"), maxsplit=1)[0]), facts, ENTRIES)
    elif any(channel.partition("/")[0] == CHANGELOG for channel in listed(listen, "channels")):
        yield f"{LISTEN}: asks for the {CHANGELOG}, HEAD holds no {ENTRIES}"
    for name in git(repo, "rev-list", "--abbrev-commit", "HEAD", *UNPUSHED).split():
        shown = git(repo, "-c", "core.quotePath=false", "log", "-1", "--no-color", "--patch", "--text", "--remerge-diff", "--unified=0", "--format=%B%x00", name)
        words, _, patch = shown.partition("\0")
        added = "\n".join([words, *(line if line.startswith(("+", "diff ")) else "@" for line in patch.split("\n"))])
        brought = "\n@\n".join(plain(added.replace("\0", gap)) for gap in ("", " "))
        yield from (f"{name}: a push would publish the open fact of {LISTEN}:{source}" for source, fact in facts if fact.search(brought))


def shortened(found: re.Match[str]) -> str:
    link = found[0].rstrip(ENDS)
    return ("x" * LINK_LENGTH if "://" in link else link) + found[0][len(link):]


def length(text: str, unit: str) -> int:
    if unit == "w":
        return len(text.split())
    return len((LINK.sub(shortened, text) if unit == "c23" else text).strip())


def wording(one: Draft, text: str, known: Known) -> Iterator[str]:
    """Returns:
        What a line of the draft may not hold, open facts left out.
    """
    shown = masked(plain(seen(one, text)), known.facts)
    written = blanked(NAMESPACE, masked(plain(text), known.facts)) if one.name.endswith(MARKUP) else shown
    for row, (line, counted, source) in enumerate(zip(shown.split("\n"), unlisted(shown), written.split("\n"), strict=True), 1):
        at = f"{one.name}:{row}:"
        if EM_DASH in line:
            yield f"{at} em dash"
        yield from (f"{at} placeholder {found[0]}" for slot in (WORD_LEFT, SLOT) for found in slot.finditer(line))
        held, linked = numbers(counted), links(source)
        yield from (f"{at} {held[number]} is not in {BRIEF}" for number in sorted(held.keys() - known.numbers))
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
        yield from dict.fromkeys([*told(plain(text), known.facts, one.name), *told(plain(seen(one, text)), known.facts, one.name)])
        yield from wording(one, text, known)


def named(folder: Path, listen: str, drafts: list[Draft], facts: list[Fact]) -> list[str]:
    names = [*slots(listen), *(one.name for one in drafts), *(path.relative_to(folder).as_posix() for path in folder.rglob("*"))]
    return [f"a channel or draft is named after the open fact of {LISTEN}:{source}" for source, fact in facts if any(map(fact.search, names))]


def basics(repo: Path, folder: Path, listen: str) -> Iterator[str]:
    if folder.resolve().is_relative_to(repo.resolve()):
        yield f"{folder}: lies inside the repository, where a commit would publish it"
    yield from (f"{LISTEN}: no {key}" for key in KEYS if not re.search(rf"^{key}:", listen, re.MULTILINE))


def findings(repo: Path, folder: Path, drafts: list[Draft]) -> list[str]:
    brief, listen = (plain((folder / name).read_text(encoding="utf-8")) for name in (BRIEF, LISTEN))
    git(repo, "rev-parse", "--verify", "HEAD")
    facts = open_facts(listen)
    tag = TAG.search(listen)
    claims = "\n".join(claimed(line)[0] for line in brief.split("\n"))
    known = Known(set(numbers(claims)), set(links(claims)), facts)
    return named(folder, listen, drafts, facts) or [
        *basics(repo, folder, listen),
        *unread(listen),
        *unasked(listen, drafts),
        *published(repo, listen, facts),
        *told(brief, facts, BRIEF),
        *unproven(repo, masked(brief, facts), COMMENT.sub("", tag[1]) if tag else ""),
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
    parser.add_argument("files", nargs="*", type=draft, metavar="[CHANNEL/LANGUAGE:]FILE=MIN-MAXUNIT")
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
