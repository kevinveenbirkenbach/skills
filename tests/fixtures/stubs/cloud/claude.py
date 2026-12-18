#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

calls = Path(os.environ["FAKE_CLAUDE_CALLS"])
count = len(calls.read_text(encoding="utf-8").splitlines()) if calls.exists() else 0
with calls.open("a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
print(f"Created cloud session: fake {count}")
print(f"View: https://claude.ai/code/session_fake{count}?from=cli&m=0")
