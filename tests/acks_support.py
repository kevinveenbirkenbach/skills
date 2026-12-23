from __future__ import annotations

import hub_support

REPO_ROOT = hub_support.REPO_ROOT
NOW = 1_800_000_000.0
T = NOW - 1000
EARLY = T - 100


def message(cls: str, ts: float, to: list[str], sender: str = "One") -> dict:
    return {"ts": ts, "from": sender, "to": to, "text": cls, "class": cls, "v": 2}


def receipt(reader: str, ts: float, call: object) -> dict:
    return {"ts": ts, "from": reader, "to": ["One"], "text": "c", "class": "receipt", "v": 2, "call": call}
