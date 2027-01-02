from __future__ import annotations

import datetime
import itertools
import json
import os
import stat
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import BinaryIO, NamedTuple

ASKING = frozenset({"AskUserQuestion", "ExitPlanMode"})
WORKING = frozenset({"Agent", "Task", "Workflow"})
FOREGROUND = 600.0
EARLIER = 86400.0
NEAR = 1 << 16
HEAD = 100
NORM = 1
NOTHING = {"at": 0.0, "until": "", "rows": []}


class Span(NamedTuple):
    """Args:
        days: how many days a report holds, today the last.
        now: the time in epoch seconds.
    """

    days: int
    now: float


class Priced(NamedTuple):
    """Args:
        spend: the module spend.py.
        table: its price table.
    """

    spend: ModuleType
    table: dict


@dataclass
class Day:
    """Args:
        tokens: the billed tokens per kind of spend.KINDS.
        cost: the cost of the priced steps in USD.
        steps: the answers of the model.
        unpriced: the steps of a model without a price.
        pauses: the compactions that ended on that day.
        paused: the seconds they took.
        failures: the tool calls that ended with an error and the answers
            the API refused.
        stood: the spans (start, end) a tool call stood still.
        model: the model of the last step.
        effort: the effort of the last step, "" where the record names none.
        size: the tokens the last step read.
    """

    tokens: dict[str, float]
    cost: float = 0.0
    steps: int = 0
    unpriced: int = 0
    pauses: int = 0
    paused: float = 0.0
    failures: int = 0
    stood: list[tuple[float, float]] = field(default_factory=list)
    model: str = ""
    effort: str = ""
    size: int = 0


@dataclass
class Told:
    """Args:
        folder: the folder the session started in, "" without one.
        days: per day what it did.
    """

    folder: str = ""
    days: dict[str, Day] = field(default_factory=dict)


def moment(entry: dict) -> float | None:
    """Returns:
        The time of a transcript line in epoch seconds, None without one
        and for one no day in UTC holds.
    """
    stamp = entry.get("timestamp")
    if not isinstance(stamp, str):
        return None
    try:
        at = datetime.datetime.fromisoformat(stamp).astimezone(datetime.UTC).timestamp()
        return at if day_of(at) else None
    except (ValueError, OverflowError):
        return None


def timed(handle: BinaryIO, middle: int, end: int, longest: int) -> tuple[int, float | None]:
    """Returns:
        (offset, time) of the first line with a time that starts between
        middle and end, (middle, None) without one.
    """
    handle.seek(middle)
    handle.readline(longest)
    while (offset := handle.tell()) < end:
        try:
            entry = json.loads(handle.readline(longest).decode("utf-8", "ignore"))
        except (ValueError, RecursionError):
            continue
        at = moment(entry) if isinstance(entry, dict) else None
        if at is not None:
            return offset, at
    return middle, None


def begun(path: Path, start: float, longest: int) -> int:
    """Args:
        start: a time in epoch seconds.
        longest: the most bytes of a line to read at once.

    Returns:
        The offset of a line of a transcript before which every line is older
        than start, found in a few steps, as a runtime only appends; at most
        NEAR bytes too early.
    """
    with path.open("rb") as handle:
        low, high = 0, handle.seek(0, os.SEEK_END)
        while high - low > NEAR:
            middle = (low + high) // 2
            offset, at = timed(handle, middle, high, longest)
            if at is not None and at < start:
                low = offset
            else:
                high = middle
    return low


def day_of(at: float) -> str:
    return datetime.datetime.fromtimestamp(at, datetime.UTC).date().isoformat()


def still(tool: str, asked: float, answered: float) -> tuple[float, float] | None:
    """Args:
        tool: the name of the tool.
        asked: when it was called.
        answered: when its answer came.

    Returns:
        The span the call stood still: a question to the operator from its
        start, a call that lets another agent work never, any other what lies
        beyond FOREGROUND, the longest a command may run in the foreground.
    """
    start = asked if tool in ASKING else asked + FOREGROUND
    return None if tool in WORKING or answered <= start else (start, answered)


def joined(spans: Iterable[tuple[float, float]]) -> float:
    """Returns:
        The seconds the spans cover, a second two of them share once.
    """
    total, reached = 0.0, float("-inf")
    for start, end in sorted(spans):
        total += max(0.0, end - max(start, reached))
        reached = max(reached, end)
    return total


class Reader:
    def __init__(self, spend: ModuleType, families: dict, first: str) -> None:
        """Args:
            spend: the module spend.py.
            families: the prices per family of models.
            first: the first day that counts.
        """
        self.spend = spend
        self.families = families
        self.first = first
        self.start = datetime.datetime.fromisoformat(f"{first}T00:00:00+00:00").timestamp()
        self.lines: set[str] = set()
        self.answers: set[str] = set()

    def day(self, told: Told, at: float) -> Day | None:
        name = day_of(at)
        return told.days.setdefault(name, Day(dict.fromkeys(self.spend.KINDS, 0.0))) if name >= self.first else None

    def fresh(self, entry: dict) -> bool:
        """Returns:
            Whether no transcript held the line before, as a resumed session
            copies the lines of the one it goes on from.
        """
        key = entry.get("uuid")
        if not isinstance(key, str):
            return True
        if key in self.lines:
            return False
        self.lines.add(key)
        return True

    def step(self, day: Day, entry: dict, message: dict) -> None:
        usage, key = message.get("usage"), message.get("id")
        if not isinstance(usage, dict) or not isinstance(key, str) or key in self.answers:
            return
        self.answers.add(key)
        tokens, model = self.spend.tokens_of(usage), str(message.get("model"))
        prices = self.spend.priced(model, self.families)
        for kind, count in tokens.items():
            day.tokens[kind] += count
        day.steps += 1
        if prices is None:
            day.unpriced += 1
        else:
            day.cost += sum(count * prices[kind] for kind, count in tokens.items()) / self.spend.MILLION
        if not entry.get("isSidechain"):
            day.model = model
            day.effort = entry["effort"] if isinstance(entry.get("effort"), str) else ""
            day.size = sum(self.spend.count(usage, name) for name in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))

    def calls(self, day: Day, message: dict, at: float, waiting: dict[str, tuple[str, float]]) -> None:
        for block in self.spend.blocks(message):
            if block.get("type") == "tool_use":
                waiting[str(block.get("id"))] = (str(block.get("name")), at)
            elif block.get("type") == "tool_result":
                day.failures += block.get("is_error") is True
                tool, asked = waiting.pop(str(block.get("tool_use_id")), ("", at))
                span = still(tool, asked, at)
                day.stood += [span] if span else []

    def folder(self, path: Path) -> str:
        """Returns:
            The folder the first HEAD lines of a transcript name, "" without
            one.
        """
        return next((entry["cwd"] for entry in itertools.islice(self.spend.lines(path, 0), HEAD) if isinstance(entry.get("cwd"), str)), "")

    def read(self, path: Path, told: Told) -> None:
        """Args:
            path: a transcript of the session or of one of its helpers, read
                from EARLIER before the first day on, so a call that waited
                over midnight keeps its start.
            told: what the session did so far, which this adds to.
        """
        waiting: dict[str, tuple[str, float]] = {}
        before: float | None = None
        told.folder = told.folder or self.folder(path)
        for entry in self.spend.lines(path, begun(path, self.start - EARLIER, self.spend.LONGEST)):
            at = moment(entry)
            if at is None or not self.fresh(entry):
                continue
            day, message = self.day(told, at), entry.get("message")
            if day is None:
                day = Day(dict.fromkeys(self.spend.KINDS, 0.0))
            if entry.get("subtype") == "compact_boundary":
                day.pauses += 1
                day.paused += max(0.0, at - before) if before is not None else 0.0
            day.failures += entry.get("isApiErrorMessage") is True
            if isinstance(message, dict):
                self.step(day, entry, message)
                self.calls(day, message, at, waiting)
            before = at


def session_of(path: Path) -> str:
    """Returns:
        The session a transcript belongs to: a helper's to the one that
        started it.
    """
    return path.parent.parent.name if path.parent.name == "subagents" else path.stem


def row(session: str, folder: str, name: str, day: Day) -> dict:
    return {
        "day": name, "session": session, "folder": folder, "steps": day.steps, "tokens": {kind: round(count) for kind, count in day.tokens.items()}, "cost": round(day.cost, 4), "unpriced": day.unpriced,
        "pauses": day.pauses, "paused": round(day.paused), "stood": round(joined(day.stood)), "failures": day.failures, "model": day.model, "effort": day.effort, "size": day.size,
    }


def did(one: dict) -> bool:
    return bool(one["steps"] or one["pauses"] or one["failures"])


def dated(paths: Iterable[Path]) -> Iterator[tuple[float, Path]]:
    """Returns:
        When each transcript last changed; one that is gone or no plain file
        is left out.
    """
    for path in paths:
        try:
            found = path.stat()
        except OSError:
            continue
        if stat.S_ISREG(found.st_mode):
            yield found.st_mtime, path


def measured(paths: Iterable[Path], first: str, spend: ModuleType, families: dict) -> list[dict]:
    """Args:
        paths: the transcripts of the sessions and their helpers.
        first: the first day that counts, as YYYY-MM-DD in UTC.
        spend: the module spend.py.
        families: the prices per family of models.

    Returns:
        One row per day and session that did something, by day, then session:
        what row() names. No word of a conversation is in it.
    """
    reader, sessions = Reader(spend, families, first), {}
    for _, path in sorted(entry for entry in dated(paths) if entry[0] >= reader.start):
        try:
            reader.read(path, sessions.setdefault(session_of(path), Told()))
        except OSError as error:
            print(f"{path}: not measured ({type(error).__name__}); give this user the right to read it, or move it away", file=sys.stderr)
    rows = [row(session, told.folder, name, day) for session, told in sessions.items() for name, day in told.days.items()]
    return sorted(filter(did, rows), key=lambda one: (one["day"], one["session"]))


def days_back(now: float, count: int) -> str:
    return (datetime.datetime.fromtimestamp(now, datetime.UTC).date() - datetime.timedelta(days=count - 1)).isoformat()


def kept(path: Path) -> dict:
    """Returns:
        The measurement path holds, one without a day while it is missing.

    Raises:
        LookupError: the file is there and holds no measurement.
    """
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
        return {"at": float(held["at"]), "until": str(held["until"]), "rows": [dict(one) for one in held["rows"]]}
    except FileNotFoundError:
        return dict(NOTHING)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise LookupError(f"{path}: no measurement ({type(error).__name__}); move it away and the next run measures anew") from error


def young(path: Path, now: float, minutes: int) -> bool:
    """Returns:
        Whether the report in path is of the last minutes, False without
        one and for one from the future.
    """
    return 0 <= now - kept(path)["at"] < minutes * 60


def written(path: Path, found: dict) -> None:
    beside = path.with_name(f".{path.name}.{os.getpid()}")
    path.parent.mkdir(parents=True, exist_ok=True)
    beside.write_text(json.dumps(found), encoding="utf-8")
    beside.replace(path)


def report(paths: Iterable[Path], span: Span, priced: Priced, beaten: Callable[[str], dict], out: Path | None) -> dict:
    """Args:
        paths: the transcripts.
        beaten: per folder a session started in, "" for any, the settings
            files that beat what it was started with (window.py).
        out: a file with the last report; its days before the last measured
            one stay, so a run reads only what was written since, and a day
            stays when its transcript is gone. The new report replaces it.

    Returns:
        {norm, at, until, prices, beaten, rows}: until the last day measured,
        beaten per folder of the rows and "".
    """
    first, today = days_back(span.now, span.days), days_back(span.now, 1)
    held = kept(out) if out else NOTHING
    since = max(first, held["until"])
    rows = [one for one in held["rows"] if first <= one["day"] < since]
    found = {"norm": NORM, "at": span.now, "until": today, "prices": priced.table["date"], "rows": [*rows, *measured(paths, since, priced.spend, priced.table["families"])]}
    found["beaten"] = {folder: beaten(folder) for folder in sorted({"", *(one["folder"] for one in found["rows"])})}
    if out:
        written(out, found)
    return found


def told(found: dict) -> Iterator[str]:
    """Returns:
        report() as lines a person reads.
    """
    for name, rows in itertools.groupby(found["rows"], key=lambda one: one["day"]):
        yield name
        for one in rows:
            yield (f"  {one['session']}\t{one['steps']} steps\t{sum(one['tokens'].values())} tokens\t{one['cost']:.2f} USD\t{one['pauses']} pauses, {one['paused']} s"
                   f"\tstood still {one['stood']} s\t{one['failures']} failures")
