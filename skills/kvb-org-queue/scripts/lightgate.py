from __future__ import annotations

import math
from collections.abc import Callable
from types import ModuleType
from typing import NamedTuple

LOW = 80.0
HIGH = 90.0
NICE = 19
WINDOW = 5.0
NICE_KEY = "light_nice"
NICE_LEVELS = range(1, 20)
SPAWNS = frozenset({"Agent", "Task"})
SEARCHES = frozenset({"grep", "egrep", "fgrep", "rg", "find"})
PREFIX = "kvb-org-queue: "


class Band(NamedTuple):
    low: float
    high: float
    nice: int
    window: float


def number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def settings(cfg: dict | None, band: Callable[[dict], dict]) -> Band:
    """Args:
        cfg: the config under the limits file in force, None without one.
        band: queue.band(), the band of cfg per resource.

    Returns:
        The CPU edges of band(cfg), load_limits.light_nice and
        load_limits.sample_seconds; LOW and HIGH while the edges cannot be
        read or break 0 < lower < upper <= 100, NICE while the level is no
        whole number of NICE_LEVELS, WINDOW while the window is no number
        above 0.
    """
    try:
        held = band(cfg)
        low, high = held["low"]["cpu"], held["high"]["cpu"]
    except (KeyError, TypeError, AttributeError):
        low, high = LOW, HIGH
    if not (number(low) and number(high) and 0 < low < high <= 100):
        low, high = LOW, HIGH
    limits = cfg.get("load_limits") if isinstance(cfg, dict) else None
    limits = limits if isinstance(limits, dict) else {}
    nice, window = limits.get(NICE_KEY, NICE), limits.get("sample_seconds", WINDOW)
    nice = nice if isinstance(nice, int) and not isinstance(nice, bool) and nice in NICE_LEVELS else NICE
    return Band(low, high, nice, window if number(window) and window > 0 else WINDOW)


def parts(command: str, watch: ModuleType) -> list[list[str]]:
    return [words for words in watch.segments(command) if words]


def name(words: list[str], watch: ModuleType) -> str:
    first = watch.bare(words[0])
    if first in watch.DIRECTORY_CHANGES:
        return first
    return watch.bare((watch.safe_run(words) or words)[0])


def trivial(words: list[str], watch: ModuleType) -> bool:
    program = name(words, watch)
    return program in watch.DIRECTORY_CHANGES or (program in watch.INERT and program not in SEARCHES)


def gated(command: str, cwd: str | None, watch: ModuleType) -> bool:
    """Returns:
        Whether watch.light() accepts command and one of its simple commands
        is more than a cd or an inert read: a test, lint or search run. kill,
        echo or cat alone stay ungated, so an agent can still stop a runaway
        job on a full host.
    """
    return watch.light(command, cwd) and not all(trivial(words, watch) for words in parts(command, watch))


def niced(command: str, nice: int, watch: ModuleType) -> str | None:
    """Returns:
        command behind `nice -n <nice>` when its first simple command starts
        the line with its bare program and every later one is trivial (a tee
        or head behind a pipe); None when nice in front would miss a run or
        break the line (an assignment, a wrapper or a quote in front, a cd
        before the run).
    """
    first, *rest = parts(command, watch)
    line = command.lstrip()
    if watch.safe_run(first) != first or not line.startswith(first[0]) or not all(trivial(words, watch) for words in rest):
        return None
    return f"nice -n {nice} {line}"


def specific(fields: dict) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", **fields}}


def answer(event: dict, held: Band, cpu: Callable[[], float], watch: ModuleType) -> dict | None:
    """Args:
        event: the PreToolUse hook event.
        held: settings().
        cpu: samples the host CPU busy percent over the load window; called
            only for a gated call.
        watch: the kvb-org-organize watch module (light(), segments()).

    Returns:
        The hook answer: a deny naming the CPU and the retry rule for an Agent
        spawn or a gated() Bash command while the CPU reaches held.high; for
        such a command between the edges updatedInput running it under nice
        (niced()), or additionalContext when nice cannot wrap it; None for
        every other call.
    """
    tool, given = event.get("tool_name"), event.get("tool_input") or {}
    command = given.get("command")
    if tool not in SPAWNS and not (tool == "Bash" and isinstance(command, str) and gated(command, watch.payload_cwd(event), watch)):
        return None
    busy = cpu()
    if busy >= held.high:
        what = "a subagent spawn" if tool in SPAWNS else "this light run"
        return specific({"permissionDecision": "deny", "permissionDecisionReason": (
            f"{PREFIX}host CPU is {busy:.0f} %, at or above the load band's upper edge {held.high:g} %, so {what} waits: "
            f"retry once below {held.high:g} %."
        )})
    if busy < held.low or tool in SPAWNS:
        return None
    line = niced(command, held.nice, watch)
    if line is None:
        return specific({"additionalContext": (
            f"{PREFIX}host CPU is {busy:.0f} %, inside the load band {held.low:g}-{held.high:g} %; this command ran without nice "
            f"because nice cannot wrap it whole: start each light run as its own call so it runs at nice {held.nice}."
        )})
    return specific({"updatedInput": {**given, "command": line}})
