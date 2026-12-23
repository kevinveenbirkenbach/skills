#!/usr/bin/env python3
"""List the open branches of a remote with their lag behind the base and their owner.

Args:
    --repo: path of the local clone.
    --remote: remote whose branches are listed, e.g. origin.
    --base: base branch on that remote, e.g. main.
    --email: the operator's commit email; a branch whose own commits all carry
        it belongs to the operator.
    --login: the operator's forge login, matched against pull request authors.
    --prs: file with `gh pr list --state open --json
        number,headRefName,author,isCrossRepository`; omit it for branches only.
    --json: print the rows as JSON instead of tab-separated lines.

Exit codes:
    0 done, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple


class Operator(NamedTuple):
    """Args:
        email: the commit email, --email.
        login: the forge login, --login.
    """

    email: str
    login: str


def fail(message: str) -> None:
    print(f"branches: {message}", file=sys.stderr)
    sys.exit(2)


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        fail(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def load_prs(path: str | None) -> list[dict]:
    if path is None:
        return []
    try:
        prs = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        fail(f"{path} is not the JSON of gh pr list")
    if not isinstance(prs, list):
        fail(f"{path} is not a list of pull requests")
    return prs


def branch_row(repo: Path, target: str, ref: str, pr: dict | None, operator: Operator) -> dict | None:
    """Args:
        repo: the local clone.
        target: the base branch as `<remote>/<base>`.
        ref: the branch as `<remote>/<branch>`.
        pr: its open pull request, None without one.
        operator: whose branches count as mine.

    Returns:
        The row of the branch, without its name; None when it has no commit
        of its own.
    """
    ahead = int(git(repo, "rev-list", "--count", f"{target}..{ref}"))
    if ahead == 0:
        return None
    behind = int(git(repo, "rev-list", "--count", f"{ref}..{target}"))
    authors = sorted(set(git(repo, "log", "--format=%ae", f"{target}..{ref}").split()))
    mine = (pr["author"]["login"] == operator.login) if pr else authors == [operator.email]
    return {"pr": pr["number"] if pr else None, "ahead": ahead, "behind": behind, "authors": authors, "mine": mine}


def fork_row(pr: dict, operator: Operator) -> dict:
    return {
        "branch": pr["headRefName"], "pr": pr["number"], "ahead": None, "behind": None,
        "authors": [pr["author"]["login"]], "mine": pr["author"]["login"] == operator.login, "fork": True,
    }


def rows(repo: Path, remote: str, base: str, operator: Operator, prs: list[dict]) -> list[dict]:
    target = f"{remote}/{base}"
    git(repo, "rev-parse", "--verify", target)
    by_branch = {pr["headRefName"]: pr for pr in prs if not pr.get("isCrossRepository")}
    found = []
    refs = git(repo, "for-each-ref", "--format=%(refname:short)", f"refs/remotes/{remote}/")
    for ref in refs.split():
        branch = ref.removeprefix(f"{remote}/")
        if branch in (base, "HEAD") or ref == remote:
            continue
        row = branch_row(repo, target, ref, by_branch.get(branch), operator)
        if row is not None:
            found.append({"branch": branch, **row})
    return [*found, *(fork_row(pr, operator) for pr in prs if pr.get("isCrossRepository"))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for name in ("--repo", "--remote", "--base", "--email", "--login"):
        parser.add_argument(name, required=True)
    parser.add_argument("--prs")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    repo = Path(args.repo)
    if not repo.is_dir():
        fail(f"{repo} is not a directory")
    found = rows(repo, args.remote, args.base, Operator(args.email, args.login), load_prs(args.prs))
    if args.json:
        print(json.dumps(found, indent=1))
        return 0
    for row in found:
        print(
            f"{row['branch']}\t#{row['pr'] or '-'}\tahead {row['ahead']}\tbehind {row['behind']}"
            f"\t{'mine' if row['mine'] else ', '.join(row['authors'])}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
