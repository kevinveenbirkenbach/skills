"""At which size a session compacts its conversation, and which settings file says so."""

from __future__ import annotations

import json
from pathlib import Path

VARIABLE = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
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


def value_in(path: Path) -> str | None:
    """Returns:
        The value a settings file gives VARIABLE, None without one.

    Raises:
        LookupError: the file exists and does not parse, so what the session
            has is not known.
    """
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise LookupError(f"{path}: not readable as settings ({type(error).__name__})") from error
    env = settings.get("env") if isinstance(settings, dict) else None
    return str(env[VARIABLE]) if isinstance(env, dict) and env.get(VARIABLE) else None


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
        value = value_in(path)
        if value is not None:
            return None if value == str(wanted) else f"compacts at {value if value.isdigit() else 'no number'}, not at {wanted}: {path} sets it"
    return f"compacts at the size Claude Code chooses, not at {wanted}: no settings file sets {VARIABLE}"
