#!/usr/bin/env python3
"""Gate subagent spawns and resumes on the editor's memory, swap and the WIP limit (requirements 326, 327, 329).

Usage:
    spawnguard.py stop     hook (SubagentStop): move the stopped subagent of
                           the payload's session from live to stopped
    spawnguard.py end      hook (SessionEnd): drop the session's ledger
    spawnguard.py status   print the editor's memory, the lines and per
                           session the live subagents with their units

kvb-org-perform's log.py spawn calls gate() for every Agent call and every
SendMessage; the resource watch calls stop_call() once per measurement.

Environment:
    KVB_CGROUP_ROOT: the cgroup v2 root the editor's app-code-oss-*.scope is
        searched under; /sys/fs/cgroup unless set.
    KVB_PROC_ROOT: the proc root of meminfo and vmstat; /proc unless set.
    KVB_ORCHESTRATOR_PORT: the port of the hub the WIP setting is read
        from, the hub .env's own name; 8737 unless set.
    KVB_SESSIONS_DIR: the folder of the harness's session files that name a
        session; ~/.claude/sessions unless set.
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council root
        (councilroot.py); a session's ledger is <root>/subagents/<id>.json,
        the swap readings <root>/spawn-swap.json, the stop call's mark
        <root>/spawn-stop.json.
    AGENTS_COUNCIL_CONFIG: the config whose load_limits may override LINES;
        ../config.default.json holds them otherwise.
"""

from __future__ import annotations

import contextlib
import importlib.util
import itertools
import json
import math
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType


def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_spawnguard_{name}", Path(__file__).resolve().parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


nofollow = sibling("nofollow")
councilroot = sibling("councilroot")
SHIPPED = Path(__file__).resolve().parents[1] / "config.default.json"
CONFIG = Path(os.environ.get("AGENTS_COUNCIL_CONFIG", str(Path.home() / ".claude" / "agents-council" / "config.json")))
RADIO = Path(__file__).resolve().parents[2] / "kvb-org-radio" / "scripts" / "radio.py"
LINES = {
    "editor_gb": 35.0,
    "editor_spawn_percent": 60.0,
    "editor_stop_percent": 75.0,
    "swap_used_percent": 70.0,
    "swap_out_mb_min": 1000.0,
    "swap_out_samples": 2,
}
UNITS = {"opus": 1.0, "sonnet": 0.5, "haiku": 0.25}
WIP_DEFAULTS = {"per_session": 4.0, "hub": 12.0}
WIP_ROUTE = "/api/wip"
HUB_TIMEOUT = 2.0
LEDGERS = "subagents"
SWAP_FILE = "spawn-swap.json"
STOP_FILE = "spawn-stop.json"
SWAP_SPAN = (50.0, 900.0)
STOP_REPEAT = 600.0
EDITOR_GLOB = "app-code-oss-*.scope"
GB = 1e9
MB = 1e6
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
FILE_MODE = 0o600
STOPPED_KEPT = 50
IDLE_S = 12 * 3600


@dataclass
class Signals:
    """Args:
        editor: (scope name, bytes) of the largest editor scope, None without
            one (requirement 328's CLI sessions).
        meminfo: the text of /proc/meminfo, "" when unreadable.
        rates: the swap-out MB per minute of the kept readings, oldest first.
        wip: {per_session, hub} in model units.
        wip_source: where wip came from, named in a refusal.
    """

    editor: tuple[str, float] | None
    meminfo: str
    rates: list[float]
    wip: dict
    wip_source: str


def proc_root() -> Path:
    return Path(os.environ.get("KVB_PROC_ROOT") or "/proc")


def cgroup_root() -> Path:
    return Path(os.environ.get("KVB_CGROUP_ROOT") or "/sys/fs/cgroup")


def number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def read_object(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def lines(cfg: dict | None = None) -> dict:
    """Args:
        cfg: a config whose load_limits may hold any of LINES; None reads
            the shipped config, then the live one over it.

    Returns:
        LINES with every number load_limits holds for one of its keys: the
        one place queue admission and the spawn gate read their swap and
        editor lines from (327 decision 3).
    """
    if cfg is None:
        found = dict(LINES)
        for source in (SHIPPED, CONFIG):
            found = lines({"load_limits": {**found, **(read_object(source).get("load_limits") or {})}})
        return found
    held = cfg.get("load_limits") if isinstance(cfg.get("load_limits"), dict) else {}
    return {key: held[key] if number(held.get(key)) else value for key, value in LINES.items()}


def units(model: object) -> float:
    """Returns:
        The WIP units of a subagent of model (329 decision 2): opus 1,
        sonnet 0.5, haiku 0.25 by the family its name holds; 1 for a model
        left out, inherited or unknown, so an unknown model never counts
        cheap.
    """
    name = str(model or "").lower()
    return next((value for family, value in UNITS.items() if family in name), 1.0)


def hub_wip(port: int | None = None) -> tuple[dict, str]:
    """Returns:
        ({per_session, hub}, source): the hub's signed WIP setting from
        WIP_ROUTE, source "hub"; WIP_DEFAULTS with the reason while the hub
        cannot be reached or answers no valid setting (329 decision 5: fail
        closed).
    """
    # Trap: at module level this loads the whole HTTP and TLS stack into every queue.py call.
    import urllib.request

    port = port or int(os.environ.get("KVB_ORCHESTRATOR_PORT") or 8737)
    request = urllib.request.Request(f"http://127.0.0.1:{port}{WIP_ROUTE}", headers={"X-Kvb-Orchestrator": "1"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=HUB_TIMEOUT) as response:
            data = json.loads(response.read())
    except (OSError, ValueError):
        return dict(WIP_DEFAULTS), "defaults: the hub is unreachable"
    setting = data.get("setting") if isinstance(data, dict) else None
    if not isinstance(setting, dict) or not all(number(setting.get(key)) and setting[key] > 0 for key in WIP_DEFAULTS):
        return dict(WIP_DEFAULTS), "defaults: the hub holds no WIP setting"
    return {key: float(setting[key]) for key in WIP_DEFAULTS}, "hub"


def editor_scopes(base: Path, uid: int) -> list[Path]:
    app = base / "user.slice" / f"user-{uid}.slice" / f"user@{uid}.service" / "app.slice"
    try:
        return sorted(app.glob(EDITOR_GLOB))
    except OSError:
        return []


def scope_bytes(scope: Path) -> float | None:
    """Returns:
        The anonymous memory of scope (memory.stat anon), which reclaimable
        file cache does not inflate; memory.current where stat lacks it;
        None when neither reads.
    """
    with contextlib.suppress(OSError, ValueError):
        for line in (scope / "memory.stat").read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition(" ")
            if key == "anon":
                return float(value)
    with contextlib.suppress(OSError, ValueError):
        return float((scope / "memory.current").read_text(encoding="utf-8").strip())
    return None


def editor_reading(base: Path, uid: int) -> tuple[str, float] | None:
    found = [(scope.name, size) for scope in editor_scopes(base, uid) if (size := scope_bytes(scope)) is not None]
    return max(found, key=lambda pair: pair[1]) if found else None


def meminfo_kb(text: str) -> dict[str, int]:
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        with contextlib.suppress(ValueError, IndexError):
            values[key] = int(rest.split()[0])
    return values


def swap_used(meminfo: str) -> float | None:
    values = meminfo_kb(meminfo)
    total = values.get("SwapTotal", 0)
    return None if not total or "SwapFree" not in values else 100.0 * (1 - values["SwapFree"] / total)


def swap_pages(vmstat: str) -> int | None:
    for line in vmstat.splitlines():
        key, _, value = line.partition(" ")
        if key == "pswpout" and value.strip().isdigit():
            return int(value)
    return None


def kept_readings(stored: list[list[float]], reading: list[float], keep: int) -> list[list[float]]:
    """Returns:
        The readings to keep: stored with reading once it lies at least
        SWAP_SPAN[0] seconds after the newest, the last keep of them; a
        stored reading from the future or above reading's counter (a reset)
        is dropped.
    """
    valid = [kept for kept in stored if kept[0] < reading[0] and kept[1] <= reading[1]]
    if valid and reading[0] - valid[-1][0] < SWAP_SPAN[0]:
        return valid[-keep:]
    return [*valid, reading][-keep:]


def swap_rates(readings: list[list[float]], page_bytes: int) -> list[float]:
    """Returns:
        The MB swapped out per minute between each two neighbouring readings
        that lie within SWAP_SPAN seconds apart.
    """
    rates = []
    for before, after in itertools.pairwise(readings):
        span = after[0] - before[0]
        if SWAP_SPAN[0] <= span <= SWAP_SPAN[1]:
            rates.append((after[1] - before[1]) * page_bytes / MB * 60 / span)
    return rates


def swap_hot(rates: list[float], line: float, samples: int) -> bool:
    """Returns:
        Whether the last samples rates all reach line (327 decision 2: two
        samples in a row); fewer rates never hold.
    """
    samples = max(1, int(samples))
    return len(rates) >= samples and all(rate >= line for rate in rates[-samples:])


def measured_rates(root: Path, keep: int, now: float) -> list[float]:
    """Returns:
        swap_rates() of <root>/spawn-swap.json after this call's vmstat
        reading joined it; [] without vmstat.
    """
    try:
        pages = swap_pages((proc_root() / "vmstat").read_text(encoding="utf-8"))
    except OSError:
        return []
    if pages is None:
        return []
    path = root / SWAP_FILE
    stored = [row for row in read_object(path).get("readings", []) if isinstance(row, list) and len(row) == 2 and all(number(value) for value in row)]
    kept = kept_readings(stored, [now, pages], keep)
    if kept != stored:
        with contextlib.suppress(OSError):
            nofollow.replace(root, path, json.dumps({"readings": kept}), FILE_MODE)
    return swap_rates(kept, os.sysconf("SC_PAGE_SIZE"))


def signals(root: Path, held: dict, now: float) -> Signals:
    try:
        meminfo = (proc_root() / "meminfo").read_text(encoding="utf-8")
    except OSError:
        meminfo = ""
    wip, source = hub_wip()
    return Signals(editor_reading(cgroup_root(), os.getuid()), meminfo, measured_rates(root, int(held["swap_out_samples"]) + 1, now), wip, source)


def editor_over(held: dict, editor: tuple[str, float] | None, line_key: str) -> str:
    """Returns:
        Why the editor's anonymous memory lies above line_key percent of
        editor_gb, naming both; "" below it or without an editor scope (326
        decision 6).
    """
    if editor is None:
        return ""
    name, size = editor
    line = held["editor_gb"] * held[line_key] / 100
    if size / GB <= line:
        return ""
    return f"the editor {name} holds {size / GB:.1f} GB, above the line {line:.1f} GB ({held[line_key]:.0f} % of {held['editor_gb']:.0f} GB)"


def memory_reasons(held: dict, seen: Signals, line_key: str) -> list[str]:
    """Args:
        held: lines().
        seen: the signals.
        line_key: editor_spawn_percent for the spawn gate, editor_stop_percent
            for the watch's stop line.

    Returns:
        One text per line crossed: the editor's anonymous memory above
        line_key percent of editor_gb (skipped without an editor scope, 326
        decision 6), swap used above swap_used_percent, the swap-out rate at
        or above swap_out_mb_min in swap_out_samples readings in a row.
    """
    found = [text] if (text := editor_over(held, seen.editor, line_key)) else []
    used = swap_used(seen.meminfo)
    if used is not None and used > held["swap_used_percent"]:
        found.append(f"swap used {used:.0f} %, above {held['swap_used_percent']:.0f} %")
    if swap_hot(seen.rates, held["swap_out_mb_min"], held["swap_out_samples"]):
        found.append(f"swap-out {seen.rates[-1]:.0f} MB/min in {int(held['swap_out_samples'])} readings in a row, at or above {held['swap_out_mb_min']:.0f} MB/min")
    return found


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
    path = session_file(root, session)
    if path is None:
        return
    councilroot.directory(root, LEDGERS)
    nofollow.replace(root, path, json.dumps({"live": data["live"], "stopped": data["stopped"][-STOPPED_KEPT:]}, sort_keys=True), FILE_MODE)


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


def target_of(tool: dict) -> str:
    for key in ("to", "recipient", "agent", "name"):
        if isinstance(tool.get(key), str) and tool[key]:
            return tool[key]
    return ""


def resumed(data: dict, target: str) -> dict | None:
    """Returns:
        The stopped entry a SendMessage to target wakes: the newest stopped
        one whose agent id or name is target; None when target names a live
        subagent, a peer session or nothing known, which is no resume.
    """
    if not target or any(target in (row.get("agent_id"), row.get("name")) for row in data["live"]):
        return None
    return next((row for row in reversed(data["stopped"]) if target in (row.get("agent_id"), row.get("name"))), None)


def cap_reasons(seen: Signals, mine: list[dict], everyone: dict[str, dict], adding: float) -> list[str]:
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


def gate(payload: dict, root: Path, held: dict, seen: Signals, now: float) -> str | None:
    """Args:
        payload: the PreToolUse event of an Agent (or Task) call or a
            SendMessage.
        root: the council root holding the ledgers.
        held: lines().
        seen: signals().
        now: epoch seconds.

    Returns:
        The one refusal line naming every crossed memory line or WIP limit
        and what is live, None when the call may go; a passing spawn joins
        the session's live ledger, a passing resume moves its stopped entry
        back to live. A SendMessage that resumes nothing always passes.
    """
    session = str(payload.get("session_id") or "")
    tool = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    data = ledger(root, session)
    if payload.get("tool_name") == "SendMessage":
        woken = resumed(data, target_of(tool))
        if woken is None:
            return None
        entry, how = woken, "resume"
    else:
        model = tool.get("model") or ""
        entry = {"key": str(payload.get("tool_use_id") or now), "name": str(tool.get("name") or tool.get("description") or "")[:120],
                 "type": str(tool.get("subagent_type") or "general-purpose"), "model": model, "family": family(model), "units": units(model)}
        how = "spawn"
    reasons = memory_reasons(held, seen, "editor_spawn_percent") + cap_reasons(seen, data["live"], ledgers(root), entry["units"])
    if reasons:
        return f"{how} refused: {'; '.join(reasons)}; live here: {live_text(data['live'])}"
    if how == "resume":
        data["stopped"] = [row for row in data["stopped"] if row is not entry]
    data["live"].append({**entry, "at": now, "how": how})
    with contextlib.suppress(OSError, ValueError):
        keep_ledger(root, session, data)
    return None


def stopped(payload: dict, root: Path, now: float) -> None:
    """Args:
        payload: a SubagentStop event; the live entry of its session bound
            to its agent_id, else the oldest of its agent_type, else the
            oldest moves to stopped with that agent_id, so a SendMessage to
            it counts as a resume; an agent_id ledger() already retired
            changes nothing.
        root: the council root holding the ledgers.
        now: epoch seconds, kept as the stop time.
    """
    session = str(payload.get("session_id") or "")
    data = ledger(root, session)
    agent_id, kind = str(payload.get("agent_id") or ""), str(payload.get("agent_type") or "")
    if not data["live"] or (agent_id and any(row.get("agent_id") == agent_id for row in data["stopped"])):
        return
    entry = next((row for row in data["live"] if agent_id and row.get("agent_id") == agent_id), None)
    entry = entry or next((row for row in data["live"] if kind and row.get("type") == kind), None) or data["live"][0]
    data["live"] = [row for row in data["live"] if row is not entry]
    data["stopped"].append({**entry, "agent_id": agent_id or entry.get("agent_id", ""), "stopped": now})
    with contextlib.suppress(OSError, ValueError):
        keep_ledger(root, session, data)


def session_names() -> dict[str, str]:
    folder = Path(os.environ.get("KVB_SESSIONS_DIR") or Path.home() / ".claude" / "sessions")
    found = {}
    with contextlib.suppress(OSError):
        for path in folder.glob("*.json"):
            data = read_object(path)
            if isinstance(data.get("sessionId"), str) and isinstance(data.get("name"), str) and data["name"]:
                found[data["sessionId"]] = data["name"]
    return found


def stop_call(root: Path, held: dict, seen: Signals, now: float) -> dict | None:
    """Args:
        root: the council root.
        held: lines().
        seen: signals(); only its editor reading counts here.
        now: epoch seconds.

    Returns:
        {session, name, count, stop, text} of the one radio call above the
        stop line (326 decision 5): to the session with the most live
        subagents, to stop its youngest half; None below the line, without
        a session holding a live subagent, while the session called last
        holds fewer than when called (its count falls, which the mark keeps
        current) or within STOP_REPEAT seconds of that call.
    """
    path = root / STOP_FILE
    if not editor_over(held, seen.editor, "editor_stop_percent"):
        with contextlib.suppress(OSError):
            if path.exists():
                path.unlink()
        return None
    counts = {session: len(data["live"]) for session, data in ledgers(root).items() if data["live"]}
    if not counts:
        return None
    session = max(sorted(counts), key=lambda name: counts[name])
    mark = read_object(path)
    if mark.get("session") == session and number(mark.get("count")) and number(mark.get("at")):
        if counts[session] < mark["count"]:
            with contextlib.suppress(OSError):
                nofollow.replace(root, path, json.dumps({**mark, "count": counts[session]}), FILE_MODE)
            return None
        if now - mark["at"] < STOP_REPEAT:
            return None
    stop = math.ceil(counts[session] / 2)
    name, size = seen.editor
    text = (f"Editor {name} at {size / GB:.1f} GB, above the stop line: stop your youngest {stop} of {counts[session]} live subagents "
            "with your own tool; they stay resumable.")
    with contextlib.suppress(OSError):
        nofollow.replace(root, path, json.dumps({"session": session, "count": counts[session], "at": now}), FILE_MODE)
    return {"session": session, "name": session_names().get(session, ""), "count": counts[session], "stop": stop, "text": text}


def send_call(call: dict) -> None:
    """Args:
        call: stop_call()'s, sent as one kvb-org-radio call pinned to its
            session; a session without a name cannot be addressed and gets
            none.
    """
    if not call["name"]:
        return
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run([sys.executable, str(RADIO), "send", "call", call["text"], "--to", call["name"], "--sid", call["session"]],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=False)


def watch_stop(cfg: dict, now: float) -> None:
    """Args:
        cfg: the watch's config, whose load_limits lines() reads.
        now: epoch seconds of the watch's measurement; stop_call() over this
            host's editor reading, sent through send_call().
    """
    root = councilroot.root()
    held = lines(cfg)
    seen = Signals(editor_reading(cgroup_root(), os.getuid()), "", [], dict(WIP_DEFAULTS), "")
    call = stop_call(root, held, seen, now)
    if call is not None:
        send_call(call)


def cmd_status(root: Path) -> int:
    held = lines()
    editor = editor_reading(cgroup_root(), os.getuid())
    print(f"editor: {'none' if editor is None else f'{editor[0]} {editor[1] / GB:.1f} GB'}; lines: {json.dumps(held, sort_keys=True)}")
    for session, data in ledgers(root).items():
        print(f"{session}: {live_text(data['live'])}")
    return 0


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("stop", "end", "status"):
        print("usage: spawnguard.py stop|end|status", file=sys.stderr)
        return 1
    root = councilroot.root()
    if sys.argv[1] == "status":
        return cmd_status(root)
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    if sys.argv[1] == "stop":
        stopped(payload, root, time.time())
        return 0
    path = session_file(root, str(payload.get("session_id") or ""))
    with contextlib.suppress(OSError):
        if path is not None and path.exists():
            path.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
