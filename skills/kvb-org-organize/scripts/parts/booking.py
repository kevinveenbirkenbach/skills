"""The ledger of the live subagents per session that spawnguard.py counts its WIP limits from.

Environment:
    KVB_PROJECTS_DIR: where the transcripts of the sessions lie, else
        ~/.claude/projects.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from types import ModuleType


def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_booking_{name}", Path(__file__).resolve().parents[1] / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


nofollow = sibling("nofollow")
councilroot = sibling("councilroot")
UNITS = {"opus": 1.0, "sonnet": 0.5, "haiku": 0.25}
LEDGERS = "subagents"
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
FILE_MODE = 0o600
STOPPED_KEPT = 50
IDLE_S = 12 * 3600


def units(model: object) -> float:
    """Returns:
        The WIP units of a subagent of model (329 decision 2): opus 1,
        sonnet 0.5, haiku 0.25 by the family its name holds; 1 for a model
        left out, inherited or unknown, so an unknown model never counts
        cheap.
    """
    name = str(model or "").lower()
    return next((value for family, value in UNITS.items() if family in name), 1.0)


def number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def read_object(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def session_file(root: Path, session: str) -> Path | None:
    return root / LEDGERS / f"{session}.json" if SESSION.fullmatch(session) else None


def projects_root() -> Path:
    return Path(os.environ.get("KVB_PROJECTS_DIR") or Path.home() / ".claude" / "projects")


def finished_agents(session: str) -> tuple[dict[str, tuple[str, float]], set[str]]:
    """Returns:
        ({tool use id: (agent id, end time)} of subagents whose meta reads finished (at its mtime) or whose transcript stayed unwritten for IDLE_S (at its last write: one that died with its editor), every meta's tool use id)
    """
    found, started = {}, set()
    idle_before = time.time() - IDLE_S
    with contextlib.suppress(OSError):
        for meta in projects_root().glob(f"*/{session}/subagents/agent-*.meta.json"):
            with contextlib.suppress(OSError):
                data = read_object(meta)
                if not isinstance(data.get("toolUseId"), str):
                    continue
                started.add(data["toolUseId"])
                agent_id = meta.name.removeprefix("agent-").removesuffix(".meta.json")
                if data.get("finished") is True:
                    found[data["toolUseId"]] = (agent_id, meta.stat().st_mtime)
                    continue
                written = max([meta.stat().st_mtime, *(path.stat().st_mtime for path in meta.parent.glob(f"agent-{agent_id}.jsonl"))])
                if written < idle_before:
                    found[data["toolUseId"]] = (agent_id, written)
    return found, started


def without_never_started(data: dict, started: set[str]) -> dict:
    latest = max([row["at"] for row in data["live"] + data["stopped"] if row.get("key") in started and number(row.get("at"))], default=-1.0)
    return {**data, "live": [row for row in data["live"] if not (row.get("how") == "spawn" and row.get("key") not in started and number(row.get("at")) and row["at"] < latest)]}


def retire_finished(session: str, data: dict) -> dict:
    """Returns:
        data with every live row whose subagent finished after the row's start moved to stopped under its agent id (a finish older than the row is the run before a resume), and without the spawn rows a hook refused after gate() booked them: no meta while a later spawn has one.
    """
    done, started = finished_agents(session) if data["live"] else ({}, set())
    data = without_never_started(data, started)
    over = [row for row in data["live"] if row.get("key") in done and done[row["key"]][1] >= (row["at"] if number(row.get("at")) else 0.0)]
    if not over:
        return data
    return {"live": [row for row in data["live"] if row not in over],
            "stopped": data["stopped"] + [{**row, "agent_id": done[row["key"]][0], "stopped": done[row["key"]][1]} for row in over]}


def ledger(root: Path, session: str) -> dict:
    """Returns:
        {live, stopped} of session's ledger: live the subagents spawned or resumed and neither stopped nor finished since, stopped the ones a resume may wake; empty lists while it is missing or unreadable.
    """
    path = session_file(root, session)
    data = {} if path is None else read_object(path)
    rows = {key: [row for row in data.get(key, []) if isinstance(row, dict) and number(row.get("units"))] for key in ("live", "stopped")}
    return rows if path is None else retire_finished(session, rows)


def keep_ledger(root: Path, session: str, data: dict) -> None:
    """Returns:
        Nothing; a ledger that cannot be kept is told on stderr, since every
        limit then counts the subagents of the ledger before.
    """
    try:
        path = session_file(root, session)
        if path is None:
            return
        councilroot.directory(root, LEDGERS)
        nofollow.replace(root, path, json.dumps({"live": data["live"], "stopped": data["stopped"][-STOPPED_KEPT:]}, sort_keys=True), FILE_MODE)
    except (OSError, ValueError) as error:
        print(f"spawnguard: the limits count {live_text(data['live'])} wrongly, {root / LEDGERS} is not written: {error}; fix the folder", file=sys.stderr)


def ledgers(root: Path) -> dict[str, dict]:
    folder = root / LEDGERS
    try:
        names = sorted(path.stem for path in folder.glob("*.json"))
    except OSError:
        return {}
    return {name: ledger(root, name) for name in names if SESSION.fullmatch(name)}


def live_units(rows: list[dict]) -> float:
    return sum(row["units"] for row in rows)


def live_text(rows: list[dict]) -> str:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.get("family") or "other"] = counts.get(row.get("family") or "other", 0) + 1
    parts = ", ".join(f"{count} {family}" for family, count in sorted(counts.items()))
    return f"{len(rows)} live ({parts or 'none'}) = {live_units(rows):g} units"


def family(model: object) -> str:
    name = str(model or "").lower()
    return next((family for family in UNITS if family in name), "default")


def resumed(data: dict, target: str) -> dict | None:
    """Returns:
        The stopped entry a SendMessage to target wakes: the newest stopped
        one whose agent id or name is target; None when target names a live
        subagent, a peer session or nothing known, which is no resume.
    """
    if not target or any(target in (row.get("agent_id"), row.get("name")) for row in data["live"]):
        return None
    return next((row for row in reversed(data["stopped"]) if target in (row.get("agent_id"), row.get("name"))), None)


def cap_reasons(seen: object, mine: list[dict], everyone: dict[str, dict], adding: float) -> list[str]:
    """Returns:
        Why adding units would cross the WIP limit (329 decision 3): this
        session's live units plus adding above per_session, or every
        session's together above hub; [] when both hold.
    """
    found = []
    if live_units(mine) + adding > seen.wip["per_session"]:
        found.append(f"the WIP limit {seen.wip['per_session']:g} units per session ({seen.wip_source}) with {live_text(mine)}")
    total = sum(live_units(data["live"]) for data in everyone.values())
    if total + adding > seen.wip["hub"]:
        found.append(f"the hub-wide WIP limit {seen.wip['hub']:g} units ({seen.wip_source}) with {total:g} units live on the host")
    return found
