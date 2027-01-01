"""Returns:
    word_of(): the word for why an operator row failed.
    noted(): the failures a row holds once one more is added.
    weekly(): the failed rows per week, agent and word (requirement 455).
    table(): weekly() as a Markdown table.
"""

from __future__ import annotations

import datetime
import re
from collections import Counter

MISSED, REMOTE, RIGHT, PROGRAM = WORDS = ("check missed it", "remote changed", "right missing", "program failed")
READ = 4000
KEPT = 50
NOBODY = "no agent"
LATEST = 253_402_300_800
SERVER_MOVED = re.compile(r"\[(?:remote )?rejected\]|non-fast-forward|stale info")
NO_RIGHT = re.compile(r"permission denied|operation not permitted|access denied|authentication failed|\bunauthorized\b|\bforbidden\b|\bHTTP 40[13]\b|must be (?:run as )?root", re.IGNORECASE)
UNSEEN = re.compile(r"no start \(|exit 12[67]\b")


def word_of(why: str, output: str) -> str:
    """Args:
        why: the row's failure reason, such as "exit 1".
        output: what the row printed; its last READ characters are read.

    Returns:
        One of WORDS: REMOTE when a server moved past the row, RIGHT when it
        was not allowed to, MISSED when the row could not start, which a
        check at add should have seen, else PROGRAM.
    """
    said = f"{why}\n{output[-READ:]}"
    if SERVER_MOVED.search(said):
        return REMOTE
    if NO_RIGHT.search(said):
        return RIGHT
    return MISSED if UNSEEN.search(why) else PROGRAM


def noted(entry: dict, word: str, now: float) -> list[dict]:
    """Args:
        entry: the row's register entry, whose failures outlive a new add of
            its slug.
        word: a word_of().

    Returns:
        Its last KEPT failures with this one: when, its word and the agents
        holding A on the row.
    """
    held = entry.get("failures") if isinstance(entry.get("failures"), list) else []
    agents = sorted(name for name, letters in entry.get("roles", {}).items() if "A" in letters)
    return [*held, {"ts": int(now), "word": word, "agents": agents}][-KEPT:]


def week_of(ts: float) -> str:
    year, week, _ = datetime.datetime.fromtimestamp(ts, datetime.UTC).isocalendar()
    return f"{year}-W{week:02}"


def well_formed(found: object) -> bool:
    """Returns:
        Whether an entry of the register, which every agent may write, is one
        noted() wrote.
    """
    if not isinstance(found, dict) or type(found.get("ts")) is not int or not 0 < found["ts"] < LATEST:
        return False
    agents = found.get("agents")
    return isinstance(found.get("word"), str) and isinstance(agents, list) and all(isinstance(name, str) for name in agents)


def noted_in(row: dict) -> list[dict]:
    held = row.get("failures")
    return [found for found in held if well_formed(found)] if isinstance(held, list) else []


def weekly(rows: dict[str, dict]) -> list[dict]:
    """Args:
        rows: the register, task to entry.

    Returns:
        Per ISO week (UTC), the newest first, and agent, NOBODY for a row
        without one: the week, the agent and how many failures each
        of WORDS counts, and any word an earlier version of WORDS held.
    """
    counts: dict[tuple[str, str], Counter[str]] = {}
    for found in (found for row in rows.values() for found in noted_in(row)):
        for agent in found["agents"] if found["agents"] else [NOBODY]:
            counts.setdefault((week_of(found["ts"]), agent), Counter(dict.fromkeys(WORDS, 0)))[found["word"]] += 1
    ordered = sorted(sorted(counts, key=lambda key: key[1]), key=lambda key: key[0], reverse=True)
    return [{"week": week, "agent": agent, "words": counts[week, agent]} for week, agent in ordered]


def table(rows: dict[str, dict]) -> str:
    lines = [f"| {' | '.join(('Week', 'Agent', 'Failed', *WORDS))} |", "|---|---|" + "---:|" * (1 + len(WORDS))]
    for found in weekly(rows):
        numbers = map(str, (sum(found["words"].values()), *(found["words"][word] for word in WORDS)))
        lines.append(f"| {' | '.join((found['week'], found['agent'], *numbers))} |")
    return "\n".join(lines)
