"""What the tool knows between two calls: the settings of the setup text and its own notes."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path

import door

SETTINGS = Path.home() / ".config" / "cloud-agent" / "config.json"
FOLDER = Path.home() / ".local" / "state" / "cloud-agent"
USE = Path.home() / ".claude.json"
KEYS = {"operator_id": int, "cloud_login": str, "account": str, "upload": str}
LABEL = re.compile(r"account-[1-9][0-9]*")
UPLOAD = "CLOUD_AGENT_UPLOAD"


def read(path: Path) -> dict:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def settings() -> dict:
    """Raises:
        door.Refused: a value is missing, or the account is no plain label;
            it stands in public comments, so a mail address must not pass.

    Returns:
        The settings; the address for packages comes from the variable UPLOAD
        of the environment, because it lets everybody write who knows it.
    """
    found = read(SETTINGS)
    wrong = sorted(key for key, kind in KEYS.items() if not isinstance(found.get(key), kind))
    if wrong:
        raise door.Refused(f"{SETTINGS} lacks {', '.join(wrong)}: the setup text of this environment writes it")
    if not LABEL.fullmatch(found["account"]):
        raise door.Refused(f"{SETTINGS}: the account is a label such as account-2, never a name or an address")
    return {**found, "upload": os.environ[UPLOAD]} if os.environ.get(UPLOAD) else found


@contextlib.contextmanager
def opened(patient: bool) -> Iterator[dict]:
    """Args:
        patient: whether to wait for a call that holds the notes; a hook must
            not hang behind a long upload, it gets door.Silent instead.

    Returns:
        The notes, held by one call at a time and written back also when the
        call fails, so a broken one goes on where it stopped. The call works
        in the folder of the repository, wherever it was started.
    """
    FOLDER.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(FOLDER / "lock", "w", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX if patient else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise door.Silent("another call of cloud-agent runs") from error
        notes = read(FOLDER / "notes.json")
        if Path(str(notes.get("folder"))).is_dir():
            os.chdir(notes["folder"])
        try:
            yield notes
        finally:
            fresh = FOLDER / "notes.json.new"
            fresh.write_text(json.dumps(notes), encoding="utf-8")
            os.replace(fresh, FOLDER / "notes.json")


def use() -> dict | None:
    """Returns:
        How much of the account's week is used, as Claude Code measured it
        last, None when it did not; never a guess.
    """
    cached = read(USE).get("cachedUsageUtilization")
    if not isinstance(cached, dict) or not isinstance(cached.get("fetchedAtMs"), int | float):
        return None
    week = (cached.get("utilization") or {}).get("seven_day") or {}
    used, resets = week.get("utilization_precise"), week.get("resets_at")
    if not isinstance(used, int | float) or not isinstance(resets, str):
        return None
    return {"week": round(used, 1), "resets": resets, "measured": cached["fetchedAtMs"] / 1000}


def session() -> str:
    found = os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID")
    return f"https://claude.ai/code/{found.replace('cse_', 'session_', 1)}" if found else ""
