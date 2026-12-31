"""
Returns:
    pins_of: the files an operator command pins, each with its sha256.
    pages: the files a command card draws, every pinned one held against its
        pin.
    blocks: why the pins of a card keep it from being accepted.
"""

from __future__ import annotations

import os
import re

from .payloads import drawn, filemarks, shown_files, words_of

PIN = "--pin"
END = "--"
DIGEST = re.compile(r"[0-9a-fA-F]{64}")
MISMATCH = "mismatch"
MISSING = "missing"
UNPROVEN = "unproven"
WORDS = {
    MISMATCH: "script differs from its pin",
    MISSING: "the pinned script is missing",
    UNPROVEN: "the pinned script cannot be held against its pin",
}


def pair_of(words: list[str]) -> tuple[str, str] | None:
    """Args:
        words: the up to two words behind a --pin.

    Returns:
        The (path, sha256) they name, as <path>=<sha256>, split at its last
        =, or as pins.py run takes them, one word each; None for a --pin of
        another tool, which names no absolute path with a sha256.
    """
    path, _, digest = words[0].rpartition("=") if words else ("", "", "")
    pairs = [(path, digest), *([tuple(words)] if len(words) == 2 else [])]
    return next(((name, mark.lower()) for name, mark in pairs if os.path.isabs(name) and DIGEST.fullmatch(mark)), None)


def pins_of(command: str) -> list[tuple[str, str]]:
    """Returns:
        The (path, sha256) pairs of the --pin options a command lists before
        its -- separator; one without a separator lists only pairs of the
        form <path>=<sha256>.
    """
    words = words_of(command)
    head = words[: words.index(END)] if END in words else words
    reach = 3 if END in words else 2
    found = [pair_of(head[at + 1 : at + reach]) for at, word in enumerate(head) if word == PIN]
    return [pair for pair in found if pair is not None]


def placed(path: str) -> str:
    return path if ".." in path.split("/") else os.path.normpath(path)


def judged(path: str, digest: str, entry: dict | None) -> dict:
    """Args:
        digest: the sha256 path is pinned with.
        entry: what the runner listed at path, None when it listed nothing.

    Returns:
        The page of the pinned file: its entry as drawn() gives it, with the
        sha256 its mark proves, `pinned` and `pin`, "" when both agree, else
        MISMATCH, MISSING or UNPROVEN; the first two are its state too, and
        a mismatch keeps the content it was read with. A path nobody looked
        at is UNPROVEN, since it may well lie there.
    """
    page = {"path": path, "state": MISSING, "reason": WORDS[MISSING], "why": "", "size": 0, "content": "", "sha256": "", "pinned": digest, "pin": MISSING}
    if entry is None:
        return {**page, "state": shown_files.REFUSED, "reason": WORDS[UNPROVEN], "pin": UNPROVEN}
    if entry["state"] == shown_files.QUIET:
        return page
    page.update(drawn([entry])[0])
    if not entry["mark"].startswith(filemarks.CONTENT):
        return {**page, "pin": UNPROVEN}
    found = entry["mark"].removeprefix(filemarks.CONTENT)
    if found == digest:
        return {**page, "sha256": found, "pin": ""}
    return {**page, "sha256": found, "state": MISMATCH, "reason": WORDS[MISMATCH], "pin": MISMATCH}


def pages(command: str, files: list[dict]) -> list[dict]:
    """Args:
        command: the command of an operator row.
        files: shown_files.listed() of it, as the runner told the hub.

    Returns:
        drawn() of the files, each one the command pins judged() instead,
        in the order listed; a pinned file nobody listed comes last.
    """
    pins = {placed(path): digest for path, digest in pins_of(command)}
    listed = {entry["path"] for entry in files}
    shown = [page for entry in files for page in ([judged(entry["path"], pins[entry["path"]], entry)] if entry["path"] in pins else drawn([entry]))]
    return [*shown, *(judged(path, digest, None) for path, digest in pins.items() if path not in listed)]


def blocks(files: list[dict]) -> str:
    """Args:
        files: pages() of a card, or the diff of a merge preview.

    Returns:
        Why the card cannot be accepted: the first pinned script that
        differs from its pin, is missing or cannot be held against it, with
        its path; "" when every pin holds.
    """
    page = next((page for page in files if page.get("pin")), None)
    return "" if page is None else f"{WORDS[page['pin']]}: {page['path']}"
