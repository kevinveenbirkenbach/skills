#!/usr/bin/env python3
"""
Args:
    api --hostname github.com PATH: prints the JSON that answers.json beside
        it holds under PATH.

Exit codes:
    0 answered; 1 a path answers.json does not hold; 2 any other call.
"""

import json
import sys
from pathlib import Path

if sys.argv[1:4] != ["api", "--hostname", "github.com"] or len(sys.argv) != 5:
    sys.exit(2)
answers = json.loads(Path(__file__).with_name("answers.json").read_text(encoding="utf-8"))
if sys.argv[4] not in answers:
    words_of_gh = "gh: Not Found (HTTP 404)"
    sys.exit(words_of_gh)
print(json.dumps(answers[sys.argv[4]]))
