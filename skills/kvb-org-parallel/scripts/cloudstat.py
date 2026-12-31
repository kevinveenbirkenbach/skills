#!/usr/bin/env python3
"""
Args:
    ROUND: a folder of cloud lanes: one brief <topic>.txt per lane that names
        its repository, by hand or from brief.py, and logs/<topic>.log once
        its start was tried. Several folders make one list, in which a topic
        counts once, with its latest start.
    --json: print the list for a program instead of the table.
    --kept: the last list as a file. What GitHub gives no answer for stays as
        it stands there, and comments are read again only where they changed.

Returns:
    One Markdown table on stdout, the agents that need an answer first: the
    lanes of the rounds, and every open pull request of the cloud user or of a
    branch cloud/ or claude/ in a repository of cloud-repositories.json. With
    --json {version, t, error, lanes, unread, read, over, accounts, more,
    cost}: t, the epoch GitHub last answered; error, why the list is not
    whole; unread, the topics without an answer, read, when each last had one,
    and over, the end of each lane that left the list a day after it; accounts
    [{label, agents, use, by, limit_until, asked}] of cloudshare.py; more, how
    many pull requests are not listed; cost {questions, points, left} of this run. Per lane:
        topic, owner, repository, model, goal, account, a label, and url, the
            session: what brief and log name; else what branch, title and
            status comment tell; "" for the rest. round: whether a round
            knows it; answerable: whether its start log names the session
        state: one of ORDER; reason: why its start failed or its status is
            broken; silent: whether it gives no sign of life for SILENT
            minutes though it should
        beat, spoke, start, pushed, ended: the epochs of its last sign of
            life, its last status or answer, its start, its last own commit
            and the merge or close, or null
        branch: where it pushes: the branch its brief names, or claude/<topic>-<suffix>
            when its session chose its own name; "" before the first push
        step {done, total, text} or null, subagents [{state, text}], questions
            [{id, to, kind, text, way, asked}], those still open: what its
            status tells or, without one, its last commit with such lines;
            told: the epoch of either, or null
        pull {number, url, draft, checks} or null; audit: the first line of
            that pull request's Audit section, missing without one
        head: the last commit that pull request shows, "" without one; taken
            {by, commit, since}: who took it over, from which commit on, or null
        status, messages [{id, kind, from, at, answers, read, answered}],
            closed, broken and stamp: what cloudtalk.py reads of its comments
    An agent without a status comment shows life only through its pushes and
    tells what it does at the end of each commit message, in the lines of
    brief.py:
        Progress: 2/5 what it does now
        Subagent: running what it does
        Needs-owner: no
    All of it is foreign text: each is one line without links, markup and
    control characters, and a line of another form is ignored.

Exit codes:
    0 printed; 1 printed, but GitHub did not answer for all, named on stderr;
    2 usage error, or nothing to list for the table.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cloudpulls
import cloudshare
import cloudtaken
import handback
from cloudlanes import (
    briefs_in,
    content,
    lane_alone,
    lane_for,
    lane_of,
    told_by,
    topic_for,
)
from cloudtalk import OPERATOR, messages_of, plain, spoke_at, status_of

VERSION = 2
SILENT = 30
DAY = 86400
GOAL_CHARS = 90
CELL_CHARS = 60
QUESTIONS = 10
MESSAGES = 10
NEEDS, ASKS, LIMIT, QUIET, WORKS = "needs you", "needs an answer", "at the limit", "silent", "working"
ORDER = (NEEDS, ASKS, "start failed", "failed", "broken", "wrong user", QUIET, LIMIT, WORKS, "not started", "stopped", "handed over", "done", "closed", "merged")
SAID = {"working": WORKS, "waiting": WORKS, "failed": "failed", "wrong-user": "wrong user", "stopped": "stopped", "handed-over": "handed over", "done": "done"}
COLUMNS = ("State", "Topic", "Now", "Account", "Model", "Started", "Last push", "Pull request", "Checks", "Audit", "Session", "Goal")
NEVER = {"version": VERSION, "t": None, "error": "", "lanes": [], "read": {}, "over": {}, "accounts": []}
NOTHING = {"stamp": None, "status": None, "broken": "", "messages": [], "closed": [], "spoke": None}
NO_LIST = f"{cloudpulls.LISTED.name} is missing or broken, so only the agents of the rounds are listed"


def said_by(seen: dict, talk: dict) -> dict:
    """Returns:
        {step, subagents, questions, told} of the agent's status, else of its
        commits. A question somebody answered is no longer open, also before
        the agent reads the answer.
    """
    status = talk["status"]
    if status is None:
        return {**told_by(seen["message"]), "told": seen["told"]}
    step = status["step"]
    still = [{key: one[key] for key in ("id", "to", "kind", "text", "way", "asked")} for one in status["questions"] if one["answered"] is None and one["id"] not in talk["closed"]]
    return {"step": {"done": step["done"], "total": step["all"], "text": step["text"]} if step["all"] else None, "subagents": [], "questions": still[:QUESTIONS], "told": talk["spoke"]}


def finished(seen: dict, step: dict | None) -> bool:
    """Returns:
        Whether an agent without a status is through: its hand-back stands, or
        its pull request is open and no step is left. The cloud user opens
        that one first and not last.
    """
    try:
        handback.checked(seen["message"])
    except handback.Refused:
        return seen["pull"] is not None and not seen["cloud"] and (step is None or step["done"] == step["total"])
    return True


def state_bare(lane: dict, seen: dict, step: dict | None) -> str:
    """Returns:
        The state of an agent without a status and a question, which its start
        log and its pushes alone tell.
    """
    if finished(seen, step):
        return "done"
    if lane["url"] or seen["pushed"] is not None:
        return WORKS
    return "start failed" if lane["reason"] else "not started"


def state_of(lane: dict, seen: dict, talk: dict, said: dict) -> str:
    """Returns:
        One of ORDER but LIMIT and QUIET, which settled() tells apart from
        WORKS.
    """
    if seen["over"]:
        return seen["over"]
    if talk["broken"]:
        return "broken"
    if said["questions"]:
        return NEEDS if any(one["to"] == OPERATOR for one in said["questions"]) else ASKS
    if talk["status"]:
        return SAID[talk["status"]["state"]]
    return state_bare(lane, seen, said["step"])


def talk_of(comments: list[dict], pull: dict, operator: int, before: dict) -> dict:
    """Args:
        comments: those of the pull request that changed last.
        before: its talk in the last list. A full page of younger comments
            may have pushed the status out of sight.

    Returns:
        The keys of NOTHING.
    """
    author = cloudpulls.author_of(pull)
    status, messages = status_of(comments, author), messages_of(comments, operator, author)
    if status is None and len(comments) >= cloudpulls.COMMENTS:
        status = before["status"]
    broken = status["broken"] if status and "broken" in status else ""
    return {
        "stamp": cloudpulls.stamp_of(pull), "status": None if broken else status, "broken": broken, "messages": messages[-MESSAGES:],
        "closed": [message["answers"] for message in messages if message["kind"] == "answer" and message["answers"]], "spoke": cloudpulls.epoch(spoke_at(comments, author)),
    }


def talks_of(pulls: dict[cloudpulls.Key, dict], held: dict[cloudpulls.Key, dict], operator: int) -> tuple[dict[cloudpulls.Key, dict], dict]:
    """Args:
        held: the talks of the last list.

    Returns:
        (the talk of each pull request, {cost, remaining} of the question):
        one that did not change, or that GitHub is silent on, stays as held.
    """
    before = {**dict.fromkeys(pulls, NOTHING), **held}
    silent = {key: {**NOTHING, "stamp": [0]} for key, pull in pulls.items() if cloudpulls.stamp_of(pull) == [0]}
    changed = [key for key, pull in pulls.items() if key not in silent and cloudpulls.stamp_of(pull) != before[key]["stamp"]]
    comments, rate = cloudpulls.comments_of(changed)
    fresh = {key: talk_of(nodes, pulls[key], operator, before[key]) for key, nodes in comments.items()}
    return {**held, **silent, **fresh}, rate


def talk_in(talks: dict[cloudpulls.Key, dict], lane: dict, pull: dict | None) -> dict:
    """Args:
        pull: the pull request of the lane, None without one.

    Returns:
        What was said there, NOTHING also for one no search ever found, such
        as one that ended before the first list.
    """
    talk = talks.get((lane["repository"].lower(), pull["number"])) if pull else None
    return talk or NOTHING


def latest(moments: tuple[float | None, ...], now: float) -> float | None:
    """Returns:
        The last of moments that does not lie ahead of now, None without one.
    """
    return max((moment for moment in moments if moment is not None and moment <= now + cloudshare.SKEW), default=None)


def entry_of(lane: dict, told: dict | None, talks: dict[cloudpulls.Key, dict], now: float) -> dict:
    """Args:
        told: what GitHub tells of it, None without an answer.

    Returns:
        The lane as --json prints it, before settled(). What its start log
        names counts more than what its status claims.
    """
    seen = told or cloudpulls.UNSEEN
    talk = talk_in(talks, lane, seen["pull"])
    said, status = said_by(seen, talk), talk["status"]
    account, session = (status["account"], status["session"]) if status else ("", "")
    start = lane["start"] or seen["first"]
    broken = {"reason": f"its status comment is broken: {talk['broken']}"} if talk["broken"] else {}
    return {
        **lane, **talk, **said, **broken, "account": lane["account"] or account, "url": lane["url"] or session, "start": start, "beat": latest((start, seen["pushed"], talk["spoke"]), now),
        "state": state_of(lane, seen, talk, said), "silent": False, "unread": told is None, "taken": cloudtaken.taken_of(talk), **{key: seen[key] for key in ("pushed", "branch", "pull", "ended", "audit", "head")},
    }


def runs(entry: dict) -> bool:
    """Returns:
        Whether it should show life: it is neither through nor stopped, by
        its state and by its own word.
    """
    return entry["state"] in (NEEDS, ASKS, WORKS) and (entry["status"] is None or entry["status"]["state"] in ("working", "waiting"))


def settled(entry: dict, full: set[str], now: float) -> dict:
    """Args:
        full: the labels of the accounts at their limit.

    Returns:
        entry with its last state and silent: whoever is through, stopped or
        at the limit is not silent. What it measured itself counts for it
        also while its account is not sure of it.
    """
    limit = runs(entry) and (entry["account"] in full or cloudshare.is_full(cloudshare.measured(entry, now), now))
    silent = runs(entry) and not limit and (entry["beat"] is None or now - entry["beat"] > SILENT * 60)
    return {**entry, "silent": silent, "state": entry["state"] if entry["state"] != WORKS else LIMIT if limit else QUIET if silent else WORKS}


def started(lane: dict) -> float:
    """Returns:
        The epoch of its start, 0 before any while nothing tells it.
    """
    return 0 if lane["start"] is None else lane["start"]


def holds(lane: dict, last: dict | None) -> bool:
    """Args:
        lane: a lane GitHub gives no answer for, as its brief and log tell it.
        last: the lane as GitHub told it last, None when it never did.

    Returns:
        Whether last still holds: the lane did not start again since.
    """
    return last is not None and started(lane) <= started(last)


def newest_of(briefs: list[Path], over: dict[str, float]) -> tuple[list[dict], dict[str, float]]:
    """Args:
        over: the ends of the lanes that left the last list.

    Returns:
        (the lanes of briefs, each topic once with its latest start; those of
        over that did not start again, which nobody asks GitHub for).
    """
    lanes = {lane["topic"]: lane for lane in sorted(map(lane_of, briefs), key=started)}
    gone = {topic: over[topic] for topic, lane in lanes.items() if topic in over and started(lane) <= over[topic]}
    return [lane for topic, lane in lanes.items() if topic not in gone], gone


def agents_of(lanes: list[dict], found: cloudpulls.Found, listed: cloudpulls.Listed | None, held: dict) -> list[tuple[dict, dict | None]]:
    """Returns:
        (lane, what GitHub tells of it, None without an answer) of every lane
        and of every pull request no lane has.
    """
    own: dict[str, list[dict]] = {lane["topic"]: [] for lane in lanes}
    named = {(lane["repository"].lower(), lane["pull"]["number"]): lane["topic"] for lane in held["lanes"] if lane["pull"] and not lane["round"]}
    others = {}
    for key, pull in found.pulls.items():
        lane = lane_for(pull, lanes)
        if lane is None:
            others[topic_for(pull, named.get(key, ""), {*own, *others})] = pull
        else:
            own[lane["topic"]].append(pull)
    told = [cloudpulls.seen_of(lane, answer, own[lane["topic"]], listed) if answer else None for lane, answer in zip(lanes, found.lanes, strict=True)]
    return [*zip(lanes, told, strict=True), *((lane_alone(pull, topic), cloudpulls.seen_alone(pull, listed)) for topic, pull in others.items())]


def unseen_now(agents: list[tuple[dict, dict | None]], last: dict[str, dict]) -> list[str]:
    """Returns:
        The topics of last that no round knows and that agents lack.
    """
    listed = {lane["topic"] for lane, _ in agents}
    return [topic for topic, lane in last.items() if not lane["round"] and topic not in listed]


def kept_of(agents: list[tuple[dict, dict | None]], silent: bool, held: dict) -> dict[str, dict]:
    """Args:
        agents: agents_of().
        silent: whether a search got no answer.

    Returns:
        The entries of the last list that still stand, by topic: what GitHub
        told of them last is all there is.
    """
    last = {lane["topic"]: {**lane, "unread": True} for lane in held["lanes"] if lane["topic"] in held["read"]}
    silenced = [lane["topic"] for lane, told in agents if told is None and holds(lane, last.get(lane["topic"]))]
    return {topic: last[topic] for topic in (*silenced, *(unseen_now(agents, last) if silent else ()))}


def talks_in(held: dict) -> dict[cloudpulls.Key, dict]:
    """Returns:
        The talks of the last list.
    """
    return {(lane["repository"].lower(), lane["pull"]["number"]): {key: lane[key] for key in NOTHING} for lane in held["lanes"] if lane["pull"]}


def entries_of(agents: list[tuple[dict, dict | None]], talks: dict[cloudpulls.Key, dict], kept: dict[str, dict], held: dict, now: float) -> tuple[list[dict], list[dict]]:
    """Args:
        agents: agents_of().
        talks: talks_of().
        kept: kept_of(), which stand as they are.

    Returns:
        (the entry of every agent, the accounts they run on).
    """
    fresh = [entry_of(lane, told, talks, now) for lane, told in agents if lane["topic"] not in kept]
    accounts = cloudshare.accounts_of([*fresh, *kept.values()], held["accounts"], now)
    full = {account["label"] for account in accounts if account["limit_until"]}
    return [*(settled(entry, full, now) for entry in fresh), *kept.values()], accounts


def standing(entries: list[dict], over: dict[str, float], now: float) -> dict:
    """Args:
        over: the ends of the lanes that left the list before.

    Returns:
        {lanes, over}: the entries still on it, by ORDER, then by topic, and
        the ends of all that left it, each a DAY after its end.
    """
    gone = over | {entry["topic"]: entry["ended"] for entry in entries if entry["ended"] is not None and now - entry["ended"] >= DAY}
    return {"lanes": sorted((entry for entry in entries if entry["topic"] not in gone), key=lambda entry: (ORDER.index(entry["state"]), entry["topic"])), "over": gone}


def error_of(silent: bool, listed: cloudpulls.Listed | None) -> str:
    """Returns:
        Why the list is not whole, "" when it is.
    """
    if silent:
        return "GitHub did not answer"
    return "" if listed else NO_LIST


def listing(briefs: list[Path], listed: cloudpulls.Listed | None, held: dict) -> dict:
    """Args:
        held: the last list, NEVER without one.

    Returns:
        The list as --json prints it.
    """
    lanes, over = newest_of(briefs, held["over"])
    found, now = cloudpulls.found(lanes, listed), time.time()
    talks, rate = talks_of(found.pulls, talks_in(held), listed.operator if listed else 0)
    agents = agents_of(lanes, found, listed, held)
    kept = kept_of(agents, found.silent, held)
    entries, accounts = entries_of(agents, talks, kept, held, now)
    silent = bool(lanes or listed) and not found.rate
    return {
        "version": VERSION, "t": held["t"] if silent else now, "error": error_of(silent, listed), **standing(entries, over, now),
        "unread": sorted(entry["topic"] for entry in entries if entry["unread"]),
        "read": {**{topic: held["read"][topic] for topic in kept}, **{entry["topic"]: now for entry in entries if not entry["unread"]}},
        "accounts": accounts, "more": found.more, "cost": cost_of([found.rate, rate]),
    }


def cost_of(rates: list[dict]) -> dict:
    answered = [rate for rate in rates if rate]
    return {"questions": len(answered), "points": sum(rate["cost"] for rate in answered), "left": answered[-1]["remaining"] if answered else None}


def since(moment: float | None, now: float) -> str:
    if moment is None:
        return "–"
    minutes = max(0, int((now - moment) // 60))
    return f"{minutes} min" if minutes < 120 else f"{minutes // 60} h"


def cell(text: str) -> str:
    return text if text else "–"


def row_of(entry: dict, now: float) -> tuple[str, ...]:
    pull, step = entry["pull"], entry["step"]
    asked = next((one["text"] for one in entry["questions"]), "")
    doing = asked or entry["reason"] or (f"{step['done']}/{step['total']} {step['text']}" if step else "–")
    return (entry["state"], entry["topic"], plain(doing, CELL_CHARS), cell(entry["account"]), cell(entry["model"]), since(entry["start"], now), since(entry["pushed"], now),
            f"[#{pull['number']}]({pull['url']})" if pull else "–", pull["checks"] if pull else "–", cell(plain(entry["audit"], CELL_CHARS)), cell(entry["url"]),
            plain(entry["goal"], GOAL_CHARS))


def table_of(entries: list[dict]) -> str:
    rows = (COLUMNS, ("---",) * len(COLUMNS), *(row_of(entry, time.time()) for entry in entries))
    return "\n".join(f"| {' | '.join(row)} |" for row in rows)


def gaps_of(found: dict) -> list[str]:
    """Returns:
        What listing() found and could not list, and each draft that moved on
        after a take-over, a line each.
    """
    lines = (found["error"], *cloudtaken.later_of(found["lanes"]), f"GitHub gave no answer for {', '.join(found['unread'])}" if found["unread"] else "", f"{found['more']} more pull requests are not listed" if found["more"] else "")
    return [line for line in lines if line]


def held_in(file: Path | None) -> dict:
    """Returns:
        The last list in file, NEVER without one of this VERSION.
    """
    try:
        found = json.loads(content(file)) if file else None
    except (ValueError, RecursionError):
        found = None
    return found if isinstance(found, dict) and found.get("version") == VERSION else NEVER


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="cloudstat.py", description="Show every cloud agent as one list (requirements 423 and 438).")
    parser.add_argument("round", nargs="*", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--kept", type=Path)
    args = parser.parse_args(argv)
    briefs, listed = briefs_in(args.round), cloudpulls.listed_in(cloudpulls.LISTED)
    if not args.json and not briefs and listed is None:
        rounds = ", ".join(map(str, args.round)) if args.round else "no round"
        print(f"cloudstat: no brief in {rounds} and no {cloudpulls.LISTED.name}", file=sys.stderr)
        return 2
    found = listing(briefs, listed, held_in(args.kept))
    print(json.dumps(found) if args.json else table_of(found["lanes"]))
    told = gaps_of(found)
    if not args.json:
        told.append(f"{found['cost']['questions']} questions took {found['cost']['points']} points of GitHub, {found['cost']['left']} left this hour")
    print("".join(f"cloudstat: {line}\n" for line in told), end="", file=sys.stderr)
    return 1 if found["unread"] or found["error"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
