"""What is looked up in one package of the norm before a line or a page sees it (requirement 464)."""

from __future__ import annotations

import importlib.util
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import IO

import cloudunpack

ORDERED = ("owner", "repository", "branch", "base", "skills")
TESTS = ("passed", "failed", "failed_before", "skipped")
CHECKS = ("static", "quality", "medusa", "lenses")
ENDS = ("passed", "failed", "not run")
E2E = (*ENDS, "running", "line", "none")
HANDOVER, PATCH = "HANDOVER.md", "commits.patch"
SCANNER = Path("kvb-check-leaks") / "scripts" / "leaks.py"
WORDS = Path("kvb-check-leaks") / "scripts" / "public_text.py"
NO_SCANNER = "nobody could look for secrets: kvb-check-leaks is not installed"
LINE_BYTES = 1 << 16
PLACES = 20
FILES = 200
SHOWN = 1 << 16
READ = 1 << 20
HUNK = re.compile(rb"@@ -\d")
WITHIN = (b" ", b"+", b"-", b"@", b"\\")
SECTION = re.compile(r"^diff --git a/(.{1,300}?) b/")
HEADING = re.compile(r"^## +(\S.*)$", re.MULTILINE)


def differs(profile: dict, order: dict) -> list[str]:
    """Args:
        order: the order whose number sealed the package; one written before
            an order named everything is compared by what it names.

    Returns:
        The names the package fills in otherwise than its order.
    """
    return [name for name in ORDERED if name in order and profile.get(name) != order[name]]


def script(skills: Path, name: Path) -> ModuleType | None:
    """Args:
        skills: the folder the skills are installed in.
        name: SCANNER, or another script below it.

    Returns:
        The script as a module, None while it is not installed.
    """
    file = skills / name
    spec = importlib.util.spec_from_file_location(f"kvb_cloudshelf_{file.stem}", file)
    if spec is None or not file.is_file():
        return None
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def lines(held: IO[bytes]) -> Iterator[tuple[int, bytes]]:
    """Returns:
        (number, words) of each line to the end of the part, without its zero
        bytes, so nothing hides behind one or between them; one longer than
        LINE_BYTES comes in pieces that overlap, so no secret hides on a cut.
    """
    number, tail = 1, b""
    while raw := held.readline(LINE_BYTES):
        chunk = raw.replace(b"\0", b"")
        yield number, tail + chunk
        ended = chunk.endswith(b"\n")
        number, tail = (number + 1, b"") if ended else (number, (tail + chunk)[-256:])


def placed(raw: bytes, below: bool, body: bool) -> tuple[bool, bool]:
    """Args:
        below: whether the line before stands below the head of a file.
        body: whether it stands in a hunk.

    Returns:
        The same two of this line.
    """
    below = not raw.startswith(b"From ") and (below or raw.startswith(b"diff --git "))
    return below, below and (body or HUNK.match(raw) is not None) and raw.startswith(WITHIN) and raw != b"-- \n"


def brought(held: IO[bytes]) -> Iterator[tuple[int, bytes]]:
    """Returns:
        The lines() of a patch it brings itself: its messages and names, and
        of its hunks the added ones, as the others stand in the repository
        already. A hunk stands below the head of a file and never in a
        message. A line that comes in pieces counts by its first words.
    """
    below, body, own, last = False, False, True, 0
    for number, raw in lines(held):
        if raw and number != last:
            below, body = placed(raw, below, body)
            own, last = not body or raw.startswith(b"+"), number
        if own:
            yield number, raw


def leaking(package: zipfile.ZipFile, skills: Path) -> list[str]:
    """Args:
        skills: as script() takes it.

    Returns:
        "<file> line <n>: <kind>" of at most PLACES places in the package that
        look like a secret, never its value. Of the patch what it brings
        counts. Every part is read to its end, so one that does not read ends
        here and is not kept.
    """
    found = script(skills, SCANNER)
    if found is None:
        return [NO_SCANNER]
    places: dict[str, None] = {}
    for name in package.namelist():
        with cloudunpack.opened(package, name) as held:
            for number, raw in brought(held) if name == PATCH else lines(held):
                if len(places) < PLACES:
                    places |= dict.fromkeys(f"{name} line {number}: {kind}" for kind in found.line_findings(raw.decode("utf-8", "replace")))
    return [*places][:PLACES]


def report(profile: dict) -> dict:
    """Returns:
        {tests, checks, e2e, private}: what the agent reports of its own
        checks, in the words of the norm alone, as nobody looked for secrets
        in any other; tests is None when it holds anything but four numbers.
    """
    tests, checks = profile.get("tests"), profile.get("checks")
    counted = isinstance(tests, dict) and all(type(tests.get(name)) is int and tests[name] >= 0 for name in TESTS)
    return {
        "tests": {name: tests[name] for name in TESTS} if counted else None,
        "checks": {name: checks[name] for name in CHECKS if checks.get(name) in ENDS} if isinstance(checks, dict) else {},
        "e2e": profile["e2e"] if profile.get("e2e") in E2E else "", "private": profile.get("private") is True,
    }


def asked(text: str) -> list[dict]:
    """Returns:
        {title, text} of each question of a QUESTIONS.md.
    """
    marks = [*HEADING.finditer(text)]
    ends = [*(mark.start() for mark in marks), len(text)][1:]
    return [{"title": mark.group(1).strip(), "text": text[mark.end():end].strip()} for mark, end in zip(marks, ends, strict=True)]


def changed(text: str) -> list[dict]:
    """Args:
        text: the start of a patch.

    Returns:
        {path, added, removed} of the first FILES files it touches.
    """
    found: dict[str, list[int]] = {}
    path, body = "", False
    for line in text.splitlines():
        section = SECTION.match(line)
        if section:
            path, body = section.group(1), False
            if len(found) < FILES:
                found.setdefault(path, [0, 0])
        elif line.startswith("@@"):
            body = True
        elif line == "-- ":
            body = False
        elif body and path in found and line[:1] in ("+", "-"):
            found[path][line[0] == "-"] += 1
    return [{"path": path, "added": added, "removed": removed} for path, (added, removed) in found.items()]


def text_of(package: zipfile.ZipFile, name: str, most: int) -> tuple[str, bool]:
    """Returns:
        (the first most bytes of a part as text, whether there is more), and
        ("", False) without the part.
    """
    if name not in package.namelist():
        return "", False
    with package.open(name) as held:
        data = held.read(most + 1)
    return data[:most].decode("utf-8", "replace"), len(data) > most


def shown(file: Path, questions: str) -> dict:
    """Args:
        file: a package read() of the store part let pass.
        questions: the name of its part with the questions.

    Returns:
        {handover, questions, files, patch, more}: the texts a page may show,
        each cut at SHOWN bytes, and the files of the first READ bytes of the
        patch; more names the parts that were cut.
    """
    with zipfile.ZipFile(file) as package:
        handover, long = text_of(package, HANDOVER, SHOWN)
        asks, many = text_of(package, questions, SHOWN)
        patch, wide = text_of(package, PATCH, READ)
    cut = [name for name, over in ((HANDOVER, long), (questions, many), (PATCH, wide or len(patch) > SHOWN)) if over]
    return {"handover": handover, "questions": asked(asks), "files": changed(patch), "patch": patch[:SHOWN], "more": cut}
