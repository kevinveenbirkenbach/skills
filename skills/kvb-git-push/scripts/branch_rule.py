#!/usr/bin/env python3
"""
Args:
    hook: the pre-bash entry of hooks.py. Reads the hook event from stdin.
        Refuses (exit 2) a `gh pr create` whose --base/-B is not the
        repository's default branch, naming the open PR whose head is that
        base. Refuses an `operator.py add` row running `approval.py push` for
        a branch that is no open PR's head when the files it changes (git diff
        --name-only <default>...<sha> in the row's worktree) overlap files of
        an open PR, unless the row's --reason has `deploys alone: <why>`.
        When GitHub or git does not answer it asks (permissionDecision ask).
        Any other command exits 0 without output or network call.

Exit codes:
    0 allowed or asked; 2 refused.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

SEPARATORS = ("&&", "||", ";", "|")
DEPLOYS_ALONE = re.compile(r"deploys alone:\s*\S")
REMOTE = re.compile(r"[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$")
TIMEOUT = 30
SHOWN = 8
GIT = ("git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")


class Unreachable(Exception):
    pass


def run(argv: list[str], cwd: str | None = None) -> str:
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, check=False, cwd=cwd, timeout=TIMEOUT, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise Unreachable(f"{argv[0]}: {error}") from error
    if done.returncode:
        raise Unreachable(
            next(
                (line.strip() for line in done.stderr.splitlines() if line.strip()),
                f"{argv[0]} exited {done.returncode}",
            )
        )
    return done.stdout


def gh_json(argv: list[str], cwd: str | None = None) -> object:
    try:
        return json.loads(run(["gh", *argv], cwd))
    except ValueError as error:
        raise Unreachable("gh answered no JSON") from error


def default_branch(repo: str | None, cwd: str | None) -> str:
    argv = ["repo", "view", *([repo] if repo else []), "--json", "defaultBranchRef"]
    try:
        return gh_json(argv, cwd)["defaultBranchRef"]["name"]
    except (KeyError, TypeError) as error:
        raise Unreachable("gh named no default branch") from error


def open_pulls(repo: str | None, cwd: str | None) -> list[dict]:
    argv = [
        "pr",
        "list",
        *(["--repo", repo] if repo else []),
        "--state",
        "open",
        "--limit",
        "200",
        "--json",
        "number,headRefName,files",
    ]
    pulls = gh_json(argv, cwd)
    if not isinstance(pulls, list):
        raise Unreachable("gh answered no pull request list")
    return pulls


def changed_files(worktree: str, default: str, sha: str) -> set[str]:
    try:
        out = run([*GIT, "diff", "--no-ext-diff", "--name-only", "--end-of-options", f"origin/{default}...{sha}", "--"], worktree)
    except Unreachable:
        out = run([*GIT, "diff", "--no-ext-diff", "--name-only", "--end-of-options", f"{default}...{sha}", "--"], worktree)
    return {line for line in out.splitlines() if line}


def option(words: list[str], *flags: str) -> str | None:
    for index, word in enumerate(words):
        if word in flags and index + 1 < len(words):
            return words[index + 1]
        for flag in flags:
            if word.startswith(flag + "=") and flag.startswith("--"):
                return word[len(flag) + 1 :]
    return None


def add_rows(tokens: list[str]) -> list[list[str]]:
    rows = []
    for start in [
        index + 2
        for index, token in enumerate(tokens[:-1])
        if Path(token).name == "operator.py" and tokens[index + 1] == "add"
    ]:
        rest = tokens[start:]
        rows.append(
            rest[
                : next(
                    (
                        index
                        for index, word in enumerate(rest)
                        if word in SEPARATORS or Path(word).name == "operator.py"
                    ),
                    len(rest),
                )
            ]
        )
    return rows


def split(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return []


def find(words: list[str], *sequence: str) -> int | None:
    names = [Path(word).name for word in words]
    return next(
        (
            index
            for index in range(len(words) - len(sequence) + 1)
            if names[index : index + len(sequence)] == list(sequence)
        ),
        None,
    )


def create_refusal(words: list[str], cwd: str | None) -> str | None:
    at = find(words, "gh", "pr", "create")
    if at is None:
        return None
    rest = words[at + 3 :]
    base = option(rest, "--base", "-B")
    if base is None:
        return None
    repo = option(rest, "--repo", "-R")
    default = default_branch(repo, cwd)
    if base == default:
        return None
    try:
        stacked = [
            pull["number"]
            for pull in open_pulls(repo, cwd)
            if pull.get("headRefName") == base
        ]
    except Unreachable:
        stacked = []
    named = f" (stacked on PR #{stacked[0]})" if stacked else ""
    return (
        f"kvb-git-push rule 'One implementation, one PR': a PR based on {base!r}{named} is forbidden; the base is the default branch {default!r}. "
        "Commit the change onto that PR's head branch, or build it to deploy alone on the default branch"
    )


def push_refusal(row: list[str], cwd: str | None) -> str | None:
    words = split(option(row, "--command") or "")
    at = find(words, "approval.py", "push")
    if at is None:
        return None
    if DEPLOYS_ALONE.search(option(row, "--reason") or ""):
        return None
    rest = words[at + 2 :]
    branch, sha, url = (
        option(rest, "--branch"),
        option(rest, "--sha"),
        option(rest, "--url"),
    )
    worktree = option(rest, "--worktree") or option(row, "--dir") or cwd
    found = REMOTE.search(url or "")
    if not (branch and sha and found and worktree):
        raise Unreachable(
            "the push row names no --branch, --sha, --url and worktree to check"
        )
    repo = found[1]
    pulls = open_pulls(repo, worktree)
    if any(pull.get("headRefName") == branch for pull in pulls):
        return None
    files = changed_files(worktree, default_branch(repo, worktree), sha)
    overlaps = {
        pull["number"]: sorted(
            files & {item["path"] for item in pull.get("files") or []}
        )
        for pull in pulls
    }
    overlaps = {number: shared for number, shared in overlaps.items() if shared}
    if not overlaps:
        return None
    shown = "; ".join(
        f"PR #{number}: {', '.join(shared[:SHOWN])}"
        for number, shared in overlaps.items()
    )
    return (
        f"kvb-git-push rule 'One implementation, one PR': branch {branch!r} has no open PR but changes files an open PR touches ({shown}). "
        "Commit onto that PR's head branch, or add `deploys alone: <why>` to the row's --reason when it builds and deploys alone"
    )


def refusal(command: str, cwd: str | None) -> str | None:
    tokens = split(command)
    rows = add_rows(tokens)
    for words in [tokens, *(split(option(row, "--command") or "") for row in rows)]:
        if message := create_refusal(words, cwd):
            return message
    for row in rows:
        if message := push_refusal(row, cwd):
            return message
    return None


def cmd_hook(_args: argparse.Namespace) -> int:
    raw = sys.stdin.read()
    creates = "pr" in raw and "create" in raw and "gh" in raw
    pushes = "operator.py" in raw and "approval.py" in raw and "push" in raw
    if not (creates or pushes):
        return 0
    try:
        event = json.loads(raw)
    except ValueError:
        return 0
    if not isinstance(event, dict):
        return 0
    command = (event.get("tool_input") or {}).get("command")
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    if not isinstance(command, str):
        return 0
    try:
        message = refusal(command, cwd)
    except Unreachable as error:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "ask",
                        "permissionDecisionReason": f"kvb-git-push: could not check the one-PR rule ({error}); confirm this command",
                    }
                }
            )
        )
        return 0
    if message:
        print(message, file=sys.stderr)
        return 2
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description='Enforce "One implementation, one PR" on `gh pr create` and push rows.')
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook")
    parser.parse_args()
    return cmd_hook(argparse.Namespace())


if __name__ == "__main__":
    sys.exit(main())
