#!/usr/bin/env python3
"""Run the four steps of kvb-code-clean in a cloud session, over every line a branch has added.

Args:
    --repo: a directory inside the git work tree to check.
    --base: the ref the branch started from, such as origin/main. Every line
        added since the merge base counts, committed or not, untracked files
        included.
    HOME, PATH: environment; quality_check.py finds quality below HOME, the
        tools of principles.py are on PATH.

Output:
    One line per hit: step, file:line, what is wrong. A step that did not run
    is open: it prints why and, after `run:`, the command that helps. Then
    one table (step, hits, tool, seconds) and last the line to run next,
    `cloud-agent skill kvb-code-clean clean|open "<counts>"`.

Exit codes:
    0 clean: no hit is left and every step ran, 1 hits are left, 2 a step did
    not run, usage error, git failure or no merge base (the message names the
    command that fetches it).
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path

import quality_check
from changed_lines import (
    ScanError,
    Scope,
    added_lines,
    git,
    index_copy,
    merge_base,
    toplevel,
)

SCRIPTS = Path(__file__).resolve().parent
PRINCIPLES = SCRIPTS.parents[1] / "kvb-check-principles" / "scripts" / "principles.py"
LIMITS = ("--ccn", "10", "--nloc", "50", "--params", "5", "--min-tokens", "50")
INSTALL = {
    "ruff": "uv tool install ruff==0.17.6",
    "lizard": "uv tool install lizard==1.24.1",
    "jscpd": "npm install --global --ignore-scripts jscpd@5.4.2",
}
INSTALL_QUALITY = "nix profile install 'git+https://github.com/infinito-nexus/quality?ref=refs/tags/v1.7.0&shallow=1'"
LOAD_DATABASE = f"bash {shlex.quote(str(SCRIPTS / 'load_quality_db.sh'))}"
QUALITY_HELP = (
    ("missing tool", INSTALL_QUALITY),
    ("shallow clone", "git fetch --unshallow"),
    ("vulnerability database", LOAD_DATABASE),
)
AUTHOR = ("-c", "user.name=clean_cloud", "-c", "user.email=clean_cloud@localhost")
RAN = frozenset({0, 1})


@dataclass(frozen=True)
class Step:
    """Args:
        script: takes --repo, --base and --json; exits 0 without a hit, 1
            with hits, anything else when it did not run.
        read: turns the script's JSON into the hit lines and the note lines.
        place: gives the directory the script checks, from the repository's.
        advice: names the command that helps against the given problem, or ""
            when only the step's own command shows more.
    """

    name: str
    tools: tuple[str, ...]
    script: Path
    options: tuple[str, ...]
    read: Callable[[list | dict], tuple[list[str], list[str]]]
    place: Callable[[Path], AbstractContextManager[Path]]
    advice: Callable[[str], str]


@dataclass(frozen=True)
class Result:
    step: Step
    hits: list[str]
    notes: list[str]
    problem: str
    seconds: float

    def count(self) -> str:
        return "open" if self.problem else str(len(self.hits))


def read_comments(rows: list) -> tuple[list[str], list[str]]:
    return [f"{row['file']}:{row['line']}\t{row['language']} {row['kind']}: {row['text']}" for row in rows if not row["directive"]], []


def read_defaults(rows: list) -> tuple[list[str], list[str]]:
    hits = []
    for row in rows:
        marks = "".join(f" [{mark}]" for mark in ("candidate", "justified") if row[mark])
        hits.append(f"{row['file']}:{row['line']}\t{row['construct']}; instead: {row['instead']}{marks}")
    return hits, []


def read_principles(rows: list) -> tuple[list[str], list[str]]:
    return [f"{row['file']}:{row['line']}\t{row['lens']}, {row['tool']}: {row['message']}" for row in rows], []


def read_quality(report: dict) -> tuple[list[str], list[str]]:
    hits = []
    for row in report["findings"]:
        place = row["path"] if row["line"] is None else f"{row['path']}:{row['line']}"
        details = "".join(f", {key} {row[key]}" for key in ("value", "commit") if row[key] is not None)
        others = "".join(f", same as {side['path']}:{side['start']}-{side['end']}" for side in row.get("related", []))
        hits.append(f"{place}\t{row['rule']} [{row['severity']}]: {row['summary']}{details}{others}")
    return hits, [*report["notes"], *(f"unchecked: {path}" for path in report["unchecked"])]


def no_advice(_problem: str) -> str:
    return ""


def principles_advice(_problem: str) -> str:
    return " && ".join(command for tool, command in INSTALL.items() if shutil.which(tool) is None)


def quality_advice(problem: str) -> str:
    try:
        binary = quality_check.binary()
    except quality_check.Failure:
        return INSTALL_QUALITY
    return next((command for said, command in QUALITY_HELP if said in problem), f"{shlex.quote(str(binary))} doctor")


@contextmanager
def committed(root: Path) -> Iterator[Path]:
    """Returns:
        root when it holds no uncommitted change, else a throwaway clone with
        those changes in one commit more and the same origin: quality judges
        commits only, and some of its rules by the forge the origin names.
    """
    if not git(root, "status", "--porcelain"):
        yield root
        return
    with tempfile.TemporaryDirectory() as tmp:
        clone = Path(tmp) / "clone"
        git(root, "clone", "--quiet", "--shared", "--no-checkout", str(root), str(clone))
        if "origin" in git(root, "remote").split():
            git(clone, "remote", "set-url", "origin", git(root, "remote", "get-url", "origin").strip())
        env = index_copy(root, clone / ".git")
        git(root, "add", "--all", env=env)
        tree = git(root, "write-tree", env=env).strip()
        commit = git(clone, *AUTHOR, "commit-tree", tree, "-p", "HEAD", "-m", "uncommitted work").strip()
        git(clone, "reset", "--quiet", "--hard", commit)
        yield clone


STEPS = (
    Step("comments", ("comments.py",), SCRIPTS / "comments.py", (), read_comments, nullcontext, no_advice),
    Step("defaults", ("defaults.py",), SCRIPTS / "defaults.py", (), read_defaults, nullcontext, no_advice),
    Step("principles", tuple(INSTALL), PRINCIPLES, LIMITS, read_principles, nullcontext, principles_advice),
    Step("quality", ("quality",), SCRIPTS / "quality_check.py", (), read_quality, committed, quality_advice),
)


def ran(step: Step, root: Path, base: str) -> tuple[list[str], list[str], str]:
    """Returns:
        The step's hits, its notes and, when it did not run, why.
    """
    try:
        with step.place(root) as place:
            command = [sys.executable, str(step.script), "--repo", str(place), "--base", base, "--json", *step.options]
            done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    except ScanError as error:
        return [], [], str(error)
    said = [line for line in done.stderr.splitlines() if line.strip()]
    if done.returncode not in RAN:
        return [], [], "\n".join([*said, f"{step.script.name} exited {done.returncode}"])
    try:
        hits, notes = step.read(json.loads(done.stdout))
    except (ValueError, LookupError, TypeError) as error:
        return [], [], "\n".join([*said, f"unreadable output of {step.script.name}: {error!r}"])
    return hits, [*said, *notes], ""


def run_step(step: Step, root: Path, base: str) -> Result:
    started = time.monotonic()
    hits, notes, problem = ran(step, root, base)
    return Result(step, hits, notes, problem, time.monotonic() - started)


def details(result: Result, root: Path, base: str) -> list[str]:
    step = result.step
    lines = [f"{step.name}\t{hit}" for hit in result.hits] + [f"{step.name}\tnote: {note}" for note in result.notes]
    if result.problem:
        own = [sys.executable, str(step.script), "--repo", str(root), "--base", base, *step.options]
        lines += [f"{step.name}\topen: {line}" for line in result.problem.splitlines()]
        lines.append(f"{step.name}\trun: {step.advice(result.problem) or shlex.join(own)}")
    return lines


def table(results: list[Result]) -> list[str]:
    rows = [f"| {result.step.name} | {result.count()} | {', '.join(result.step.tools)} | {result.seconds:.1f} |" for result in results]
    return ["| step | hits | tool | seconds |", "| --- | --- | --- | --- |", *rows]


def next_line(results: list[Result], code: int) -> str:
    counts = ", ".join(f"{result.step.name} {result.count()}" for result in results)
    return f'cloud-agent skill kvb-code-clean {"open" if code else "clean"} "{counts}"'


def exit_code(results: list[Result]) -> int:
    if any(result.problem for result in results):
        return 2
    return 1 if any(result.hits for result in results) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True, metavar="REF")
    args = parser.parse_args()
    try:
        root = toplevel(args.repo)
        base = merge_base(root, args.base)
        added = added_lines(root, Scope(False, base))
    except ScanError as error:
        print(f"clean_cloud: {error}", file=sys.stderr)
        return 2
    results = [run_step(step, root, base) for step in STEPS]
    code = exit_code(results)
    scope = f"{sum(map(len, added.values()))} added lines in {len(added)} files since {base[:12]}, the merge base with {args.base}"
    lines = [line for result in results for line in details(result, root, base)]
    print("\n".join([*lines, scope, "", *table(results), "", next_line(results, code)]))
    return code


if __name__ == "__main__":
    sys.exit(main())
