#!/usr/bin/env python3
"""Args:
    --repo: a worktree of the repository.
    --staged | --base <ref>: the change to look at.
    --judgement: the JSON findings written by ux.md of Quality's
        kvb-quality-review. With it Quality's review.py checks and counts
        them, without it `quality check` counts its ux.* rules alone.

Returns:
    One line per finding, then `✨ ux <n> %`, `~<n> %` once a judged finding
    counts, or `✨ ux –` for a change that touches no page and no line that
    speaks to a person.
    Exit 0 at 100 % or `–`, 3 below, 2 on a usage error or when Quality is
    missing, older than 1.8.0 or failed: no value, never a pass.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

OK, USAGE, BELOW = 0, 2, 3
ANSWERED = (0, 1)
FULL = 100
UX = "ux"
JUDGED = "~"
INSTALL = "install Quality 1.8.0 or newer (infinito-nexus/quality)"
PYTHON, CLI = "kvb-quality-python", "quality"


class Refused(Exception):
    pass


def program(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise Refused(f"{name} is not on PATH: {INSTALL}")
    return found


def reviewer() -> Path:
    script = Path.home() / ".claude" / "skills" / "kvb-quality-review" / "scripts" / "review.py"
    if not script.is_file():
        raise Refused(f"{script} is missing: {INSTALL}")
    return script


def report(repo: Path, command: list[str]) -> dict:
    done = subprocess.run(command, cwd=repo, capture_output=True, text=True, check=False)
    if done.returncode not in ANSWERED:
        raise Refused(f"{Path(command[0]).name} exited {done.returncode}: {done.stderr.strip()}")
    return json.loads(done.stdout)


def counted(scores: dict) -> object:
    if UX not in scores:
        raise Refused(f"this Quality counts no UX: {INSTALL}")
    return scores[UX]


def measured(repo: Path, mode: list[str]) -> tuple[object, list[dict]]:
    found = report(repo, [program(CLI), "check", *mode, "--json"])
    hits = [hit for hit in found["findings"] if hit["rule"].startswith(f"{UX}.")]
    return counted(found), [{**hit, "message": hit["summary"]} for hit in hits]


def judged(repo: Path, mode: list[str], answer: Path) -> tuple[object, list[dict]]:
    command = [program(PYTHON), str(reviewer()), "--repo", str(repo), *mode, "--ux-judgement", str(answer), "--json"]
    found = report(repo, command)
    return counted(found["scores"]), [hit for hit in found["findings"] if hit["lens"] == UX]


def shown(hit: dict) -> str:
    place = hit["path"] if hit["line"] is None else f"{hit['path']}:{hit['line']}"
    return f"{place}: {hit['rule']} [{hit['severity']}] {hit['message']}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--staged", action="store_true")
    where.add_argument("--base")
    parser.add_argument("--judgement", type=Path)
    args = parser.parse_args()
    mode = ["--staged"] if args.staged else ["--base", args.base]
    try:
        repo = args.repo.resolve()
        value, hits = judged(repo, mode, args.judgement.resolve()) if args.judgement else measured(repo, mode)
    except (Refused, OSError, ValueError, LookupError, TypeError) as error:
        print(f"ux: {error}", file=sys.stderr)
        return USAGE
    if value is None:
        print("✨ ux – (no page and no line that speaks to a person changed)")
        return OK
    print("\n".join([*map(shown, hits), f"✨ ux {value} %"]))
    return OK if int(str(value).removeprefix(JUDGED)) == FULL else BELOW


if __name__ == "__main__":
    sys.exit(main())
