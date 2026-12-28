#!/usr/bin/env python3
"""Run every cheap check over the staged files at once and name all findings.

Args:
    --repo: a directory inside the git work tree whose index is checked. The
        content is read as a checkout of the index writes it; the working
        tree is never looked at, nor what a link names outside of it. In a
        git hook the index of the commit counts, if it is the one of --repo.
    --json: print one JSON object instead of tab-separated lines.
    HOME: environment, where quality_check.py of the kvb-code-clean skill
        finds the quality binary. Every other tool comes from PATH.

Output:
    One `<file>:<line>\t<check>\t<message>\t<repair>` per finding, one `not
    checked\t<tool>\t<reason>\t<next step>` per tool that a staged file needs
    and that is missing, failed or ran out of time, then how much was looked at, then the verdict:
    `clean`, `findings: <n>` or `incomplete: <tool>, ...`. With findings and
    an unchecked tool the verdict is findings.

    <check> is one of these. Each judges a staged file whole, as the later
    checks do, unless it says otherwise.

    quality: quality check --staged. What it leaves unread is no clean file.
    jscpd: a block a staged line is part of, repeated anywhere in the index,
        in files with the suffix of a programming language. With jscpd
        settings of the repository only those count, and jscpd 4 then leaves
        out files over 1000 lines without a word.
    ruff, markdownlint: with the settings of the repository; a file
        without such a settings file in its folder or above is left out. The
        key markdownlint-cli2 in the package.json of the top folder counts as
        one for the whole repository, unless a .markdownlint-cli2.* file is
        beside it, and needs markdownlint-cli2 0.22 or newer.
    shellcheck: shell files by #! line or suffix.
    package: a new Python file in a folder without __init__.py, except the
        paths the repository excepts from coding.implicit-namespace of quality.
    json, yaml, toml: a file its parser refuses.
    link: a relative Markdown link that leads nowhere, on an added line or in
        a new or moved file, or whose target a staged deletion takes away, in
        any Markdown file. One that was dead before is not named.
    requirement: a new docs/requirements/<number>-<name>.md without its line
        in the README.md beside it, or with a number already taken.
    skill-words: a SKILL.md over 600 words, where the repository has no
        scripts/budget.py.
    budget: scripts/budget.py of the repository, run as it is staged, over
        the staged skills.
    conflict: merge conflict markers on added lines, and unmerged paths. A
        lone ======= is a heading below any text in Markdown, and below a
        short title in .rst, .txt, .adoc, .py and files without a suffix.

    budget, jscpd, markdownlint-cli2, ruff and shellcheck see only PATH of the
    caller, an empty HOME and LANG=C.UTF-8.

    A check that still runs LIMIT_SECONDS after the start is ended and named
    as not checked.

Exit codes:
    0 clean, 1 findings, 2 usage error, a failing git, a GIT_DIR that leaves
    open which repository is meant or no room for the staged files in the
    temporary folder, 3 incomplete.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import signal
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from quickcheck import runner, staged, tools

AT_ONCE = 4
LIMIT_SECONDS = 58.0
CLEAN, FINDINGS, USAGE, INCOMPLETE = 0, 1, 2, 3
MESSAGE_CHARS = 500
AGAIN = "; repair them, git add the files and run it again"
BY_HAND = "repair it by hand: the file name holds a sign that cannot be shown"


def judged(findings: list[staged.Finding], unchecked: list[runner.Unchecked]) -> tuple[str, int]:
    if findings:
        return f"findings: {len(findings)}", FINDINGS
    if unchecked:
        return f"incomplete: {', '.join(dict.fromkeys(entry.tool for entry in unchecked))}", INCOMPLETE
    return "clean", CLEAN


def look(repo: Path, scratch: Path, end: float) -> tuple[int, list[staged.Finding], list[runner.Unchecked]]:
    """Args:
        scratch: an empty folder, where the checks start: beside a file of the
            repository Python could take that file for a module.
        end: the time.monotonic() at which every check still running is ended.
    """
    os.environ["PATH"] = staged.own_path()
    if shutil.which("git") is None:
        return 0, [], [runner.Unchecked("git", "not installed, so no staged file was read", tools.INSTALL["git"])]
    root = staged.own_environment(repo)
    with contextlib.chdir(scratch):
        index = runner.read_index(root, scratch, end)
        if isinstance(index, runner.Unchecked):
            return 0, [], [index]
        return len(index.status), *runner.run_all(runner.CHECKS, index, AT_ONCE, end)


def printable(text: str) -> str:
    return "".join(sign if sign.isprintable() else "?" for sign in text)


def one_line(text: str) -> str:
    return printable(" ".join(text.split()))


def lines(findings: list[staged.Finding], unchecked: list[runner.Unchecked]) -> list[str]:
    found = [
        (f"{printable(entry.file)}:{entry.line}", entry.check, one_line(entry.message)[:MESSAGE_CHARS], entry.repair if entry.repair.isprintable() else BY_HAND)
        for entry in findings
    ]
    return ["\t".join(row) for row in (*found, *(("not checked", entry.tool, one_line(entry.reason), printable(entry.next_step)) for entry in unchecked))]


def say(files: int, findings: list[staged.Finding], unchecked: list[runner.Unchecked], seconds: float, as_json: bool) -> int:
    """Returns:
        The exit code of the verdict it prints.
    """
    verdict, code = judged(findings, unchecked)
    if as_json:
        rows = {"findings": [asdict(entry) for entry in findings], "not_checked": [asdict(entry) for entry in unchecked]}
        print(json.dumps({"verdict": verdict, "files": files, "seconds": seconds, **rows}, indent=1), flush=True)
    else:
        end = f"{files} staged files in {seconds} s{AGAIN if findings else ''}"
        print("\n".join([*lines(findings, unchecked), end, verdict]), flush=True)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")
    for ending in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(ending, lambda number, _: sys.exit(128 + number))
    started = time.monotonic()
    repo = Path(args.repo)
    if not repo.is_dir():
        print(f"quickcheck: {repo} is not a directory; pass --repo <a checkout>", file=sys.stderr)
        return USAGE
    try:
        with tempfile.TemporaryDirectory(prefix="quickcheck-") as scratch:
            seen = look(repo, Path(scratch).resolve(), started + LIMIT_SECONDS)
            return say(*seen, round(time.monotonic() - started, 1), args.json)
    except (staged.GitError, OSError) as error:
        print(f"quickcheck: {one_line(str(error))}; fix that, then run it again", file=sys.stderr)
        return USAGE


if __name__ == "__main__":
    sys.exit(main())
