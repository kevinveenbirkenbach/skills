"""The swap and editor lines of queue admission (requirement 327), read through spawnguard like the spawn gate."""

from __future__ import annotations

import fnmatch
import importlib.util
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

SPAWNGUARD = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "spawnguard.py"
GB = 1e9
SWAP_HOLD = "swap hold: "
EDITOR_HOLD = "editor line: "
SHOWN = ("swap_used_percent", "swap_out_mb_min", "swap_out_samples", "editor_gb")


def loaded() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_queue_spawnguard", SPAWNGUARD)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


spawnguard = loaded()


@dataclass
class Reading:
    """Args:
        lines: spawnguard.lines() of the queue's config.
        swap: one text per swap line crossed (swap used, swap-out rate).
        used: swap used in percent, None without swap.
        rate: the newest swap-out rate in MB per minute, None before two
            readings lie far enough apart.
        editor: (scope name, anonymous bytes) of the largest editor scope,
            None without one.
    """

    lines: dict
    swap: list[str]
    used: float | None
    rate: float | None
    editor: tuple[str, float] | None


def read(root: Path, cfg: dict, now: float) -> Reading:
    """Args:
        root: the council root holding spawnguard's swap readings, which the
            spawn gate and every hold share.
        cfg: the queue's config; its load_limits hold the lines (327
            decision 3).
        now: epoch seconds of the reading.

    Returns:
        The Reading of this poll.
    """
    held = spawnguard.lines(cfg)
    try:
        meminfo = (spawnguard.proc_root() / "meminfo").read_text(encoding="utf-8")
    except OSError:
        meminfo = ""
    rates = spawnguard.measured_rates(root, int(held["swap_out_samples"]) + 1, now)
    seen = spawnguard.Signals(None, meminfo, rates, {}, "")
    return Reading(held, spawnguard.memory_reasons(held, seen, "editor_spawn_percent"), spawnguard.swap_used(meminfo),
                   rates[-1] if rates else None, spawnguard.editor_reading(spawnguard.cgroup_root(), os.getuid()))


def editor_scope(pid: object) -> str | None:
    """Returns:
        The app-code-oss-*.scope the cgroup of pid lies in (its cgroup file
        under spawnguard.proc_root()), None outside one, for no pid or an
        unreadable file.
    """
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    try:
        text = (spawnguard.proc_root() / str(pid) / "cgroup").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        for part in line.split(":", 2)[-1].split("/"):
            if fnmatch.fnmatchcase(part, spawnguard.EDITOR_GLOB):
                return part
    return None


def held(entries: list[dict], reading: Reading, cost_gb: Callable[[dict], float], resident: Callable[[dict], int],
         scope_of: Callable[[object], str | None] = editor_scope) -> dict[str, tuple[str, bool]]:
    """Args:
        entries: the queue's entries.
        reading: read() of the pass.
        cost_gb: the learned memory of an entry in GB, the share history
            learned from its own tree RSS (327 decision 4).
        resident: the resident bytes of an active entry's process tree now.
        scope_of: the editor scope of a hold's pid (editor_scope()).

    Returns:
        {waiting entry id: (reason, alone)}, alone True where the reason
        holds with every queue job gone. Above a swap line every waiting
        entry waits with SWAP_HOLD and the lines crossed, alone. Else a
        waiting entry whose hold runs in the largest editor scope waits with
        EDITOR_HOLD while a granted job runs there and the editor's memory
        outside those jobs, each one's larger of learned cost and resident
        bytes, and its own cost together pass editor_gb; alone when the
        outside memory and its own cost pass it. Active entries never appear:
        a line holds grants, never a running job.
    """
    waiting = [e for e in entries if e["status"] == "waiting"]
    if reading.swap:
        text = SWAP_HOLD + "; ".join(reading.swap)
        return {e["id"]: (text, True) for e in waiting}
    if reading.editor is None:
        return {}
    name, size = reading.editor
    inside = [e for e in entries if scope_of(e.get("pid")) == name]
    running = [e for e in inside if e["status"] == "active"]
    if not running:
        return {}
    sizes = {e["id"]: resident(e) for e in running}
    outside = max(0.0, size - sum(sizes.values())) / GB
    booked = sum(max(cost_gb(e), sizes[e["id"]] / GB) for e in running)
    line = reading.lines["editor_gb"]
    found = {}
    for entry in (e for e in inside if e["status"] == "waiting"):
        mine = cost_gb(entry)
        total = outside + booked + mine
        if total > line:
            text = (f"{EDITOR_HOLD}the editor {name} holds {outside:.1f} GB beside {len(running)} granted jobs booking {booked:.1f} GB; "
                    f"with this job's {mine:.1f} GB it would reach {total:.1f} GB, above {line:g} GB")
            found[entry["id"]] = (text, outside + mine > line)
    return found


def summary(reading: Reading) -> dict:
    """Returns:
        {lines, used, rate, editor, holding}: the SHOWN lines, swap used in
        percent and the newest swap-out rate (None unmeasured), the editor
        {name, gb} (None without one) and the swap lines crossed, for
        `queue.py learned --json` and the hub's Controls (327 decision 5).
    """
    editor = None if reading.editor is None else {"name": reading.editor[0], "gb": round(reading.editor[1] / GB, 1)}
    return {"lines": {key: reading.lines[key] for key in SHOWN}, "used": None if reading.used is None else round(reading.used, 1),
            "rate": None if reading.rate is None else round(reading.rate, 1), "editor": editor, "holding": list(reading.swap)}


def headline(reading: Reading) -> str | None:
    """Returns:
        The line `queue.py list` prints first while a swap line holds every
        grant, None below both.
    """
    return None if not reading.swap else f"{SWAP_HOLD}{'; '.join(reading.swap)}: no new grant, running jobs go on"
