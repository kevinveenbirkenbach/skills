#!/usr/bin/env python3
"""
Args:
    BRANCH: reads the hand-back from the body of BRANCH's last commit in the
        repository at the working directory: a cloud lane's cloud/<topic>
        branch, or a local lane's once it committed.
    --message FILE: reads it from a local lane's final message, saved in
        FILE, instead.

Returns:
    The block on stdout, at most LINES lines: the last HEADER line and the
    lines after it up to the first blank one. Each label of FIELDS starts a
    line `<label>: <value>`; a line without a label continues the field
    above. brief.py prints template() as the lane's answer format.

Exit codes:
    0 a complete block, 1 refused: no block, more than LINES lines, or a
    field missing, empty or still its template hint, each named; 2 usage
    error, or a branch or file that cannot be read.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HEADER = "Hand-back:"
LINES = 15
FIELDS = (
    ("Verdict", "ready, proposal or abandoned, and why"),
    ("Score", "the two lines of kvb-check-score's score.py, verbatim"),
    ("Evidence", "the strongest proof lines, each marked proven or derived"),
    ("Residuals", "what keeps each number below 100, or none"),
    ("CI runs", "the run URLs or ids, or none"),
    ("Commands", "the commands that produced the evidence"),
)
LABELS = dict(FIELDS)
REFUSED, USAGE = 1, 2


class Refused(Exception):
    pass


def template() -> list[str]:
    return [HEADER, *(f"{label}: <{hint}>" for label, hint in FIELDS)]


def block(text: str) -> list[str]:
    """Returns:
        The stripped lines of the last hand-back block in text.

    Raises:
        Refused: text holds no HEADER line.
    """
    lines = [line.strip() for line in text.splitlines()]
    starts = [number for number, line in enumerate(lines) if line == HEADER]
    if not starts:
        raise Refused(f"no hand-back block: no line {HEADER!r}")
    found = lines[starts[-1]:]
    return found[: found.index("")] if "" in found else found


def fields(lines: list[str]) -> dict[str, str]:
    """Args:
        lines: a block() whose first line is HEADER.

    Returns:
        Each label's value, its continuation lines joined with spaces.
    """
    found, label = {}, None
    for line in lines[1:]:
        head, colon, rest = line.partition(":")
        if colon and head in LABELS:
            label = head
            found[label] = f"{found.get(label, '')} {rest}".strip()
        elif label:
            found[label] = f"{found[label]} {line}".strip()
    return found


def checked(text: str) -> list[str]:
    """Returns:
        The hand-back block of text.

    Raises:
        Refused: no block, more than LINES lines, or a field missing, empty
            or still its template hint, naming each such field.
    """
    lines = block(text)
    if len(lines) > LINES:
        raise Refused(f"the hand-back holds {len(lines)} lines, at most {LINES}")
    found = fields(lines)
    missing = [label for label, hint in FIELDS if found.get(label, "") in ("", f"<{hint}>")]
    if missing:
        raise Refused(f"the hand-back lacks {', '.join(missing)}")
    return lines


def commit_body(branch: str) -> str:
    """Raises:
        OSError: git cannot read the last commit of branch.
    """
    done = subprocess.run(["git", "log", "-1", "--format=%B", "--end-of-options", branch, "--"], capture_output=True, text=True, check=False)
    if done.returncode:
        raise OSError(f"git cannot read the last commit of {branch}, exit {done.returncode}: {' '.join(done.stderr.split())}")
    return done.stdout


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="handback.py", description="Check and print a lane's hand-back (requirement 349).")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("branch", nargs="?")
    source.add_argument("--message", type=Path)
    args = parser.parse_args(argv)
    try:
        text = args.message.read_text(encoding="utf-8", errors="replace") if args.message else commit_body(args.branch)
        lines = checked(text)
    except Refused as error:
        print(f"handback: {error}", file=sys.stderr)
        return REFUSED
    except OSError as error:
        print(f"handback: {error}", file=sys.stderr)
        return USAGE
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
