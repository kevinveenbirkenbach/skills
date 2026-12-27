"""Record the jobs of the kvb-org-queue and learn disk need per command and slot limits per kind.

Pure functions over rows and paths: queue.py passes the council history file
and the copy the kvb-org-organize watch hook keeps in ~/.local/state.

A row: id, kind, signature, workdir, start, end (epoch seconds), minutes, exit,
free_before_gb, min_free_gb, disk_gb (free_before_gb - min_free_gb, at least
0), mem_before, mem_max, cpu_before, cpu_max (percent), concurrent (other
active jobs at the grant), PREDICTED ({ram, cpu}, the footprint the grant
booked) only on a run granted on a learned footprint, TREE_RSS and
TREE_CPU_S (the job's own process tree: peak resident bytes, CPU seconds)
with its TREE_SHARES tree_ram and tree_cpu (percent of the host: the peak
RAM, the mean CPU over the run) on a run hold measured, the shares left out
for a tree that handed work to a daemon, and HUNG ({cpu_s,
read_bytes, written_bytes, still_min, members, tree}, the report of
standstill.py) only on a run hold ended for standing still, whose exit is
124, and override (true) only on a run `queue.py override` started past the
budget; learn() counts it like every other run. A row of a queue that knows
the layers (requirement 270) also names its SUBKIND (`<kind>/<sub>`, see
subkind()), its REPOSITORY, its BRANCH and the LAYER its booked footprint
was learned from.
"""

from __future__ import annotations

import importlib.util
import json
import math
import operator
import os
import re
from collections.abc import Callable, Hashable, Iterable, Iterator
from pathlib import Path

HUBROWS = importlib.util.spec_from_file_location("kvb_history_hubrows", Path(__file__).resolve().with_name("hubrows.py"))
hubrows = importlib.util.module_from_spec(HUBROWS)
HUBROWS.loader.exec_module(hubrows)
MIN_RUNS = 5
WINDOW_SECONDS = 30 * 86400
DISK_MARGIN_GB = 1
MIN_SHARE_PERCENT = 1
SEED_LIMIT = 1
INTERPRETERS = re.compile(r"python[\d.]*|bash|sh|zsh|node|perl|ruby")
MAKE_VALUE_OPTIONS = frozenset({
    "-C", "-f", "-I", "-o", "-W", "--directory", "--file", "--makefile", "--include-dir", "--old-file", "--assume-old",
    "--what-if", "--new-file", "--assume-new",
})
TARGET_DRIVERS = frozenset({"make", "docker", "nix", "npm", "npx", "act", "ansible-playbook", "bash", "sh"})
TOOL_PREFIX = "tool: "
RESOURCES = ("ram", "cpu")
SIGNATURE_KEY = operator.itemgetter("kind", "signature")
NAME_KEY = operator.itemgetter("signature")
KIND_KEY = operator.itemgetter("kind")
ANY_KIND = "*"
RAM_CAP = "ram_cap_percent"
HUNG = "hung"
PREDICTED = "predicted"
MARGIN = (1.0, 2.0)
MARGINS = {"ram": "margin", "cpu": "cpu_margin"}
CPU_MARGIN = 1.2
SHARE_SOURCES = {"ram": "mem", "cpu": "cpu"}
TREE_RSS = "tree_rss_max"
TREE_CPU_S = "tree_cpu_s"
TREE_SHARES = {"mem": "tree_ram", "cpu": "tree_cpu"}
SUBKIND = "subkind"
REPOSITORY = "repository"
BRANCH = "branch"
LAYER = "layer"
LAYERS = "layers"
SUBKIND_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
SUBKINDS = (
    ("test", "e2e", re.compile(r"\b(?:pytest|py\.test|playwright)\b[^|;&]*\be2e\b|\bmake\b[^|;&]*\stest-e2e\b")),
    ("test", "lint", re.compile(r"\bmake\b[^|;&]*\slint\b|\b(?:ruff|eslint|shellcheck|yamllint|mypy|pylint|flake8)\b")),
)
SUBKIND_FALLBACK = {"test": "unit"}
LAYER_ORDER = ("branch", "repository", "subkind", "kind")
LAYER_RUNS = 3
WINDOW_RUNS = 10
WINDOW_KEY = "learn_window"
ETA_OWN = "own"
ETA_FEW = "own-few"
ETA_KIND = "kind"
ETA_ALL = "all"

def first_operand(tokens: Iterable[str]) -> list[str]:
    operand = next((token for token in tokens if not token.startswith("-")), None)
    return [] if operand is None or os.sep in operand else [operand]


def make_target(tokens: Iterator[str]) -> list[str]:
    for token in tokens:
        if token in MAKE_VALUE_OPTIONS:
            next(tokens, None)
        # A bare number is the count of a preceding -j or -l, not a target.
        elif not (token.startswith("-") or "=" in token or token.isdigit()):
            return [token]
    return []


def signature(argv: list[str]) -> str:
    """Name a command apart from its paths, options and variables.

    Args:
      argv: the command as run.

    Returns:
      `make <first target>` for make, skipping MAKE_VALUE_OPTIONS with their
      values, other options, job counts and VAR=value; `<script basename>
      <first operand>` for an interpreter running a script (python, bash, ...)
      and `<interpreter> -c` for inline code; else `<argv[0] basename> <first
      operand>`. An operand is an argument not starting with `-`; a missing
      target or operand is left out, and so is an operand holding a path
      separator.
    """
    name = os.path.basename(argv[0])
    tokens = iter(argv[1:])
    if name == "make":
        return " ".join([name, *make_target(tokens)])
    if INTERPRETERS.fullmatch(name):
        for token in tokens:
            if token == "-c":
                return f"{name} -c"
            if not token.startswith("-"):
                name = os.path.basename(token)
                break
    return " ".join([name, *first_operand(tokens)])


def row(job: dict, start: float, end: float, code: int, samples: list[dict[str, float]], concurrent: int) -> dict:
    """Build the history row of a finished job.

    Args:
      job: its id, kind, signature and workdir, with HUNG and override when
        set.
      start: epoch seconds the command started.
      end: epoch seconds it ended.
      code: its exit code.
      samples: {free_gb, mem, cpu} measurements, the first taken at the grant.
      concurrent: other active jobs at the grant.
    """
    before = samples[0]
    min_free = min(s["free_gb"] for s in samples)
    return {
        **job,
        "start": start,
        "end": end,
        "minutes": round((end - start) / 60, 2),
        "exit": code,
        "free_before_gb": round(before["free_gb"], 2),
        "min_free_gb": round(min_free, 2),
        "disk_gb": round(max(0.0, before["free_gb"] - min_free), 2),
        "mem_before": round(before["mem"], 1),
        "mem_max": round(max(s["mem"] for s in samples), 1),
        "cpu_before": round(before["cpu"], 1),
        "cpu_max": round(max(s["cpu"] for s in samples), 1),
        "concurrent": concurrent,
    }


def line(entry: dict) -> str:
    return json.dumps(entry, sort_keys=True) + "\n"


def read(paths: Iterable[Path]) -> list[dict]:
    """Merge the rows of every history file.

    Args:
      paths: JSON-lines files; a missing file holds no rows and a line that is
        no JSON object with an id is skipped.

    Returns:
      The rows, the first one of each id winning.
    """
    rows: dict[str, dict] = {}
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and "id" in entry:
                rows.setdefault(entry["id"], entry)
    return list(rows.values())


def p90(values: list[float]) -> float:
    import statistics

    return statistics.quantiles(values, n=10, method="inclusive")[-1]


def p95(values: list[float]) -> float:
    import statistics

    return statistics.quantiles(values, n=20, method="inclusive")[-1]


def median(values: Iterable[float]) -> float:
    import statistics

    return statistics.median(values)


def used(row: dict, source: str) -> float:
    """Args:
        row: a history row.
        source: mem or cpu.

    Returns:
        What the job itself used of source in percentage points of the
        host: its tree's share (TREE_SHARES) when hold measured one, else
        the host-wide max minus before, which other load inflates.
    """
    own = row.get(TREE_SHARES[source])
    if isinstance(own, (int, float)) and not isinstance(own, bool) and math.isfinite(own):
        return own
    return row[f"{source}_max"] - row[f"{source}_before"]


def shares(rows: list[dict], resource: str) -> list[float]:
    return [used(r, resource) for r in rows]


def ratio(row: dict, resource: str) -> float | None:
    """Returns:
        used() over what the row's PREDICTED booked of resource; None for a
        row without PREDICTED or with nothing above 0 booked.
    """
    booked = row.get(PREDICTED)
    share = booked.get(resource) if isinstance(booked, dict) else None
    if not isinstance(share, (int, float)) or isinstance(share, bool) or share <= 0:
        return None
    return used(row, SHARE_SOURCES[resource]) / share


def under(rows: list[dict]) -> int:
    """Returns:
        The runs at the end of rows, by end, that used less than their
        booking on every resource (ratio() below 1); a run at or above
        its booking ends the streak, a row without PREDICTED is skipped.
    """
    streak = 0
    for row in sorted(rows, key=lambda r: r["end"]):
        found = [part for resource in RESOURCES if (part := ratio(row, resource)) is not None]
        if found:
            streak = streak + 1 if max(found) < 1 else 0
    return streak


def grouped(rows: list[dict], key: Callable[[dict], Hashable]) -> dict[Hashable, list[dict]]:
    groups: dict[Hashable, list[dict]] = {}
    for entry in rows:
        groups.setdefault(key(entry), []).append(entry)
    return groups


def tool_of(signature: str) -> str | None:
    """Returns:
        TOOL_PREFIX and the first word of the command a signature names,
        without its repository prefix, the key that pools one tool's runs
        over every repository and qualifier; None for an empty command and
        for a word of TARGET_DRIVERS, whose disk depends on its target.
    """
    words = signature.partition(": ")[2].split() if ": " in signature else signature.split()
    return None if not words or words[0] in TARGET_DRIVERS else TOOL_PREFIX + words[0]


def command_stats(rows: list[dict]) -> dict:
    stats = {"runs": len(rows), "minutes": None, "longest": None, "disk_gb": None, "ram_share": None, "cpu_share": None,
             "need_gb": None, **{key: margin(rows, resource) for resource, key in MARGINS.items()}}
    if len(rows) >= MIN_RUNS:
        disk = p90([r["disk_gb"] for r in rows])
        stats.update(
            minutes=median(r["minutes"] for r in rows), longest=max(r["minutes"] for r in rows), disk_gb=disk,
            ram_share=p95(shares(rows, "mem")), cpu_share=median(shares(rows, "cpu")),
            need_gb=math.ceil(disk + DISK_MARGIN_GB),
        )
    return stats


def margin(rows: list[dict], resource: str) -> float:
    """Returns:
        The factor a command's learned share of resource is booked with,
        replayed over its rows by end: from MARGIN[0], each row that booked
        the resource multiplies it by its ratio(), so an overshoot grows it
        and an undershoot shrinks it alike (requirement 417); always within
        MARGIN. The other resource never moves it (requirement 428).
    """
    value = MARGIN[0]
    for row in sorted(rows, key=lambda r: r["end"]):
        found = ratio(row, resource)
        if found is not None:
            value = min(MARGIN[1], max(MARGIN[0], value * found))
    return value


def fit(ceiling: float, rows: list[dict], resource: str, share: float) -> int:
    before = median(r[f"{resource}_before"] for r in rows)
    return math.floor((ceiling - before) / max(share, MIN_SHARE_PERCENT))


def kind_stats(rows: list[dict], limits: dict) -> dict:
    stats = {"runs": len(rows), "ram_share": None, "cpu_share": None, "limit": None, "need_gb": None}
    if len(rows) >= MIN_RUNS:
        ram, cpu = p90(shares(rows, "mem")), median(shares(rows, "cpu"))
        stats.update(need_gb=math.ceil(p90([r["disk_gb"] for r in rows]) + DISK_MARGIN_GB), ram_share=ram, cpu_share=cpu, limit=max(1, min(
            fit(limits["mem_percent"], rows, "mem", ram), fit(limits["cpu_percent"], rows, "cpu", cpu),
        )) + under(rows))
    return stats


def learn(rows: list[dict], now: float, cfg: dict) -> tuple[dict[tuple[str, str], dict], dict[str, dict]]:
    """Derive disk need per command and slot limit per kind from recent rows.

    Args:
      rows: history rows, as read() returns them; HUNG rows are ignored, as
        their standstill would stretch the minutes and the shares.
      now: epoch seconds; rows that ended more than WINDOW_SECONDS earlier are
        ignored.
      cfg: the config; load_limits.mem_percent and cpu_percent bound a limit,
        hubrows.light_kinds() marks a kind light, RAM_CAP {kind: percent}
        sets its ram_cap.

    Returns:
      (signatures, kinds). signatures: {(kind, signature): {runs, minutes,
      longest, disk_gb, ram_share, cpu_share, need_gb, margin, cpu_margin}}, and {(ANY_KIND, signature):
      ...} over the rows of every kind with that signature, which is what a
      queue before the per-kind learning booked; kinds: {kind: {runs,
      ram_share, cpu_share, limit, need_gb, light, ram_cap}}, ram_cap None
      without a cap. With fewer than MIN_RUNS rows every value but runs, the margins,
      light and ram_cap is None.
      minutes is the median and longest the largest minutes, disk_gb the
      p90 of the disk taken; a signature's ram_share and cpu_share are the
      p95 of used() in percentage points, the job tree's own share where
      hold measured it, its MARGINS margin(); a kind's ram_share is the p90
      and its cpu_share the median of used(); need_gb is ceil(disk_gb +
      DISK_MARGIN_GB); limit is max(1, min over RAM and CPU of
      floor((load limit - median before) / max(share, MIN_SHARE_PERCENT)))
      plus under(), one slot per latest run that stayed below its booking,
      so the limit climbs back up to the config cap (slot_limits()) and a
      run above its booking drops it to the fit again.
      Each kind also carries LAYERS, layer_stats() of its rows of every age
      but HUNG ones: the memory window of runs, not the time window, decides
      what a layer remembers (requirement 270).
    """
    kept = [r for r in rows if HUNG not in r]
    recent = [r for r in kept if now - r["end"] <= WINDOW_SECONDS]
    light = hubrows.light_kinds(cfg)
    caps = cfg.get(RAM_CAP, {})
    signatures = {(ANY_KIND, name): command_stats(group) for name, group in grouped(recent, NAME_KEY).items()}
    signatures.update(((ANY_KIND, tool), command_stats(group)) for tool, group in grouped(recent, lambda r: tool_of(r["signature"])).items() if tool)
    signatures.update((key, command_stats(group)) for key, group in grouped(recent, SIGNATURE_KEY).items())
    layers = grouped(layer_stats(kept, cfg), operator.itemgetter("base"))
    kinds = {
        name: {**kind_stats(group, cfg["load_limits"]), "light": name in light, "ram_cap": caps.get(name), LAYERS: layers.get(name, [])}
        for name, group in grouped(recent, KIND_KEY).items()
    }
    return signatures, kinds


def subkind(kind: str, command: str) -> str | None:
    """Name the subkind a held command belongs to (requirement 270, decision 2).

    Args:
      kind: the base kind of the hold.
      command: the held command line.

    Returns:
      `<kind>/<sub>` of the first SUBKINDS rule of kind whose pattern the
      command matches, else `<kind>/<SUBKIND_FALLBACK of kind>`; None for a
      kind SUBKINDS and SUBKIND_FALLBACK name no subkind for.
    """
    found = next((sub for owner, sub, pattern in SUBKINDS if owner == kind and pattern.search(command)), SUBKIND_FALLBACK.get(kind))
    return None if found is None else f"{kind}/{found}"


def fibonacci(count: int) -> list[int]:
    """Returns:
        F(1) ... F(count): 1, 1, 2, 3, 5, ...
    """
    found = [1, 1][:count]
    while len(found) < count:
        found.append(found[-1] + found[-2])
    return found


def weighted(values: list[float]) -> float:
    """Args:
        values: one value per run, oldest first, at least one.

    Returns:
        Their mean weighted by fibonacci(): the oldest weighs F(1) = 1, the
        newest F(len(values)).
    """
    weights = fibonacci(len(values))
    return sum(weight * value for weight, value in zip(weights, values, strict=True)) / sum(weights)


def repository_of(row: dict) -> str | None:
    """Returns:
        The row's REPOSITORY, else the repository prefix of its signature
        (`<repository>: <command>`), else None.
    """
    named = row.get(REPOSITORY)
    if isinstance(named, str) and named:
        return named
    signature = row.get("signature", "")
    return signature.partition(": ")[0] if ": " in signature else None


def layer_keys(row: dict) -> list[tuple[str, str, str | None, str | None]]:
    """Returns:
        (layer, name, repository, branch) of every layer the row counts in,
        most specific first: name is its SUBKIND, else its kind; branch and
        repository layers only for a row naming them, the subkind layer
        only for a row with a SUBKIND, the kind layer always.
    """
    kind, sub, repo, branch = row["kind"], row.get(SUBKIND), repository_of(row), row.get(BRANCH)
    name = sub or kind
    keys = [("branch", name, repo, branch)] if repo and isinstance(branch, str) and branch else []
    keys += [("repository", name, repo, None)] if repo else []
    keys += [("subkind", sub, None, None)] if sub else []
    return [*keys, ("kind", kind, None, None)]


def layer_stats(rows: list[dict], cfg: dict) -> list[dict]:
    """
    Args:
      rows: history rows, HUNG ones already left out.
      cfg: the config; WINDOW_KEY {kind: N} sets a kind's window, else
        WINDOW_RUNS; load_limits bound the slot limit as in kind_stats().

    Returns:
      One object per layer: base (the kind), layer (LAYER_ORDER), kind (the
      layer's name, a kind or `<kind>/<sub>`), repository, branch, runs (in
      the window), ram_share, cpu_share (weighted() of used() over the last
      N runs by end), limit (kind_stats()' fit of those shares plus
      under()) and history ({id, end, ram, cpu, weight} per run of the
      window, oldest first); ram_share, cpu_share and limit are None below
      LAYER_RUNS runs. Sorted by base, layer name, LAYER_ORDER, repository
      and branch.
    """
    windows = cfg.get(WINDOW_KEY, {})
    found = []
    for (layer, name, repo, branch), group in grouped(
        [(key, row) for row in rows for key in layer_keys(row)], operator.itemgetter(0),
    ).items():
        base = group[0][1]["kind"]
        window = sorted((row for _, row in group), key=lambda r: r["end"])[-windows.get(base, WINDOW_RUNS):]
        ram, cpu = shares(window, "mem"), shares(window, "cpu")
        stats = {"base": base, "layer": layer, "kind": name, REPOSITORY: repo, BRANCH: branch, "runs": len(window),
                 "ram_share": None, "cpu_share": None, "limit": None,
                 "history": [{"id": row["id"], "end": row["end"], "ram": round(r, 2), "cpu": round(c, 2), "weight": w}
                             for row, r, c, w in zip(window, ram, cpu, fibonacci(len(window)), strict=True)]}
        if len(window) >= LAYER_RUNS:
            stats.update(ram_share=round(weighted(ram), 2), cpu_share=round(weighted(cpu), 2))
            fitted = min(fit(cfg["load_limits"]["mem_percent"], window, "mem", stats["ram_share"]),
                         fit(cfg["load_limits"]["cpu_percent"], window, "cpu", stats["cpu_share"]))
            stats["limit"] = max(1, fitted) + under(window)
        found.append(stats)
    return sorted(found, key=lambda s: (s["base"], s["kind"], LAYER_ORDER.index(s["layer"]), s[REPOSITORY] or "", s[BRANCH] or ""))


def layer_for(layers: list[dict], kind: str, sub: str | None, repository: str | None, branch: str | None) -> dict | None:
    """
    Args:
      layers: layer_stats() of the job's kind.
      kind: its base kind.
      sub: its SUBKIND or None.
      repository: its repository or None.
      branch: its branch or None.

    Returns:
      The most specific layer with at least LAYER_RUNS runs, trying
      repository + branch + subkind, repository + subkind, subkind, kind (a
      job without a subkind names its kind in the first two); None when
      none has.
    """
    name = sub or kind
    wanted = [("branch", name, repository, branch), ("repository", name, repository, None), ("subkind", sub, None, None), ("kind", kind, None, None)]
    held = {(s["layer"], s["kind"], s[REPOSITORY], s[BRANCH]): s for s in layers if s["runs"] >= LAYER_RUNS}
    return next((held[key] for key in wanted if key in held and key[1] is not None), None)


def layered(kinds: dict[str, dict], kind: str, layer: dict | None) -> dict[str, dict]:
    """Returns:
        kinds with the RAM and CPU share of kind taken from layer, the
        source footprint() books a job on before its signature is learned;
        kinds itself without a layer or for a kind kinds does not know.
    """
    if layer is None or kind not in kinds:
        return kinds
    return {**kinds, kind: {**kinds[kind], "ram_share": layer["ram_share"], "cpu_share": layer["cpu_share"]}}


def own(signatures: dict[tuple[str, str], dict], kind: str, aliases: tuple[str, ...]) -> dict | None:
    stats = signatures.get((kind, aliases[0])) if aliases else None
    return stats if stats is not None and stats["runs"] >= MIN_RUNS else None


def wider(signatures: dict[tuple[str, str], dict], aliases: tuple[str, ...], kind: str) -> list[dict]:
    found = [(name, signatures.get((ANY_KIND, name))) for name in aliases]
    return [{**stats, **{key: margin_of(signatures.get((kind, name), {}), key) for key in MARGINS.values()}}
            for name, stats in found if stats is not None and stats["runs"] >= MIN_RUNS]


def margin_of(stats: dict, key: str) -> float:
    return stats[key] if key in stats else MARGIN[0]


def footprint(kind: str, aliases: tuple[str, ...], signatures: dict[tuple[str, str], dict],
              kinds: dict[str, dict]) -> dict[str, float] | None:
    """Predict the RAM and CPU share a job takes, in percentage points.

    Args:
      kind: the job's kind.
      aliases: its signature, then the signature rows before the runner
        naming carry for the same command.
      signatures: the signature map of learn().
      kinds: the kind map of learn().

    Returns:
      {ram, cpu}: the signature's share under kind once MIN_RUNS rows exist
      there, each share times its margin (largest()), for a kind not light
      at least booked_before(); else the largest of the kind's share and
      each alias's over every kind at its kind's margin (wider()); at least
      MIN_SHARE_PERCENT, RAM at most the kind's ram_cap (capped()); None for a kind not learned yet.
    """
    if kind not in kinds or kinds[kind]["ram_share"] is None:
        return None
    mine = own(signatures, kind, aliases)
    if mine is None:
        sources = [kinds[kind], *wider(signatures, aliases, kind)]
    else:
        sources = [mine] if kinds[kind]["light"] else [mine, booked_before(kind, aliases, signatures, kinds)]
    return capped(kinds[kind], largest(sources))


def booked_before(kind: str, aliases: tuple[str, ...], signatures: dict[tuple[str, str], dict],
                  kinds: dict[str, dict]) -> dict:
    """Returns:
        The share a queue before the per-kind learning booked the job on:
        its last alias over every kind once learned (wider()), else its kind's.
    """
    pooled = wider(signatures, aliases[-1:], kind)
    return pooled[0] if pooled else kinds[kind]


def ceiling(kind: str, aliases: tuple[str, ...], signatures: dict[tuple[str, str], dict],
            kinds: dict[str, dict]) -> dict[str, float] | None:
    """Returns:
        The largest of every share footprint() can pick for the job: its
        signature under kind once learned, its kind's, each alias's over every
        kind at its kind's and at its pooled margin (what an older queue
        booked), holding booked_before(); RAM at most the kind's ram_cap
        (capped()); None while the kind is not learned yet.
    """
    if kind not in kinds or kinds[kind]["ram_share"] is None:
        return None
    pools = [*wider(signatures, aliases, kind), *wider(signatures, aliases, ANY_KIND), *filter(None, [own(signatures, kind, aliases)])]
    return capped(kinds[kind], largest([kinds[kind], *pools]))


def largest(sources: list[dict]) -> dict[str, float]:
    """Returns:
        {ram, cpu}: the largest share of sources, each times its margin
        (1.0 for a kind's stats), the CPU margin at most CPU_MARGIN, at
        least MIN_SHARE_PERCENT.
    """
    return {
        resource: max(MIN_SHARE_PERCENT, *(s[f"{resource}_share"] * booked_margin(resource, s) for s in sources))
        for resource in RESOURCES
    }


def booked_margin(resource: str, stats: dict) -> float:
    """Returns:
        The margin stats learned for resource, for CPU at most CPU_MARGIN,
        since a CPU share booked too small only slows jobs while RAM booked
        too small risks the host (decision 334/9, card d79bb07f).
    """
    found = margin_of(stats, MARGINS[resource])
    return min(found, CPU_MARGIN) if resource == "cpu" else found


def capped(stats: dict, shares: dict[str, float]) -> dict[str, float]:
    """Returns:
        shares with RAM lowered to the ram_cap of the kind stats, learn()'s
        RAM_CAP value; unchanged without one.
    """
    cap = stats.get("ram_cap")
    return shares if cap is None else {**shares, "ram": min(shares["ram"], cap)}


def learned_value(signatures: dict[tuple[str, str], dict], kind: str, aliases: tuple[str, ...],
                  field: str) -> float | None:
    """Returns:
        field of the signature under kind once MIN_RUNS rows exist there,
        else the largest field of the aliases over every kind, else None.
    """
    mine = own(signatures, kind, aliases)
    return mine[field] if mine is not None else max((s[field] for s in wider(signatures, aliases, kind)), default=None)


def seed_ram(kinds: dict[str, dict]) -> float:
    """Returns:
        The RAM share assumed for a kind not learned yet: the largest of the
        learned kinds' p90 RAM shares, 0 while none is learned.
    """
    return max((stats["ram_share"] for stats in kinds.values() if stats["ram_share"] is not None), default=0.0)


def need_gb(signatures: dict[tuple[str, str], dict], kinds: dict[str, dict], kind: str,
            aliases: tuple[str, ...]) -> int | None:
    """Returns:
        The disk need learned_value() finds; for a kind not light at least
        that of the last alias over every kind, as a queue before the
        per-kind learning booked; without either, the need of the command's
        tool pooled over every repository (tool_of()), so a unit run in a
        repository without history books its tool's few GB, not the seed;
        None while nothing is learned (holder.hold_need() goes on).
    """
    learned = learned_value(signatures, kind, aliases, "need_gb")
    pooled = [] if kind in kinds and kinds[kind]["light"] else wider(signatures, aliases[-1:], kind)
    if pooled:
        return max(learned, pooled[0]["need_gb"]) if learned is not None else pooled[0]["need_gb"]
    if learned is not None:
        return learned
    tool = tool_of(aliases[0]) if aliases else None
    found = wider(signatures, (tool,), kind) if tool else []
    return found[0]["need_gb"] if found else None


def slot_limits(kinds: dict[str, dict], caps: dict[str, int], names: Iterable[str]) -> dict[str, tuple[int, str]]:
    """Report the slot limit history fits for every kind; queue.py admits by
    its utilization band, and only the config caps bind there.

    Args:
      kinds: the kind map of learn().
      caps: the config's optional slot_limits {kind: N}; a cap only lowers.
      names: kinds to decide besides those of kinds and caps.

    Returns:
      {kind: (limit, source)}, sorted by kind: the learned limit (source
      `learned`), else SEED_LIMIT (`seed`), lowered to a smaller cap
      (`capped by config`).
    """
    limits = {}
    for kind in sorted({*names, *kinds, *caps}):
        limit, source = SEED_LIMIT, "seed"
        if kind in kinds and kinds[kind]["limit"] is not None:
            limit, source = kinds[kind]["limit"], "learned"
        if kind in caps and caps[kind] < limit:
            limit, source = caps[kind], "capped by config"
        limits[kind] = (limit, source)
    return limits


def eta(signatures: dict[tuple[str, str], dict], running: list[tuple[tuple[str, tuple[str, ...]], float]],
        ahead: list[tuple[str, tuple[str, ...]]], now: float) -> float | None:
    """Estimate the minutes until a waiting job starts, or until a running one ends.

    Args:
      signatures: the signature map of learn(); its median minutes
        (learned_value()) drive the estimate.
      running: ((kind, aliases), grant epoch seconds) of the running jobs
        counted.
      ahead: (kind, aliases) of the waiting jobs before it.
      now: epoch seconds.

    Returns:
      The remaining median minutes of running plus the median minutes of
      ahead, as if run one after another; None when one has no median yet.
    """
    return eta_by(lambda key: learned_value(signatures, key[0], key[1], "minutes"), running, ahead, now)


def eta_by(minutes_of: Callable[[tuple[str, tuple[str, ...]]], float | None],
           running: list[tuple[tuple[str, tuple[str, ...]], float]], ahead: list[tuple[str, tuple[str, ...]]], now: float) -> float | None:
    """Args:
        minutes_of: the expected minutes of a (kind, aliases) key, or None.
        running: as in eta().
        ahead: as in eta().
        now: epoch seconds.

    Returns:
        The remaining minutes of running plus the minutes of ahead, as if
        run one after another; None when one has no minutes.
    """
    parts = [(minutes_of(name), (now - granted) / 60) for name, granted in running]
    parts += [(minutes_of(name), 0.0) for name in ahead]
    if any(minutes is None for minutes, _ in parts):
        return None
    return sum(max(0.0, minutes - elapsed) for minutes, elapsed in parts)


def durations(rows: list[dict], now: float) -> dict:
    """
    Args:
      rows: history rows, as read() returns them; HUNG rows and rows that
        ended more than WINDOW_SECONDS earlier are left out, as in learn().
      now: epoch seconds.

    Returns:
      {"own": {(kind, signature): [minutes]}, "kind": {kind: [minutes]},
      "all": [minutes]} over the rows kept.
    """
    kept = [r for r in rows if HUNG not in r and now - r["end"] <= WINDOW_SECONDS]
    return {
        ETA_OWN: {key: [r["minutes"] for r in group] for key, group in grouped(kept, SIGNATURE_KEY).items()},
        ETA_KIND: {kind: [r["minutes"] for r in group] for kind, group in grouped(kept, KIND_KEY).items()},
        ETA_ALL: [r["minutes"] for r in kept],
    }


def expected(found: dict, kind: str, aliases: tuple[str, ...]) -> tuple[float | None, str | None]:
    """
    Args:
      found: durations().
      kind: the job's kind.
      aliases: its signature and the older namings of the same command.

    Returns:
      (median minutes, source): the median of its own command's runs under
      kind, ETA_OWN from MIN_RUNS runs and ETA_FEW below; else the median
      of its kind (ETA_KIND); else the median of every finished job
      (ETA_ALL); (None, None) without any run.
    """
    own = [minutes for name in aliases for minutes in found[ETA_OWN].get((kind, name), [])]
    if own:
        return median(own), ETA_OWN if len(own) >= MIN_RUNS else ETA_FEW
    if found[ETA_KIND].get(kind):
        return median(found[ETA_KIND][kind]), ETA_KIND
    if found[ETA_ALL]:
        return median(found[ETA_ALL]), ETA_ALL
    return None, None
