"""What a reader of a lens gets: its rules, the parts it has to judge and large files by name."""

from __future__ import annotations

import re
from pathlib import Path

import review_lenses
import review_parts
import review_rules
import review_scope
import review_words

LARGE = 200 * 1024
LARGE_DATA = 50 * 1024
GENERATED = re.compile(r"(^|/)go\.sum$|\.min\.(js|css)$|\.pb\.go$|_pb2\.py$")
MARKED = re.compile(r"@generated\b|\bDO NOT EDIT\b")
FIRST_LINES = 5
LINE_CHARS = 200
SHOWN = 20


def capped(names: list[str]) -> str:
    more = [f"+{len(names) - SHOWN} more"] if len(names) > SHOWN else []
    return ", ".join([*names[:SHOWN], *more])


def data(path: str, first: list[str]) -> bool:
    """Args:
        first: the first lines of the file.

    Returns:
        Whether the file holds data or a program wrote it, by its name or by
        what its first lines say.
    """
    kinds = review_rules.kinds(path)
    held = not kinds.isdisjoint({review_rules.DATA, review_rules.SETTINGS}) and review_rules.PROGRAMS not in kinds
    return held or bool(GENERATED.search(path)) or any(MARKED.search(line) for line in first)


def told(text: str, nothing: str) -> str:
    return text if text else nothing


def places(parts: list[review_parts.Part]) -> str:
    spans = [(part.own.start, max(part.own.start, part.own.stop - 1)) for part in parts if part.hunk is not None]
    return told(capped([f"{start}" if start == end else f"{start}-{end}" for start, end in spans]), "none, only its mode")


def named(repo: Path, change: review_parts.Change, parts: list[review_parts.Part], sizes: dict[str, int]) -> str | None:
    """Args:
        parts: the parts of the change the reader has to judge.
        sizes: the bytes of its blobs.

    Returns:
        The file by path, size, checksum, changed lines and first lines when
        it is too large to quote, before the change or after it, else None.
    """
    size = max([0, *(sizes[blob] for blob in (change.old, change.new) if blob in sizes)])
    if size <= LARGE_DATA:
        return None
    first = review_scope.rows(repo, change.new)[:FIRST_LINES]
    if size <= LARGE and not data(change.path, first):
        return None
    about = f"{change.path}: {sizes[change.new]} bytes, checksum {change.new}, changed: {places(parts)}"
    return "\n".join([about, *(f"| {line[:LINE_CHARS]}" for line in first)])


def quotes(found: dict, item: dict) -> list[str]:
    """Returns:
        The parts the lens has to judge, then the large files among them.
    """
    changes, due = found["changes"], {}
    for part in item["due"]:
        due.setdefault(part.path, []).append(part)
    sizes = review_scope.sizes(found["repo"], [blob for path in due for blob in (changes[path].old, changes[path].new)])
    large = {path: text for path, parts in due.items() if (text := named(found["repo"], changes[path], parts, sizes)) is not None}
    hunks = [review_parts.quoted(changes[path], parts) for path, parts in due.items() if path not in large]
    listed = [review_words.LARGE.format(range=" ".join(review_scope.diff_args(found["scope"]))), *large.values()] if large else []
    return [*(hunks if hunks else ["none"]), *listed]


def brief(found: dict, item: dict, run: tuple[str, str, str]) -> str:
    """Args:
        found: review.py state().
        item: file_state() of the lens in it.
        run: the model, effort and task class the subagent is spawned with.

    Returns:
        The subagent's brief: only the parts the memory lacks, the large
        files by name and the index of the sections it may cite, of the rules
        that apply to its files alone, never a whole standards document.
    """
    lens, paths = item["lens"], item["missing"]
    repository = found["rules"] if lens.standards else []
    rules = review_rules.applying([*repository, *review_lenses.rules(lens)], paths)
    left = [f"{path} ({reason})" for path, reason in sorted(found["left_out"].items())]
    return "\n".join([
        f"task-class: {run[2]}",
        f"model: {run[0]}; effort: {run[1]}",
        review_words.ORDER.format(lens=lens.name, spec=found["scope"].spec),
        f"Files: {', '.join(paths) or 'none'}",
        *([f"Left out, no reader gets them: {capped(left)}"] if left else []),
        review_words.CITE.format(source=told(", ".join(dict.fromkeys(str(rule.root) for rule in rules)), "none")),
        told(review_rules.index(rules, paths), "none"),
        "Hunks:",
        *quotes(found, item),
        review_words.ANSWER,
    ])
