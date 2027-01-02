#!/usr/bin/env python3
"""Report what agent sessions cost and re-read per turn, from Claude Code's session transcripts.

Args:
    --root: transcripts root, e.g. ~/.claude/projects (every session transcript
        */*.jsonl and every subagent transcript */*/subagents/*.jsonl below).
    --session: report this session id instead of days: its cost by kind,
        its repeated calls, the size at which compacting it is cheapest and
        the scripts it runs that no skill holds (spend.py). A call shows as
        tool and digest; no word of the conversation is printed.
    --prices: the price table, default the hub's prices.json.
    --wanted: the size sessions are meant to compact at; names each session
        of the report whose settings say another one, with the file that
        sets it (window.py). Changes no settings.
    --days: how many days back, one row per day, newest last.
    --daily: with --days, what each session did per day instead (daily.py,
        requirement 501): steps, tokens, cost, pauses, standstill, failures.
    --out: with --daily, the file that keeps the report; a run measures
        again only from the last day the file holds.
    --older: with --out, the minutes a report has to be old; a younger one
        stays and nothing is read.
    --threshold: a context size in tokens; per threshold the report adds the
        share of turns above it and the share of context tokens above it.
        Repeatable.
    --json: print the rows as JSON instead of tab-separated lines.

Output:
    per day: date, turns, context tokens, median and p90 context per turn,
    compactions, then per threshold `>N: turns% tokens%`. A turn is one model
    message, counted once although the transcript repeats its usage per
    content block. With a price table the row ends with `<USD> per turn`,
    the mean cost of a turn of that day.

Exit codes:
    0 done, 2 usage error, no such session, or no price table for --session.
"""

from __future__ import annotations

import argparse
import datetime
import functools
import importlib.util
import json
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType


@functools.cache
def part(name: str) -> ModuleType:
    """Returns:
        The neighbour name.py, loaded once; this file is loaded by its path
        too, so its folder is not on the module path.
    """
    spec = importlib.util.spec_from_file_location(f"kvb_context_{name}", Path(__file__).resolve().with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def fail(message: str) -> None:
    print(f"context: {message}", file=sys.stderr)
    sys.exit(2)


def transcripts(root: Path) -> list[Path]:
    """Args:
        root: the transcripts root, e.g. ~/.claude/projects.

    Returns:
        Every session transcript <project>/<session>.jsonl and every subagent
        transcript <project>/<session>/subagents/<agent>.jsonl below it.
    """
    return [*root.glob("*/*.jsonl"), *root.glob("*/*/subagents/*.jsonl")]


def scan(root: Path, since: float) -> tuple[dict[str, tuple[str, int]], dict[str, int]]:
    turns: dict[str, tuple[str, int]] = {}
    compactions: dict[str, int] = {}
    for path in transcripts(root):
        if path.stat().st_mtime < since:
            continue
        with path.open(encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                if '"usage"' not in line and "compact_boundary" not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                day = str(entry.get("timestamp", ""))[:10]
                if not day:
                    continue
                if entry.get("subtype") == "compact_boundary":
                    compactions[day] = compactions.get(day, 0) + 1
                message = entry.get("message")
                usage = message.get("usage") if isinstance(message, dict) else None
                if usage and message.get("id"):
                    size = sum(usage.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                    turns[message["id"]] = (day, size)
    return turns, compactions


def rows(root: Path, days: int, thresholds: list[int], now: float) -> list[dict]:
    first = datetime.datetime.fromtimestamp(now, datetime.UTC).date() - datetime.timedelta(days=days - 1)
    start = datetime.datetime.combine(first, datetime.time.min, tzinfo=datetime.UTC).timestamp()
    turns, compactions = scan(root, start)
    by_day: dict[str, list[int]] = {}
    for day, size in turns.values():
        if day >= first.isoformat():
            by_day.setdefault(day, []).append(size)
    out = []
    for offset in range(days):
        day = (first + datetime.timedelta(days=offset)).isoformat()
        sizes = sorted(by_day.get(day, []))
        total = sum(sizes)
        row = {
            "day": day,
            "turns": len(sizes),
            "tokens": total,
            "median": sizes[len(sizes) // 2] if sizes else 0,
            "p90": sizes[int(len(sizes) * 0.9)] if sizes else 0,
            "compactions": compactions.get(day, 0),
            "over": {},
        }
        for limit in thresholds:
            above = [s for s in sizes if s > limit]
            row["over"][str(limit)] = {
                "turns": round(100 * len(above) / len(sizes)) if sizes else 0,
                "tokens": round(100 * sum(s - limit for s in above) / total) if total else 0,
            }
        out.append(row)
    return out


def dated(entry: dict, families: dict) -> tuple[str, str, float] | None:
    """Args:
        entry: one line of a transcript.
        families: the prices per family of models.

    Returns:
        (id, day, cost in USD) of the answer in it, None without one a price
        is known for.
    """
    spend, message = part("spend"), entry.get("message")
    usage = message.get("usage") if isinstance(message, dict) else None
    if not isinstance(usage, dict) or not message.get("id") or not isinstance(entry.get("timestamp"), str):
        return None
    prices = spend.priced(str(message.get("model")), families)
    if prices is None:
        return None
    return message["id"], entry["timestamp"][:10], sum(count * prices[kind] for kind, count in spend.tokens_of(usage).items()) / spend.MILLION


def costs(root: Path, since: str, families: dict) -> dict[str, float]:
    """Args:
        root: the transcripts root.
        since: the first day that counts.
        families: the prices per family of models.

    Returns:
        Per day the mean cost of a priced turn in USD.
    """
    spend = part("spend")
    turns: dict[str, tuple[str, float]] = {}
    start = datetime.datetime.fromisoformat(f"{since}T00:00:00+00:00").timestamp()
    for path in transcripts(root):
        if path.stat().st_mtime < start:
            continue
        for key, day, cost in filter(None, (dated(entry, families) for entry in spend.lines(path, 0))):
            if day >= since:
                turns[key] = (day, cost)
    by_day: dict[str, list[float]] = {}
    for day, cost in turns.values():
        by_day.setdefault(day, []).append(cost)
    return {day: sum(found) / len(found) for day, found in by_day.items()}


def folders(root: Path, since: float) -> dict[str, Path]:
    """Returns:
        Per session written to since then the folder it started in.
    """
    spend = part("spend")
    found = {}
    for path in root.glob("*/*.jsonl"):
        if path.stat().st_mtime >= since:
            folder = next((entry["cwd"] for entry in spend.lines(path, 0) if isinstance(entry.get("cwd"), str)), None)
            if folder:
                found[path.stem] = Path(folder)
    return found


def astray(sessions: dict[str, Path], wanted: int) -> list[str]:
    """Returns:
        One line per session that compacts at another size than wanted.
    """
    window, said = part("window"), []
    for session, folder in sorted(sessions.items()):
        try:
            line = window.differs(folder, wanted, Path.home(), window.MANAGED)
        except LookupError as error:
            line = f"compacts at a size nobody knows: {error}"
        said += [f"session {session} {line}"] if line else []
    return said


def shown(lines: Iterable[str]) -> str:
    """Returns:
        The lines as text in which no folder or script name adds a line or moves the terminal.
    """
    return "\n".join("".join(char if char.isprintable() or char == "\t" else "?" for char in line) for line in lines)


def one(args: argparse.Namespace, root: Path) -> int:
    spend = part("spend")
    try:
        found = spend.report(root, args.session, spend.price_table(args.prices))
    except LookupError as error:
        fail(str(error))
    found["limit"] = astray({args.session: Path(found["folder"])}, args.wanted) if args.wanted else []
    print(json.dumps(found, indent=1) if args.json else shown([*spend.told(found), *found["limit"]]))
    return 0


def days(args: argparse.Namespace, root: Path) -> int:
    now = time.time()
    report = rows(root, args.days, sorted(args.threshold), now)
    try:
        mean = costs(root, report[0]["day"], part("spend").price_table(args.prices)["families"])
    except LookupError as error:
        mean = {}
        print(f"context: the cost of a turn is left out, --prices names the table to use: {error}", file=sys.stderr)
    for row in report:
        row["step_cost"] = mean.get(row["day"])
    differing = astray(folders(root, now - args.days * 86400), args.wanted) if args.wanted else []
    if args.json:
        print(json.dumps({"days": report, "limits": differing} if args.wanted else report, indent=1))
        return 0
    for row in report:
        over = " ".join(f">{k}: {v['turns']}% {v['tokens']}%" for k, v in row["over"].items())
        spent = "" if row["step_cost"] is None else f"\t{row['step_cost']:.4f} USD per turn"
        print(f"{row['day']}\t{row['turns']}\t{row['tokens']}\t{row['median']}\t{row['p90']}\t{row['compactions']}\t{over}{spent}")
    print(shown(differing), end="\n" if differing else "")
    return 0


def daily(args: argparse.Namespace, root: Path) -> int:
    spend, measure, window = part("spend"), part("daily"), part("window")
    now = time.time()
    try:
        if args.older is not None and measure.young(args.out, now, args.older):
            return 0
        found = measure.report(transcripts(root), measure.Span(args.days, now), measure.Priced(spend, spend.price_table(args.prices)), functools.partial(window.beaten, home=Path.home(), managed=window.MANAGED), args.out)
    except LookupError as error:
        fail(str(error))
    if not args.out:
        print(json.dumps(found, indent=1) if args.json else shown(measure.told(found)))
    return 0


def misused(args: argparse.Namespace) -> str | None:
    """Returns:
        Why the options do not fit together, None when they do.
    """
    if args.out and not args.daily:
        return "--out keeps the report of --daily"
    if args.older is not None and not args.out:
        return "--older asks how old the report of --out is"
    if not args.days or args.days < 1 or not (args.threshold or args.daily):
        return "name a --session, or --days of at least 1 with a --threshold or --daily"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True)
    parser.add_argument("--session")
    parser.add_argument("--prices", type=Path)
    parser.add_argument("--wanted", type=int)
    parser.add_argument("--days", type=int)
    parser.add_argument("--threshold", type=int, action="append")
    parser.add_argument("--daily", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--older", type=int)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = Path(args.root).expanduser()
    if not root.is_dir():
        fail("--root must be a directory")
    if args.session:
        return one(args, root)
    if problem := misused(args):
        fail(problem)
    return daily(args, root) if args.daily else days(args, root)


if __name__ == "__main__":
    sys.exit(main())
