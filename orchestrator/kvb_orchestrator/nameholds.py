from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .records import epoch, read_json, write_atomic

NAME_HOLDS = "name-holds.json"


@dataclass
class NameHolds:
    """Args:
        file: where the reasons outlive a hub restart, None to keep them in
            memory only.
        reasons: per session key whose name went to, or stayed with, another
            session the operator signed (409): {why, until}, why its calls
            are refused until the epoch its own binding would have ended.
            Only an expired reason leaves, so no eviction and no restart turns
            it into an unknown key its stdio proxy answers by asking again.
        lock: guards reasons and the file.
    """

    file: Path | None = None
    reasons: dict = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        stored = read_json(self.file) if self.file is not None else None
        if isinstance(stored, dict):
            self.reasons = {key: reason for key, reason in stored.items() if isinstance(reason, dict) and isinstance(reason.get("why"), str) and epoch(reason.get("until")) is not None}

    def hold(self, key: str, why: str, until: float, now: float) -> None:
        """Args:
            key: the retired session key.
            why: the reason its calls are refused.
            until: the epoch that reason expires.
            now: the current epoch; expired reasons leave on this write.
        """
        with self.lock:
            reasons = {**{held: reason for held, reason in self.reasons.items() if reason["until"] > now}, key: {"why": why, "until": until}}
            if self.file is not None:
                write_atomic(self.file, json.dumps(reasons, sort_keys=True).encode("utf-8"))
            self.reasons = reasons

    def why(self, key: str, now: float) -> str:
        """Returns:
            The unexpired reason held for key, "" for none.
        """
        with self.lock:
            reason = self.reasons.get(key)
        return reason["why"] if reason is not None and reason["until"] > now else ""
