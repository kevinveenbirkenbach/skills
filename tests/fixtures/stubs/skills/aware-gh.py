#!/usr/bin/env python3
import json
import sys
from pathlib import Path

here, args = Path(sys.argv[0]), sys.argv[1:]
with here.with_name("calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\n")
for refusal in (here.with_name(f"refused-{args[1]}"), here.with_name(f"refused-{args[1]}-{args[2]}")):
    if refusal.exists():
        sys.exit(refusal.read_text(encoding="utf-8"))
answer = here.with_name(f"pr-{args[2]}.diff" if args[:2] == ["pr", "diff"] else "prs.json")
print(answer.read_text(encoding="utf-8") if answer.exists() else "", end="")
