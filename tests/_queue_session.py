"""Args:
    session: the session id this process registers in ~/.claude/sessions, as every agent program does.
    folder: where it writes `session` once its commands started.
    commands: a JSON list of argument lists, each started as a child whose output this process reads through a pipe,
        the next one once the queue below AGENTS_COUNCIL_ROOT holds the one before.

Returns:
    Nothing: it stays until it is killed. On SIGTERM it closes as an agent program does: it kills the whole process tree
    of its commands first and ends then.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path


def start_time(pid: int) -> str:
    return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[19]


def children(pid: int) -> list[int]:
    found = []
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = path.read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        except OSError:
            continue
        if int(fields[1]) == pid:
            found.append(int(path.parent.name))
    return found


def tree(pid: int) -> list[int]:
    return [pid, *(below for child in children(pid) for below in tree(child))]


def close(_signum: int, _frame: object) -> None:
    for pid in (below for child in children(os.getpid()) for below in tree(child)):
        os.kill(pid, signal.SIGKILL)
    os._exit(0)


def queued() -> int:
    store = Path(os.environ["AGENTS_COUNCIL_ROOT"]) / "queue.json"
    return len(json.loads(store.read_text(encoding="utf-8"))["entries"]) if store.exists() else 0


def start(command: list[str], folder: Path) -> int:
    before = queued()
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    threading.Thread(target=listen, args=(child, folder), daemon=True).start()
    while queued() == before and child.poll() is None:
        time.sleep(0.02)
    return child.pid


def listen(child: subprocess.Popen, folder: Path) -> None:
    with open(folder / f"heard-{child.pid}", "wb") as heard:
        for line in child.stdout:
            heard.write(line)
            heard.flush()
    begun = folder / f"begun-{child.pid}"
    begun.write_text(str(child.wait()), encoding="utf-8")
    begun.replace(folder / f"code-{child.pid}")


def main() -> None:
    session, folder, commands = sys.argv[1], Path(sys.argv[2]), json.loads(sys.argv[3])
    records = Path.home() / ".claude" / "sessions"
    records.mkdir(parents=True, exist_ok=True)
    (records / f"{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": session, "procStart": start_time(os.getpid()), "name": "Ada"}), encoding="utf-8")
    signal.signal(signal.SIGTERM, close)
    (folder / "session").write_text(json.dumps([start(command, folder) for command in commands]), encoding="utf-8")
    while True:
        signal.pause()


if __name__ == "__main__":
    main()
