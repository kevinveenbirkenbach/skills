"""
Returns:
    Verdict: the file runner-row answers in before it hands over to the
        command of a held row. It writes why the command never starts, on a
        full disk only takes the right to write away from the file, or
        removes the file right before the command starts, so nothing the
        command does turns its own end into a refusal. The file is a regular
        one in signing.scratch_root(), which a sandbox mounts read-only: a
        pipe would take writes there all the same.
"""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path
from typing import Self

import signing

ROW_VERDICT = "KVB_ROW_VERDICT"
REFUSED = "refused: "
ROOM = 8 << 10
UNWRITTEN = f"{REFUSED}the command never started, and its wrapper could not write down why"
OPEN_TO_AGENTS = "the runner has no folder of its own that sandboxed agents cannot write"


class Verdict:
    def __init__(self) -> None:
        """Raises:
            OSError when the file cannot be made where only the runner and
            its rows write.
        """
        root = signing.scratch_root()
        if root is None:
            raise PermissionError(OPEN_TO_AGENTS)
        self.folder = tempfile.TemporaryDirectory(prefix="kvb-row-", dir=root)
        self.answer = Path(self.folder.name, "verdict")
        try:
            self.end = os.open(self.answer, os.O_RDONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError:
            self.folder.cleanup()
            raise
        self.env = {ROW_VERDICT: str(self.answer)}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        os.close(self.end)
        self.folder.cleanup()

    def refusal(self) -> str | None:
        """Returns:
            Asked once the wrapper ended: why it never started the command;
            None once it did, and for a row the queue never handed to it.
        """
        try:
            info = self.answer.lstat()
        except FileNotFoundError:
            return None
        if not os.path.samestat(info, os.fstat(self.end)):
            return None
        first = os.pread(self.end, ROOM, 0).decode("utf-8", "replace").partition("\n")[0]
        if first.startswith(REFUSED):
            return first
        return None if info.st_mode & stat.S_IWUSR else UNWRITTEN
