"""What the memory holds of the changed parts of files, for the lenses that judge files."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

import parsers
import review_lenses
import review_memory
import review_parts
import review_rules
import review_scope
import review_store
import review_tiers
import review_words

Parts = dict[str, list[review_parts.Part]]
TEXT = "text"


def records(connection: sqlite3.Connection, lens: review_lenses.Lens, parts: Parts, contexts: dict[str, str]) -> tuple[dict[review_parts.Part, str], dict[review_parts.Part, dict | None]]:
    """Args:
        parts: per file the parts the lens judges.
        contexts: per file the digest of the rules of the repository that
            apply to it.

    Returns:
        Per part the key new findings get, and what the memory holds of it.
    """
    versions, keys = {}, {}
    for path, own in parts.items():
        kinds = review_rules.kinds(path)
        if kinds not in versions:
            versions[kinds] = review_lenses.versions(lens, [path])
        for part in own:
            keys[part] = [review_memory.file_key(lens.name, version, path, part.digest, contexts[path] if lens.standards else "") for version in versions[kinds]]
    found = review_store.fetched(connection, "files", [key for each in keys.values() for key in each])
    return {part: each[0] for part, each in keys.items()}, {part: review_words.first(found, each) for part, each in keys.items()}


def judged(connection: sqlite3.Connection, parts: Parts, contexts: dict[str, str], need: tuple[dict | None, list[str]]) -> dict[review_parts.Part, list]:
    """Returns:
        Per part both judges of a larger tier reviewed at the level a SMALL
        review's reviewer needs, their findings together, so such a part is
        never reviewed again in SMALL.
    """
    held = [records(connection, lens, parts, contexts)[1] for lens in review_lenses.JUDGES]
    return {part: [entry for each in held for entry in each[part]["value"]] for part in held[0] if all(review_tiers.kept(each[part], *need) for each in held)}


def standing(part: review_parts.Part, entry: dict) -> dict:
    """Returns:
        A finding kept with the part at the line it stands at now.
    """
    return entry if TEXT in entry or entry.get("line") is None else {**entry, "line": part.wide.start + entry["line"]}


def lacking(parts: Parts, stored: dict[review_parts.Part, list]) -> Parts:
    return {path: [part for part in own if part not in stored] for path, own in parts.items()}


def file_state(connection: sqlite3.Connection, lens: review_lenses.Lens, parts: Parts, contexts: dict[str, str], need: tuple[dict | None, list[str]]) -> dict:
    keys, held = records(connection, lens, parts, contexts)
    stored = {part: record["value"] for part, record in held.items() if review_tiers.kept(record, *need)}
    if lens.name == review_lenses.REVIEWER.name:
        stored = {**judged(connection, lacking(parts, stored), contexts, need), **stored}
    due = [part for part in keys if part not in stored]
    found = [standing(part, entry) for part, entries in stored.items() for entry in entries]
    return {"lens": lens, "version": review_lenses.versions(lens, parts)[0], "keys": keys, "required": need[0], "due": due, "missing": list(dict.fromkeys(part.path for part in due)),
            "findings": found, "skipped": None}


def placed(due: list[review_parts.Part], entry: dict, flagged: Callable[[dict], str]) -> list[tuple[review_parts.Part, dict]]:
    """Returns:
        The parts a finding is kept with, each with what is kept there.
    """
    here = [part for part in due if part.path == entry["path"]]
    owner = review_parts.holding(here, entry["line"])
    if owner is not None:
        return [(owner, {**entry, "line": entry["line"] - owner.wide.start})]
    text = flagged(entry)
    return [(part, {**entry, TEXT: text}) for part in (here if here else due)]


def refuse_late(item: dict, entries: list[dict]) -> None:
    """Args:
        item: file_state() of a lens.

    Raises:
        ValueError: the lens has nothing left to judge, and the memory does
            not hold one of its findings.
    """
    known = [{name: value for name, value in entry.items() if name != TEXT} for entry in item["findings"]]
    late = [] if item["due"] else [entry for entry in entries if entry not in known]
    if late:
        raise ValueError(f"nothing is left to judge for {item['lens'].name}, so {len(late)} finding(s) have no place")


def rows(item: dict, entries: list[dict], flagged: Callable[[dict], str]) -> list[tuple[str, list[dict], dict | None]]:
    """Args:
        item: file_state() of the lens.
        flagged: says of a finding the text of its line, "" for none.

    Returns:
        The record of every part the lens had to judge. A finding inside a
        part is kept with it, by its place in it; one outside of them with
        every part of its file, or of the change, so it lasts as long as one
        of them, by the text of its line.

    Raises:
        ValueError: as refuse_late().
    """
    refuse_late(item, entries)
    kept = {part: [] for part in item["due"]}
    for entry in entries:
        for part, held in placed(item["due"], entry, flagged):
            kept[part].append(held)
    return [(item["keys"][part], found, item["required"]) for part, found in kept.items()]


def nearest(lines: list[str], text: str, line: int) -> int | None:
    return min((at for at, row in enumerate(lines, 1) if row == text), key=lambda at: abs(at - line), default=None)


def settled(repo: Path, files: dict[str, str], findings: list[dict]) -> list[dict]:
    """Args:
        files: review_scope.changed() of the change.

    Returns:
        The findings once each, those kept by the text of their line at the
        line that holds it now. One whose line is gone from the changed file
        is dropped, as the line that took its place is judged anew.
    """
    found = {}
    for entry in {json.dumps(entry, sort_keys=True): entry for entry in findings}.values():
        plain = {name: value for name, value in entry.items() if name != TEXT}
        if entry.get(TEXT) and entry["path"] in files:
            plain["line"] = nearest(review_scope.rows(repo, files[entry["path"]]), entry[TEXT], entry["line"])
            if plain["line"] is None:
                continue
        found.setdefault(json.dumps(plain, sort_keys=True), plain)
    return list(found.values())


def content(parts: list[review_parts.Part], entry: dict, blob: str) -> str:
    """Args:
        parts: the parts of the finding's file.
        blob: the file after the change.

    Returns:
        What a verdict on the finding holds for: the part its line stands
        in, for a script lens with its message, as it measures more than the
        part; the whole file outside of every part.
    """
    part = review_parts.holding(parts, entry["line"])
    if part is None:
        return blob
    return f"{part.digest}\0{entry['message']}" if entry["lens"] in review_lenses.MEASURED else part.digest


def flagged(found: dict, entry: dict) -> str:
    """Returns:
        The text of the line a finding flags, "" for none and for a file no
        lens reads.
    """
    blob = found["files"].get(entry["path"], "")
    return review_scope.line_text(found["repo"], blob, entry["line"]) if blob and entry["path"] not in found["left_out"] else ""


def keyed(found: dict, findings: list[dict], sent: str) -> list[dict]:
    """Args:
        sent: review_scope.sent(), the key of a file nobody could search, so
            a verdict on it holds for these commits alone.
    """
    out = []
    for entry in findings:
        path = entry["path"]
        held = sent if entry["rule"] == parsers.UNREAD else content(found["parts"].get(path, []), entry, found["files"].get(path, ""))
        out.append({**entry, "key": review_memory.finding_key(entry, held, flagged(found, entry))})
    return out
