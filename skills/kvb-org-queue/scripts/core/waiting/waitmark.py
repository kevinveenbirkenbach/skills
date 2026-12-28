from __future__ import annotations

import contextlib
import os
import time

from kvbq_common import LINE_KEPT, LOG_WAITS, WAITS_LINE


class WaitMark:
    """Whether the newest line of a job log says that its command waits (requirement 474)."""

    def __init__(self) -> None:
        self.recent = b""
        self.since: int | None = None

    def noted(self, fd: int, data: bytes) -> None:
        """Args:
            fd: the open log.
            data: what the log took last. While its newest line that is not
                blank starts with WAITS_LINE, the log's LOG_WAITS xattr
                holds the epoch second the command began to wait; any other
                line removes it, one still without its end only once it can
                no longer become such a line.
        """
        self.recent = (self.recent + data)[-LINE_KEPT:]
        newest = next((line for line in reversed(self.recent.splitlines()) if line.strip()), b"")
        if not self.recent.endswith((b"\n", b"\r")) and WAITS_LINE.startswith(newest):
            return
        since = (self.since or int(time.time())) if newest.startswith(WAITS_LINE) else None
        if since != self.since:
            self.since = since
            self.kept(fd)

    def kept(self, fd: int) -> None:
        with contextlib.suppress(OSError):
            if self.since is None:
                os.removexattr(fd, LOG_WAITS)
            else:
                os.setxattr(fd, LOG_WAITS, str(self.since).encode())
