#!/usr/bin/env python3
"""Stands in for claude --cloud.

Args:
    the brief says how it behaves: ASK <question> shows that question, or
    SILENT shows nothing, and both then wait for an answer; ENDS <words> ends
    at once with those words and a token as its error, or with nothing for no
    words; LEAVES ends well with an address of another form; otherwise it prints a session address. A folder its configuration
    does not trust makes it ask about trust first.
"""

import json
import os
import sys
import time
from pathlib import Path

WAIT_SECONDS = 60


def ask(question: str) -> None:
    """Shows question as Claude does, each word placed by a cursor code."""
    column = 3
    for word in question.split():
        print(f"\x1b[{column}G{word}", end="")
        column += len(word) + 1
    print("\r", flush=True)
    time.sleep(WAIT_SECONDS)


argv = sys.argv[1:]
options = dict(zip(argv[::2], argv[1::2], strict=True))
brief = options["--cloud"]
trusted = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8"))["projects"].get(os.getcwd(), {}).get("hasTrustDialogAccepted")
calls = Path(os.environ["FAKE_CLOUD_CALLS"])
count = calls.read_text(encoding="utf-8").count('"claude"') if calls.exists() else 0
with calls.open("a", encoding="utf-8") as kept:
    kept.write(json.dumps({"program": "claude", "options": options, "origin": Path("origin").read_text(encoding="utf-8"), "pid": os.getpid()}) + "\n")
Path(options["--debug-file"]).write_text(f"12:00 [DEBUG] theme loaded\n12:01 [ERROR] checkGithubAppInstalled: Bearer {os.environ['FAKE_TOKEN']} of kim@example.org said no\n", encoding="utf-8")
if not trusted:
    ask("Trust this folder?")
if "ASK " in brief:
    ask(brief.partition("ASK ")[2])
if "SILENT" in brief:
    time.sleep(WAIT_SECONDS)
if "ENDS" in brief:
    words = brief.partition("ENDS")[2].strip()
    sys.exit(f"starting\n\x1b[31mError: {words}\x1b[39m {os.environ['FAKE_TOKEN']}\n" if words else 1)
if "LEAVES" in brief:
    sys.exit(print("View: https://claude.ai/remote/start0000"))
print(f"Created cloud session: fake {count}")
print(f"View: https://claude.ai/code/session_start{count:04}?from=cli&m=0")
