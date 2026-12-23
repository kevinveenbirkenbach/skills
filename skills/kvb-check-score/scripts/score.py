#!/usr/bin/env python3
"""Fold fix confidence, break risk, tokens, velocity and security into one score and one gate verdict.

Args:
    --fix: fix confidence in percent, 0 to 100.
    --break: break risk in percent, 0 to 100.
    --efficiency: tokens in percent above 0, from kvb-check-efficiency; `-` when not
        measured or not relevant, `new` when the change has no base. Both count as 100
        in the score.
    --speed: velocity in percent above 0, from kvb-check-efficiency; `-` or `new` as for
        --efficiency.
    --security: security in percent, 0 to 100, from security.py of kvb-check-security;
        `~<n>` for a value from a review by hand.
    --critical: count of critical security findings.
    --table: print one markdown table instead of the two lines.
    --commit-table <repo>: the same table, led by the branch and staged diff stat of
        that repository, then a blank line, `📁 Worktree:` and the top level path
        alone in a ```text block, so it copies in one go.
    --commit <sha>: with --commit-table, the diff stat of that commit instead of
        the staged one, plus a commit column; appends one row with the full sha
        and the commit time to the score journal of journal.py unless it holds
        one for that remote and sha, so the hub counts the commit once.
    --message-block: print the commit message block instead of the two lines, one
        value per line: `🎯 Fix: <f> %`, `💥 Break: <b> %`, `💸 Tokens: <c>`,
        `⏱️ Velocity: <t>`, `🛡️ Security: <n> %`, `💰 Value: <n:n>` with --value only,
        `🏆 Score: <n>`, `🚦 Gate: <verdict>`; values and markers as in line 1. Each
        render appends one row to the score journal of journal.py; a failed append
        prints one stderr line and keeps the exit code. Both journal rows carry
        journal.author() as their author.
    --value <n:n|?>: with --table, --commit-table or --message-block, a value after
        the tokens one (--message-block: after security): the cost:value quotient of
        tokens.py of kvb-check-efficiency, `?` when unknown. It changes neither score nor gate.

Labels and emojis come from ../labels.json.

Output:
    Line 1: `🎯 fix <f> % · 💥 break <b> % · 💸 tokens <c> % · ⏱️ velocity <t> % ·
        🛡️ security <n> % · 🏆 score <n>`, `–` in place of `<x> %` for `-`, `new` for `new`.
        Score is fix * (100 - break) / 100 * 100 / tokens * 100 / velocity * security / 100,
        capped to 0..100, rounded half up.
    Line 2: the gate verdict, `✅ gate: ...`, `⛔ gate: ...` or `⚠️ gate: ...`.

Exit codes:
    0 gate passed, 1 fix under 90 or break over 5, 2 usage error, a malformed
    labels.json or a --commit-table repository git cannot read, one stderr line
    and nothing on stdout (4 still wins with a critical finding), 3 tokens or
    velocity over 100 or new, or security under 100: ask the operator before the
    commit, 4 a critical security finding: do not commit.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import time
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Exception: a running hub reloads this file but keeps the journal it imported first, so a name new to journal.py fails there.
from journal import (
    LABELS,
    append,
    authored,
    entry,
    git,
    git_read,
    journal_path,
    known,
    load_labels,
    origin,
)

FIX_MIN = 90
BREAK_MAX = 5
COST_MAX = 100
SAFE = 100
DASH = "-"
NEW = "new"
ESTIMATE = "~"
COMMIT_HEADER = ("🌿 Branch", "📊 Diff stat")
WORKTREE = "📁 Worktree:"
UNKNOWN = "?"
LABEL_ERRORS = (OSError, ValueError, LookupError, TypeError, AttributeError)
QUOTIENT = re.compile(r"\d+(?:\.\d+)?:\d+(?:\.\d+)?")
SHORTSTAT = re.compile(
    r"(\d+) files? changed(?:, (\d+) insertions?\(\+\))?(?:, (\d+) deletions?\(-\))?"
)


def percent(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None
    if not 0 <= value <= 100:
        raise argparse.ArgumentTypeError(f"{text!r} is outside 0..100")
    return value


def cost(text: str) -> float | str:
    if text in (DASH, NEW):
        return text
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is neither a number, {DASH!r} nor {NEW!r}") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"{text!r} must be a positive number")
    return value


def security(text: str) -> tuple[float, str]:
    mark = ESTIMATE if text.startswith(ESTIMATE) else ""
    return percent(text.removeprefix(ESTIMATE)), mark


def worth(text: str) -> str:
    if text == UNKNOWN or QUOTIENT.fullmatch(text):
        return text
    raise argparse.ArgumentTypeError(f"{text!r} is neither n:n nor {UNKNOWN!r}")


def count(text: str) -> int:
    if not text.isdigit():
        raise argparse.ArgumentTypeError(f"{text!r} is not a count")
    return int(text)


def number(value: float) -> str:
    return f"{value:g}"


def shown(value: float | str) -> str:
    if value == DASH:
        return "–"
    if value == NEW:
        return NEW
    return f"{number(value)} %"


def factor(value: float | str) -> float:
    return 100 / value if isinstance(value, float) else 1.0


def score(args: argparse.Namespace) -> int:
    raw = (
        args.fix * (100 - args.risk) / 100 * factor(args.efficiency) * factor(args.speed)
        * args.security[0] / 100
    )
    return math.floor(min(max(raw, 0.0), 100.0) + 0.5)


def over(name: str, value: float | str) -> str | None:
    if value == NEW:
        return f"{name} {NEW}"
    if isinstance(value, float) and value > COST_MAX:
        return f"{name} {number(value)} % > {COST_MAX}"
    return None


def labels(keys: set[str]) -> tuple[dict, dict]:
    """Args:
        keys: the metric keys score.py measures.

    Returns:
        (metrics, extras) of labels.json; ValueError when it lacks one of the
        keys, holds another or an entry has no string emoji and label.
    """
    found = load_labels(LABELS)
    metrics, extras = found["metrics"], found["extras"]
    named = [*metrics.values(), extras["value"], extras["gate"]]
    if set(metrics) != keys or not all(isinstance(item["emoji"], str) and isinstance(item["label"], str) for item in named):
        raise ValueError(f"needs a string emoji and label for {', '.join(sorted(keys))}, value and gate")
    return metrics, extras


def word(metrics: dict, key: str) -> str:
    return metrics[key]["label"].lower()


def asked(args: argparse.Namespace, metrics: dict) -> list[str]:
    """Args:
        args: the parsed flags.
        metrics: labels() metrics.

    Returns:
        What the operator must allow before the commit: tokens or velocity
        over COST_MAX or new, security below SAFE.
    """
    value, mark = args.security
    unsafe = f"{word(metrics, 'security')} {mark}{number(value)} % < {SAFE}" if value < SAFE else None
    return [text for text in (over(word(metrics, "tokens"), args.efficiency), over(word(metrics, "velocity"), args.speed), unsafe) if text]


def gate(args: argparse.Namespace, metrics: dict) -> tuple[str, str, int]:
    if args.critical > 0:
        return "⛔", f"critical {word(metrics, 'security')} finding: do not commit", 4
    failed = []
    if args.fix < FIX_MIN:
        failed.append(f"{word(metrics, 'fix')} {number(args.fix)} % < {FIX_MIN}")
    if args.risk > BREAK_MAX:
        failed.append(f"{word(metrics, 'break')} {number(args.risk)} % > {BREAK_MAX}")
    asks = asked(args, metrics)
    ask = f"{', '.join(asks)}: ask the operator before the commit" if asks else ""
    if failed:
        return "⛔", "; ".join(part for part in (", ".join(failed), ask) if part), 1
    if asks:
        return "⚠️", ask, 3
    return "✅", f"{FIX_MIN}/{BREAK_MAX}, {word(metrics, 'tokens')} and {word(metrics, 'velocity')} <= {COST_MAX}, {word(metrics, 'security')} {SAFE} %", 0


def diffstat(shortstat: str) -> str:
    match = SHORTSTAT.search(shortstat)
    files, added, removed = (int(g or 0) for g in match.groups()) if match else (0, 0, 0)
    return f"{files} file{'' if files == 1 else 's'} +{added}/-{removed}"


def commit_cells(repo: str, commit: str | None) -> tuple[list[str], list[str]]:
    branch = git(repo, "branch", "--show-current") or f"detached at {git(repo, 'rev-parse', '--short', 'HEAD')}"
    if commit is None:
        return list(COMMIT_HEADER), [branch, diffstat(git(repo, "diff", "--cached", "--shortstat"))]
    stat = git(repo, "show", "--shortstat", "--format=", commit)
    return [*COMMIT_HEADER, "🔖 Commit"], [branch, diffstat(stat), git(repo, "rev-parse", "--short", commit)]


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def table(header: list[str], row: list[str]) -> str:
    return "\n".join(
        (
            "| " + " | ".join(header) + " |",
            "|" + " --- |" * len(header),
            "| " + " | ".join(cell(value) for value in row) + " |",
        )
    )


class Rendered(NamedTuple):
    """Args:
        header: the column names of the markdown table.
        row: its one row.
        block: the commit message block.
    """

    header: list[str]
    row: list[str]
    block: str


def rendered(measured: dict[str, str], quotient: str | None, named: tuple[dict, dict], judged: str) -> Rendered:
    """Args:
        measured: per metric key its shown value.
        quotient: the --value one, None without it.
        named: labels() of the metric keys.
        judged: emoji and verdict of the gate.

    Returns:
        The table and the block, the quotient after the tokens in one and
        before the score in the other.
    """
    metrics, extras = named
    header = [*(f"{metric['emoji']} {metric['label']}" for metric in metrics.values()), extras["gate"]["label"]]
    row = [*(measured[key] for key in metrics), judged]
    lines = [f"{metric['emoji']} {metric['label']}: {measured[key]}" for key, metric in metrics.items()]
    if quotient:
        keys, column = list(metrics), f"{extras['value']['emoji']} {extras['value']['label']}"
        header.insert(keys.index("tokens") + 1, column)
        row.insert(keys.index("tokens") + 1, quotient)
        lines.insert(keys.index("score"), f"{column}: {quotient}")
    return Rendered(header, row, "\n".join((*lines, f"{extras['gate']['emoji']} {extras['gate']['label']}: {judged}")))


def printed_commit_table(repo: str, commit: str | None, found: Rendered) -> bool:
    """Args:
        repo: the --commit-table repository.
        commit: the --commit revision, None for the staged diff.
        found: the table without the commit's own columns.

    Returns:
        False when git cannot read the repository, with one stderr line and
        nothing on stdout.
    """
    try:
        lead, cells = commit_cells(repo, commit)
        top = git(repo, "rev-parse", "--show-toplevel")
    except LookupError as error:
        print(f"score: {error}", file=sys.stderr)
        return False
    print(table([*lead, *found.header], [*cells, *found.row]))
    print(f"\n{WORKTREE}\n\n```text\n{top}\n```", flush=True)
    return True


def parsed() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fix", type=percent, required=True)
    parser.add_argument("--break", dest="risk", type=percent, required=True)
    parser.add_argument("--efficiency", type=cost, required=True)
    parser.add_argument("--speed", type=cost, required=True)
    parser.add_argument("--security", type=security, required=True)
    parser.add_argument("--critical", type=count, required=True)
    layout = parser.add_mutually_exclusive_group()
    layout.add_argument("--table", action="store_true")
    layout.add_argument("--commit-table", metavar="REPO")
    layout.add_argument("--message-block", action="store_true")
    parser.add_argument("--commit", metavar="SHA")
    parser.add_argument("--value", type=worth)
    args = parser.parse_args()
    if args.commit and not args.commit_table:
        parser.error("--commit needs --commit-table")
    if args.value and not (args.table or args.commit_table or args.message_block):
        parser.error("--value needs --table, --commit-table or --message-block")
    return args


def main() -> int:
    args = parsed()
    total = score(args)
    value, mark = args.security
    measured = {
        "fix": f"{number(args.fix)} %", "break": f"{number(args.risk)} %", "tokens": shown(args.efficiency),
        "velocity": shown(args.speed), "security": f"{mark}{number(value)} %", "score": str(total),
    }
    try:
        metrics, extras = labels(set(measured))
    except LABEL_ERRORS as error:
        print(f"score: labels {LABELS}: {error!r}", file=sys.stderr)
        return 4 if args.critical > 0 else 2
    emoji, verdict, code = gate(args, metrics)
    found = rendered(measured, args.value, (metrics, extras), f"{emoji} {verdict}")
    if args.commit_table:
        if not printed_commit_table(args.commit_table, args.commit, found):
            return 4 if code == 4 else 2
        if args.commit:
            committed(args.commit_table, args.commit, values_of(args, total), found.block)
    elif args.table:
        print(table(found.header, found.row))
    elif args.message_block:
        print(found.block, flush=True)
        journal(args, total, found.block)
    else:
        print(" · ".join(f"{metric['emoji']} {metric['label'].lower()} {measured[key]}" for key, metric in metrics.items()))
        print(f"{emoji} gate: {verdict}")
    return code


def plain(value: float | str) -> float | int | None:
    if not isinstance(value, float):
        return None
    return int(value) if value.is_integer() else value


def values_of(args: argparse.Namespace, total: int) -> dict:
    return {
        "fix": plain(args.fix), "break": plain(args.risk), "tokens": plain(args.efficiency),
        "velocity": plain(args.speed), "security": plain(args.security[0]), "score": total,
    }


def journal(args: argparse.Namespace, total: int, block: str) -> None:
    try:
        path = journal_path()
    except OSError as error:
        print(f"score: journal: {error}", file=sys.stderr)
        return
    try:
        here = Path.cwd()
        append(path, [authored(entry(int(time.time()), (origin(here), git_read(here, "branch", "--show-current") or None, None), values_of(args, total), block))])
    except (OSError, ValueError) as error:
        print(f"score: journal {path}: {getattr(error, 'strerror', None) or error}", file=sys.stderr)


def committed(repo: str, commit: str, values: dict, block: str) -> None:
    """Args:
        repo: the --commit-table repository.
        commit: the --commit revision.
        values: values_of() the block.
        block: the message block the commit carries.

    Returns:
        Appends one row with the full sha and the commit time unless the
        journal holds one for its remote and sha; a failure prints one
        stderr line.
    """
    path = journal_path()
    try:
        sha = git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}")
        place = origin(Path(repo))
        if (place[0], sha) not in known(path):
            when = int(git(repo, "show", "-s", "--format=%ct", sha))
            append(path, [authored(entry(when, (place, git_read(Path(repo), "branch", "--show-current") or None, sha), values, block))])
    except (OSError, ValueError, LookupError) as error:
        print(f"score: journal {path}: {getattr(error, 'strerror', None) or error}", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
