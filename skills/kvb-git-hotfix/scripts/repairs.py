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
from collections.abc import Iterable
from typing import NoReturn

SHOWN = 15
TERMS = 12
DEPTH = 40
SAME = 3
SHORT = 3
LONG = 300
NONE = 3
WORD = re.compile(r"[\w.@+/-]+")
NAME = re.compile(r"[A-Za-z_]\w{4,}")
MIXED = re.compile(r"[A-Za-z0-9]_[A-Za-z0-9]|[a-z][A-Z]")
QUOTED = re.compile(r"(?=(?:(?<!\w)|(?<=\b[bBuUrRfF]))'([^'\s][^']{2,})'|\"([^\"\s][^\"]{2,})\"|`([^`\s][^`]{2,})`)")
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


def mentions(line: str, ends: dict[str, list[str]], stems: dict[str, list[str]]) -> dict[str, list[str]]:
    """Returns:
        Every path in the line with its files, and every name in it with the
        files it is the stem of, unless that is a file found by its path.
    """
    paths = {token: longest(token.rstrip("."), ends) for token in WORD.findall(line)}
    known_by_path = {path for same in paths.values() for path in same}
    names = {name: stems.get(name, []) for name in NAME.findall(line) if MIXED.search(name)}
    return paths | {name: same for name, same in names.items() if not known_by_path & set(same)}


def split(found: Iterable[list[str]]) -> tuple[list[str], list[str]]:
    """Returns:
        The files of the names at most SAME files share, then the others.
    """
    few, many = [], []
    for same in found:
        (few if len(same) <= SAME else many).extend(same)
    return few, many


def files(line: str, terms: list[str], tracked: set[str]) -> tuple[list[str], list[str], list[str]]:
    """Returns:
        The tracked files the line and the terms name, by the end of a path,
        however long its foreign beginning is, or by the stem; those of a term
        more than SAME files share; and the names of the line that many files
        share, which are left out unless a term names one of the files.
    """
    ends, stems = known(tracked)
    asked, many = split(longest(term.rstrip("."), ends) or stems.get(term, []) for term in terms)
    found = mentions(line, ends, stems)
    crowded = [name for name, same in found.items() if len(same) > SAME and not set(same) & {*asked, *many}]
    return asked + split(found.values())[0], many, crowded


def lines_of(texts: list[str]) -> list[str]:
    """Returns:
        The texts line by line, as git takes every line of a pattern for a
        pattern of its own and an empty one for a match of everything.
    """
    return [part.strip() for text in texts for part in text.splitlines() if part.strip()]


def quoted(line: str) -> tuple[list[str], list[str]]:
    """Returns:
        What stands between two neighbouring quotes of one line, then the
        lines of what goes over a line break. An odd quote, as a cut line has
        it, therefore hides no other text.
    """
    texts = ["".join(groups) for groups in QUOTED.findall(line)]
    broken = lines_of([text for text in texts if "\n" in text])
    return [text[:LONG].strip() for text in texts if "\n" not in text], [part[:LONG] for part in broken if len(part) >= SHORT]


def literals(line: str) -> list[str]:
    whole, broken = quoted(line)
    return [*whole, *(name for name in NAME.findall(line) if MIXED.search(name) and not hasattr(builtins, name)), *broken]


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
        What to look for, and whether that is all the line and the terms
        name. The many files of one term come last.
    """
    paths, many, crowded = files(args.line, args.term, files_of("HEAD", ref))
    if crowded:
        print(plain(f"repairs: more than {SAME} files are called {', '.join(crowded)}; to look for them name the path or the file with --term"), file=sys.stderr)
    terms = [*(("literal", term) for term in args.term), *(("file", path) for path in paths), *(("literal", text) for text in literals(args.line)), *(("file", path) for path in many)]
    unique = list(dict.fromkeys(terms))
    if not unique:
        fail("the line names no file, function or quoted text; quote the line that does, or name one with --term")
    if len(unique) > TERMS:
        print(f"repairs: only the first {TERMS} of {len(unique)} terms are looked for", file=sys.stderr)
    return unique[:TERMS], not crowded and len(unique) <= TERMS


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
