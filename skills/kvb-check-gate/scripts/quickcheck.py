#!/usr/bin/env python3
"""Run every cheap check over the staged files at once and name all findings.

Args:
    --repo: a directory inside the git work tree whose index is checked. The
        content is read as staged; the working tree is never looked at. In a
        git hook the index of the commit counts, if it is the one of --repo.
    --json: print one JSON object instead of tab-separated lines.
    HOME: environment, where quality_check.py of the kvb-code-clean skill
        finds the quality binary. Every other tool comes from PATH.

Checks:
    quality: quality check --staged.
    jscpd: a block a staged line is part of, repeated anywhere in the index.
    ruff, markdownlint-cli2: with the settings of the repository; a file
        without such a settings file in its folder or above is left out.
    shellcheck: shell files by suffix or #! line.
    package: a new Python file in a folder without __init__.py, except the
        paths .qualityignore.yml lists under coding.implicit-namespace.
    json, yaml, toml: a file its parser refuses.
    link: a relative Markdown link that leads nowhere, on an added line or in
        a new or moved file, or whose target a staged deletion takes away, in
        any Markdown file. One that was dead before is not named.
    requirement: a new docs/requirements/<number>-<name>.md without its line
        in the README.md beside it, or with a number already taken.
    skill-words: a SKILL.md over 600 words.
    budget: scripts/budget.py of the repository, run as it is staged, over
        the staged skills.
    conflict: merge conflict markers on added lines, and unmerged paths.
    Every other check judges a staged file whole, as the later checks do.

    AT_ONCE checks run side by side, the built-in ones first. LIMIT_SECONDS
    after the start whatever still runs is killed and named as not checked,
    so the command ends within a minute.

Output:
    One `<file>:<line>\t<check>\t<message>\t<repair>` per finding, one `not
    checked\t<tool>\t<reason>\t<install command>` per tool that is missing,
    failed or ran out of time, then how much was looked at, then the verdict:
    `clean`, `findings: <n>` or `incomplete: <tool>, ...`. With findings and
    an unchecked tool the verdict is findings.

Exit codes:
    0 clean, 1 findings, 2 usage error, a failing git, a GIT_DIR that leaves
    open which repository is meant or no room for the staged files in the
    temporary folder, 3 incomplete.
"""

from __future__ import annotations

import argparse
import json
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


def judged(findings: list[staged.Finding], unchecked: list[runner.Unchecked]) -> tuple[str, int]:
    if findings:
        return f"findings: {len(findings)}", FINDINGS
    if unchecked:
        return f"incomplete: {', '.join(dict.fromkeys(entry.tool for entry in unchecked))}", INCOMPLETE
    return "clean", CLEAN


def look(repo: Path, end: float) -> tuple[int, list[staged.Finding], list[runner.Unchecked]]:
    if shutil.which("git") is None:
        return 0, [], [runner.Unchecked("git", "not installed, so no staged file was read", tools.INSTALL["git"])]
    with tempfile.TemporaryDirectory(prefix="quickcheck-") as scratch:
        index = runner.read_index(staged.own_environment(repo), Path(scratch).resolve(), end)
        if isinstance(index, runner.Unchecked):
            return 0, [], [index]
        return len(index.status), *runner.run_all(runner.CHECKS, index, AT_ONCE, end)


def shown(text: str) -> str:
    return "".join(sign if sign.isprintable() else "?" for sign in " ".join(text.split()))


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
        print(f"quickcheck: {repo} is not a directory", file=sys.stderr)
        return USAGE
    try:
        files, findings, unchecked = look(repo, started + LIMIT_SECONDS)
    except (staged.GitError, OSError) as error:
        print(f"quickcheck: {error}", file=sys.stderr)
        return USAGE
    seconds = round(time.monotonic() - started, 1)
    verdict, code = judged(findings, unchecked)
    if args.json:
        rows = {"findings": [asdict(entry) for entry in findings], "not_checked": [asdict(entry) for entry in unchecked]}
        print(json.dumps({"verdict": verdict, "files": files, "seconds": seconds, **rows}, indent=1))
        return code
    for entry in findings:
        print("\t".join([f"{shown(entry.file)}:{entry.line}", entry.check, shown(entry.message), shown(entry.repair)]))
    for entry in unchecked:
        print("\t".join(["not checked", entry.tool, shown(entry.reason), entry.install]))
    print(f"{files} staged files in {seconds} s")
    print(verdict)
    return code


if __name__ == "__main__":
    sys.exit(main())
