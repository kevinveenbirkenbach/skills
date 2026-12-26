from __future__ import annotations

import re
from collections.abc import Callable, Collection
from html import unescape
from pathlib import PurePosixPath
from posixpath import basename, dirname, join, normpath
from urllib.parse import unquote

from quickcheck.staged import Finding, Staged

SKILL_WORDS = 600
MARKDOWN = frozenset({".md", ".markdown"})
FENCE = re.compile(r"^[ \t]*(?:[-*+>] *|\d+[.)] *)*(`{3,}(?![^\n]*`)|~{3,})")
MASKED = re.compile(r"<!--.*?-->|(?<!`)(`+)(?!`)(?:(?!\n\s*\n).)+?(?<!`)\1(?!`)", re.DOTALL)
TARGET = r"<[^<>\n]*>|[^\s()<>]+(?:\([^\s()]*\)[^\s()<>]*)*"
LINK = re.compile(
    rf"""\]\(\s*(?P<inline>{TARGET})(?:\s+(?:"[^"]*"|'[^']*'|\([^()]*\)))?\s*\)"""
    rf"""|^ {{0,3}}\[(?!\^)[^\]\n]+\]:[ \t]*(?P<reference>{TARGET})(?=[ \t]*(?:["'(][^\n]*)?\r?$)"""
    r"""|<(?:a|img|source)\b[^>]*?\s(?:href|src)=["'](?P<html>[^"'\n]+)["']""",
    re.MULTILINE,
)
ELSEWHERE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:|[/#?]")
PLACEHOLDER = re.compile(r"[{}$*…]|\.\.\.")
ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
REQUIREMENTS = "docs/requirements"
REQUIREMENT = re.compile(rf"{REQUIREMENTS}/\d+-[^/]+\.md")
HEADING = re.compile(r"^# +(.+?) *$", re.MULTILINE)


def blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match[0])


def visible(text: str) -> str:
    """Returns:
        text with fenced code, code spans and HTML comments blanked, every
        line where it was.
    """
    lines, fence = [], None
    for line in text.split("\n"):
        mark = FENCE.match(line)
        closes = mark is not None and fence is not None and mark[1].startswith(fence) and not line[mark.end():].strip("`~ \t\r")
        lines.append("" if mark or fence else line)
        if closes:
            fence = None
        elif mark and fence is None:
            fence = mark[1]
    return MASKED.sub(blank, "\n".join(lines))


def relative_links(path: str, text: str) -> list[tuple[int, str, str]]:
    """Returns:
        The line, the link as written and the path of the repository it names,
        for each relative link; a link that leaves the repository and one with
        a placeholder name no file of it.
    """
    shown = visible(text)
    found = []
    for match in LINK.finditer(shown):
        written = match[match.lastgroup].strip("<>")
        if ELSEWHERE.match(written) or PLACEHOLDER.search(written):
            continue
        target = normpath(join(dirname(path), unquote(re.split(r"[#?]", unescape(ESCAPED.sub(r"\1", written)))[0])))
        if target != ".." and not target.startswith("../"):
            found.append((shown.count("\n", 0, match.start(match.lastgroup)) + 1, written, target))
    return found


def folders(paths: frozenset[str]) -> set[str]:
    known = {"."}
    for path in paths:
        while (path := dirname(path)) and path not in known:
            known.add(path)
    return known


def dead_links(staged: Staged, path: str, exists: Callable[[str], bool], lost: Collection[str]) -> list[Finding]:
    fresh = path in staged.status and staged.status[path] == "A"
    added = staged.added.get(path, set())
    found = []
    for line, written, target in relative_links(path, staged.text(path)):
        if target in lost:
            found.append(Finding(path, line, "link", f"{written} leads nowhere, this change deletes {target}", "point the link to the new place or remove it"))
        elif (fresh or line in added) and not exists(target):
            found.append(Finding(path, line, "link", f"{written} leads nowhere", f"{target} is not in the repository: correct the path or stage the file"))
    return found


def links(staged: Staged) -> list[Finding]:
    """Returns:
        Every relative link that leads nowhere because of the change: it
        stands on an added line or in a new or moved file, or a staged
        deletion took its target away, in whatever Markdown file it stands.
        A link that was dead before stays unnamed, and what lies in a
        submodule or behind a linked folder is taken as there.
    """
    gone = staged.gone()
    paths = [path for path in staged.regular if path.lower().endswith(tuple(MARKDOWN))] if gone else staged.suffixed(MARKDOWN)
    if not paths:
        return []
    known = staged.tracked | folders(staged.tracked)
    lost = {*gone, *folders(frozenset(gone))} - known
    unseen = staged.tracked - staged.regular

    def exists(target: str) -> bool:
        return target in known or not unseen.isdisjoint(map(str, PurePosixPath(target).parents))

    return [finding for path in paths for finding in dead_links(staged, path, exists, lost)]


def unlisted(staged: Staged, new: list[str]) -> list[Finding]:
    index = f"{REQUIREMENTS}/README.md"
    if index not in staged.regular:
        return []
    listed = {target for _, _, target in relative_links(index, staged.text(index))}
    found = []
    for path in new:
        if path not in listed:
            title = HEADING.search(staged.text(path))
            line = f"- [{title[1] if title else basename(path)}]({basename(path)})"
            found.append(Finding(path, 1, "requirement", f"{index} has no line for it", f"add `{line}` to {index}"))
    return found


def number(path: str) -> int:
    return int(basename(path).split("-")[0])


def taken_numbers(staged: Staged, new: list[str]) -> list[Finding]:
    every = sorted((path for path in staged.tracked if REQUIREMENT.fullmatch(path)), key=lambda path: (path in new, path))
    found = []
    for path in new:
        owner = next(other for other in every if number(other) == number(path))
        if owner != path:
            free = max(map(number, every)) + 1
            found.append(Finding(path, 1, "requirement", f"number {number(path)} is taken by {owner}", f"rename it to the next free number, {free}"))
    return found


def requirements(staged: Staged) -> list[Finding]:
    new = [path for path in staged.new() if REQUIREMENT.fullmatch(path)]
    return unlisted(staged, new) + taken_numbers(staged, new)


def skill_words(staged: Staged) -> list[Finding]:
    found = []
    for path in staged.files():
        if basename(path) != "SKILL.md":
            continue
        text = staged.text(path)
        words = list(re.finditer(r"\S+", text))
        if len(words) > SKILL_WORDS:
            line = text.count("\n", 0, words[SKILL_WORDS].start()) + 1
            found.append(Finding(path, line, "skill-words", f"{len(words)} words, {len(words) - SKILL_WORDS} over the limit of {SKILL_WORDS}, which this line passes", "move detail into a file beside it that the skill names"))
    return found
