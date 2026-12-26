#!/usr/bin/env python3
"""Check the generated gettext catalogs of a change as one reviewed unit.

Args:
    --repo <root>: the repository.
    --rev <commit> | --staged: the tree the catalogs are read from, the
        commit's or the index.
    --msgfmt <path>: the msgfmt binary.
    --file <path>...: the changed catalogs (review_scope.domain()).

Returns:
    Prints a JSON array of findings {path, line, rule, message}: every
    changed catalog `msgfmt --check-format --check-header` rejects, and every
    catalog of a changed catalog's domain whose msgid set differs from the
    set most catalogs of that domain carry. Exit 0 once printed, 2 for a git
    error. msgstr text is never judged.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import review_scope

KEYWORD = re.compile(r'^(msgctxt|msgid|msgid_plural|msgstr(?:\[\d+\])?)\s+"(.*)"$')
STRING = re.compile(r'^"(.*)"$')
PLACE = re.compile(r"^<stdin>:(\d+):")
FORMAT = "msgfmt:check"
IDS = "msgid:set"
SHOWN = 5
ERRORS = 3


def msgids(text: str) -> set[tuple[str, str, str]]:
    """Returns:
        (msgctxt, msgid, msgid_plural) of every live entry but the header;
        obsolete `#~` entries are comments and left out.
    """
    found, entry, field = set(), {}, ""
    for line in map(str.strip, text.splitlines()):
        match = KEYWORD.match(line)
        if match is not None:
            field = match.group(1)
            if field.startswith("msgstr"):
                if entry.get("msgid"):
                    found.add((entry.get("msgctxt", ""), entry["msgid"], entry.get("msgid_plural", "")))
                entry = {}
            else:
                entry[field] = match.group(2)
        elif (more := STRING.match(line)) is not None and field in entry:
            entry[field] += more.group(1)
    return found


def tracked(repo: Path, rev: str | None) -> list[str]:
    listing = review_scope.git(repo, "ls-files", "-z") if rev is None else review_scope.git(repo, "ls-tree", "-r", "-z", "--name-only", rev)
    return [path for path in listing.split("\0") if path]


def blob(repo: Path, rev: str | None, path: str) -> bytes:
    return review_scope.git_bytes(repo, ["cat-file", "blob", f"{rev or ''}:{path}"], None)


def format_finding(msgfmt: str, path: str, data: bytes) -> dict | None:
    done = subprocess.run([msgfmt, "--check-format", "--check-header", "-o", "/dev/null", "-"], input=data, capture_output=True, check=False)
    if done.returncode == 0:
        return None
    lines = [line for line in done.stderr.decode(errors="replace").splitlines() if "warning:" not in line]
    place = next((PLACE.match(line) for line in lines if PLACE.match(line)), None)
    message = "; ".join(line.replace("<stdin>", path) for line in lines[:ERRORS]) or f"msgfmt exit {done.returncode}"
    return {"path": path, "line": int(place.group(1)) if place else None, "rule": FORMAT, "message": message}


def set_findings(sets: dict[str, frozenset]) -> list[dict]:
    """Args:
        sets: per catalog of one domain its msgids().

    Returns:
        A finding per catalog whose set differs from the most common one,
        with the count and the first msgids it adds and drops.
    """
    usual = Counter(sets.values()).most_common(1)[0][0]
    out = []
    for path, found in sorted(sets.items()):
        added, dropped = sorted(found - usual), sorted(usual - found)
        if added or dropped:
            names = ", ".join(repr(item[1]) for item in (added + dropped)[:SHOWN])
            out.append({"path": path, "line": None, "rule": IDS,
                        "message": f"msgid set differs from the {len(usual)} msgids most catalogs of its domain carry: {len(added)} added, {len(dropped)} dropped ({names})"})
    return out


def findings(repo: Path, rev: str | None, msgfmt: str, files: list[str]) -> list[dict]:
    domains = {review_scope.domain(path) for path in files} - {None}
    members = [path for path in tracked(repo, rev) if review_scope.domain(path) in domains]
    data = {path: blob(repo, rev, path) for path in sorted(set(members) | set(files))}
    out = [item for path in sorted(files) if (item := format_finding(msgfmt, path, data[path])) is not None]
    for name in sorted(domains):
        sets = {path: frozenset(msgids(data[path].decode(errors="replace"))) for path in data if review_scope.domain(path) == name}
        out += set_findings(sets)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, required=True)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--rev")
    where.add_argument("--staged", action="store_true")
    parser.add_argument("--msgfmt", required=True)
    parser.add_argument("--file", action="append", default=[])
    args = parser.parse_args()
    try:
        print(json.dumps(findings(args.repo, None if args.staged else args.rev, args.msgfmt, args.file)))
    except review_scope.ScopeError as error:
        print(f"catalogs: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
