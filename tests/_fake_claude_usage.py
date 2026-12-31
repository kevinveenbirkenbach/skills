#!/usr/bin/env python3
"""Args:
    any: a fake Claude Code for tests; it writes its arguments, one JSON list
        a line, to calls.jsonl beside the running copy of itself, prints
        answer.jsonl from there and exits with the code in code.txt. With
        sleep.txt it writes its process id to pid.txt and never ends. Like
        the real one it leaves a session in ../.claude/sessions, which the
        hub lists as an agent, unless told to keep none and to run no hook.
"""

import json
import os
import sys
import time
from pathlib import Path

folder = Path(__file__).resolve().parent
with (folder / "calls.jsonl").open("a", encoding="utf-8") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\n")
settings = json.loads(sys.argv[sys.argv.index("--settings") + 1]) if "--settings" in sys.argv else {}
if "--no-session-persistence" not in sys.argv or not settings.get("disableAllHooks"):
    sessions = folder.parent / ".claude" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / f"{os.getpid()}.json").write_text(json.dumps({"sessionId": f"usage-{os.getpid()}"}), encoding="utf-8")
if (folder / "sleep.txt").exists():
    (folder / "pid.txt").write_text(str(os.getpid()), encoding="utf-8")
    while True:
        time.sleep(1)
sys.stdout.write((folder / "answer.jsonl").read_text(encoding="utf-8"))
sys.exit(int((folder / "code.txt").read_text(encoding="utf-8")))
