"""Returns:
    The average clock and the throughput index of requirement 314, read from
    the world-readable cpufreq files under /sys and the per-core lines of
    /proc/stat, so the host sampler needs no root for them.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

CPUS = Path("devices") / "system" / "cpu"
CURRENT = Path("cpufreq") / "scaling_cur_freq"
MAXIMUM = Path("cpufreq") / "cpuinfo_max_freq"
ONLINE = "online"
OFFLINE = "0"
CORE = "cpu"
KHZ_PER_MHZ = 1000
PERCENT = 100
DIGITS = 1
COUNTERS = 8
LEAST_COUNTERS = 5
IDLE_COUNTERS = (3, 4)
STORE = "cores.json"
FIELDS = ("clock_mhz", "clock_max_mhz", "throughput_pct")
CORES = "cores"

Ticks = dict[int, tuple[int, int]]
Clocks = dict[int, tuple[int, int | None]]
Files = tuple[Callable[[Path], str], Callable[[Path], object], Callable[[Path, str], None]]


def counter(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def core_number(name: str) -> int | None:
    """Returns:
        N of a cpuN name; None for any other name, such as cpu, cpufreq or
        cpuidle.
    """
    digits = name.removeprefix(CORE)
    return int(digits) if name.startswith(CORE) and digits.isdecimal() else None


def ticks(fields: list[str]) -> tuple[int, int] | None:
    """Args:
        fields: one cpu or cpuN line of /proc/stat split on blanks.

    Returns:
        (idle, total) ticks: idle counts idle and iowait, total the first
        eight counters, which already hold guest time; None for fewer than
        five counters or one that is no number.
    """
    counters = fields[1 : 1 + COUNTERS]
    if len(counters) < LEAST_COUNTERS or not all(item.isdecimal() for item in counters):
        return None
    values = [int(item) for item in counters]
    return sum(values[index] for index in IDLE_COUNTERS), sum(values)


def core_ticks(text: str) -> Ticks:
    """Returns:
        ticks() of every cpuN line of the /proc/stat text by N; the summary
        cpu line and every other line are left out.
    """
    found = {}
    for line in text.splitlines():
        fields = line.split()
        core = core_number(fields[0]) if fields else None
        counted = ticks(fields) if core is not None else None
        if core is not None and counted is not None:
            found[core] = counted
    return found


def kilohertz(text: str) -> int | None:
    value = text.strip()
    return int(value) if value.isdecimal() and int(value) > 0 else None


def online_clocks(sys_root: Path, read: Callable[[Path], str]) -> Clocks:
    """Args:
        sys_root: where /sys is mounted.
        read: the text of a file, "" when it cannot be read.

    Returns:
        {N: (scaling_cur_freq, cpuinfo_max_freq)} in kHz of every cpuN under
        sys_root that is online and reads a current clock, its maximum None
        while unread. A core whose online file reads 0 is offline; cpu0
        often has no such file and counts as online.
    """
    found = {}
    for folder in sorted((sys_root / CPUS).glob(f"{CORE}*")):
        core = core_number(folder.name)
        if core is None or read(folder / ONLINE).strip() == OFFLINE:
            continue
        current = kilohertz(read(folder / CURRENT))
        if current is not None:
            found[core] = (current, kilohertz(read(folder / MAXIMUM)))
    return found


def mean_clock(clocks: Clocks) -> float | None:
    """Returns:
        The mean current clock of clocks in MHz, one decimal; None without a
        core.
    """
    if not clocks:
        return None
    total = sum(current for current, _ in clocks.values())
    return round(total / len(clocks) / KHZ_PER_MHZ, DIGITS)


def top_clock(clocks: Clocks) -> float | None:
    """Returns:
        The largest cpuinfo_max_freq of clocks in MHz, one decimal, the full
        scale of the clock gauge; None while no core reads one.
    """
    tops = [top for _, top in clocks.values() if top is not None]
    return round(max(tops) / KHZ_PER_MHZ, DIGITS) if tops else None


def busy_shares(before: Ticks, after: Ticks) -> dict[int, float]:
    """Returns:
        Per core in both the busy share of its ticks between them, from 0 to
        1; a core whose total did not grow, as after a counter reset, is left
        out.
    """
    found = {}
    for core, (idle, total) in after.items():
        if core in before and total > before[core][1]:
            spent = total - before[core][1]
            waited = idle - before[core][0]
            found[core] = min(1.0, max(0.0, (spent - waited) / spent))
    return found


def throughput(clocks: Clocks, busy: dict[int, float]) -> float | None:
    """Returns:
        sum(busy_i × clock_i) / sum(max_i) in percent, one decimal, over the
        cores of clocks with a maximum and a busy share, so a hybrid CPU
        weighs each core by its own maximum, at most PERCENT, as
        scaling_cur_freq can read above cpuinfo_max_freq for a moment; None
        without such a core.
    """
    pairs = [
        (busy[core] * current, top)
        for core, (current, top) in clocks.items()
        if top is not None and core in busy
    ]
    total = sum(top for _, top in pairs)
    if not total:
        return None
    return min(float(PERCENT), round(PERCENT * sum(work for work, _ in pairs) / total, DIGITS))


def loads(busy: dict[int, float]) -> list[dict] | None:
    """Returns:
        {core, load} of every core of busy_shares() in core order, core its
        own number, so an offline core leaves a gap instead of renumbering
        the rest, and load its busy share in percent, one decimal: the
        furnaces of the citadel's engine room (396 decision 4); None without
        a core, as on the first run.
    """
    return [{"core": core, "load": round(PERCENT * busy[core], DIGITS)} for core in sorted(busy)] if busy else None


def kept(value: object, t: int, gap: int) -> Ticks:
    """Args:
        value: the parsed state file stored() wrote, {t, cores: {N: [idle,
            total]}}.
        t: this run's epoch seconds.
        gap: the most seconds the kept ticks may lie before t.

    Returns:
        The kept per-core ticks while they lie at most gap seconds before t,
        else {}.
    """
    if not isinstance(value, dict) or not counter(value.get("t")):
        return {}
    cores = value.get("cores")
    if not t - gap <= value["t"] <= t or not isinstance(cores, dict):
        return {}
    return {
        int(core): (pair[0], pair[1])
        for core, pair in cores.items()
        if core.isdecimal()
        and isinstance(pair, list)
        and len(pair) == 2
        and all(counter(item) for item in pair)
    }


def stored(t: int, found: Ticks) -> dict:
    """Returns:
        The state file object kept() reads back: {t, cores: {N: [idle,
        total]}}.
    """
    return {"t": t, "cores": {str(core): list(pair) for core, pair in sorted(found.items())}}


def clock_since(proc: Path, sys_root: Path, state: Path, t: int, gap: int, files: Files) -> dict[str, float | None]:
    """Args:
        proc: the /proc root.
        sys_root: the /sys root.
        state: the sampler's state folder, which keeps the per-core ticks in
            STORE from one run to the next.
        t: this run's epoch seconds.
        gap: the most seconds the kept ticks may lie before t.
        files: (read, load, write) of the sampler: a file's text or "", its
            parsed JSON or None, and an atomic replace of its text.

    Returns:
        {FIELDS} of requirement 314: mean_clock() and top_clock() of the
        online cores under sys_root, and throughput() of their busy shares
        since the ticks kept() reads back, None on the first run and after a
        longer gap; this run's ticks replace the kept ones. CORES holds
        loads() of the same busy shares. All four are None without cpufreq,
        which leaves the kept ticks alone.
    """
    read, load, write = files
    clocks = online_clocks(sys_root, read)
    if not clocks:
        return dict.fromkeys((*FIELDS, CORES))
    found = core_ticks(read(proc / "stat"))
    before = kept(load(state / STORE), t, gap)
    if found:
        write(state / STORE, json.dumps(stored(t, found)))
    busy = busy_shares(before, found)
    return {**dict(zip(FIELDS, (mean_clock(clocks), top_clock(clocks), throughput(clocks, busy)), strict=True)), CORES: loads(busy)}
