"""Asks the operator for what the rules of a project do not allow by themselves (requirement 453)."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import workfields
from workboards import CREATE
from workdesk import Writing, noted

PLANS = "plans"
AT_ONCE = 10
TITLE = 80
DIGEST = re.compile(r"[0-9a-f]{64}")
WAITS = "waits for your click on the card {}"
DECLINED = "you declined it on a card; you are asked again once the task changes"
QUEUED = "waits for the card that is still open for project {}"


class Counter(NamedTuple):
    """Args:
        out: the folder of the plans.
        command: the words of the signed row before the digest of its plan.
        rows: the register rows by task, those of the operator with them.
        add: puts a row (slug, command, reason) into the queue of the
            operator; "" once it lies there, else why not.
    """

    out: Path
    command: list[str]
    rows: dict[str, dict]
    add: Callable[[str, str, str], str]


def line_of(writing: Writing) -> str:
    """Returns:
        What the card says about one task.
    """
    said = f"{writing.act} {writing.want['subject'][:TITLE]}"
    if writing.act == CREATE:
        return said
    return f"{said} ({', '.join(writing.keys)}{'; its reason goes below as a comment' if 'state' in writing.keys and writing.want['state'] == 'stopped' else ''})"


def reason_of(project: int, plan: Path, writings: list[Writing]) -> str:
    listed = "; ".join(line_of(writing) for writing in writings)
    return f"Large tasks of the agents in OpenProject, project {project}: {listed}. Exactly this is written, and nothing else; the whole text lies in {plan}. Without a line for the project in the rules you are asked each time."


def ended(counter: Counter, slug: str) -> str:
    """Returns:
        "" while the card is open, else how its row ended: done, failed when
        it ran and did not write all of it, or stopped when the operator
        declined it, as one the register does not hold any more.
    """
    task = f"{workfields.RECORDS[0]}{slug}"
    if task not in counter.rows:
        return "stopped"
    row = counter.rows[task]
    if row["status"] not in workfields.ENDED:
        return ""
    return "failed" if row.get("failed") else row["status"]


def closed(counter: Counter, kept: dict) -> None:
    """Args:
        kept: {tasks, cards, declined}; the cards that ended leave it, and
            what one of them asked in vain is asked no second time.
    """
    for project, card in list(kept["cards"].items()):
        found = ended(counter, card["slug"])
        if found:
            kept["declined"] += card["marks"] if found == "stopped" else []
            del kept["cards"][project]
            (counter.out / PLANS / f"{card['plan']}.json").unlink(missing_ok=True)


def asked(counter: Counter, kept: dict, writings: list[Writing]) -> None:
    """Args:
        writings: what waits for a word of the operator; each project has one
            open card at a time, with at most AT_ONCE of them.
    """
    closed(counter, kept)
    for writing in writings:
        noted(kept["tasks"], writing.task, DECLINED if writing.mark() in kept["declined"] else QUEUED.format(writing.project))
    fresh = [writing for writing in writings if writing.mark() not in kept["declined"]]
    for project in sorted({writing.project for writing in fresh}):
        waiting(counter, kept, project, [writing for writing in fresh if writing.project == project])


def waiting(counter: Counter, kept: dict, project: int, fresh: list[Writing]) -> None:
    """Args:
        fresh: what nobody declined for this project; it gets a card where
            none is open.
    """
    if str(project) not in kept["cards"]:
        kept["cards"] |= carded(counter, kept, project, fresh[:AT_ONCE])
    for card in [kept["cards"][str(project)]] if str(project) in kept["cards"] else []:
        for writing in [one for one in fresh if one.mark() in card["marks"]]:
            noted(kept["tasks"], writing.task, WAITS.format(card["slug"]))


def carded(counter: Counter, kept: dict, project: int, writings: list[Writing]) -> dict:
    """Returns:
        {project: {slug, plan, marks}} of the new card, {} when the queue did
        not take it.
    """
    text = json.dumps({"url": kept["url"], "writings": [writing._asdict() for writing in writings]}, sort_keys=True, indent=1)
    digest = hashlib.sha256(text.encode()).hexdigest()
    plan, slug = counter.out / PLANS / f"{digest}.json", f"openproject-{project}-{digest[:8]}"
    plan.parent.mkdir(mode=0o700, exist_ok=True)
    plan.write_text(text, encoding="utf-8")
    failed = counter.add(slug, shlex.join([*counter.command, digest]), reason_of(project, plan, writings))
    for writing in writings if failed else []:
        noted(kept["tasks"], writing.task, f"no card could be made: {failed}")
    return {} if failed else {str(project): {"slug": slug, "plan": digest, "marks": [writing.mark() for writing in writings]}}


def planned(out: Path, digest: str, url: str) -> list[Writing]:
    """Args:
        url: the OpenProject the hub writes to now.

    Raises:
        ValueError: the plan is not there, it is not the one the card
            showed, or that one was for another OpenProject.
    """
    if not DIGEST.fullmatch(digest):
        raise ValueError("a plan is named by its sha256; run the row of the card")
    try:
        text = (out / PLANS / f"{digest}.json").read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ValueError("the plan of this card is gone; the next run asks anew") from error
    if hashlib.sha256(text.encode()).hexdigest() != digest:
        raise ValueError("the plan is not the one the card showed; the next run asks anew")
    plan = json.loads(text)
    if plan["url"] != url:
        raise ValueError(f"the card was made for {plan['url']}; the next run asks anew for {url}")
    return [Writing(**row) for row in plan["writings"]]
