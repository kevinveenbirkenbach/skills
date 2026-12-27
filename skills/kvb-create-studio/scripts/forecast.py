"""Forecast station time from measured rates and decide: render, flatten, stop or measure first."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from fields import Refused, count, load, need, number, positive, text
from shots import Manifest, Segment, Shot, plain
from store import HIT, MISSING

LIMIT_HOURS = 6
LIMIT_MINUTES = 45
RESERVE = 1.2
SAMPLE_FRAMES = 48
HOUR = 3600
REGULAR, BAKING = "regular", "baking"
OK, FAILED, SAMPLE = "ok", "failed", "sample"
RENDER, FLATTEN, STOP, UNMEASURED = "render", "flatten", "stop", "unmeasured"


@dataclass(frozen=True)
class Rate:
    per_frame: float
    per_segment: float


def rates(path: Path, manifest: Manifest) -> dict[str, Rate]:
    """Returns:
        Per shot class the slowest measured rate of samples made on the same
        station, renderer, size and settings, failed attempts included.
    """
    found: dict[str, Rate] = {}
    for place, sample in enumerate(need(load(path), "samples", list, "rates"), 1):
        where = f"sample {place}"
        group = text(sample, "class", where)
        frames, segments = count(sample, "frames", where), count(sample, "segments", where)
        spent = positive(sample, "render_seconds", where) + number(sample, "failed_seconds", where)
        overhead = number(sample, "overhead_seconds", where)
        same = text(sample, "station", where) == manifest.station and plain(need(sample, "render", dict, where)) == plain(manifest.render)
        if not same or frames < SAMPLE_FRAMES:
            continue
        rate = Rate(spent / frames, overhead / segments)
        if group in found:
            rate = Rate(max(rate.per_frame, found[group].per_frame), max(rate.per_segment, found[group].per_segment))
        found[group] = rate
    return found


def ledger(path: Path) -> list[dict]:
    """Returns:
        Every attempt on the station, one JSON object per line.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise Refused(f"{path}: {error.strerror}; create an empty ledger only when the station has done nothing yet") from error
    found = []
    for place, line in enumerate(lines, 1):
        where = f"ledger line {place}"
        try:
            entry = json.loads(line)
        except ValueError as error:
            raise Refused(f"{where}: {error}") from error
        number(entry, "seconds", where)
        count(entry, "segment", where)
        for name in ("episode", "shot"):
            text(entry, name, where)
        if text(entry, "kind", where) not in (REGULAR, BAKING) or text(entry, "result", where) not in (OK, FAILED, SAMPLE):
            raise Refused(f"{where}: unknown kind or result")
        found.append(entry)
    return found


def kind(manifest: Manifest, segment: Segment, attempts: list[dict]) -> str:
    """Returns:
        "baking" only for a listed shot whose segment was never finished
        before; a second bake counts against the episode.
    """
    done = any(entry["result"] == OK and (entry["shot"], entry["segment"]) == (segment.shot, segment.index + 1) for entry in attempts)
    return BAKING if segment.shot in manifest.baking and not done else REGULAR


class Planner:
    def __init__(self, manifest: Manifest, measured: dict[str, Rate], attempts: list[dict], states: dict[str, str]):
        self.manifest, self.measured, self.attempts, self.states = manifest, measured, attempts, states
        self.limit = LIMIT_HOURS * HOUR * min(1, manifest.minutes / LIMIT_MINUTES)
        self.spent = math.fsum(entry["seconds"] for entry in attempts if entry["kind"] == REGULAR and entry["episode"] == manifest.episode)
        self.baking_spent = math.fsum(entry["seconds"] for entry in attempts if entry["kind"] == BAKING)

    def missing(self, names: Iterable[str]) -> dict[str, dict[str, Segment]]:
        """Returns:
            Per kind the segments to render, each content key once.
        """
        found: dict[str, dict[str, Segment]] = {BAKING: {}, REGULAR: {}}
        wanted = [segment for name in names for segment in self.manifest.shots[name].segments if self.states[segment.key] != HIT]
        for segment in wanted:
            if kind(self.manifest, segment, self.attempts) == BAKING:
                found[BAKING][segment.key] = segment
        for segment in wanted:
            if segment.key not in found[BAKING]:
                found[REGULAR][segment.key] = segment
        return found

    def seconds(self, segments: Iterable[Segment]) -> float:
        total = []
        for segment in segments:
            rate = self.measured[self.manifest.shots[segment.shot].group]
            total.append(segment.frames * rate.per_frame + rate.per_segment)
        return math.fsum(total) * RESERVE

    def fits(self, names: Iterable[str]) -> bool:
        pending = self.missing(names)[REGULAR]
        return not pending or self.spent + self.seconds(pending.values()) <= self.limit

    def ready(self, shot: Shot) -> bool:
        return shot.fallback is not None and all(self.states[part.key] == HIT for part in self.manifest.shots[shot.fallback].segments)

    def flattened(self, names: list[str]) -> tuple[list[str], dict[str, str]]:
        """Returns:
            The shots that stay and the swaps to verified fallbacks, taken
            from the lowest priority up until the rest fits.
        """
        shots = [self.manifest.shots[name] for name in names if name not in self.manifest.baking]
        open_shots = [shot for shot in shots if self.missing([shot.name])[REGULAR] and self.ready(shot)]
        swaps: dict[str, str] = {}
        for shot in sorted(open_shots, key=lambda one: (one.priority, -sum(part.frames for part in one.segments), one.name)):
            if self.fits(name for name in names if name not in swaps):
                break
            swaps[shot.name] = shot.fallback
        return [name for name in names if name not in swaps], swaps

    def left(self, kept: str) -> float:
        if kept == BAKING:
            return max(0, self.baking_limit() - self.baking_spent)
        return max(0, self.limit - self.spent)

    def unmeasured(self, names: Iterable[str]) -> list[dict]:
        """Returns:
            One bounded sample per shot class without a rate.
        """
        found: dict[str, dict] = {}
        for kept, parts in self.missing(names).items():
            for part in parts.values():
                group = self.manifest.shots[part.shot].group
                if group not in self.measured and group not in found:
                    found[group] = {
                        "class": group, "shot": part.shot, "segment": part.key, "kind": kept,
                        "frames": SAMPLE_FRAMES, "worker_stop_after": self.left(kept),
                    }
        return [found[group] for group in sorted(found)]

    def order(self, segments: Iterable[Segment]) -> list[dict]:
        return [
            {"key": part.key, "shot": part.shot, "first": part.first, "last": part.last, "inputs": self.manifest.shots[part.shot].inputs}
            for part in segments
        ]

    def report(self, names: list[str], decision: str, swaps: dict[str, str]) -> dict:
        pending = self.missing(names)
        sent = decision in (RENDER, FLATTEN)
        used = {part.key for name in names for part in self.manifest.shots[name].segments}
        return {
            "decision": decision,
            "swaps": swaps,
            "render": {kept: self.order(parts.values()) if sent else [] for kept, parts in pending.items()},
            "reused_segments": sum(self.states[one] == HIT for one in used),
            "damaged_segments": sorted(one for one in used if self.states[one] not in (HIT, MISSING)),
            "regular_seconds": {
                "limit": self.limit,
                "spent": self.spent,
                "forecast_with_reserve": self.seconds(pending[REGULAR].values()),
                "worker_stop_after": self.left(REGULAR),
            },
            "baking_seconds": {
                "limit": self.baking_limit(),
                "spent": self.baking_spent,
                "forecast_with_reserve": self.seconds(pending[BAKING].values()),
                "worker_stop_after": self.left(BAKING),
            },
        }

    def baking_limit(self) -> float:
        return 0 if self.manifest.baking_hours is None else self.manifest.baking_hours * HOUR

    def decide(self) -> dict:
        names = list(dict.fromkeys([*self.manifest.baking, *self.manifest.shown]))
        samples = self.unmeasured(names)
        if samples:
            decision = UNMEASURED if all(one["worker_stop_after"] > 0 for one in samples) else STOP
            return {"decision": decision, "station": self.manifest.station, "samples": samples if decision == UNMEASURED else []}
        baking = self.missing(names)[BAKING]
        if baking and self.baking_spent + self.seconds(baking.values()) > self.baking_limit():
            return self.report(names, STOP, {})
        if self.fits(names):
            return self.report(names, RENDER, {})
        kept, swaps = self.flattened(names)
        return self.report(kept, FLATTEN, swaps) if self.fits(kept) else self.report(names, STOP, {})
