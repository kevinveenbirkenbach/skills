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
    Tab-separated lines: the step, then `hit` with file:line and what is
    wrong, `note` with what no count holds, `open` with a file the step did
    not read or a rule that did not run, or, for a step that did not run,
    `open` with why and `run` with the command that helps. Then one table
    (step, hits, tool, seconds) and last the line to run next, `cloud-agent
    skill kvb-code-clean clean|open "<counts>"`.

Exit codes:
    0 clean: no hit is left and every step read every file, 1 hits are left,
    2 a step did not run or left a file or a rule out, usage error, git
    failure or no merge base (the message names the command that fetches it).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import signal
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
    Reader,
    ScanError,
    branch_lines,
    git,
    git_in,
    is_shallow,
    merge_base,
    quiet_env,
    toplevel,
    work_index,
)

SCRIPTS = Path(__file__).resolve().parent
PRINCIPLES = SCRIPTS.parents[1] / "kvb-check-principles" / "scripts" / "principles.py"
LIMITS = ("--ccn", "10", "--nloc", "50", "--params", "5", "--min-tokens", "50")
VENV = "~/.local/share/clean-cloud"
HASHED = (
    f"python3 -m venv {VENV} && {VENV}/bin/pip install --require-hashes --only-binary=:all: "
    f"--requirement {shlex.quote(str(SCRIPTS / 'cloud_tools.txt'))} "
    f"&& mkdir -p ~/.local/bin && ln -sf {VENV}/bin/ruff {VENV}/bin/lizard ~/.local/bin/"
)
INSTALL = {
    "ruff": HASHED,
    "lizard": HASHED,
    "jscpd": "npm install --global --ignore-scripts jscpd@5.4.2",
}
INSTALL_QUALITY = "nix profile install 'git+https://github.com/infinito-nexus/quality?ref=refs/tags/v1.11.1&rev=e11dd050342f93fd8fa778a711964ec97ea15515&shallow=1'"
LOAD_DATABASE = f"bash {shlex.quote(str(SCRIPTS / 'load_quality_db.sh'))}"
QUALITY_HELP = (
    ("missing tool", INSTALL_QUALITY),
    ("shallow clone", "git fetch --unshallow"),
    ("git object missing", "git fetch --refetch --no-filter"),
    ("vulnerability database", LOAD_DATABASE),
)
AUTHOR = ("-c", "user.name=clean_cloud", "-c", "user.email=clean_cloud@localhost")
RAN = frozenset({0, 1})
WAIVERS = (".nocheck", ".qualityignore.yml")
SETTINGS = ".quality/"
UNREAD = re.compile(r"(?:quality: )?(?:unchecked|parse incomplete|not_covered|not checked): |.* and is not read$")
BY_DESIGN = re.compile(
    r"not_covered: ([\w.-]+): (?:no github\.com remote, so the GitHub bots do not apply"
    r"|[\w-]+: the visibility is unknown without .*|passledger not on PATH)"
)


@dataclass(frozen=True)
class Step:
    """Args:
        script: takes --repo, --base and --json; exits 0 without a hit, 1
            with hits, anything else when it did not run.
        read: turns the script's JSON and the lines the branch adds per path
            into the hit lines and the note lines.
        place: gives the directory the script checks, from the repository's.
        advice: names the command that helps against the given problem, or ""
            when only the step's own command shows more.
    """

    name: str
    tools: tuple[str, ...]
    script: Path
    options: tuple[str, ...]
    read: Callable[[list | dict, dict[str, set[int]]], tuple[list[str], list[str]]]
    place: Callable[[Path], AbstractContextManager[Path]]
    advice: Callable[[str], str]


@dataclass(frozen=True)
class Branch:
    root: Path
    base: str
    added: dict[str, set[int]]


@dataclass(frozen=True)
class Result:
    step: Step
    hits: list[str]
    notes: list[str]
    problem: str
    seconds: float

    def count(self) -> str:
        return "open" if self.problem or any(map(UNREAD.match, self.notes)) else str(len(self.hits))


def read_comments(rows: list, _added: dict) -> tuple[list[str], list[str]]:
    lines: dict[bool, list[str]] = {False: [], True: []}
    for row in rows:
        kind = "directive" if row["directive"] else row["kind"]
        lines[row["directive"]].append(f"{row['file']}:{row['line']}\t{row['language']} {kind}: {row['text']}")
    return lines[False], lines[True]


def read_defaults(rows: list, _added: dict) -> tuple[list[str], list[str]]:
    hits = []
    for row in rows:
        marks = "".join(f" [{mark}]" for mark in ("candidate", "justified") if row[mark])
        hits.append(f"{row['file']}:{row['line']}\t{row['construct']}; instead: {row['instead']}{marks}")
    return hits, []


def read_principles(rows: list, _added: dict) -> tuple[list[str], list[str]]:
    return [f"{row['file']}:{row['line']}\t{row['lens']}, {row['tool']}: {row['message']}" for row in rows], []


def waiver(path: str) -> bool:
    return Path(path).name in WAIVERS or path.startswith(SETTINGS)


def finding(row: dict) -> str:
    place = row["path"] if row["line"] is None else f"{row['path']}:{row['line']}"
    more = "".join(f", {key} {row[key]}" for key in ("value", "commit") if row[key] is not None)
    others = "".join(f", same as {side['path']}:{side['start']}-{side['end']}" for side in row.get("related", []))
    return f"{place}\t{row['rule']} [{row['severity']}]: {row['summary']}{more}{others}"


def left_out(report: dict) -> list[str]:
    """Returns:
        The notes of quality, a line for each file it did not read and one for
        the rules no cloud machine runs.
    """
    unread = [f"{kind}: {path}" for kind, key in (("unchecked", "unchecked"), ("parse incomplete", "parse_incomplete")) for path in report[key]]
    absent = sorted({match[1] for match in map(BY_DESIGN.fullmatch, report["notes"]) if match})
    never = [f"no cloud machine runs these rules of quality, so nobody judged them: {', '.join(absent)}"] if absent else []
    return list(dict.fromkeys([*(note for note in report["notes"] if not BY_DESIGN.fullmatch(note)), *unread, *never]))


def read_quality(report: dict, added: dict[str, set[int]]) -> tuple[list[str], list[str]]:
    hidden = [f"{row['path']}:{row['line']}\t{row['rule']}: hidden by a nocheck" for row in report["nocheck"]]
    waivers = [f"{path}:{min(lines)}\ta waiver or a setting of quality the branch adds" for path, lines in added.items() if waiver(path)]
    waived = [f"waived in {' or '.join(WAIVERS)}: {row['rule']}, {row['reason']}" for row in report["ignored"]]
    return [*map(finding, report["findings"]), *hidden, *waivers], [*waived, *left_out(report)]


def no_advice(_problem: str) -> str:
    return ""


def principles_advice(_problem: str) -> str:
    return " && ".join(dict.fromkeys(command for tool, command in INSTALL.items() if shutil.which(tool) is None))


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
    if is_shallow(root):
        raise ScanError("quality judges no shallow clone")
    if not git(root, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=dirty"):
        yield root
        return
    with tempfile.TemporaryDirectory() as tmp:
        clone = Path(tmp) / "clone"
        git(root, "clone", "--quiet", "--shared", "--no-checkout", "--origin", "origin", str(root), str(clone))
        if "origin" in git(root, "remote").split():
            address = git(root, "remote", "get-url", "origin").strip()
            git(clone, "remote", "set-url", "origin", re.sub(r"(?<=://)[^/]*@|\?.*", "", address))
        env = work_index(root, Path(tmp) / "index", clone / ".git" / "objects")
        tree = git_in(env, root, "write-tree").strip()
        commit = git(clone, *AUTHOR, "commit-tree", tree, "-p", "HEAD", "-m", "uncommitted work").strip()
        git(clone, "reset", "--quiet", "--hard", commit)
        yield clone


STEPS = (
    Step("comments", ("comments.py",), SCRIPTS / "comments.py", (), read_comments, nullcontext, no_advice),
    Step("defaults", ("defaults.py",), SCRIPTS / "defaults.py", (), read_defaults, nullcontext, no_advice),
    Step("principles", tuple(INSTALL), PRINCIPLES, LIMITS, read_principles, nullcontext, principles_advice),
    Step("quality", ("quality",), SCRIPTS / "quality_check.py", (), read_quality, committed, quality_advice),
)


def ran(step: Step, branch: Branch) -> tuple[list[str], list[str], str]:
    """Returns:
        The step's hits, its notes and, when it did not run, why.
    """
    try:
        with step.place(branch.root) as place:
            command = [sys.executable, str(step.script), "--repo", str(place), "--base", branch.base, "--json", *step.options]
            done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    except ScanError as error:
        return [], [], str(error)
    said = [line for line in done.stderr.splitlines() if line.strip()]
    if done.returncode not in RAN:
        return [], [], "\n".join([*said, f"{step.script.name} exited {done.returncode}"])
    try:
        hits, notes = step.read(json.loads(done.stdout), branch.added)
    except (ValueError, LookupError, TypeError) as error:
        return [], [], "\n".join([*said, f"unreadable output of {step.script.name}: {error!r}"])
    return hits, [*said, *notes], ""


def run_step(step: Step, branch: Branch) -> Result:
    started = time.monotonic()
    hits, notes, problem = ran(step, branch)
    return Result(step, hits, notes, problem, time.monotonic() - started)


def printable(text: str) -> str:
    return "".join(char if char.isprintable() or char == "\t" else char.encode("unicode_escape").decode() for char in text)


def details(result: Result, branch: Branch) -> list[str]:
    step = result.step
    lines = [("hit", hit) for hit in result.hits] + [("open" if UNREAD.match(note) else "note", note) for note in result.notes]
    if result.problem:
        own = [sys.executable, str(step.script), "--repo", str(branch.root), "--base", branch.base, *step.options]
        lines += [("open", line) for line in result.problem.splitlines()]
        lines.append(("run", step.advice(result.problem) or shlex.join(own)))
    return [f"{step.name}\t{kind}\t{printable(text)}" for kind, text in lines]


def table(results: list[Result]) -> list[str]:
    rows = [f"| {result.step.name} | {result.count()} | {', '.join(result.step.tools)} | {result.seconds:.1f} |" for result in results]
    return ["| step | hits | tool | seconds |", "| --- | --- | --- | --- |", *rows]


def next_line(results: list[Result], code: int) -> str:
    counts = ", ".join(f"{result.step.name} {result.count()}" for result in results)
    return f'cloud-agent skill kvb-code-clean {"open" if code else "clean"} "{counts}"'


def exit_code(results: list[Result]) -> int:
    if any(result.count() == "open" for result in results):
        return 2
    return 1 if any(result.hits for result in results) else 0


def own_environment() -> None:
    # Exception: git hands a hook its repository in GIT_DIR and GIT_INDEX_FILE, which every git call on the throwaway clone would then change.
    own = git(Path.cwd(), "rev-parse", "--local-env-vars").split()
    for name in os.environ.keys() & own:
        if not name.startswith("GIT_CONFIG"):
            del os.environ[name]
    os.environ.update(quiet_env())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True, metavar="REF")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda number, _frame: sys.exit(128 + number))
    try:
        own_environment()
        root = toplevel(args.repo)
        base = merge_base(root, args.base)
        branch = Branch(root, base, branch_lines(root, base, Reader(waiver, nul=True)))
    except ScanError as error:
        print(printable(f"clean_cloud: {error}"), file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["TMPDIR"] = tempfile.tempdir = tmp
        results = [run_step(step, branch) for step in STEPS]
    code = exit_code(results)
    count = sum(map(len, branch.added.values()))
    scope = f"{count} added lines in {len(branch.added)} files since {base[:12]}, the merge base with {args.base}"
    lines = [line for result in results for line in details(result, branch)]
    print("\n".join([*lines, printable(scope), "", *table(results), "", next_line(results, code)]))
    return code


if __name__ == "__main__":
    sys.exit(main())
