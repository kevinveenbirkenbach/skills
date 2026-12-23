#!/usr/bin/env python3
"""Name the newer commits of the base branch that touch what a failing log line names.

Args:
    --line: the failing log line, quoted literally.
    --base: the branch the pull request of this session goes into.
    --term: a further literal or file name to look for, such as a function
        the line does not name; repeatable.

Output:
    `terms: <term>, ...`, then one line per commit, most hits first:
    `<sha>\t<day>\t<subject>\t<where> <term>; ...` with where one of file,
    change and message, then `repairs: <n> of <m> newer commits of
    origin/<base> touch it`. A hit is a lead; its diff decides.

Exit codes:
    0 at least one commit, 3 none, 2 a shallow clone, a line that names
    nothing, nothing found while stderr names what was not looked for, a
    base git cannot fetch or a usage error.
"""

from __future__ import annotations

import argparse
import builtins
import re
import subprocess
import sys
from typing import NoReturn

SHOWN = 15
TERMS = 12
DEPTH = 40
SAME = 3
NONE = 3
WORD = re.compile(r"[\w.@+/-]+")
NAME = re.compile(r"[A-Za-z_]\w{4,}")
MIXED = re.compile(r"[A-Za-z0-9]_[A-Za-z0-9]|[a-z][A-Z]")
QUOTED = re.compile(r"(?:(?<!\w)|(?<=\b[bBuUrRfF]))'([^'\s][^'\n]{2,79})'|\"([^\"\s][^\"\n]{2,79})\"|`([^`\s][^`\n]{2,79})`")
COLOUR = re.compile(r"\x1b?\[\d[\d;]*m|\x1b\[m")
SPECIAL = re.compile(r"([][\\.*+?^$|(){}])")


def fail(message: str) -> NoReturn:
    print(f"repairs: {message}", file=sys.stderr)
    sys.exit(2)


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", check=False)
    if done.returncode:
        fail(f"git {' '.join(args)}: {done.stderr.strip()[-300:]}")
    return done.stdout


def plain(text: str) -> str:
    return "".join(char if char.isprintable() else " " for char in text)


def endings(path: str) -> list[str]:
    parts = path.split("/")[-DEPTH:]
    return ["/".join(parts[start:]) for start in range(len(parts))]


def known(tracked: set[str]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Returns:
        The tracked files by every ending of their path and by their stem.
    """
    ends: dict[str, list[str]] = {}
    stems: dict[str, list[str]] = {}
    for path in sorted(tracked):
        for end in endings(path):
            ends.setdefault(end, []).append(path)
        stems.setdefault(end.rsplit(".", 1)[0], []).append(path)
    return ends, stems


def longest(token: str, ends: dict[str, list[str]]) -> list[str]:
    return next((ends[end] for end in endings(token) if end in ends), [])


def mentions(line: str, ends: dict[str, list[str]], stems: dict[str, list[str]]) -> list[tuple[str, list[str]]]:
    paths = [(token, longest(token.rstrip("."), ends)) for token in WORD.findall(line)]
    return paths + [(name, stems.get(name, [])) for name in NAME.findall(line) if MIXED.search(name)]


def files(line: str, terms: list[str], tracked: set[str]) -> tuple[list[str], list[str]]:
    """Returns:
        The tracked files whose path ends like a term or like a path in the
        line, however long its foreign beginning is, and those a name in the
        line is the stem of; then the names of the line more than SAME files
        share, whose files are left out.
    """
    ends, stems = known(tracked)
    asked = [path for term in terms for path in longest(term.rstrip("."), ends)]
    rest = {name: same for name, same in mentions(line, ends, stems) if not set(same) <= set(asked)}
    clear = [path for same in rest.values() if len(same) <= SAME for path in same]
    return asked + clear, [name for name, same in rest.items() if len(same) > SAME]


def literals(line: str) -> list[str]:
    quoted = ["".join(groups) for groups in QUOTED.findall(line)]
    names = [name for name in NAME.findall(line) if MIXED.search(name) and not hasattr(builtins, name)]
    return [*quoted, *names]


def queries(kind: str, term: str) -> list[tuple[str, list[str]]]:
    message = ("message", ["--fixed-strings", "--regexp-ignore-case", f"--grep={term}"])
    if kind == "file":
        return [("file", ["--full-history", "--", f":(top,literal){term}"]), message]
    return [("change", ["-G" + SPECIAL.sub(r"\\\1", term)]), message]


def hits(newer: str, terms: list[tuple[str, str]]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for kind, term in terms:
        for where, query in queries(kind, term):
            for sha in git("log", "--format=%H", newer, *query).split():
                found.setdefault(sha, []).append(f"{where} {term}")
    return found


def files_of(*trees: str) -> set[str]:
    return {path for tree in trees for path in git("ls-tree", "-r", "-z", "--full-tree", "--name-only", tree).split("\0") if path}


def named(args: argparse.Namespace, ref: str) -> tuple[list[tuple[str, str]], bool]:
    """Returns:
        What to look for, and whether that is all the line and the terms name.
    """
    paths, crowded = files(args.line, args.term, files_of("HEAD", ref))
    if crowded:
        print(plain(f"repairs: more than {SAME} files are called {', '.join(crowded)}; to look for them give a path or the name with --term"), file=sys.stderr)
    terms = [*(("literal", term) for term in args.term), *(("file", path) for path in paths), *(("literal", text) for text in literals(args.line))]
    unique = list(dict.fromkeys(terms))
    if not unique:
        fail("the line names no file, function or quoted text; quote the line that does, or name one with --term")
    if len(unique) > TERMS:
        print(f"repairs: only the first {TERMS} of {len(unique)} terms are looked for", file=sys.stderr)
    return unique[:TERMS], not crowded and len(unique) <= TERMS


def lines_of(terms: list[str]) -> list[str]:
    """Returns:
        The terms line by line, as git takes every line of a pattern for a
        pattern of its own and an empty one for a match of everything.
    """
    return [part.strip() for term in terms for part in term.splitlines() if part.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--line", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--term", action="append", default=[])
    args = parser.parse_args()
    args.line = COLOUR.sub("", args.line.encode(errors="replace").decode())
    args.term = lines_of(args.term)
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        fail("this clone is shallow, so older commits would pass for newer ones: git fetch --unshallow origin")
    ref = f"refs/remotes/origin/{args.base}"
    git("fetch", "--quiet", "origin", f"+refs/heads/{args.base}:{ref}")
    newer = f"HEAD..{ref}"
    terms, whole = named(args, ref)
    print(plain(f"terms: {', '.join(term for _, term in terms)}"))
    order = {sha: place for place, sha in enumerate(git("rev-list", newer).split())}
    found = hits(newer, terms)
    ranked = sorted(found, key=lambda sha: (-len(found[sha]), order[sha]))
    for sha in ranked[:SHOWN]:
        said = git("log", "-1", "--format=%h%x09%cs%x09%s", sha).rstrip("\n").split("\t", 2)
        print("\t".join(plain(part) for part in (*said, "; ".join(found[sha]))))
    if len(ranked) > SHOWN:
        print(f"... {len(ranked) - SHOWN} more, name the broken part with --term")
    print(f"repairs: {len(ranked)} of {len(order)} newer commits of origin/{args.base} touch it")
    return 0 if ranked else NONE if whole else 2


if __name__ == "__main__":
    sys.exit(main())
