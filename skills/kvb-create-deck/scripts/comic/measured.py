"""What a slide shows of a pull request: its light, marks, runs and where its lines went."""

from __future__ import annotations

import html
from typing import TYPE_CHECKING

from comic.content import Stop
from comic.marks import KEYS, UNREVIEWED, YELLOW, head_marks, light
from comic.record import COLUMNS
from comic.text import anchor, measured, table

if TYPE_CHECKING:
    from comic.diff import Diff
    from comic.text import Words

TILES = ("score", "autonomy")
SHORT = 7
DARK = "dark"


def lamp(frame: dict, state: str | None) -> str:
    colour = {None: DARK, UNREVIEWED: YELLOW}[state] if state in (None, UNREVIEWED) else state
    return f'<div class="light {colour}"><i></i><i></i><i></i><b>{html.escape(frame["light"][state] if state else frame["unmeasured"])}</b></div>'


def mark(frame: dict, commit: dict, key: str) -> str:
    """Returns:
        What the commit says as HTML, or in a quieter tone that nobody
        measured it, so that the real values stand out.
    """
    return measured(commit["marks"][key]) if key in commit["marks"] else f'<span class="unknown">{html.escape(frame["unmeasured"])}</span>'


def marks_table(frame: dict, facts: dict, words: Words) -> str:
    """Returns:
        The light, the score with the autonomy beside it, and one column of
        marks for the head and for each earlier commit with a score block,
        COLUMNS of them.
    """
    names = frame["metrics"]
    shown = [{"sha": facts["head"], "marks": head_marks(facts)}, *(commit for commit in facts["commits"] if commit["sha"] != facts["head"])][:COLUMNS]
    tiles = "".join(f'<div class="tile"><small>{html.escape(names[key][0])}</small><b>{mark(frame, shown[0], key)}</b></div>' for key in TILES)
    head = [words.text(cell) for cell in frame["rating"]] + [f"{html.escape(commit['sha'][:SHORT])} ({words.text(frame['states'][at > 0])})" for at, commit in enumerate(shown)]
    rows = [[*map(words.text, names[key]), *(mark(frame, commit, key) for commit in shown)] for key in KEYS if key not in (*TILES, "gate")]
    return f'<div class="top">{lamp(frame, light(facts))}{tiles}</div>{table(head, rows)}'


def runs_table(frame: dict, facts: dict) -> str:
    """Returns:
        The review and each run of GitHub; the name of a run is text from
        outside and stays text.
    """
    review = frame["reviews"][facts["review"]] if facts["review"] in frame["reviews"] else frame["unmeasured"]
    rows = [[html.escape(frame["review"]), html.escape(review)]]
    rows += [[anchor(run["url"], html.escape(run["name"])), html.escape(frame["runs"][run["state"]])] for run in facts["runs"]]
    if not facts["runs"]:
        rows.append(["GitHub", html.escape(frame["unmeasured"])])
    return table([html.escape(cell) for cell in frame["checks"]], rows)


def groups(bars: list[dict], diff: Diff) -> list[tuple[int, int]]:
    """Returns:
        Per group of bars how many files start with one of its paths and how
        many lines are new in them; each file counts once, and Stop names one
        that is in no group.
    """
    left, rows = dict(diff.added), []
    for group in bars:
        mine = [path for path in left if path.startswith(tuple(group["start"]))]
        rows.append((len(mine), sum(left.pop(path) for path in mine)))
    if left:
        raise Stop(f"{min(left)}: no group of the bars holds this file")
    return rows


def bars(frame: dict, counted: list[tuple[int, int]], entries: list[dict], words: Words) -> str:
    if len(counted) != len(entries):
        raise Stop(f"{len(counted)} groups of files, but {len(entries)} texts for the bars")
    most = max([1, *(lines for _, lines in counted)])
    rows = "".join(
        f'<div class="bar"><b>{words.text(entry["name"])}</b><span class="track"><svg aria-hidden="true"><rect width="{100 * lines / most:.1f}%" height="100%"/></svg></span>'
        f'<em>{big(lines, frame)} {html.escape(frame["lines"])}</em><small>{files} {html.escape(frame["files"])}. {words.text(entry["text"])}</small></div>'
        for (files, lines), entry in zip(counted, entries, strict=True)
    )
    return f'<div class="bars">{rows}</div>'


def big(number: int, frame: dict) -> str:
    return f"{number:,}".replace(",", str(frame["thousand"]))


def values(facts: dict, diff: Diff, frame: dict) -> dict[str, str]:
    """Returns:
        What the texts of a deck may name as %name%.
    """
    counts = {"files": len(diff.files), "added": sum(diff.added.values()), "removed": sum(diff.removed.values())}
    return {**{name: big(count, frame) for name, count in counts.items()}, "number": str(facts["number"])}
