"""What one agent session costs, by kind, and at which size compacting it is cheapest."""

from __future__ import annotations

import collections
import contextlib
import hashlib
import itertools
import json
import re
import statistics
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

KINDS = ("input", "cache_read", "cache_write", "output")
MILLION = 1_000_000
HOUR_WRITE = 2 / 1.25
CHARS_PER_TOKEN = 4
SUMMARY = 8_000
STEP = 20_000
MOST = 10**12
LONGEST = 32 * 1024 * 1024
WINDOW = 1_000_000
SHOWN = 8
TOOL = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]{0,99}")
SCRIPT = re.compile(r"[^\s'\"`;|&<>()=]+\.(?:py|sh|js|mjs)\b")
PRICES = (
    Path.home() / ".local" / "share" / "kvb-orchestrator" / "kvb_orchestrator" / "prices.json",
    Path(__file__).resolve().parents[3] / "orchestrator" / "kvb_orchestrator" / "prices.json",
)


@dataclass
class Step:
    """Args:
        model: the model id the answer names.
        tokens: the billed tokens per kind of KINDS; an hour's cache write
            counts as HOUR_WRITE writes of five minutes.
        size: the tokens the model read, the size of the conversation.
        fresh: whether the conversation was compacted right before it.
    """

    model: str
    tokens: dict[str, float]
    size: int
    fresh: bool = False


@dataclass
class Course:
    """Args:
        steps: the steps in their order, one per answer of the model.
        calls: per tool call its tool, digest and the characters it answered.
        commands: per shell command its folder and text; they stay inside
            this program.
        folder: the folder the session started in, "" without one.
    """

    steps: list[Step] = field(default_factory=list)
    calls: dict[str, dict] = field(default_factory=dict)
    commands: list[tuple[str, str]] = field(default_factory=list)
    folder: str = ""


def price_table(path: Path | None) -> dict:
    """Args:
        path: a price table; None takes the first of PRICES that exists.

    Raises:
        LookupError: there is none, or it does not parse.
    """
    found = path or next((place for place in PRICES if place.is_file()), None)
    if found is None:
        raise LookupError("no price table: install the hub or name one with --prices")
    try:
        table = json.loads(found.read_text(encoding="utf-8"))
        return {"date": str(table["date"]), "families": dict(table["families"])}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise LookupError(f"{found}: no price table ({type(error).__name__})") from error


def priced(model: str, families: dict) -> dict | None:
    lowered = model.lower()
    return next((prices for name, prices in families.items() if name in lowered), None)


def count(usage: object, key: str) -> int:
    """Returns:
        The tokens a transcript gives under key, 0 where it gives none: a
        runtime leaves out a kind it did not use, or writes null. A number
        beyond MOST is none a runtime wrote.
    """
    found = usage.get(key) if isinstance(usage, dict) else None
    return found if isinstance(found, int) and 0 <= found <= MOST else 0


def tokens_of(usage: dict) -> dict[str, float]:
    return {
        "input": count(usage, "input_tokens"),
        "cache_read": count(usage, "cache_read_input_tokens"),
        "cache_write": count(usage, "cache_creation_input_tokens") + count(usage.get("cache_creation"), "ephemeral_1h_input_tokens") * (HOUR_WRITE - 1),
        "output": count(usage, "output_tokens"),
    }


def lines(path: Path, offset: int) -> Iterator[dict]:
    """Args:
        offset: the byte to start at, the first of a line.

    Returns:
        The entries of a transcript, up to a line longer than LONGEST, which
        no runtime writes: stderr names the file then.
    """
    with path.open("rb") as handle:
        handle.seek(offset)
        for line in iter(lambda: handle.readline(LONGEST), b""):
            if len(line) == LONGEST:
                print(f"{path}: read up to a line of over {LONGEST} bytes only; move the file away if no agent wrote it", file=sys.stderr)
                return
            try:
                entry = json.loads(line.decode("utf-8", "ignore"))
            except (ValueError, RecursionError):
                continue
            if isinstance(entry, dict):
                yield entry


def blocks(message: dict) -> list[dict]:
    content = message.get("content")
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def noted(course: Course, block: dict, folder: str) -> None:
    given = json.dumps(block.get("input"), sort_keys=True)
    name = str(block.get("name"))
    course.calls[str(block.get("id"))] = {"tool": name if TOOL.fullmatch(name) else "other", "digest": hashlib.sha256(given.encode()).hexdigest()[:8], "answered": 0}
    command = block["input"].get("command") if isinstance(block.get("input"), dict) else None
    if isinstance(command, str):
        course.commands.append((folder, command))


def worked(course: Course, message: dict, folder: str) -> None:
    for block in blocks(message):
        if block.get("type") == "tool_use":
            noted(course, block, folder)
        elif block.get("type") == "tool_result" and str(block.get("tool_use_id")) in course.calls:
            course.calls[str(block["tool_use_id"])]["answered"] += len(json.dumps(block.get("content")))


def course_of(path: Path) -> Course:
    """Args:
        path: one transcript.

    Returns:
        Its steps, tool calls and shell commands. A transcript repeats the
        usage of an answer per block, so an answer counts once by its id.
    """
    course, held, fresh = Course(), {}, False
    for entry in lines(path, 0):
        folder = entry["cwd"] if isinstance(entry.get("cwd"), str) else ""
        course.folder = course.folder or folder
        fresh = fresh or entry.get("subtype") == "compact_boundary"
        message = entry.get("message")
        if not isinstance(message, dict):
            continue
        usage = message.get("usage")
        if isinstance(usage, dict) and isinstance(message.get("id"), str):
            size = sum(count(usage, key) for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            known = held.get(message["id"])
            held[message["id"]] = Step(str(message.get("model")), tokens_of(usage), size, known.fresh if known else fresh)
            fresh = False
        worked(course, message, folder)
    course.steps = list(held.values())
    return course


def by_kind(steps: list[Step], families: dict) -> tuple[dict[str, float], int]:
    """Returns:
        The cost per kind in USD and how many steps no price is known for.
    """
    costs, unknown = dict.fromkeys(KINDS, 0.0), 0
    for step in steps:
        prices = priced(step.model, families)
        if prices is None:
            unknown += 1
            continue
        for kind in KINDS:
            costs[kind] += step.tokens[kind] * prices[kind] / MILLION
    return costs, unknown


def repeated(courses: list[Course]) -> list[dict]:
    """Returns:
        Per call made more than once with the same input its tool, digest,
        count and the tokens its answers brought, the dearest first.
    """
    found = collections.defaultdict(list)
    for course in courses:
        for call in course.calls.values():
            found[call["tool"], call["digest"]].append(call["answered"])
    rows = [{"tool": tool, "digest": digest, "count": len(sizes), "tokens": sum(sizes) // CHARS_PER_TOKEN} for (tool, digest), sizes in found.items() if len(sizes) > 1]
    return sorted(rows, key=lambda row: (-row["tokens"], -row["count"], row["tool"], row["digest"]))


def owned(script: Path) -> bool:
    """Returns:
        Whether a skill or a checkout holds the script.
    """
    return any(parent.name == "skills" or (parent / ".git").exists() for parent in script.parents)


def homeless(courses: list[Course]) -> list[dict]:
    """Returns:
        Per script run more than once that neither a skill nor a checkout
        holds its file name and count; a word that names no file, or none
        this user may look at, is left out.
    """
    runs = collections.Counter()
    for course in courses:
        for folder, command in course.commands:
            for word in set(SCRIPT.findall(command)):
                path = Path("/", folder, Path(word).expanduser() if word.startswith("~/") else word)
                with contextlib.suppress(OSError, ValueError):
                    if path.is_file() and not owned(path.resolve()):
                        runs[path.resolve()] += 1
    return [{"script": path.name, "count": count} for path, count in sorted(runs.items(), key=lambda item: (-item[1], item[0].name)) if count > 1]


def kept_after(steps: list[Step]) -> tuple[int, bool]:
    """Returns:
        The size a conversation has right after it was compacted and whether
        it was measured: the median of its fresh steps, else its first size
        and a summary of SUMMARY tokens.
    """
    sizes = [step.size for step in steps if step.fresh]
    return (int(statistics.median(sizes)), True) if sizes else (steps[0].size + SUMMARY, False)


def course_cost(steps: list[Step], limit: int, kept: int, prices: dict) -> float:
    """Args:
        steps: the measured steps, whose growth and answers are kept.
        limit: the size at which the conversation is compacted.
        kept: the size right after that.
        prices: the prices of its model.

    Returns:
        What the same steps cost when each step reads the conversation from
        the cache and writes what is new, and a compaction reads it once
        more, writes a summary and starts over from kept.
    """
    base = min(steps[0].size, kept)
    size = steps[0].size
    total = size * prices["cache_write"] + steps[0].tokens["output"] * prices["output"]
    for before, step in itertools.pairwise(steps):
        grown = 0 if step.fresh else max(0, step.size - before.size)
        if size + grown > limit:
            total += size * prices["cache_read"] + (kept - base) * (prices["output"] + prices["cache_write"])
            size = kept
        total += size * prices["cache_read"] + grown * prices["cache_write"] + step.tokens["output"] * prices["output"]
        size += grown
    return total / MILLION


def cheapest(steps: list[Step], families: dict) -> dict | None:
    """Returns:
        {limit, cost, never, kept, measured}: the size at which compacting
        this conversation is cheapest, None where never compacting is, its
        cost and that of never compacting; None without a priced step.
    """
    known = [step for step in steps if priced(step.model, families)]
    if not known:
        return None
    prices = priced(known[-1].model, families)
    kept, measured = kept_after(known)
    never = course_cost(known, WINDOW, kept, prices)
    first = (kept // STEP + 1) * STEP
    costs = {limit: course_cost(known, limit, kept, prices) for limit in range(first, WINDOW, STEP)}
    best = min(costs, key=lambda limit: (costs[limit], -limit), default=None)
    saves = best is not None and costs[best] < never
    return {"limit": best if saves else None, "cost": costs[best] if saves else never, "never": never, "kept": kept, "measured": measured}


def session_files(root: Path, session: str) -> list[Path]:
    """Returns:
        The transcript of the session and those of its subagents.

    Raises:
        LookupError: no transcript below root carries the id.
    """
    main = sorted(path for path in root.glob("*/*.jsonl") if path.stem == session)
    if not main:
        raise LookupError(f"no transcript of the session below {root}")
    return [main[0], *sorted((main[0].with_suffix("") / "subagents").glob("*.jsonl"))]


def report(root: Path, session: str, table: dict) -> dict:
    courses = [course_of(path) for path in session_files(root, session)]
    costs, unknown = by_kind([step for course in courses for step in course.steps], table["families"])
    total = sum(costs.values())
    return {
        "session": session, "prices": table["date"], "steps": sum(len(course.steps) for course in courses), "subagents": len(courses) - 1, "unpriced": unknown,
        "cost": total, "kinds": {kind: {"cost": cost, "share": round(100 * cost / total) if total else 0} for kind, cost in costs.items()},
        "largest": max((step.size for step in courses[0].steps), default=0), "cheapest": cheapest(courses[0].steps, table["families"]),
        "repeated": repeated(courses), "scripts": homeless(courses), "folder": courses[0].folder,
    }


def told(found: dict) -> list[str]:
    """Returns:
        report() as lines a person reads.
    """
    size = found["cheapest"]
    said = [f"session {found['session']}: {found['steps']} steps, {found['subagents']} subagents, {found['cost']:.2f} USD at the prices of {found['prices']}"]
    said += [f"  {kind}: {part['cost']:.2f} USD, {part['share']} %" for kind, part in found["kinds"].items()]
    said += [f"  not counted: {found['unpriced']} steps of a model without a price"] if found["unpriced"] else []
    if size and size["limit"]:
        after = "measured" if size["measured"] else f"assumed, the first size and a summary of {SUMMARY}"
        said.append(f"  cheapest to compact at {size['limit']} tokens: {size['cost']:.2f} USD, never {size['never']:.2f} USD; {size['kept']} tokens stay ({after})")
    elif size:
        said.append(f"  cheapest not to compact at all; the largest size was {found['largest']} tokens")
    said += [f"  same call {row['count']} times: {row['tool']} {row['digest']}, {row['tokens']} tokens of answers" for row in found["repeated"][:SHOWN]]
    said += [f"  {len(found['repeated']) - SHOWN} more repeated calls"] if len(found["repeated"]) > SHOWN else []
    return said + [f"  script without a skill, {row['count']} times: {row['script']}" for row in found["scripts"][:SHOWN]]
