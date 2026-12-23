#!/usr/bin/env python3
"""
Args:
    read FILE: writes the description of the open pull request of the branch
        checked out here into FILE and, for the check of write, FILE.old.
    write FILE: makes FILE that description.

Returns:
    The address of the pull request.

Exit codes:
    1 refused, the reason on stderr, neither FILE nor the description
        changed: no branch, no open pull request, no answer, or a description
        that is no longer the one in FILE.old.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

PULLS = "repos/{owner}/{repo}/pulls"


class Refused(Exception):
    pass


def answer(*command: str) -> str:
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode:
        raise Refused(f"{' '.join(command[:2])}: {done.stderr.strip()}")
    return done.stdout


def own_pull() -> dict:
    branch = answer("git", "branch", "--show-current").strip()
    if not branch:  # GitHub answers an empty head with every open pull request
        raise Refused("no branch is checked out")
    # only -F fills in {owner}, -f sends it as it stands
    found = json.loads(answer("gh", "api", "--method", "GET", PULLS, "-f", "state=open", "-F", f"head={{owner}}:{branch}"))
    if not found:
        raise Refused(f"{branch} has no open pull request")
    return found[0]


def read(file: Path, old: Path) -> str:
    pull = own_pull()
    for path in (file, old):
        path.write_bytes((pull["body"] or "").encode())
    return pull["html_url"]


def write(file: Path, old: Path) -> str:
    if not old.is_file():
        raise Refused(f"{old} is missing: read before you write")
    pull = own_pull()
    if (pull["body"] or "").encode() != old.read_bytes():
        raise Refused("somebody changed the description since you read it: read again and put your change into the new text")
    sent = json.loads(answer("gh", "api", "--method", "PATCH", f"{PULLS}/{pull['number']}", "-F", f"body=@{file}"))
    old.write_bytes((sent["body"] or "").encode())
    return sent["html_url"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Read or write the description of this branch's pull request.")
    parser.add_argument("word", choices=("read", "write"))
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    act = {"read": read, "write": write}[args.word]
    try:
        print(act(args.file, Path(f"{args.file}.old")))
    except Refused as reason:
        print(f"refused: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
