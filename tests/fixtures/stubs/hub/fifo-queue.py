#!/usr/bin/env python3
"""Args:
    hold --kind=<kind> --task=<task> [--session=<session>] -- <command>...:
        a hold as client/runner.py and the tests run it.

Environment:
    STUB_QUEUE_DIR: the fake queue's directory: line.jsonl gets each hold
        in arrival order, {pid, kind, task}; runs.jsonl each grant and end,
        {event, kind, task, at}.

Returns:
    The command's exit code: a queue of one slot that grants the holds in
    arrival order, each once every hold before it has exited.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

folder = Path(os.environ["STUB_QUEUE_DIR"])
argv = sys.argv[1:]
split = argv.index("--")
words = dict(word[2:].split("=", 1) for word in argv[1:split])
me = {"pid": os.getpid(), "kind": words["kind"], "task": words["task"]}


def note(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(row) + "\n")


def alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0]
    except OSError:
        return False
    return state != "Z"


def ahead() -> list[dict]:
    rows = [json.loads(line) for line in (folder / "line.jsonl").read_text(encoding="utf-8").splitlines()]
    mine = next(at for at, row in enumerate(rows) if row["pid"] == me["pid"])
    return [row for row in rows[:mine] if alive(row["pid"])]


note(folder / "line.jsonl", me)
while ahead():
    time.sleep(0.05)
note(folder / "runs.jsonl", {"event": "start", "kind": me["kind"], "task": me["task"], "at": time.time()})
code = subprocess.run(argv[split + 1 :], check=False).returncode
note(folder / "runs.jsonl", {"event": "end", "kind": me["kind"], "task": me["task"], "at": time.time()})
sys.exit(code)
