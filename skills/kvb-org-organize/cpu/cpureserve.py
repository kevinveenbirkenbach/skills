#!/usr/bin/env python3
"""Keep a share of the processor free by moving the quota of the agents.

Args:
    run: every PAUSE seconds give the agents what the rest of the machine
        leaves below the cpu level "upper" of the limits file (Controls of the
        hub); kvb-cpu-reserve.service runs it.
    show: measure once for PAUSE seconds and print what run would set; changes
        nothing.
    lift: take every quota back; the service does so when it ends.

    The agents are the scope of the editor, where their sessions and all their
    commands run, and agents.slice of claude-scope. A new scope, as after a
    restart of the editor, gets its quota in the next round. Containers belong
    to neither: they count as the rest, and the queue holds them. The agents
    always keep FLOOR of the cores, so a busy machine slows them and never
    stops them.

Exit codes:
    0 done, 1 a quota could not be set or taken back, 2 usage error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import councilroot
import limits
import watch

PAUSE = 10
FLOOR = 0.25
CHANGE = 0.5
WITHOUT_FILE = 90.0
STAT = Path("/proc/stat")
USER = Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service")
PLACES = ("app.slice/app-*code*oss*.scope", "agents.slice")


class Reading(NamedTuple):
    """Args:
        at: monotonic seconds.
        busy: the core seconds of the whole machine that were not idle.
        agents: the core seconds of each group of agents by its unit.
    """

    at: float
    busy: float
    agents: dict[str, float]


def reading(stat: Path, user: Path) -> Reading:
    fields = [int(field) for field in stat.read_text(encoding="utf-8").split("\n", 1)[0].split()[1:9]]
    agents = {}
    for place in PLACES:
        for folder in user.glob(place):
            try:
                agents[folder.name] = int((folder / "cpu.stat").read_text(encoding="utf-8").split()[1]) / 1e6
            except OSError:
                continue
    return Reading(time.monotonic(), (sum(fields) - fields[3] - fields[4]) / os.sysconf("SC_CLK_TCK"), agents)


def upper(root: Path) -> tuple[float, str | None]:
    """Returns:
        The percent of the machine that may be busy: the cpu level "upper" in
        force, WITHOUT_FILE while no limits file is valid; and why the file
        was refused, None when it was not.
    """
    totals = watch.limit_totals(watch.load_config() or {})
    held, why = limits.read(root, totals, False)
    return (WITHOUT_FILE if held is None else limits.resolved(held, totals)["cpu"]["upper"]), why


def spent(before: Reading, after: Reading) -> dict[str, float]:
    """Returns:
        The cores each group of agents used between the readings, 0 for a
        group the first one does not know.
    """
    passed = after.at - before.at
    return {unit: max(0.0, now - before.agents[unit]) / passed if unit in before.agents else 0.0 for unit, now in after.agents.items()}


def shares(before: Reading, after: Reading, cores: int, percent: float) -> dict[str, float]:
    """Returns:
        The cores each group of agents may use from now on: percent of the
        machine less what the rest used, at least FLOOR of the cores. A group
        gets what the other groups leave of it and never less than an equal
        part, so one that was idle can start at once; the others give way in
        the next round.
    """
    used = spent(before, after)
    rest = max(0.0, (after.busy - before.busy) / (after.at - before.at) - sum(used.values()))
    allowed = max(cores * percent / 100 - rest, cores * FLOOR)
    return {unit: max(allowed / len(used), allowed - sum(used.values()) + one) for unit, one in used.items()}


def quota(unit: str, cores: float | None) -> bool:
    """Args:
        cores: how many the unit may use, None for as many as it wants.
    """
    value = "" if cores is None else f"{cores * 100:.0f}%"
    argv = ["systemctl", "--user", "set-property", "--runtime", unit, f"CPUQuota={value}"]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    if done.returncode:
        print(f"cpureserve: {unit}: {done.stderr.strip()}", file=sys.stderr)
    return done.returncode == 0


def turned(standing: dict[str, float], wanted: dict[str, float]) -> dict[str, float]:
    """Args:
        standing: the quotas set so far.
        wanted: shares() of this round.

    Returns:
        The quotas that stand now; one that grows by less than CHANGE cores
        stays as it is, a smaller one always holds, and a unit that ended is
        forgotten.
    """
    now = {unit: cores for unit, cores in standing.items() if unit in wanted}
    for unit, cores in wanted.items():
        if (unit not in now or not now[unit] <= cores < now[unit] + CHANGE) and quota(unit, cores):
            now[unit] = cores
    return now


def run() -> int:
    standing, said, before = {}, None, reading(STAT, USER)
    while True:
        time.sleep(PAUSE)
        after, (percent, why) = reading(STAT, USER), upper(councilroot.root())
        if why != said:
            print(f"cpureserve: {'the limits file is valid again' if why is None else why}", file=sys.stderr, flush=True)
        standing, said, before = turned(standing, shares(before, after, os.cpu_count(), percent)), why, after


def show() -> int:
    (percent, _), before = upper(councilroot.root()), reading(STAT, USER)
    time.sleep(PAUSE)
    after, cores = reading(STAT, USER), os.cpu_count()
    used = spent(before, after)
    print(f"machine: {(after.busy - before.busy) / (after.at - before.at):.1f} of {cores} cores busy, at most {cores * percent / 100:.1f} wanted")
    for unit, allowed in shares(before, after, cores, percent).items():
        print(f"{unit}: uses {used[unit]:.1f} cores, would get {allowed:.1f}")
    return 0


def lift() -> int:
    return 1 if False in [quota(unit, None) for unit in reading(STAT, USER).agents] else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Keep a share of the processor free by moving the quota of the agents.")
    parser.add_argument("command", choices=("run", "show", "lift"))
    return {"run": run, "show": show, "lift": lift}[parser.parse_args(argv).command]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
