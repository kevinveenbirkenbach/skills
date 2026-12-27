"""Returns:
    The emergency stop of requirement 440 on this host: Standing, the stop or
    go signed last, and run(), one run of the installed cloud_rules.py.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

import drain
import github_actions
import signing
import verifier

STOP, GO = signing.CLOUD_SWITCHES
NONE = {"expires": 0, "action": "", "nonce": "", "items": [], "at": 0.0}
LATE = "refused: a stop or go signed later stands already; nothing was changed"
BEAT = 0.2
RULE_SECONDS = 180.0
TEXT_LIMIT = 64 << 10


def rank(mark: dict) -> tuple[int, bool]:
    """Returns:
        What orders two signatures: when each was signed, and a stop before
        a go of the same second.
    """
    return mark["expires"], mark["action"] == STOP


def shaped(kept: object) -> bool:
    return isinstance(kept, dict) and set(kept) == set(NONE) and all(type(kept[key]) is type(value) for key, value in NONE.items())


class Standing:
    """Args:
        path: the file beside the replay store that keeps the stop or go
            signed last, so a go that waited does not undo a stop after a
            restart of the runner, and a stop the restart cut off goes on.
            words is held around the last look at what stands and the
            comment that follows it, so the newest comment on a pull request
            is always that of the order that stands.
    """

    def __init__(self, path: Path) -> None:
        kept = drain.read(path)
        self.path = path
        self.last = kept if shaped(kept) else NONE
        self.lock = threading.Lock()
        self.rules = threading.Lock()
        self.words = threading.Lock()

    def take(self, payload: dict, action: str) -> str | None:
        """Args:
            payload: the verified approval of the order; its expires is when
                it was signed plus signing.LIFETIME.
            action: STOP or GO.

        Returns:
            Why a go changes nothing: one signed later stands, or it cannot
            be kept on disk; None once the order stands. A stop always does,
            and keeps the later time of a go signed with a wrong clock, so
            no go signed before the stop comes after it.
        """
        mark = {"expires": payload["expires"], "action": action, "nonce": payload["nonce"], "items": payload["items"], "at": time.time()}
        with self.lock:
            if action == GO and rank(mark) < rank(self.last):
                return LATE
            mark["expires"] = max(mark["expires"], self.last["expires"])
            try:
                verifier.write_private(self.path, mark)
            except OSError as error:
                if action == GO:
                    return f"refused: the runner cannot keep this go: {error}"
            self.last = mark
        return None

    def over(self, nonce: str) -> bool:
        with self.lock:
            return self.last["nonce"] != nonce

    def resumes(self, proof: object, item: dict) -> bool:
        """Returns:
            Whether the item is the stop that stands already: its signature
            was checked when it was taken, and a restart of the runner cut
            it off.
        """
        payload = proof.get("payload") if isinstance(proof, dict) else None
        with self.lock:
            return self.last["action"] == STOP and isinstance(payload, dict) and payload.get("nonce") == self.last["nonce"] and signing.item_hash(item) in self.last["items"]

    def since(self) -> float:
        with self.lock:
            return self.last["at"]


def read(handle: object) -> str:
    handle.seek(0)
    return handle.read(TEXT_LIMIT).decode("utf-8", "replace")


def run(script: Path, words: list[str], over: Callable[[], bool]) -> tuple[int | None, str, str]:
    """Args:
        script: cloud_rules.py of the installed kvb-org-parallel.
        words: its arguments.
        over: asked on every beat; True ends the program and all it started.

    Returns:
        (exit code, stdout, stderr); the code is None once over() or
        RULE_SECONDS ended it.
    """
    env = {"PATH": github_actions.SAFE_PATH, "HOME": str(Path.home()), **github_actions.GH_ENV}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            process = subprocess.Popen([sys.executable, "-B", str(script), *words], cwd="/", env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
        except OSError as error:
            return 127, "", f"could not start: {error}"
        deadline = time.monotonic() + RULE_SECONDS
        while process.poll() is None and not over() and time.monotonic() < deadline:
            time.sleep(BEAT)
        ended = process.poll()
        if ended is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        return ended, read(out), read(err)
