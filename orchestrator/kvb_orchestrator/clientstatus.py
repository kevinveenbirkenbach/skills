"""What a host client says of itself: whether it can send now, and why not."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

from .errors import ToolError
from .fields import REASON_LIMIT, expect
from .ledger import Ledger
from .records import epoch, read_json, write_atomic

RUN_SECONDS = 300
CUT_OFF = "the laptop stopped while it sent this message; it may have gone out: ask its recipient before you send it again"


def status_of(file: Path, absent: str) -> dict:
    """Args:
        file: where kept_status() wrote what the client said last.
        absent: the reason while it has said nothing yet.

    Returns:
        {"ready", "reason", "t"}.
    """
    raw = read_json(file)
    if not isinstance(raw, dict) or not isinstance(raw.get("ready"), bool):
        return {"ready": False, "reason": absent, "t": None}
    return {"ready": raw["ready"], "reason": str(raw.get("reason", ""))[:REASON_LIMIT], "t": epoch(raw.get("t"))}


def end_cut_off(ledger: Ledger, report: Callable[[str, dict], dict]) -> None:
    """Args:
        ledger: the messages a host client sends.
        report: what takes its report of one. It ends as failed each message
            a run took more than RUN_SECONDS ago, longer than any run lasts,
            and never reported.
    """
    for record in ledger.listed():
        if record["status"] == "running" and time.time() - record["started"] > RUN_SECONDS:
            report(record["id"], {"status": "failed", "output": CUT_OFF})


def kept_status(file: Path, payload: dict) -> dict:
    expect(payload, ("ready", "reason"))
    if not isinstance(payload["ready"], bool) or not isinstance(payload["reason"], str):
        raise ToolError("ready must be true or false and reason text")
    status = {"ready": payload["ready"], "reason": payload["reason"][:REASON_LIMIT], "t": time.time()}
    write_atomic(file, json.dumps(status).encode("utf-8"))
    return status
