#!/usr/bin/env python3
"""A gh that lists one change per area and fails the first request for what changed.

Args:
    as gh takes them; the listing of an area answers 304 once it gets the ETag of the listing.

Exit codes:
    0 answered; 1 the first request for a source, remembered by a marker beside this file;
    one pull request never fails.
"""

import json
import re
import sys
from pathlib import Path

WORKS = "number=4"
SOURCE = re.compile(r"code-scanning|secret-scanning|dependabot|issue|number=[48]")
COMMENTS = {"nodes": [{"id": "C1", "author": {"login": "bob"}, "body": "x"}]}
PULL = {"state": "OPEN", "author": {"login": "alice"}, "reviewThreads": {"nodes": []}, "comments": COMMENTS}
ANSWERS = {
    "code-scanning": {"number": 5, "rule": "r", "path": "app.py", "line": 1},
    "secret-scanning": {"number": 9, "type": "some_token"},
    "dependabot": {"number": 3, "rule": "GHSA-x", "path": "requirements.txt", "package": "p"},
    "issue": [{"number": 5, "title": "t"}],
}


def answer(source: str) -> object:
    if source in ANSWERS:
        return ANSWERS[source]
    comments = {"nodes": [{**COMMENTS["nodes"][0], "id": source}]}
    return {"data": {"repository": {"pullRequest": {**PULL, "comments": comments}}}}


def main(argv: list[str]) -> int:
    asked = " ".join(argv)
    if argv[:2] == ["api", "-i"]:
        known = "If-None-Match" in asked
        head = "304 Not Modified" if known else '200 OK\r\nEtag: "e1"'
        body = "" if known else '[{"number": 4}, {"number": 8}]'
        sys.stdout.write(f"HTTP/2.0 {head}\r\n\r\n{body}")
        return 0
    source = SOURCE.search(asked)[0]
    marker = Path(__file__).with_name(f"failed-{source}")
    if source != WORKS and not marker.exists():
        marker.touch()
        print("gh: Bad Gateway (HTTP 502)", file=sys.stderr)
        return 1
    print(json.dumps(answer(source)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
