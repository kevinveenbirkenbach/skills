"""At which size a session compacts its conversation, and which settings file says so."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

VARIABLE = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
LEVEL = "CLAUDE_CODE_EFFORT_LEVEL"
PLAIN = re.compile(r"[0-9]{1,9}|low|medium|high|xhigh|max|auto")
SETTINGS_BYTES = 1 << 20
MANAGED = Path("/etc/claude-code/managed-settings.json")


def places(folder: Path, home: Path, managed: Path) -> list[Path]:
    """Args:
        folder: the folder the session started in.
        home: the home folder of the user.
        managed: the managed settings of the machine.

    Returns:
        The settings files of a session, the one that wins first.
    """
    return [managed, folder / ".claude" / "settings.local.json", folder / ".claude" / "settings.json", home / ".claude" / "settings.json"]


def content(path: Path) -> bytes:
    """Raises:
        OSError, ValueError: path is no plain file of at most SETTINGS_BYTES.
            An agent can write it, and a pipe or a device would never end.
    """
    handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    with os.fdopen(handle, "rb") as file:
        raw = file.read(SETTINGS_BYTES + 1) if stat.S_ISREG(os.fstat(handle).st_mode) else b""
    if len(raw) > SETTINGS_BYTES:
        raise ValueError(f"over {SETTINGS_BYTES} bytes, which no settings file needs")
    return raw


def value_in(path: Path, variable: str) -> str | None:
    """Returns:
        The value a settings file gives an environment variable, None without
        one.

    Raises:
        LookupError: the file exists and does not parse, so what the session
            has is not known.
    """
    try:
        settings = json.loads(content(path))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as error:
        raise LookupError(f"{path}: not readable as settings ({type(error).__name__})") from error
    env = settings.get("env") if isinstance(settings, dict) else None
    return str(env[variable]) if isinstance(env, dict) and env.get(variable) else None


def deciding(paths: list[Path], variable: str) -> dict | None:
    """Args:
        paths: settings files, the one that wins first (places()).
        variable: the environment variable asked for.

    Returns:
        {"file", "value", "read"} of the first file that names it, which beats
        what a session was started with; the value "" for one that is no
        number and no level of effort. A file that does not parse ends the look
        with read False. None when no file names it.
    """
    for path in paths:
        try:
            value = value_in(path, variable)
        except LookupError:
            return {"file": str(path), "value": "", "read": False}
        if value is not None:
            return {"file": str(path), "value": value if PLAIN.fullmatch(value) else "", "read": True}
    return None


def beaten(folder: str, home: Path, managed: Path) -> dict:
    """Args:
        folder: the folder a session started in, "" for any.
        home: the home folder of the user.
        managed: the managed settings of the machine.

    Returns:
        {"compact", "effort"}: per value the file that beats it
        (deciding()).
    """
    paths = places(Path(folder), home, managed) if folder else [managed, home / ".claude" / "settings.json"]
    return {"compact": deciding(paths, VARIABLE), "effort": deciding(paths, LEVEL)}


def differs(folder: Path, wanted: int, home: Path, managed: Path) -> str | None:
    """Args:
        folder: the folder the session started in.
        wanted: the size a session is meant to compact at.
        home: the home folder of the user.
        managed: the managed settings of the machine.

    Returns:
        None when the session compacts at wanted, else one line with the
        size it has and the file that sets it.

    Raises:
        LookupError: a file that outranks the answer does not parse.
    """
    for path in places(folder, home, managed):
        value = value_in(path, VARIABLE)
        if value is not None:
            return None if value == str(wanted) else f"compacts at {value if value.isdigit() else 'no number'}, not at {wanted}: {path} sets it"
    return f"compacts at the size Claude Code chooses, not at {wanted}: no settings file sets {VARIABLE}"
