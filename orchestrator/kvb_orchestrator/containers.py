"""Returns:
    CONTAINERS_POST: the route the rootless Docker runner posts its sample
        to (requirement 282, client/docker_status.py).
    CONTAINERS_ROUTE: the page's read-only view of that sample. No route of
        the hub starts, stops or execs a container: the hub holds no Docker
        socket and only keeps what the runner reported.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

from .errors import ToolError
from .fields import decode, expect

CONTAINERS_POST = "/api/runner/containers"
CONTAINERS_ROUTE = "/api/containers"
CONTAINER_LIMIT = 24
REPORTED_LIMIT = 100000
REPORTED = "reported"
LOG_LINES = 40
LINE_LIMIT = 240
TEXT_LIMITS = {"id": 12, "name": 128, "image": 256, "state": 32, "status": 128}
KEYS = (*TEXT_LIMITS, "job", "logs")
CONTAINER_ID = re.compile(r"[0-9a-f]{12}")
JOB_ID = re.compile(r"(?:[0-9a-f]{16})?")
PRINTABLE = re.compile(r"[^\x00-\x08\x0b-\x1f\x7f]*")


@dataclass
class ContainerBoard:
    """
    Args:
        containers: its containers as checked().
        at: epoch seconds of the post, None before the first.
        reported: how many containers the daemon listed, the kept ones and
            those beyond CONTAINER_LIMIT.
    """

    containers: list[dict] = field(default_factory=list)
    at: float | None = None
    reported: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


def checked(entry: object) -> dict:
    """Returns:
        One posted container with exactly KEYS: id 12 hex, the texts within
        TEXT_LIMITS, job a hub job id or "", logs at most LOG_LINES printable
        lines of at most LINE_LIMIT characters.

    Raises:
        ToolError for any other shape.
    """
    if not isinstance(entry, dict):
        raise ToolError("a container must be an object")
    expect(entry, KEYS)
    texts = {key: entry[key] for key in TEXT_LIMITS}
    if not all(isinstance(value, str) and len(value) <= TEXT_LIMITS[key] and PRINTABLE.fullmatch(value) for key, value in texts.items()):
        raise ToolError(f"a container's {', '.join(TEXT_LIMITS)} must be printable text within {TEXT_LIMITS}")
    if not CONTAINER_ID.fullmatch(entry["id"]):
        raise ToolError("a container id must be 12 hex digits")
    if not isinstance(entry["job"], str) or not JOB_ID.fullmatch(entry["job"]):
        raise ToolError("a container's job must be a hub job id or empty")
    logs = entry["logs"]
    if not isinstance(logs, list) or len(logs) > LOG_LINES or not all(isinstance(line, str) and len(line) <= LINE_LIMIT and PRINTABLE.fullmatch(line) for line in logs):
        raise ToolError(f"a container's logs must be at most {LOG_LINES} printable lines of at most {LINE_LIMIT} characters")
    return {**texts, "job": entry["job"], "logs": list(logs)}


def reported_of(payload: dict, kept: int) -> int:
    """Returns:
        The daemon's whole container count the runner reported, from kept
        to REPORTED_LIMIT; kept when a runner from before 396 sends none.

    Raises:
        ToolError for any other value.
    """
    if REPORTED not in payload:
        return kept
    value = payload[REPORTED]
    if not isinstance(value, int) or isinstance(value, bool) or not kept <= value <= REPORTED_LIMIT:
        raise ToolError(f"reported must be a count from the kept containers to {REPORTED_LIMIT}")
    return value


class Containers:
    def record_containers(self, body: bytes) -> dict:
        """Args:
            body: {"containers": [...], "reported": n} from the rootless
                runner: at most CONTAINER_LIMIT containers, each as checked()
                takes it, and how many the daemon listed (reported_of()).

        Returns:
            {"kept": n} once the sample replaced the one before.
        """
        payload = decode(body)
        expect(payload, ("containers", *[key for key in (REPORTED,) if key in payload]))
        listed = payload["containers"]
        if not isinstance(listed, list) or len(listed) > CONTAINER_LIMIT:
            raise ToolError(f"containers must be a list of at most {CONTAINER_LIMIT}")
        kept = [checked(entry) for entry in listed]
        reported = reported_of(payload, len(kept))
        with self.container_board.lock:
            self.container_board.containers = kept
            self.container_board.at = time.time()
            self.container_board.reported = reported
        return {"kept": len(kept)}

    def containers_view(self) -> dict:
        """Returns:
            {"at", "containers", "reported"}: the last sample, read-only, and
            how many containers the daemon listed; at None while the rootless
            runner has posted none.
        """
        with self.container_board.lock:
            board = self.container_board
            return {"at": board.at, "containers": [dict(entry, logs=list(entry["logs"])) for entry in board.containers], REPORTED: board.reported}
