#!/usr/bin/env python3
"""Name the newer commits of the base branch that touch what a failing log line names.

Args:
    --line: the failing log line, quoted literally.
    --base: the branch the pull request of this session goes into.
    --term: a further literal to look for, such as a function the line does
        not name; repeatable.
    --repo: the checkout; default the current directory.

Output:
    `terms: <term>, ...`, then one line per commit, most hits first:
    `<sha>\t<day>\t<subject>\t<where> <term>; ...` with where one of file,
    change and message, then `repairs: <n> of <m> newer commits of
    origin/<base> touch it`. A hit is a lead; its diff decides.

Exit codes:
    0 at least one commit, 1 none, 2 a shallow clone, a line that names
    nothing, a base git cannot fetch or a usage error.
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
SAME = 3
PATH = re.compile(r"[\w.@+-]*(?:/[\w.@+-]+)+|[\w-]+\.[A-Za-z]{1,5}\b")
NAME = re.compile(r"[A-Za-z_]\w{4,}")
MIXED = re.compile(r"[A-Za-z0-9]_[A-Za-z0-9]|[a-z][A-Z]")
QUOTED = re.compile(r"'([^'\s][^']{2,79})'|\"([^\"\s][^\"]{2,79})\"|`([^`\s][^`]{2,79})`")
SPECIAL = re.compile(r"([][\\.*+?^$|(){}])")


def fail(message: str) -> NoReturn:
    print(f"repairs: {message}", file=sys.stderr)
    sys.exit(2)


def git(repo: str, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if done.returncode:
        fail(f"git {' '.join(args)}: {done.stderr.strip()[-300:]}")
    return done.stdout


def files(line: str, tracked: set[str]) -> list[str]:
    """Returns:
        The tracked files whose path ends like a path in the line, however
        long its foreign beginning is, and those a name in the line is the
        stem of; a name more than SAME files share says nothing and is left
        out.
    """
    found = []
    for token in PATH.findall(line):
        parts = token.strip("./").split("/")
        ends = ("/".join(parts[start:]) for start in range(len(parts)))
        found.append(next((same for end in ends if (same := [path for path in tracked if f"/{path}".endswith(f"/{end}")])), []))
    names = dict.fromkeys(name for name in NAME.findall(line) if MIXED.search(name))
    found += [[path for path in tracked if path.rsplit("/", 1)[-1].rsplit(".", 1)[0] == name] for name in names]
    return [path for same in found if len(same) <= SAME for path in sorted(same)]


def literals(line: str) -> list[str]:
    quoted = ["".join(groups) for groups in QUOTED.findall(line)]
    names = [name for name in NAME.findall(line) if MIXED.search(name) and not hasattr(builtins, name)]
    return [*quoted, *names]


def queries(kind: str, term: str) -> list[tuple[str, list[str]]]:
    message = ("message", ["--fixed-strings", "--regexp-ignore-case", f"--grep={term}"])
    if kind == "file":
        return [("file", ["--full-history", "--", f":(top,literal){term}"]), message]
    return [("change", ["-G" + SPECIAL.sub(r"\\\1", term)]), message]


def hits(repo: str, newer: str, terms: list[tuple[str, str]]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for kind, term in terms:
        for where, query in queries(kind, term):
            for sha in git(repo, "log", "--format=%H", newer, *query).split():
                found.setdefault(sha, []).append(f"{where} {term}")
    return found


def named(repo: str, args: argparse.Namespace, ref: str) -> list[tuple[str, str]]:
    tracked = {path for tree in ("HEAD", ref) for path in git(repo, "ls-tree", "-r", "--full-tree", "--name-only", tree).splitlines()}
    paths = files(args.line, tracked)
    terms = [*(("literal", term) for term in args.term), *(("file", path) for path in paths), *(("literal", text) for text in literals(args.line))]
    unique = list(dict.fromkeys(terms))
    if not unique:
        fail("the line names no file, function or quoted text; quote the line that does, or name one with --term")
    if len(unique) > TERMS:
        print(f"repairs: only the first {TERMS} of {len(unique)} terms are looked for", file=sys.stderr)
    return unique[:TERMS]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--line", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--term", action="append", default=[])
    parser.add_argument("--repo", default=".")
    args = parser.parse_args()
    if git(args.repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        fail("this clone is shallow, so older commits would pass for newer ones: git fetch --unshallow origin")
    ref = f"refs/remotes/origin/{args.base}"
    git(args.repo, "fetch", "--quiet", "origin", f"+refs/heads/{args.base}:{ref}")
    newer = f"HEAD..{ref}"
    terms = named(args.repo, args, ref)
    print(f"terms: {', '.join(term for _, term in terms)}")
    order = {sha: place for place, sha in enumerate(git(args.repo, "rev-list", newer).split())}
    found = hits(args.repo, newer, terms)
    ranked = sorted(found, key=lambda sha: (-len(found[sha]), order[sha]))
    for sha in ranked[:SHOWN]:
        print(f"{git(args.repo, 'log', '-1', '--format=%h%x09%cs%x09%s', sha).strip()}\t{'; '.join(found[sha])}")
    if len(ranked) > SHOWN:
        print(f"... {len(ranked) - SHOWN} more, name the broken part with --term")
    print(f"repairs: {len(ranked)} of {len(order)} newer commits of origin/{args.base} touch it")
    return 0 if ranked else 1


if __name__ == "__main__":
    sys.exit(main())
