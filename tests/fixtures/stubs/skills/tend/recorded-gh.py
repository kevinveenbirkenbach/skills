#!/usr/bin/env python3
"""A gh that answers from answers.json beside it, as gh prints after its --jq.

Args:
    as gh takes them.

Exit codes:
    0 answered; 1 no key of answers.json is part of what was asked. A conditional request always answers 304.
"""

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    asked = " ".join(argv)
    if argv[:2] == ["api", "-i"]:
        sys.stdout.write("HTTP/2.0 304 Not Modified\r\n\r\n")
        return 0
    answers = json.loads(Path(__file__).with_name("answers.json").read_text(encoding="utf-8"))
    found = next((answer for part, answer in answers.items() if part in asked), None)
    if found is None:
        print("gh: Bad Gateway (HTTP 502)", file=sys.stderr)
        return 1
    print(found, end="\n" if found else "")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
