"""The self-tuning admission target of kvb-org-queue (requirement 083): additive increase, multiplicative decrease.

queue.py keeps the state in <root>/NAME, next to the kvb-org-organize limits
file: {ram, cpu: the target in percent, psi: the PSI some avg10 at the last
step or None, stepped: that step's epoch seconds, samples: [[epoch seconds,
CPU busy, RAM used], ...] of the last WINDOW_SECONDS}. Pure functions.
STEP and WINDOW_SECONDS are the 2 points and 10 minutes requirement 083
fixes; PSI_CALM is the calm bound while no limits file names psi lower:
below 1 % some avg10 no task waits on memory long enough to slow a job.
"""

from __future__ import annotations

import math
from typing import NamedTuple

NAME = "limits-target.json"
RESOURCES = ("ram", "cpu")
STEP = 2
WINDOW_SECONDS = 600
PSI_CALM = 1.0


class Pace(NamedTuple):
    """Args:
        psi_calm: the PSI some avg10 below which memory counts as calm (the
            limits file's psi lower, else PSI_CALM).
        now: epoch seconds.
        every: seconds from one step to the next; a pass sooner only adds
            its sample.
    """

    psi_calm: float
    now: float
    every: float


def number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def target(state: dict, band: dict[str, dict[str, float]]) -> dict[str, float]:
    """Args:
        state: the stored state, {} for none.
        band: {low, high} per resource: the lower and the upper limit.

    Returns:
        {ram, cpu}: the stored target kept between low and high, high where
        none is stored, so a fresh queue admits up to the upper limit until
        the host shows pressure.
    """
    return {r: min(band["high"][r], max(band["low"][r], state[r])) if number(state.get(r)) else band["high"][r] for r in RESOURCES}


def raised(state: dict, band: dict[str, dict[str, float]]) -> dict:
    """Args:
        state: the stored state, {} for none.
        band: {low, high} per resource.

    Returns:
        state with each target() one STEP higher, at most high: the step of
        a run that used less than its grant booked (requirement 267); the
        samples and the last step's time stay, so the next pass decides
        anew on the load.
    """
    aim = target(state, band)
    return {**state, **{r: min(band["high"][r], aim[r] + STEP) for r in RESOURCES}}


def kept(samples: object, now: float) -> list[list[float]]:
    rows = samples if isinstance(samples, list) else []
    return [
        row for row in rows
        if isinstance(row, list) and len(row) == 3 and all(number(v) for v in row) and 0 <= now - row[0] <= WINDOW_SECONDS
    ]


def average(samples: list[list[float]]) -> dict[str, float]:
    return {"cpu": sum(row[1] for row in samples) / len(samples), "ram": sum(row[2] for row in samples) / len(samples)}


def memory_signals(pressure: dict[str, float | None], before: object, psi_calm: float) -> tuple[bool, bool]:
    """Args:
        pressure: the watch memory sample, as stepped() takes it.
        before: the PSI some avg10 at the last step, None without one.
        psi_calm: Pace.psi_calm.

    Returns:
        (whether PSI is calm; whether memory strains: PSI at or above
        psi_calm and above before, or without one, or swap goes out).
    """
    psi = pressure.get("psi_some")
    calm = psi is None or psi < psi_calm
    rising = not calm and (not number(before) or psi > before)
    swapping = (pressure.get("swap_out_mb_min") or 0) > 0
    return calm, rising or swapping


def stepped(state: dict, band: dict[str, dict[str, float]], load: dict[str, float], pressure: dict[str, float | None],
            *pace: float) -> dict:
    """Args:
        state: the stored state, {} for none.
        band: {low, high} per resource: the lower and the upper limit.
        load: {ram, cpu} measured now, in percent.
        pressure: the watch memory sample: psi_some (PSI some avg10, None
            without PSI) and swap_out_mb_min (None without a rate).
        pace: the fields of Pace in order: psi_calm, now, every.

    Returns:
        The new state: this sample added, those older than WINDOW_SECONDS
        dropped. Once every seconds passed since the last step, per
        resource the target falls at once to the middle of low and itself
        when the load now passes high, for RAM also when PSI rises (at or
        above psi_calm and above the last step's, or without one) or swap
        goes out; else it rises by STEP, at most to high, for RAM while the
        WINDOW_SECONDS average lies below low and PSI is calm, for CPU while
        that average lies below high: memory signals never move the CPU
        target (decision 334/8, card b34e2f70).
    """
    psi_calm, now, every = Pace(*pace)
    samples = [*kept(state.get("samples"), now), [now, load["cpu"], load["ram"]]]
    aim = target(state, band)
    last = state.get("stepped")
    if number(last) and 0 <= now - last < every:
        return {**state, **aim, "samples": samples}
    calm, strained = memory_signals(pressure, state.get("psi"), psi_calm)
    mean = average(samples)
    falls = {"ram": strained, "cpu": False}
    rises = {"ram": calm and mean["ram"] < band["low"]["ram"], "cpu": mean["cpu"] < band["high"]["cpu"]}
    for r in RESOURCES:
        low, high = band["low"][r], band["high"][r]
        if load[r] > high or falls[r]:
            aim[r] = (low + aim[r]) / 2
        elif rises[r]:
            aim[r] = min(high, aim[r] + STEP)
    return {**state, **aim, "samples": samples, "psi": pressure.get("psi_some"), "stepped": now}
