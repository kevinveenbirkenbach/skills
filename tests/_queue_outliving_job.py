"""Args:
    folder: where the job leaves its facts: `<name>.before` at its start, `<name>.after` at its end, one line in `runs`
        per start. It ends once `<name>.go` stands there.
    name: the name of the job.
    code: its exit code.
    tries: a JSON object of what it tries at its end: `write`, a path; `host`, an address; `socket`, a Unix socket.

Returns:
    The exit code, after a line of output every 50 ms until then.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from collections.abc import Callable
from pathlib import Path


def facts() -> dict:
    return {
        "pid": os.getpid(), "spaces": {name: os.readlink(f"/proc/self/ns/{name}") for name in ("mnt", "net", "pid", "user")},
        "mounts": Path("/proc/self/mountinfo").read_text(encoding="utf-8"), "environment": dict(os.environ),
    }


def outcome(attempt: Callable[[str], object], target: str) -> str:
    try:
        attempt(target)
    except OSError as error:
        return type(error).__name__ if error.errno is None else os.strerror(error.errno)
    return "done"


def asked(path: str) -> None:
    with socket.socket(socket.AF_UNIX) as door:
        door.connect(path)


def main() -> int:
    folder, name, code, tries = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), json.loads(sys.argv[4])
    with open(folder / "runs", "a", encoding="utf-8") as runs:
        runs.write(f"{name}\n")
    ways = {
        "write": lambda path: Path(path).write_text("out", encoding="utf-8"),
        "host": lambda host: socket.create_connection((host, 80), 2).close(),
        "socket": asked,
    }
    first = {key: outcome(ways[key], value) for key, value in tries.items()}
    (folder / f"{name}.before").write_text(json.dumps({**facts(), "tries": first}), encoding="utf-8")
    deadline = time.monotonic() + 100
    while not (folder / f"{name}.go").exists() and time.monotonic() < deadline:
        print(f"{name} works", flush=True)
        time.sleep(0.05)
    last = {key: outcome(ways[key], value) for key, value in tries.items()}
    (folder / f"{name}.after").write_text(json.dumps({**facts(), "tries": last}), encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
