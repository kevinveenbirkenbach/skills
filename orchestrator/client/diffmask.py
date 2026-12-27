from __future__ import annotations

import bisect
import itertools
import re

import hub_limits

VALUE_FLOOR = 6
VALUE_SEPARATOR = re.compile(r"[=:]")
VALUE_QUOTES = "\"'` \t"
VALUE_QUOTED = re.compile(r'"([^"]*)"|\'([^\']*)\'|`([^`]*)`')
ARMOUR = re.compile(r"-----BEGIN [A-Z0-9 ]+-----")
ARMOUR_END = re.compile(r"-----END [A-Z0-9 ]+-----")
HUNK = re.compile(r"@@ -([0-9]+)(?:,[0-9]+)? \+([0-9]+)(?:,[0-9]+)? @@")
Patterns = list[re.Pattern]
Spans = list[list[tuple[int, int]]]


def text_lines(text: str) -> list[str]:
    lines = text.split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def armour_lines(lines: list[str]) -> set[int]:
    """Returns:
        The numbers (from 0) of every line from an ARMOUR line through its
        ARMOUR_END line, through the last line when no end follows.
    """
    found, inside = set(), False
    for number, line in enumerate(lines):
        inside = inside or ARMOUR.search(line) is not None
        if inside:
            found.add(number)
            inside = ARMOUR_END.search(line) is None
    return found


def hit_spans(text: str, patterns: Patterns) -> Spans:
    """Returns:
        Per line of text (text_lines), the [start, end) columns that a match
        of a pattern covers, the whole line inside an armour block.
    """
    lines = text_lines(text)
    spans: Spans = [[] for _ in lines]
    starts = list(itertools.accumulate((len(line) + 1 for line in lines), initial=0))
    for number in armour_lines(lines):
        spans[number].append((0, len(lines[number])))
    for pattern in patterns:
        for match in pattern.finditer(text):
            for number in range(bisect.bisect_right(starts, match.start()) - 1, len(lines)):
                if starts[number] >= match.end():
                    break
                begin, end = max(match.start(), starts[number]) - starts[number], min(match.end(), starts[number] + len(lines[number])) - starts[number]
                if end > begin:
                    spans[number].append((begin, end))
    return spans


def merged(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for begin, end in sorted(spans):
        if found and begin <= found[-1][1]:
            found[-1] = (found[-1][0], max(found[-1][1], end))
        else:
            found.append((begin, end))
    return found


def mask_of(clear: str) -> str:
    return hub_limits.MASK if hub_limits.TOKEN.fullmatch(clear) else hub_limits.MASK_TEXT


def masked(line: str, spans: list[tuple[int, int]]) -> str:
    parts, at = [], 0
    for begin, end in merged(spans):
        parts += [line[at:begin], mask_of(line[begin:end])]
        at = end
    return "".join([*parts, line[at:]])


def masked_patch(lines: list[str], old: Spans, new: Spans) -> list[str]:
    """Args:
        lines: unified diff lines from the first hunk header on.
        old, new: hit_spans() of the old and the new text.

    Returns:
        The lines with every span of their old or new line masked; a
        context line takes the spans of both sides.
    """
    found, before, after = [], 0, 0
    for line in lines:
        hunk = HUNK.match(line)
        if hunk:
            before, after = int(hunk.group(1)) - 1, int(hunk.group(2)) - 1
            found.append(line)
            continue
        sign, spans = line[:1], []
        if sign in " -":
            spans += old[before]
            before += 1
        if sign in " +":
            spans += new[after]
            after += 1
        found.append(sign + masked(line[1:], spans) if spans else line)
    return found


def secret_values(line: str, spans: list[tuple[int, int]]) -> set[str]:
    """Returns:
        Per merged span of line: its text, the contents of every quoted
        string in it and, for a key=value or key: value match, the text
        after the first separator without quotes; each at least VALUE_FLOOR
        characters long, so a one-letter value never blanks a whole file.
    """
    found: set[str] = set()
    for piece in (line[begin:end] for begin, end in merged(spans)):
        found |= {piece.strip(), VALUE_SEPARATOR.split(piece, maxsplit=1)[-1].strip().strip(VALUE_QUOTES)}
        found |= {quoted for groups in VALUE_QUOTED.findall(piece) for quoted in groups}
    return {value for value in found if len(value) >= VALUE_FLOOR}


def values_index(values: set[str]) -> tuple[frozenset[str], dict[str, list[int]], frozenset[str]]:
    """Returns:
        (values, lengths, prefixes), built once for a whole file pair: the
        distinct value lengths, longest first, under each first VALUE_FLOOR
        characters, and those prefixes.

    A regex alternation or a startswith() per value is no index here: both
    try every value at each position, 10 s for 5000 values sharing a prefix
    over 175 KB; a set lookup per distinct length is not.
    """
    lengths: dict[str, set[int]] = {}
    for value in values:
        lengths.setdefault(value[:VALUE_FLOOR], set()).add(len(value))
    return frozenset(values), {prefix: sorted(found, reverse=True) for prefix, found in lengths.items()}, frozenset(lengths)


def value_spans(line: str, index: tuple[frozenset[str], dict[str, list[int]], frozenset[str]]) -> list[tuple[int, int]]:
    """Returns:
        The span of the longest value of values_index() starting at each
        position of line, overlapping ones included.
    """
    values, lengths, prefixes = index
    found: list[tuple[int, int]] = []
    for at in range(len(line) - VALUE_FLOOR + 1):
        prefix = line[at:at + VALUE_FLOOR]
        if prefix in prefixes:
            size = next((size for size in lengths[prefix] if line[at:at + size] in values), 0)
            if size:
                found.append((at, at + size))
    return found
