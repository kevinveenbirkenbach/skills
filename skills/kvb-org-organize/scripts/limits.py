"""Read and check the resource limits file of the agents council (requirement 083).

<root>/limits.json (root: councilroot.py) is the one source of the load limits
queue.py and watch.py apply over their config, and of the lines the hub draws
(requirement 084). One JSON object holding every metric with its four levels:

    {"cpu":  {"lower": 70, "upper": 90, "stop": 95, "mayday": 99},
     "ram":  {"lower": 70, "upper": 85, "stop": 92, "mayday": 97},
     "swap": {"lower": 20, "upper": 60, "stop": 90, "mayday": 97},
     "disk": {"lower": 70, "upper": 85, "stop": 95, "mayday": 98},
     "psi":  {"lower": 1, "upper": 10, "stop": 30, "mayday": 60}}

A bare value is a percent from 0 to 100: cpu is CPU busy, ram RAM used (100
less MemAvailable), swap swap used, disk the used share of the watch disk,
psi the memory PSI some avg10. A level may instead be {value, unit}
(requirement 103) in one of UNITS of its metric: percent as above, GB left
free for ram, swap and disk (a lower level means more GB free), busy cores
for cpu; psi knows percent only. Per metric lower < upper < stop < mayday
once every level is converted to percent of the current total (totals());
an absolute level whose total is unknown is refused, so no reader accepts
what one that knows the total refuses.
applied() maps them onto the config keys their readers use: the queue band
from cpu and ram lower and upper, its AIMD target between them with psi
lower as its calm bound, the live guard load_limits cpu_percent and
mem_percent from cpu and ram stop; the watch memory stage warn from ram,
swap and psi upper, stop from their stop; the disk stages warn, stop and
critical (thresholds_gb, whose stop is the queue's floor) from disk upper,
stop and mayday; KEY holds every level as its percent (resolved()). A
file valid over the host's live totals() is kept as
<root>/limits.last.json; a file that breaks the checks is refused and that
copy stays in force; without the file the config applies. Only a keeping
read() writes that copy: watch.py and queue.py on the host, both over
totals() measured at that call (watch.limit_totals()). The watch's
measuring keeps its totals as <root>/limits.totals.json (publish()), which
the hub's container cannot measure (the watch disk); that file is agent
writable, so the hub checks the order and shows the units with it
(facts()) but never decides with it whether a change loosens (looser()
over no totals: a change of unit counts as looser). The hub never writes
either file.
"""

from __future__ import annotations

import contextlib
import importlib.util
import itertools
import json
import math
import os
import stat
from pathlib import Path

METRICS = ("cpu", "ram", "swap", "disk", "psi")
LEVELS = ("lower", "upper", "stop", "mayday")
NAME = "limits.json"
LAST = "limits.last.json"
FACTS = "limits.totals.json"
TOTALED = ("cpu", "ram", "swap", "disk")
KEY = "limits"
MEMORY_STAGES = {"warn": "upper", "stop": "stop"}
DISK_STAGES = {"warn": "upper", "stop": "stop", "critical": "mayday"}
UNREADABLE = (OSError, ValueError, RecursionError)
PERCENT = "percent"
FREE = "GB"
CORES = "cores"
UNITS = {"cpu": (PERCENT, CORES), "ram": (PERCENT, FREE), "swap": (PERCENT, FREE), "disk": (PERCENT, FREE), "psi": (PERCENT,)}
FIELDS = ("value", "unit")
EXACT = 2**53
GB = 1e9
KIB = 1024
MEMINFO = Path("/proc/meminfo")
MEMINFO_TOTALS = {"ram": "MemTotal", "swap": "SwapTotal"}


def _nofollow():
    spec = importlib.util.spec_from_file_location("kvb_limits_nofollow", Path(__file__).resolve().parent / "nofollow.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


nofollow = _nofollow()


def number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def percent(value: object) -> bool:
    return number(value) and 0 <= value <= 100


def entry(level: object) -> tuple[float, str]:
    """Returns:
        (value, unit) of a level that passed level_fault(): a bare number is
        a percent.
    """
    return (level["value"], level["unit"]) if isinstance(level, dict) else (level, PERCENT)


def level_fault(metric: str, level: object) -> str | None:
    """Returns:
        Why level is neither a percent from 0 to 100 nor {value, unit} with a
        unit of UNITS[metric] and a value of that unit up to EXACT, the
        largest whole number a browser holds exactly, so the hub never shows
        a level other than the one in force; None when it is one.
    """
    if not isinstance(level, dict):
        return None if percent(level) else f"{metric} holds a value that is no percent from 0 to 100"
    if set(level) != set(FIELDS):
        return f"{metric} holds a level that is no object of exactly {', '.join(FIELDS)}"
    value, unit = level["value"], level["unit"]
    if not isinstance(unit, str) or unit not in UNITS[metric]:
        return f"{metric} holds a level whose unit is not one of {', '.join(UNITS[metric])}"
    if unit == PERCENT:
        return None if percent(value) else f"{metric} holds a value that is no percent from 0 to 100"
    if not number(value) or value < 0:
        return f"{metric} holds a value in {unit} that is no number from 0 up"
    return None if value <= EXACT else f"{metric} holds {value} {unit}, above 2^53, which a browser cannot hold exactly"


def share(metric: str, level: object, totals: dict | None) -> float | None:
    """Args:
        metric: one of METRICS.
        level: a level that passed level_fault().
        totals: totals(), None when no total is known.

    Returns:
        The level as a percent of the metric's current total: GB free count
        as the used share left over, cores as the busy share of all; None
        for an absolute level whose total is unknown or zero.
    """
    value, unit = entry(level)
    if unit == PERCENT:
        return value
    total = None if totals is None else totals.get(metric)
    if not number(total) or total <= 0:
        return None
    return 100 * value / total if unit == CORES else 100 * (1 - value / total)


def resolved(held: dict, totals: dict | None) -> dict:
    """Returns:
        held with every level as its share() percent, None where an absolute
        level's total is unknown.
    """
    return {metric: {level: share(metric, held[metric][level], totals) for level in LEVELS} for metric in METRICS}


def looser(metric: str, new: object, old: object, totals: dict | None) -> bool:
    """Args:
        metric: one of METRICS.
        new: a valid level about to replace old.
        old: the valid level in force.
        totals: totals(), None when no total is known.

    Returns:
        Whether new admits more load or raises an alarm threshold: a higher
        percent of the current total; without that total a lower GB free in
        the same unit, and any change of unit.
    """
    shares = share(metric, new, totals), share(metric, old, totals)
    if None not in shares:
        return shares[0] > shares[1]
    (value, unit), (was, before) = entry(new), entry(old)
    if unit != before:
        return True
    return value < was if unit == FREE else value > was


def order_fault(metric: str, levels: dict, totals: dict | None) -> str | None:
    """Returns:
        Why the valid levels of metric break lower < upper < stop < mayday
        in percent of the current total, reach beyond that total or hold an
        absolute level while that total is unknown, None when they hold.
    """
    shares = [share(metric, levels[level], totals) for level in LEVELS]
    if None in shares:
        units = {entry(levels[level])[1] for level in LEVELS} - {PERCENT}
        return f"{metric} holds a level in {' and '.join(sorted(units))} while its current total is unknown"
    if not all(0 <= value <= 100 for value in shares):
        return f"{metric} holds a level beyond its current total"
    if not all(low < high for low, high in itertools.pairwise(shares)):
        return f"{metric} breaks lower < upper < stop < mayday"
    return None


def shape_fault(metric: str, levels: object) -> str | None:
    if not isinstance(levels, dict) or set(levels) != set(LEVELS):
        return f"{metric} holds not exactly {', '.join(LEVELS)}"
    return next((why for level in LEVELS if (why := level_fault(metric, levels[level])) is not None), None)


def untotaled(metric: str, levels: object, totals: dict | None) -> bool:
    """Returns:
        Whether levels are valid by shape_fault() and hold an absolute level
        whose total totals lacks, which order_fault() cannot check.
    """
    return shape_fault(metric, levels) is None and None in (share(metric, levels[level], totals) for level in LEVELS)


def fault(data: object, totals: dict | None, skipped: tuple[str, ...]) -> str | None:
    """Args:
        data: the limits object to check.
        totals: totals() the absolute levels convert against, None when no
            total is known.
        skipped: metrics whose order order_fault() leaves unchecked; their
            levels still pass shape_fault().

    Returns:
        Why data is no limits object (exactly METRICS, each with exactly
        LEVELS, every level valid by level_fault(), lower < upper < stop <
        mayday by order_fault()), None when it is one.
    """
    if not isinstance(data, dict) or set(data) != set(METRICS):
        return f"the limits are no object of exactly {', '.join(METRICS)}"
    for metric in METRICS:
        why = shape_fault(metric, data[metric])
        if why is None and metric not in skipped:
            why = order_fault(metric, data[metric], totals)
        if why is not None:
            return why
    return None


def problem(data: object, totals: dict | None = None) -> str | None:
    """Returns:
        fault() of data over totals with no metric skipped.
    """
    return fault(data, totals, ())


def unverified(data: object, totals: dict | None) -> list[str]:
    """Returns:
        The metrics problem() refuses data for only because totals lack
        the total of one of their absolute levels (untotaled()), when
        fault() finds nothing else; [] when data passes or another fault
        stands.
    """
    if not isinstance(data, dict) or set(data) != set(METRICS):
        return []
    open_metrics = tuple(metric for metric in METRICS if untotaled(metric, data[metric], totals))
    return list(open_metrics) if open_metrics and fault(data, totals, open_metrics) is None else []


def meminfo_totals() -> dict[str, float]:
    try:
        text = MEMINFO.read_text(encoding="utf-8")
    except OSError:
        return {}
    fields = dict(line.split(":", 1) for line in text.splitlines() if ":" in line)
    found = {}
    for metric, name in MEMINFO_TOTALS.items():
        with contextlib.suppress(KeyError, ValueError, IndexError):
            found[metric] = int(fields[name].split()[0]) * KIB / GB
    return found


def disk_total(disk: str | None) -> float | None:
    if disk is None:
        return None
    try:
        st = os.statvfs(disk)
    except OSError:
        return None
    return st.f_blocks * st.f_frsize / GB


def totals(disk: str | None) -> dict[str, float | None]:
    """Args:
        disk: the disk the watch guards, None when unknown.

    Returns:
        {cpu, ram, swap, disk}: this host's cores, MemTotal and SwapTotal in
        GB and the disk's size in GB, each None when it cannot be read.
    """
    memory = meminfo_totals()
    return {"cpu": os.cpu_count(), "ram": memory.get("ram"), "swap": memory.get("swap"), "disk": disk_total(disk)}


def parsed(root: Path, path: Path) -> object:
    return json.loads(nofollow.read_text(root, path))


def keep(root: Path, last: Path, data: dict) -> None:
    with contextlib.suppress(*UNREADABLE):
        if parsed(root, last) == data:
            return
    with contextlib.suppress(OSError):
        nofollow.replace(root, last, json.dumps(data, indent=1, sort_keys=True) + "\n", 0o600)


def publish(root: Path, totals: dict) -> None:
    """Args:
        root: the council directory.
        totals: totals() the watch checks against; kept as FACTS (TOTALED
            only), rewritten only when they changed.
    """
    keep(root, root / FACTS, {metric: totals.get(metric) for metric in TOTALED})


def facts(root: Path) -> dict | None:
    """Returns:
        The totals the watch last published (publish(), FACTS): exactly
        TOTALED, each a number from 0 up or None; None while FACTS is
        missing, unreadable or of another shape.
    """
    try:
        data = parsed(root, root / FACTS)
    except UNREADABLE:
        return None
    if not isinstance(data, dict) or set(data) != set(TOTALED):
        return None
    if not all(value is None or (number(value) and value >= 0) for value in data.values()):
        return None
    return data


def facts_age(root: Path, now: float) -> float | None:
    """Returns:
        The seconds since FACTS was last written at epoch now, None while it
        is missing or no regular file; the last of the watches writing it
        wins, so the totals shown are that old.
    """
    try:
        info = os.stat(root / FACTS, follow_symlinks=False)
    except OSError:
        return None
    return max(0.0, now - info.st_mtime) if stat.S_ISREG(info.st_mode) else None


def read(root: Path, totals: dict | None, keeping: bool) -> tuple[dict | None, str | None]:
    """Args:
        root: the council directory.
        totals: totals() problem() checks against, None when no total is
            known.
        keeping: whether this reader is the watch's (watch.py, queue.py on
            the host), whose verdict is the one in force: NAME passing is
            kept as LAST; the hub passes False and writes nothing.

    Returns:
        (the limits in force, None while the config applies; why NAME was
        refused, None when it was not): NAME when it passes problem(); else
        LAST while that passes, else None. Without NAME the config applies
        and LAST stays as it is.
    """
    path, last = root / NAME, root / LAST
    if not os.path.lexists(path):
        return None, None
    try:
        data = parsed(root, path)
    except UNREADABLE as error:
        why = f"{path} is unreadable ({error})"
    else:
        why = problem(data, totals)
        if why is None:
            if keeping:
                keep(root, last, data)
            return data, None
        why = f"{path} is refused: {why}"
    try:
        kept = parsed(root, last)
    except UNREADABLE:
        kept = None
    if problem(kept, totals) is None:
        return kept, f"{why}; the last valid copy {last} stays in force"
    return None, f"{why}; no valid copy is kept, so the config applies"


def viewed(root: Path, totals: dict | None) -> tuple[dict | None, str | None, list[str]]:
    """Args:
        root: the council directory.
        totals: the totals the viewer knows, None when none.

    Returns:
        (NAME, None, unverified() of it) when only totals it lacks stand
        against NAME, whose verdict and whether it is in force then only
        the watch knows; else (read() without keeping, []).
    """
    path = root / NAME
    with contextlib.suppress(*UNREADABLE):
        data = parsed(root, path) if os.path.lexists(path) else None
        open_metrics = unverified(data, totals)
        if open_metrics:
            return data, None, open_metrics
    held, why = read(root, totals, False)
    return held, why, []


def memory_bounds(shares: dict, level: str) -> dict[str, float]:
    return {"available": 100 - shares["ram"][level], "swap_free": 100 - shares["swap"][level], "psi_some": shares["psi"][level]}


def free_gb(level: object, total: float | None) -> float | None:
    """Returns:
        The GB a disk level leaves free: its own value in FREE, else its
        percent over total, None while total is unknown.
    """
    value, unit = entry(level)
    if unit == FREE:
        return value
    return None if total is None else round(total * (100 - value) / 100, 1)


def applied(cfg: dict, held: dict | None, totals: dict | None) -> dict:
    """Args:
        cfg: the config.
        held: the limits in force (read() over the same totals), None for
            none.
        totals: totals(), None when no total is known; a disk stage in
            percent then stays the config's.

    Returns:
        cfg itself without limits, else a copy holding them under KEY as
        percents (resolved()) with load_limits cpu_percent and mem_percent,
        memory_limits warn and stop (available, swap_free, psi_some) and
        thresholds_gb (GB left free at each disk level) taken from them; a
        section cfg lacks or holds as no object stays as it is, so the
        config check still names it.
    """
    if held is None:
        return cfg
    shares = resolved(held, totals)
    out = {**cfg, KEY: shares}
    if isinstance(cfg.get("load_limits"), dict):
        out["load_limits"] = {**cfg["load_limits"], "cpu_percent": shares["cpu"]["stop"], "mem_percent": shares["ram"]["stop"]}
    memory = cfg.get("memory_limits")
    if isinstance(memory, dict) and all(isinstance(memory.get(stage), dict) for stage in MEMORY_STAGES):
        out["memory_limits"] = {
            **memory, **{stage: {**memory[stage], **memory_bounds(shares, level)} for stage, level in MEMORY_STAGES.items()},
        }
    if isinstance(cfg.get("thresholds_gb"), dict):
        total = None if totals is None else totals.get("disk")
        stages = {stage: free_gb(held["disk"][level], total) for stage, level in DISK_STAGES.items()}
        out["thresholds_gb"] = {**cfg["thresholds_gb"], **{stage: gb for stage, gb in stages.items() if gb is not None}}
    return out
