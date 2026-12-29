from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import NamedTuple

SETTINGS = "feedback.json"
COUNCILROOT = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "councilroot.py"
OUTCOMES = ("success", "failure", "cancel")
CHANNELS = ("call", "post", "off")
CONTENTS = ("code", "note", "full")
DEFAULTS = {"success": {"channel": "post", "content": "code"}, "failure": {"channel": "call", "content": "code"}, "cancel": {"channel": "call", "content": "code"}}
CANCEL_CODE = 130
NO_START_CODE = 127
TIMEOUT_CODE = 75
EXIT = re.compile(r"\bexit (-?\d+)\b")


class Message(NamedTuple):
    """Args:
        note: what code and note appends: the cancel reason, the failure's
            reason and output place, an open check, why a row was refused.
        full: the long message from before 205.
        content: code, note or full.
    """

    note: str
    full: str
    content: str


def council_settings() -> Path:
    spec = importlib.util.spec_from_file_location("kvb_feedback_councilroot", COUNCILROOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return Path(module.root()) / SETTINGS


def settings(path: Path | None = None) -> dict[str, dict[str, str]]:
    """Args:
        path: the settings file; None reads council_settings().

    Returns:
        Per outcome {channel, content}; each value the file holds when it is
        one of CHANNELS or CONTENTS, else the DEFAULTS one.
    """
    try:
        found = json.loads((path or council_settings()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        found = {}
    found = found if isinstance(found, dict) else {}
    chosen = {}
    for outcome in OUTCOMES:
        entry = found.get(outcome) if isinstance(found.get(outcome), dict) else {}
        channel, content = entry.get("channel"), entry.get("content")
        chosen[outcome] = {"channel": channel if channel in CHANNELS else DEFAULTS[outcome]["channel"], "content": content if content in CONTENTS else DEFAULTS[outcome]["content"]}
    return chosen


def code_of(why: str) -> int | None:
    """Returns:
        The exit code a failure reason such as "exit 2" names, None for one
        without (a restart, a signal, no start).
    """
    found = EXIT.search(why)
    return int(found[1]) if found else None


def line(outcome: str, slug: str, code: int | None, message: Message) -> str:
    """Args:
        outcome: success, failure, cancel or refused, a row that never
            started.
        code: the exit code, None when the command left none.
        message: the texts it may take and which of them.

    Returns:
        The message: full for content full; else `✅ <slug> exit 0`, `❌
        <slug> exit <n>` (`exit ?` without a code) or `🚫 <slug> cancelled
        exit 130`, with `: <note>` for content note; `⛔ <slug> did not
        start: <note>` for a refused row, which has no exit code.
    """
    note, full, content = message
    if content == "full":
        return full
    if outcome == "refused":
        return f"⛔ {slug} did not start: {note}"
    shown = "?" if code is None else str(code)
    short = {"success": f"✅ {slug} exit 0", "failure": f"❌ {slug} exit {shown}", "cancel": f"🚫 {slug} cancelled exit {CANCEL_CODE}"}[outcome]
    return f"{short}: {note}" if content == "note" and note else short
