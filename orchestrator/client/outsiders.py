"""Returns:
    The programs that take the most processor time outside the queue, which
    the host sampler (resources.py) adds to every sample. The queue pins each
    job to cores of its own and writes them into queue.json, so a process that
    may use only the cores of one running job belongs to it. The containers of
    a job run below the container daemon and count as outside. Only program
    names are read, never an argument or an environment; stdlib only.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

KEPT = "procs.json"
QUEUE = "queue.json"
SHOWN = 5
GAP = 900
ALLOWED = re.compile(r"^Cpus_allowed_list:\s*([\d,-]+)$", re.MULTILINE)
BOOTED = re.compile(r"^btime (\d+)$", re.MULTILINE)
KEY = re.compile(r"\d+:\d+")


def text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def cores_of(task: Path) -> set[int]:
    """Returns:
        The cores the process may use, out of a list like 0-3,8.
    """
    parts = [part.partition("-") for part in ALLOWED.findall(text(task / "status"))[0].split(",")]
    return {core for first, _, last in parts for core in range(int(first), int(last or first) + 1)}


def held(queue: object) -> list[set[int]]:
    """Args:
        queue: what queue.json holds.

    Returns:
        The cores of each running job; one in the lane for short jobs holds
        none and names the one it runs on under lane.
    """
    entries = queue.get("entries") if isinstance(queue, dict) else None
    active = [one for one in entries if isinstance(one, dict) and one.get("status") == "active"] if isinstance(entries, list) else []
    return [{core for core in (*one["cores"], one.get("lane")) if isinstance(core, int)} for one in active if isinstance(one.get("cores"), list)]


def read(proc: Path, jobs: list[set[int]]) -> tuple[dict[str, int], dict[str, str]]:
    """Args:
        jobs: held() of the queue.

    Returns:
        ({"<pid>:<start>": the ticks it used itself} of every process, {the
        same key: its name} of those outside the queue); one that ends while
        it is read is left out.
    """
    ticks, names = {}, {}
    for task in [entry for entry in proc.iterdir() if entry.name.isdigit()]:
        with contextlib.suppress(ValueError, IndexError):
            stat = text(task / "stat")
            rest = stat[stat.rindex(")") + 2 :].split()
            key = f"{task.name}:{rest[19]}"
            ticks[key] = int(rest[11]) + int(rest[12])
            cores = cores_of(task)
            if not any(cores <= job for job in jobs):
                names[key] = stat[stat.index("(") + 1 : stat.rindex(")")]
    return ticks, names


def kept(value: object, t: float, booted: int) -> tuple[float, dict[str, int]] | None:
    """Args:
        value: what KEPT holds.
        t: now, in epoch seconds.
        booted: when the machine started, as the counts start anew then.

    Returns:
        (seconds since, its ticks) of the run before, None without a sound
        one in the last GAP seconds.
    """
    if not isinstance(value, dict) or not isinstance(value.get("t"), (int, float)) or not isinstance(value.get("ticks"), dict):
        return None
    at, ticks = value["t"], value["ticks"]
    whole = all(KEY.fullmatch(key) and isinstance(used, int) for key, used in ticks.items())
    return (t - at, ticks) if whole and booted <= at < t <= at + GAP else None


def busiest(folders: tuple[Path, Path, Path], clock: Callable[[], float], files: tuple[Callable[[Path], object], Callable[[Path, str], None]]) -> dict:
    """Args:
        folders: where /proc is mounted, the folder of the sampler, whose KEPT
            holds this run for the next one, and the council directory.
        clock: gives the epoch seconds, asked when the counts are read, as
            the rest of a sample takes seconds.
        files: read_json() and replace() of resources.py.

    Returns:
        {busiest: the SHOWN programs outside the queue with the most
        processor time since the run before as [{name, cpu}], cpu in percent
        of every core together, most first}; None without a run before. What
        ended since then is missing.
    """
    proc, state, council = folders
    load, replace = files
    started = BOOTED.search(text(proc / "stat"))
    jobs, last = held(load(council / QUEUE)), load(state / KEPT)
    t = clock()
    ticks, names = read(proc, jobs)
    before = kept(last, t, int(started.group(1)) if started else 0)
    replace(state / KEPT, json.dumps({"t": t, "ticks": ticks}, separators=(",", ":")))
    if before is None:
        return {"busiest": None}
    seconds, old = before[0], Counter(before[1])
    used: Counter[str] = Counter()
    for key, name in names.items():
        used[name] += max(0, ticks[key] - old[key])
    whole = seconds * os.sysconf("SC_CLK_TCK") * os.cpu_count()
    shares = [(name, round(100 * count / whole, 1)) for name, count in used.most_common(SHOWN)]
    return {"busiest": [{"name": name, "cpu": share} for name, share in shares if share > 0]}
