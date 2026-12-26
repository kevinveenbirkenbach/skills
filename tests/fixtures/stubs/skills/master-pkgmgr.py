#!/usr/bin/env python3
import json
import sys
from pathlib import Path

here = Path(sys.argv[0])
with here.with_name("calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
print(here.with_name("plan.json").read_text(encoding="utf-8"))
