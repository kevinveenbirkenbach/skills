#!/usr/bin/env python3
"""Args:
    --repo <dir>: the repository.
    --staged: scan the staged change against HEAD.
    --base <rev> [--head <rev>]: scan the change from <rev> to <head>
        (default HEAD).
    --json: print the findings as a JSON array.

Returns:
    Exit 0 when no added line waives a text-presence or value-pinning test,
    1 with one high finding per such line (path, line, rule, message), 2 when
    git fails.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

WAIVER = re.compile(r"(?:#|//)\s*nocheck:\s*test\.(text-presence|value-pinning)\b")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
RULES = "skills/kvb-code-review/tests.md"


def added(diff: str) -> list[tuple[str, int, str]]:
    lines, path, number = [], "", 0
    for text in diff.splitlines():
        if text.startswith("+++ "):
            path = text[6:] if text.startswith("+++ b/") else ""
        elif hunk := HUNK.match(text):
            number = int(hunk.group(1))
        elif text.startswith("+") and path:
            lines.append((path, number, text[1:]))
            number += 1
        elif text.startswith(" "):
            number += 1
    return lines


def findings(diff: str) -> list[dict]:
    return [
        {"path": path, "line": number, "severity": "high", "rule": f"{RULES}#waivers",
         "message": f"added waiver nocheck test.{match.group(1)}: delete the test it waives instead"}
        for path, number, text in added(diff) if (match := WAIVER.search(text))
    ]


def diff_of(repo: Path, args: argparse.Namespace) -> str:
    span = ["--cached"] if args.staged else [args.base, args.head]
    return subprocess.run(["git", "diff", "-U0", "--no-color", "--no-ext-diff", *span], cwd=repo, capture_output=True, text=True, check=True).stdout


def main() -> int:
    parser = argparse.ArgumentParser(prog="waivers")
    parser.add_argument("--repo", type=Path, required=True)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--staged", action="store_true")
    scope.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        found = findings(diff_of(args.repo, args))
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"waivers: git diff failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(found) if args.json else "\n".join(f"{item['path']}:{item['line']}: {item['message']}" for item in found))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
