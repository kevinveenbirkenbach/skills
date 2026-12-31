"""
Returns:
    Verdict: the file runner-row answers in before it hands over to the
        command of a held row. It writes why the command never starts, on a
        full disk only takes the right to write away from the file, or
        removes the file right before the command starts, so nothing the
        command does turns its own end into a refusal. The file is a regular
        one in signing.scratch_root(), which a sandbox mounts read-only: a
        pipe would take writes there all the same. Its folder stays locked
        while the runner that made it lives, and gets a name that starts with
        FOLDER only once it is, so no runner that starts takes it for the
        folder of a killed one.
    clear_ended(), which removes the folders of runners that were killed. It
        only looks at names that start with FOLDER or UNLOCKED: a runner from
        before the lock made its folders as "kvb-row-", so an open one may
        still be used. One that starts with UNLOCKED goes only while it is
        empty and once it is older than STALE_SECONDS: a runner killed before
        it locked its folder left it, a living one renames it at once.
"""

from __future__ import annotations

import fcntl
import os
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from typing import Self

import signing

ROW_VERDICT = "KVB_ROW_VERDICT"
REFUSED = "refused: "
FOLDER = "kvb-held-row-"
UNLOCKED = "kvb-new-row-"
STALE_SECONDS = 86400
ROOM = 8 << 10
UNWRITTEN = f"{REFUSED}the command never started, and its wrapper could not write down why"
OPEN_TO_AGENTS = "the runner has no folder of its own that sandboxed agents cannot write"


@contextmanager
def held(folder: Path) -> Iterator[None]:
    """Args:
        folder: the folder of a row, locked for as long as the block runs.

    Raises:
        OSError when another process holds it or it is gone.
    """
    end = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(end, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(end)


def clear_ended() -> None:
    try:
        root = signing.scratch_root()
    except OSError as error:
        print(f"runner: the folders of ended rows stay: {error}; check that this path is a folder of your own and restart the runner", file=sys.stderr)
        return
    if root is None:
        return
    for folder in Path(root).glob(f"{FOLDER}*"):
        with suppress(OSError), held(folder):
            shutil.rmtree(folder, ignore_errors=True)
    for folder in Path(root).glob(f"{UNLOCKED}*"):
        with suppress(OSError):
            if time.time() - folder.lstat().st_mtime > STALE_SECONDS:
                folder.rmdir()


class Verdict:
    def __init__(self) -> None:
        """Raises:
            OSError when the file cannot be made where only the runner and
            its rows write.
        """
        root = signing.scratch_root()
        if root is None:
            raise PermissionError(OPEN_TO_AGENTS)
        unlocked = Path(tempfile.mkdtemp(prefix=UNLOCKED, dir=root))
        self.folder = unlocked.with_name(unlocked.name.replace(UNLOCKED, FOLDER, 1))
        self.answer = self.folder / "verdict"
        with ExitStack() as made:
            made.callback(shutil.rmtree, unlocked, ignore_errors=True)
            made.enter_context(held(unlocked))
            unlocked.rename(self.folder)
            made.callback(shutil.rmtree, self.folder, ignore_errors=True)
            self.end = os.open(self.answer, os.O_RDONLY | os.O_CREAT | os.O_EXCL, 0o600)
            made.callback(os.close, self.end)
            self.ends = made.pop_all()
        self.env = {ROW_VERDICT: str(self.answer)}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.ends.close()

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
