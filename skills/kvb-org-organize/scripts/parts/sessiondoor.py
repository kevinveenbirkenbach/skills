from __future__ import annotations

import json
import os
import socket
from pathlib import Path

DOOR_FOLDER = "kvb-mcp-proxy"
DOOR_LIMIT = 1 << 16
ANCESTRY_LIMIT = 64
CHECK = "operator_message"


def parent_of(pid: int) -> int:
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return 0
    fields = text.rsplit(")", 1)[-1].split()
    return int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else 0


def door() -> Path | None:
    """Returns:
        The socket the stdio MCP proxy of this process's agent session
        listens on: <runtime pid>.sock in DOOR_FOLDER of XDG_RUNTIME_DIR, for
        the first ancestor of this process that has one; None outside every
        agent session (a terminal, a timer) and in a sandbox.
    """
    folder = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / DOOR_FOLDER
    pid, seen = os.getpid(), 0
    while pid > 1 and seen < ANCESTRY_LIMIT:
        if (folder / f"{pid}.sock").is_socket():
            return folder / f"{pid}.sock"
        pid, seen = parent_of(pid), seen + 1
    return None


def checked(path: Path, arguments: dict, seconds: float) -> object:
    """Args:
        path: the door() of the session.
        arguments: those of the hub's tool operator_message, of a purpose the
            door relays.
        seconds: how long the hub may take.

    Returns:
        The JSON the door answered, signed by the key of the session.

    Raises:
        OSError or ValueError for a door that gave no JSON in time.
    """
    request = json.dumps({"tool": CHECK, "arguments": arguments}).encode() + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as line:
        line.settimeout(seconds)
        line.connect(str(path))
        line.sendall(request)
        return json.loads(line.makefile("rb").readline(DOOR_LIMIT))
