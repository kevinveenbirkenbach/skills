"""Turn an episode manifest into shots, each cut into segments whose key names their content."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from pathlib import Path

from fields import Refused, count, load, need, number, only, positive, text

KEY_VERSION = 1
SEGMENT_SECONDS = 60
HOLD_SECONDS = 2
EPISODE = ("episode", "station", "render", "baking", "shots", "cues", "chapters", "interactions")
RENDER = ("renderer", "width", "height", "fps", "settings")
SHOT = ("id", "class", "inputs", "camera", "lighting", "animation", "seed", "first", "last", "priority", "fallback", "loop_tolerance", "move")


@dataclass(frozen=True)
class Segment:
    key: str
    shot: str
    index: int
    first: int
    last: int

    @property
    def frames(self) -> int:
        return self.last - self.first + 1


@dataclass(frozen=True)
class Shot:
    name: str
    group: str
    priority: float
    fallback: str | None
    loop_tolerance: float | None
    inputs: dict[str, dict[str, str]]
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class Manifest:
    episode: str
    minutes: float
    station: str
    render: dict
    shots: dict[str, Shot]
    shown: tuple[str, ...]
    baking: tuple[str, ...]
    baking_hours: float | None


@cache
def digest(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as error:
        raise Refused(f"{path}: {error.strerror}") from error


def plain(value):
    """Returns:
        The value with 1.0 written as 1, so equal numbers give equal keys.
    """
    if isinstance(value, dict):
        return {name: plain(entry) for name, entry in value.items()}
    if isinstance(value, list):
        return [plain(entry) for entry in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def key(content: dict) -> str:
    try:
        written = json.dumps(plain(content), sort_keys=True, separators=(",", ":"), allow_nan=False)
    except ValueError as error:
        raise Refused(f"a render parameter is not a finite number: {error}") from error
    return hashlib.sha256(written.encode("utf-8")).hexdigest()


def rendering(source: dict) -> dict:
    found = need(source, "render", dict, "manifest")
    only(found, RENDER, "render")
    text(found, "renderer", "render")
    need(found, "settings", dict, "render")
    for name in ("width", "height", "fps"):
        count(found, name, "render")
    return found


def cut(name: str, content: dict, fps: int, span: tuple[int, int]) -> tuple[Segment, ...]:
    """Args:
        content: everything that decides how a picture looks.
        span: first and last frame, both counted from 1.

    Returns:
        The segments on a grid that starts at frame 1, so two shots that
        share a stretch share its keys.
    """
    size = fps * SEGMENT_SECONDS
    first, last = span
    found = []
    for index in range((first - 1) // size, (last - 1) // size + 1):
        start, end = max(first, index * size + 1), min(last, (index + 1) * size)
        found.append(Segment(key({**content, "first": start, "last": end}), name, index, start, end))
    return tuple(found)


def returns_to_start(source: dict, fps: int, where: str) -> None:
    """Refuse a board move that does not hold a readable detail and come back."""
    poses = need(need(source, "camera", dict, where), "poses", list, where)
    frames = [count(entry, "frame", where) for entry in poses]
    views = [need(entry, "pose", dict, where) for entry in poses]
    if len(poses) < 4 or frames != sorted(set(frames)) or (frames[0], frames[-1]) != (source["first"], source["last"]):
        raise Refused(f"{where}: a board move needs four or more poses in order, from its first to its last frame")
    if plain(views[0]) != plain(views[-1]):
        raise Refused(f"{where}: a board move ends at the pose where it began")
    if longest_hold(frames, [plain(view) for view in views]) < HOLD_SECONDS * fps:
        raise Refused(f"{where}: a board move holds the detail for {HOLD_SECONDS} seconds or more")


def longest_hold(frames: list[int], views: list[dict]) -> int:
    """Returns:
        The most frames the camera rests anywhere but at its first pose.
    """
    held = [0]
    for (start, one), (end, two) in pairwise(zip(frames, views, strict=True)):
        if one == two and one != views[0]:
            held.append(end - start)
    return max(held)


def movement(source: dict, fps: int, segments: tuple[Segment, ...], where: str) -> None:
    """Refuse a move or a loop that breaks its own rule."""
    if "move" in source:
        if source["move"] != "board":
            raise Refused(f"{where}: 'move' can only be board")
        returns_to_start(source, fps, where)
    if "loop_tolerance" in source and len(segments) > 1:
        raise Refused(f"{where}: a loop lies inside one segment of {SEGMENT_SECONDS} seconds")


def shot(source: dict, render: dict, folder: Path) -> Shot:
    name = text(source, "id", "shot")
    where = f"shot {name}"
    only(source, SHOT, where)
    first, last = count(source, "first", where), count(source, "last", where)
    if last < first:
        raise Refused(f"{where}: 'last' lies before 'first'")
    paths = need(source, "inputs", dict, where)
    if not paths:
        raise Refused(f"{where}: 'inputs' names no file")
    inputs = {role: {"path": text(paths, role, where), "sha256": digest(folder / text(paths, role, where))} for role in sorted(paths)}
    content = {
        "version": KEY_VERSION,
        "render": render,
        "inputs": {role: entry["sha256"] for role, entry in inputs.items()},
        "seed": need(source, "seed", int, where),
        **{part: need(source, part, dict, where) for part in ("camera", "lighting", "animation")},
    }
    segments = cut(name, content, render["fps"], (first, last))
    movement(source, render["fps"], segments, where)
    return Shot(
        name=name,
        group=text(source, "class", where),
        priority=number(source, "priority", where),
        fallback=text(source, "fallback", where) if "fallback" in source else None,
        loop_tolerance=number(source, "loop_tolerance", where) if "loop_tolerance" in source else None,
        inputs=inputs,
        segments=segments,
    )


def all_shots(source: dict, render: dict, folder: Path) -> dict[str, Shot]:
    found: dict[str, Shot] = {}
    for entry in need(source, "shots", list, "manifest"):
        one = shot(entry, render, folder)
        if one.name in found:
            raise Refused(f"shot {one.name}: the id is used twice")
        found[one.name] = one
    for one in found.values():
        if one.fallback is not None and (one.fallback == one.name or one.fallback not in found):
            raise Refused(f"shot {one.name}: fallback {one.fallback} is no other shot")
    return found


def overlays_stay_local(cue: dict, folder: Path, sent: set[str], where: str) -> None:
    for overlay in need(cue, "overlays", list, where):
        private = need(overlay, "private", bool, where)
        if digest(folder / text(overlay, "file", where)) in sent and private:
            raise Refused(f"{where}: a private overlay is also an input for the station")


def shown(source: dict, shots: dict[str, Shot], folder: Path, seconds: float) -> tuple[str, ...]:
    """Returns:
        The shots the cues show, each once, after checking times and overlays.
    """
    sent = {entry["sha256"] for one in shots.values() for entry in one.inputs.values()}
    names, before = [], 0.0
    for place, cue in enumerate(need(source, "cues", list, "manifest"), 1):
        where = f"cue {place}"
        start, end, name = number(cue, "start", where), positive(cue, "end", where), text(cue, "shot", where)
        if name not in shots:
            raise Refused(f"{where}: no shot {name}")
        if not before <= start < end <= seconds:
            raise Refused(f"{where}: its time overlaps the cue before it or leaves the episode")
        overlays_stay_local(cue, folder, sent, where)
        names.append(name)
        before = end
    return tuple(dict.fromkeys(names))


def baked(source: dict, shots: dict[str, Shot]) -> tuple[tuple[str, ...], float | None]:
    """Returns:
        The shots of the one-time studio baking and its own limit in hours.
    """
    if "baking" not in source:
        return (), None
    found = need(source, "baking", dict, "manifest")
    only(found, ("limit_hours", "shots"), "baking")
    names = tuple(need(found, "shots", list, "baking"))
    unknown = [str(name) for name in names if name not in shots]
    if unknown:
        raise Refused(f"baking: no shot {', '.join(unknown)}")
    return names, positive(found, "limit_hours", "baking")


def read(path: Path) -> tuple[Manifest, dict]:
    """Returns:
        The checked manifest and its raw JSON object.
    """
    source = load(path)
    only(source, EPISODE, "manifest")
    episode = need(source, "episode", dict, "manifest")
    render = rendering(source)
    shots = all_shots(source, render, path.parent)
    minutes = positive(episode, "minutes", "episode")
    names, hours = baked(source, shots)
    return Manifest(
        episode=text(episode, "name", "episode"),
        minutes=minutes,
        station=text(source, "station", "manifest"),
        render=render,
        shots=shots,
        shown=shown(source, shots, path.parent, minutes * 60),
        baking=names,
        baking_hours=hours,
    ), source
