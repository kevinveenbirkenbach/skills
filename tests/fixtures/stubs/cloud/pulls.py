#!/usr/bin/env python3
"""Stand-in for gh that reads and changes the pull requests of one file.

Environment:
    FAKE_GH_PULLS: a JSON file {number: [pull request, ...]}; each read of a
        number takes its next entry and then stays on the last one. A
        repository has no workflow runs and no rule sets.
    FAKE_GH_CALLS: a file that receives one JSON list per call: the arguments
        of gh pr, or ["read", number].
    FAKE_GH_REFUSES: a JSON object {verb: [first error line, ...]}; each call
        of gh pr <verb> takes the next line and fails with it until none is
        left.
"""

import json
import os
import sys
from pathlib import Path

calls = Path(os.environ["FAKE_GH_CALLS"])
earlier = [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()] if calls.exists() else []


def record(call: list[str]) -> None:
    with calls.open("a", encoding="utf-8") as log:
        log.write(json.dumps(call) + "\n")


if sys.argv[1] == "pr":
    verb = sys.argv[2]
    lines = json.loads(os.environ["FAKE_GH_REFUSES"]).get(verb, [])
    seen = sum(call[0] == verb for call in earlier)
    record(sys.argv[2:])
    if seen < len(lines):
        sys.exit(lines[seen])
    sys.exit(0)

if sys.argv[2].startswith("repos/"):
    print(json.dumps({"total_count": 0, "workflow_runs": []} if "/actions/runs" in sys.argv[2] else []))
    sys.exit(0)

number = sys.argv[-1].partition("=")[2]
pulls = json.loads(Path(os.environ["FAKE_GH_PULLS"]).read_text(encoding="utf-8"))
if number not in pulls:
    sys.exit("Could not resolve to a PullRequest")
turn = min(earlier.count(["read", number]), len(pulls[number]) - 1)
record(["read", number])
print(json.dumps({"data": {"repository": {"pullRequest": pulls[number][turn]}}}))
