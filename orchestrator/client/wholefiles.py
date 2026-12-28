"""Args:
    found: the diff entry of a changed path.
    pair: its old and its new side.

Returns:
    whole: the whole text of both sides for the File mode, no secret of one
        place or one side in clear at another.
"""

from __future__ import annotations

import hub_limits
from diffmask import (
    Patterns,
    hit_spans,
    mask_of,
    masked,
    merged,
    secret_values,
    text_lines,
    value_spans,
    values_index,
)
from fileforms import escaped
from plumbing import Contents, Pair, gitlink
from secretrules import Rules, any_pattern, rule_patterns

ValueIndex = tuple[frozenset[str], dict[str, list[int]], frozenset[str]]


def whole(found: dict, pair: Pair, contents: Contents, rules: Rules | None) -> dict | None:
    """Args:
        found: the diff entry of the path, without its patch.
        pair: the path's old and new side, None where it does not exist.

    Returns:
        {"old", "new"}: the whole text of each side masked by
        masked_texts(), at least as far as its patch; None for a
        side that does not exist. None for a binary or withheld file, a
        gitlink, a side over BLOB_LIMIT or one sandbox_paths denies.
    """
    if found["status"] == "B" or found["note"] == hub_limits.WITHHELD or not any_pattern(rules) or any(map(gitlink, pair)):
        return None
    texts = side_texts(pair, contents)
    if texts is None:
        return None
    old, new = masked_texts(texts, rule_patterns(found["path"], rules))
    return {"old": old, "new": new}


def side_texts(pair: Pair, contents: Contents) -> list[str | None] | None:
    """Returns:
        The escaped() text of each side, None for one that does not exist;
        None when a side was not read.
    """
    found = [None if side is None else contents.get(side[1]) for side in pair]
    if any(side is not None and text is None for side, text in zip(pair, found, strict=True)):
        return None
    return [None if text is None else escaped(text) for text in found]


def masked_texts(texts: list[str | None], patterns: Patterns) -> list[str | None]:
    """Args:
        texts: the old and the new whole text, None for a missing side.

    Returns:
        Each text with every line whose text some side covers by a secret
        span masked: partly by those spans when every occurrence of that
        line text on both sides carries the same spans, else whole; and
        every occurrence anywhere in either text of a secret_values() of
        either side masked, so no secret of one place or one side ships in
        clear at another.
    """
    sides = [None if text is None else list(zip(text_lines(text), hit_spans(text, patterns), strict=True)) for text in texts]
    pairs = [pair for side in sides if side is not None for pair in side]
    covered = covered_lines(pairs)
    values = secret_index(pairs)
    return [None if side is None else "\n".join(shown_line(line, covered.get(line, set()), values) for line, _ in side) for side in sides]


def secret_index(pairs: list[tuple[str, list[tuple[int, int]]]]) -> ValueIndex:
    return values_index({value for line, spans in pairs if spans for value in secret_values(line, spans)})


def shown_line(line: str, kinds: set[tuple[tuple[int, int], ...]], values: ValueIndex) -> str:
    """Args:
        kinds: the different span sets covered_lines() gives of the line.
        values: the secret_index() of both sides.
    """
    if len(kinds) > 1:
        return mask_of(line)
    spans = [*(span for kind in kinds for span in kind), *value_spans(line, values)]
    return masked(line, spans) if spans else line


def covered_lines(pairs: list[tuple[str, list[tuple[int, int]]]]) -> dict[str, set[tuple[tuple[int, int], ...]]]:
    """Args:
        pairs: each line of both sides with the secret spans in it.

    Returns:
        The different span sets of every line text some occurrence covers.
    """
    seen: dict[str, set[tuple[tuple[int, int], ...]]] = {}
    for line, spans in pairs:
        seen.setdefault(line, set()).add(tuple(merged(spans)))
    return {line: kinds for line, kinds in seen.items() if any(kinds)}
