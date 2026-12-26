#!/usr/bin/env python3
"""Args:
    --repo: a worktree of the repository.
    --base: count for the commits since the merge base with <ref> instead of
        the staged change.
    --json: print {"names", "by_file_name_only"}.

Returns:
    Per function, class, constant and file the change alters or removes, how
    many lines name it in files the change leaves alone, counted in the state
    before the change. `STILL NAMED`: the change removes it, nothing defines
    it any more and lines after the change still name it. `also defined in`:
    other files define the same name, so the count mixes them; --json
    names them.
    The count is by name. It sees no call built from text, no import of a
    module by its bare name, no other repository and no reader of an output,
    and it counts mentions in documents. Definitions are read in CODE files;
    any other changed file is looked up by its file name only.
    Exit 0 when nothing outside the change names it, 3 when something does,
    1 with a name STILL NAMED, 2 on a usage error, a git failure or without
    a change.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import NamedTuple

NONE, LEFT, USAGE, FOUND = 0, 1, 2, 3
CODE = {".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".rs", ".go"}
LOCAL = {"const", "let", "var"}
DEFINITION = re.compile(
    r"^(?P<indent>[ \t]*)(?:export\s+)?(?:default\s+)?(?:pub(?:\([a-z]+\))?\s+)?(?:async\s+)?"
    r"(?:(?P<word>def|class|function|fn|func|struct|enum|trait|interface|type|const|let|var)\s+(?P<named>[A-Za-z_]\w*)"
    r"|(?P<constant>[A-Z][A-Z0-9_]{2,})\s*(?::[^=]+)?=(?!=)"
    r"|(?P<shell>[A-Za-z_]\w*)\s*\(\)\s*\{)"
)
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
INDEX = ""


class Refused(Exception):
    pass


class Definition(NamedTuple):
    line: int
    indent: int
    name: str


class Hit(NamedTuple):
    path: str
    text: str


class Change(NamedTuple):
    """Attributes:
        old: the commit before the change.
        new: the commit after it, INDEX for the staged change.
        paths: the changed paths of both sides.
    """

    old: str
    new: str
    paths: set[str]


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo, capture_output=True, check=False)
    if done.returncode != 0 and not (args[0] == "grep" and done.returncode == 1):
        raise Refused(f"git {args[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def sides(old: str, new: str) -> list[str]:
    return ["--cached", old] if new == INDEX else [old, new]


def change_of(repo: Path, base: str | None) -> Change:
    head = git(repo, "rev-parse", "--verify", "HEAD").strip()
    old, new = (head, INDEX) if base is None else (git(repo, "merge-base", "--", base, "HEAD").strip(), head)
    paths = set(filter(None, git(repo, "diff", *sides(old, new), "--name-only", "--no-renames", "-z").split("\0")))
    if not paths:
        raise Refused("no change to count for")
    return Change(old, new, paths)


def tracked(repo: Path, side: str) -> set[str]:
    listed = git(repo, "ls-files", "-z") if side == INDEX else git(repo, "ls-tree", "-r", "-z", "--name-only", side)
    return set(filter(None, listed.split("\0")))


def is_code(path: str) -> bool:
    return PurePosixPath(path).suffix in CODE


def defined(text: str) -> list[Definition]:
    found = []
    for number, line in enumerate(text.split("\n"), 1):
        match = DEFINITION.match(line)
        if match and not (match["word"] in LOCAL and match["indent"]):
            found.append(Definition(number, len(match["indent"]), match["named"] or match["constant"] or match["shell"]))
    return found


def around(line: str, number: int, found: list[Definition]) -> set[str]:
    """Returns:
        The names defined on that line and by every definition it stands in,
        read from the indentation; none for a blank line.
    """
    if not line.strip():
        return set()
    indent = len(line) - len(line.lstrip())
    names = {item.name for item in found if item.line == number}
    for item in reversed([item for item in found if item.line < number]):
        if item.indent < indent:
            names.add(item.name)
            indent = item.indent
    return names


def touched(text: str, changed: set[int]) -> set[str]:
    found, lines = defined(text), text.split("\n")
    return {name for number in changed for name in around(lines[number - 1], number, found)}


def changed_lines(patch: str) -> tuple[set[int], set[int]]:
    before, after = set(), set()
    for match in filter(None, map(HUNK.match, patch.split("\n"))):
        first, count, start, length = match.groups()
        before |= set(range(int(first), int(first) + (1 if count is None else int(count))))
        after |= set(range(int(start), int(start) + (1 if length is None else int(length))))
    return before, after


def altered(repo: Path, change: Change) -> tuple[set[str], set[str]]:
    """Returns:
        (names defined before the change that it alters, those of them no
        changed file defines afterwards).
    """
    held, kept = tracked(repo, change.old), tracked(repo, change.new)
    old_names, new_names, names = set(), set(), set()
    for path in sorted(filter(is_code, change.paths)):
        patch = git(repo, "diff", *sides(change.old, change.new), "-U0", "--no-renames", "--no-color", "--no-ext-diff", "--no-textconv", "--", path)
        before, after = changed_lines(patch)
        if path in held:
            text = git(repo, "show", f"{change.old}:{path}")
            old_names |= {item.name for item in defined(text)}
            names |= touched(text, before)
        if path in kept:
            text = git(repo, "show", f"{change.new}:{path}")
            new_names |= {item.name for item in defined(text)}
            names |= touched(text, after)
    return names & old_names, (names & old_names) - new_names


def file_names(repo: Path, change: Change) -> tuple[set[str], set[str]]:
    """Returns:
        (how other files name the changed files that existed before, those of
        them no file answers to afterwards): the file name, with its folder
        when several files share it.
    """
    held, kept = tracked(repo, change.old), tracked(repo, change.new)
    shared = Counter(PurePosixPath(path).name for path in held)

    def label(path: str) -> str:
        parts = PurePosixPath(path).parts
        return "/".join(parts[-2:]) if shared[parts[-1]] > 1 else parts[-1]

    known = {label(path) for path in change.paths & held}
    return known, {name for name in known if not any(f"/{path}".endswith(f"/{name}") for path in kept)}


def hits(repo: Path, side: str, names: set[str]) -> dict[str, list[Hit]]:
    """Returns:
        Per name the lines of that side which hold it as a whole word.
    """
    found: dict[str, list[Hit]] = {name: [] for name in names}
    if not names:
        return found
    patterns = [word for name in sorted(names) for word in ("-e", name)]
    text = git(repo, "grep", "-n", "-z", "-I", "-w", "-F", *patterns, "--cached" if side == INDEX else side)
    whole = {name: re.compile(rf"(?<!\w){re.escape(name)}(?!\w)") for name in names}
    for row in filter(None, text.split("\n")):
        path, _, line = row.split("\0", 2)
        hit = Hit(path if side == INDEX else path.removeprefix(f"{side}:"), line)
        for name in (name for name, pattern in whole.items() if pattern.search(line)):
            found[name].append(hit)
    return found


def defines(hit: Hit, name: str) -> bool:
    return is_code(hit.path) and any(item.name == name for item in defined(hit.text))


def left_over(name: str, found: list[Hit]) -> list[str]:
    return [] if any(defines(hit, name) for hit in found) else sorted({hit.path for hit in found})


def row_of(name: str, outside: list[Hit], left: list[Hit]) -> dict:
    others = {hit for hit in outside if defines(hit, name)}
    named = [hit for hit in outside if hit not in others]
    return {
        "name": name, "outside": len(named), "files": sorted({hit.path for hit in named}),
        "also_defined_in": sorted({hit.path for hit in others}), "still_named": left_over(name, left),
    }


def counted(repo: Path, change: Change) -> list[dict]:
    symbols, gone = altered(repo, change)
    files, dropped = file_names(repo, change)
    before = hits(repo, change.old, symbols | files)
    after = {**{name: [] for name in before}, **hits(repo, change.new, gone | dropped)}
    rows = [row_of(name, [hit for hit in found if hit.path not in change.paths], after[name]) for name, found in before.items()]
    return sorted(rows, key=lambda row: (not row["still_named"], -row["outside"], row["name"]))


def shown(row: dict) -> str:
    text = f"{row['name']}: {row['outside']} line(s) in {len(row['files'])} file(s) outside the change"
    if row["also_defined_in"]:
        text += f"; also defined in {len(row['also_defined_in'])} other file(s)"
    if row["still_named"]:
        text += f"; STILL NAMED in {', '.join(row['still_named'])}"
    return "".join(char if char.isprintable() else "?" for char in text)


def exit_code(rows: list[dict]) -> int:
    if any(row["still_named"] for row in rows):
        return LEFT
    return FOUND if any(row["outside"] for row in rows) else NONE


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--base")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        root = Path(git(args.repo, "rev-parse", "--show-toplevel").rstrip("\n"))
        change = change_of(root, args.base)
        rows = counted(root, change)
    except (Refused, OSError, ValueError) as error:
        print(f"consumers: {error}", file=sys.stderr)
        return USAGE
    unread = sorted(path for path in change.paths if not is_code(path))
    if args.json:
        print(json.dumps({"names": rows, "by_file_name_only": unread}))
    else:
        print("\n".join([*map(shown, rows), f"{len(rows)} name(s) counted; {len(unread)} changed file(s) looked up by file name only"]))
    return exit_code(rows)


if __name__ == "__main__":
    sys.exit(main())
