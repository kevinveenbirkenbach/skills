#!/usr/bin/env python3
"""
Args:
    propose --successor <agent>: prepares the card that asks the operator
        for the order; the operator's answer starts the sign-off, nobody else.
    start --successor <agent> --message <id> --answer <text>: takes that
        answer, spent before by the agent's own call of operator_message with
        purpose waive, and sends the one security call that names the agent
        and its successor. It asks the hub over the session's own door, which
        no sandbox reaches. The record of a sign-off that is over goes, and
        so does one whose session is gone; hand, answer, check, finish and
        farewell run only in the session that started.
    list [--json]: every card, row, job, helper, office, task, package, pull
        request, watch and clone of the agent, read now. A pull request from
        a fork is listed and counts for nothing.
    hand <line> ... (--to <agent> | --closed <why>): names who takes a line.
    answer <question> <text>: answers one of the fixed questions.
    confirm: run by a successor in its own session, it takes every line that
        is handed to it.
    check: what still stops the sign-off.
    finish: writes the page of the successors once nothing is left. It asks
        the hub, over the same door, which messages the operator signed.
    farewell: the one newsletter at the end.
    window: run by whoever holds the chair once an agent finished. It looks
        whether a point is open again and writes down what it read: an open
        one goes back to the agent, one of a session that is gone becomes a
        task of the chair, and a card that waits already is taken back; with
        none it prepares the card that asks whether the window is closed.
    --as <name>: the name of the calling session, where its runtime gives it
        none; an office it holds has to stand behind it.
    --agent <name>: whose sign-off, this session's own name by default.
    --session <id>: the calling session, where the runtime does not name it.
    --folder <dir>: a folder of the agent no task names; it may be repeated.
    --port <port>: the port of the hub, 8737 by default.

Returns:
    Exit code 0 when done, 1 with the open lines and the next step on stderr.
    A card is printed as {"tool", "arguments"}: the call of the hub the agent
    makes as it stands. A line "wake: SendMessage to <name>: <text>" on
    stderr names a session no program wakes: the agent sends it that text.
    What others wrote is printed escaped, so it begins no line of its own,
    and the text of a wake holds none of it.
    No session, window or process is ended here, and no folder deleted.
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import deciding
import holdings
import looking
import record

PORT = 8737
CLAUDE = "claude-code"
OPEN_SHOWN = 10
RADIO = holdings.SKILLS / "kvb-org-radio" / "scripts" / "radio.py"
RASCI = holdings.SKILLS / "kvb-org-rasci" / "scripts" / "rasci.py"
WAKE = "wake: "


def told(*args: str) -> None:
    """Args:
        args: those of radio.py, last the text, which holds nothing others
            wrote. For each session it cannot wake the radio prints a line,
            which goes on to the agent here.
    """
    done = subprocess.run([sys.executable, str(RADIO), *args], capture_output=True, text=True, check=False, env=os.environ)
    if done.returncode:
        raise record.Refused(f"the radio did not take the message: {holdings.untrusted.escaped(done.stderr)}; nothing else happened, run the step again")
    for line in done.stdout.splitlines():
        if line.startswith(WAKE):
            print(f"{line}: {holdings.plain(args[-1])}\nnext: use the message tool of your runtime to send that text there once", file=sys.stderr)


def filed(task: str, *args: str) -> None:
    done = subprocess.run([sys.executable, str(RASCI), "set", task, *args], capture_output=True, text=True, check=False, env=os.environ)
    if done.returncode:
        raise record.Refused(f"the register did not take {task}: {holdings.untrusted.escaped(done.stderr)}; write the task by hand")


def backed(said: str, sid: str, live: dict[str, str | None]) -> bool:
    """Returns:
        Whether the session holds an office, and none under another name.
    """
    offices = [claim for _, claim in holdings.council.claims() if claim["session"] == sid and not holdings.council.is_stale(claim, live)]
    return bool(offices) and all(holdings.rasci.plain_agent(claim["name"]).casefold() == said.casefold() for claim in offices if claim.get("name"))


def calling(args: argparse.Namespace) -> str:
    """Returns:
        The id of the calling session.

    Raises:
        Refused: --session names one whose runtime says it itself.
    """
    session, runtime = holdings.council.caller(args.session)
    if runtime != CLAUDE and session in holdings.council.live_sessions():
        raise record.Refused(f"the runtime of session {session} names it by itself: run the step in that session, without --session")
    return session


def own_name(args: argparse.Namespace) -> str:
    """Returns:
        The name of the calling session: the one its runtime gives it, else
        the one it says where that is backed().
    """
    sid = calling(args)
    live = holdings.council.live_sessions()
    if live.get(sid):
        return holdings.rasci.plain_agent(live[sid])
    said = holdings.rasci.plain_agent(args.me.strip()) if args.me else ""
    if not said or not backed(said, sid, live):
        raise record.Refused(f"the runtime of session {sid} gives it no name: claim an office with council.py claim, then pass --as with the name of this agent")
    return said


def some(entries: list[dict]) -> str:
    words = "; ".join(f"{holdings.key(entry)} {entry['text']}" for entry in entries[:OPEN_SHOWN])
    return words + (f"; and {len(entries) - OPEN_SHOWN} more, signoff.py list names them" if len(entries) > OPEN_SHOWN else "")


def counted(agent: str, entries: list[dict]) -> str:
    """Returns:
        How many of the entries each kind has and where to read them, without
        a word others wrote. No source gives a loop, so the page names it.
    """
    kinds = collections.Counter(entry["source"] for entry in entries)
    loops = f", {record.path_of(agent, looking.PAGE)} the loops" if kinds["loop"] else ""
    return f"{', '.join(f'{kind} ({number})' for kind, number in kinds.items())}; signoff.py list --agent {shlex.quote(agent)} names them{loops}"


def looked(args: argparse.Namespace) -> holdings.Seen:
    """Returns:
        The agent and every line of it; the folders its caller named are
        kept with the sign-off, so that they are named once.
    """
    agent, found = holdings.agent_of(args.agent), record.read(args.agent)
    if found:
        agent = dataclasses.replace(agent, sessions=agent.sessions | {found["session"]})
    named = sorted({*found.get("folders", []), *(str(folder.resolve()) for folder in args.places.folders)})
    if found and named != found["folders"]:
        record.keep({**found, "folders": named})
    places = args.places._replace(folders=tuple(map(Path, named)))
    return holdings.listed(agent, places)


def lives(session: str) -> bool:
    """Returns:
        Whether the runtime lists the session, or an office it holds says so.
    """
    live = holdings.council.live_sessions()
    return session in live or any(claim["session"] == session and not holdings.council.is_stale(claim, live) for _, claim in holdings.council.claims())


def mine(args: argparse.Namespace) -> dict:
    """Returns:
        The record of the sign-off, for the session that began it.

    Raises:
        Refused: another session calls, or this one has another name now. A
            runtime that names no session gives only the id to compare: the
            office own_name() asks for may be handed over already.
    """
    found = record.started(args.agent)
    session = calling(args)
    if found["session"] != session:
        raise record.Refused(f"session {holdings.plain(found['session'])} of {args.agent} began this sign-off and only it goes on: run the step there; a later agent of the name runs signoff.py propose for an order of its own")
    title = holdings.council.live_sessions().get(session)
    if title and holdings.rasci.plain_agent(title).casefold() != args.agent.casefold():
        raise record.Refused(f"this session is {holdings.plain(title)} and only {args.agent} itself signs off: give the window its name back, then run the step again")
    return found


def spent_orders(args: argparse.Namespace) -> list[str]:
    """Returns:
        The orders of the sign-offs of this name that are over.

    Raises:
        Refused: no order can begin this sign-off, so none is asked for.
    """
    found, session = record.read(args.agent), calling(args)
    if found and not record.over(found, session):
        raise record.Refused(f"the sign-off of {args.agent} has begun already: run signoff.py check")
    if found and "told" not in found and lives(found["session"]):
        raise record.Refused(f"session {holdings.plain(found['session'])} of {args.agent} began a sign-off and still runs: only it goes on, with signoff.py check there; once it has ended, run signoff.py propose again")
    if holdings.rasci.plain_agent(args.successor).casefold() == args.agent.casefold():
        raise record.Refused("an agent is not its own successor: name another one")
    return [*found["spent"], found["order"]] if found else []


def propose(args: argparse.Namespace) -> None:
    deciding.reachable(args.agent)
    spent_orders(args)
    print(json.dumps(deciding.order_card(args.agent, args.successor), indent=1))


def start(args: argparse.Namespace) -> None:
    spent = spent_orders(args)
    if args.message in spent:
        raise record.Refused(f"message {args.message} began an earlier sign-off of {args.agent}, and an order counts once: run signoff.py propose")
    deciding.ordered(args.message, args.answer, args.agent, args.successor)
    session, runtime = holdings.council.caller(args.session)
    told("send", "security", f"{args.agent} signs off for good. {args.successor} takes over. Send nothing new to {args.agent}.")
    record.keep({"agent": args.agent, "successor": args.successor, "order": args.message, "spent": spent, "started": record.now(), "session": session, "runtime": runtime, "owners": {}, "answers": {}, "folders": [], "standing": []})
    print("\n".join(["told everybody; next: signoff.py list, then answer each question:", *(f"  {name}: {words}" for name, words in record.QUESTIONS.items())]))


def show(args: argparse.Namespace) -> None:
    found, seen = record.read(args.agent), looked(args)
    remaining = record.left(found, seen.lines)
    if args.json:
        print(json.dumps([*remaining, *seen.forks], indent=1))
        return
    for entry in (*remaining, *seen.forks):
        owner = found.get("owners", {}).get(holdings.key(entry), {})
        notes = [*entry["marks"], *(["runs now"] if entry["running"] else []), *([f"for {holdings.plain(owner['to'])}"] if "to" in owner else [])]
        print(f"{holdings.key(entry)}  {entry['text']}" + (f"  [{'; '.join(notes)}]" if notes else ""))
    print(f"{len(remaining)} lines" + (f", and {len(seen.forks)} {holdings.FORK}, which nobody has to take" if seen.forks else ""))


def hand(args: argparse.Namespace) -> None:
    mine(args)
    lines = looked(args).lines
    found = record.started(args.agent)
    strangers = set(args.line) - {holdings.key(entry) for entry in lines}
    if strangers:
        raise record.Refused(f"no such line now: {', '.join(map(holdings.plain, sorted(strangers)))}; run signoff.py list")
    owner = {"to": holdings.rasci.plain_agent(args.to)} if args.to else {record.CLOSED: args.closed}
    if args.to and owner["to"].casefold() == args.agent.casefold():
        raise record.Refused(f"{args.agent} leaves and takes nothing: name another agent")
    record.keep({**found, "owners": {**found["owners"], **dict.fromkeys(args.line, owner)}})


def answer(args: argparse.Namespace) -> None:
    found = mine(args)
    if not args.text.strip():
        raise record.Refused("an empty answer is written out: answer \"none\"")
    if args.question == record.PRIVATE and args.text.strip().casefold() != record.NOTHING and not record.WHOLE_PATH.search(args.text):
        raise record.Refused("name each private place by its whole path, from / or ~ on")
    record.keep({**found, "answers": {**found["answers"], args.question: " ".join(args.text.split())}})


def confirm(args: argparse.Namespace) -> None:
    me = own_name(args)
    lines = looked(args).lines
    found = record.started(args.agent)
    mine = [entry for entry in lines if found["owners"].get(holdings.key(entry), {}).get("to", "").casefold() == me.casefold()]
    if not mine:
        raise record.Refused(f"nothing is handed to {holdings.plain(me)}: only the agent a line is for can confirm it, so {args.agent} runs signoff.py hand <line> --to {holdings.plain(shlex.quote(me))} first")
    record.keep({**found, "owners": {**found["owners"], **{holdings.key(entry): {"to": me, "confirmed": record.now(), "marks": entry["marks"]} for entry in mine}}})
    print(f"{holdings.plain(me)} has {len(mine)} lines of {args.agent}")


def checked(args: argparse.Namespace) -> tuple[dict, list[dict]]:
    """Returns:
        The record of the sign-off and every line of the agent.

    Raises:
        Refused: a point is open, or the sign-off is not mine().
    """
    mine(args)
    lines = looked(args).lines
    found = record.started(args.agent)
    reasons = record.stops(found, lines)
    if reasons:
        raise record.Refused("\n".join(reasons))
    return found, lines


def check(args: argparse.Namespace) -> None:
    checked(args)
    print("nothing stops the sign-off; next: signoff.py finish")


def finish(args: argparse.Namespace) -> None:
    found, lines = checked(args)
    known = {(order["id"], order["text"]): order["signed"] for order in found["standing"]}
    orders = [(order, (order["id"], order["text"])) for order in record.standing_orders(holdings.agent_of(args.agent))]
    found["standing"] = [{**order, "signed": known[key] if key in known else deciding.signed(order, found["agent"])} for order, key in orders]
    place = record.path_of(args.agent, looking.PAGE)
    record.write(place, record.page(found, lines))
    record.keep({**{name: value for name, value in found.items() if name != "told"}, "finished": time.time()})
    print(f"page of the successors: {place}\nnext: call the hub tool caller_leave, then signoff.py farewell")


def finished(name: str) -> dict:
    found = record.started(name)
    if "finished" not in found:
        raise record.Refused("the sign-off is not finished: run signoff.py finish first")
    return found


def farewell(args: argparse.Namespace) -> None:
    mine(args)
    found = finished(args.agent)
    if "told" in found:
        raise record.Refused("the newsletter went out already; the window can be closed, which only the operator does")
    told("post", f"{args.agent} signed off. {found['successor']} took over; what went to whom: {record.path_of(args.agent, looking.PAGE)}. The chair asks about the window: signoff.py window --agent {shlex.quote(args.agent)}")
    record.keep({**found, "answers": {**found["answers"], record.PRIVATE: record.veiled(found["answers"][record.PRIVATE])}, "told": record.now()})
    print("This window can be closed. Only the operator closes it; this skill ends nothing.")


def passed_on(found: dict, left: list[dict]) -> list[dict]:
    """Args:
        left: the open points of the last look.

    Returns:
        Those the agent itself has to end. Each new owner that confirmed a
        point before it changed is told to look at it again.
    """
    owners = {}
    for entry in left:
        owner = found["owners"].get(holdings.key(entry), {})
        owners.setdefault(owner["to"] if "confirmed" in owner else "", []).append(entry)
    own = owners.pop("", [])
    for name, entries in owners.items():
        told("send", "call", "--to", name, f"What you took over from {found['agent']} changed after you confirmed it: {counted(found['agent'], entries)}. Look at it, then run signoff.py confirm --agent {shlex.quote(found['agent'])} again.")
    return own


def to_the_chair(args: argparse.Namespace, own: list[dict]) -> str:
    task = f"work/signoff-{record.slug(args.agent)}"
    filed(task, "--title", f"What {args.agent} left open: {counted(args.agent, own)}", "--status", "queued", "--worker", own_name(args))
    return f"what it left is your task {task} now: {some(own)}"


def still_held(args: argparse.Namespace, own: list[dict], alive: bool, unseen: bool) -> None:
    """Args:
        own: the points the agent itself has to end.
        alive: whether its session runs.
        unseen: whether its runtime tells no program so.
    """
    if alive or unseen:
        told("send", "call", "--to", args.agent, f"Your window stays open, you still hold: {counted(args.agent, own)}. Hand each over or end it, then run signoff.py finish again.")
    if alive:
        raise record.Refused(f"no card, {args.agent} still holds {some(own)}; it was told, so run this again once it finished anew")
    gone = f"nobody can see whether {args.agent} still runs; it was told" if unseen else f"the session of {args.agent} is gone"
    print(f"{gone}, so there is no card; {to_the_chair(args, own)}")


def taken_back(args: argparse.Namespace) -> None:
    """Returns:
        Nothing. Each card that still asks the operator to close this window
        is named with the call of the hub that takes it back.
    """
    agent = holdings.agent_of(args.agent)
    for card in args.places.hub("/api/match")["cards"]:
        if agent.called(card.get("window")):
            print(f"card {card['ref']} still asks the operator to close this window: make the printed call now; only the agent that laid the card can", file=sys.stderr)
            print(json.dumps({"tool": "decision_withdraw", "arguments": {"id": card["ref"], "reason": f"{args.agent} holds open work again"}}))


def window(args: argparse.Namespace) -> None:
    found = finished(args.agent)
    left, look = looking.taken(found, looked(args))
    if left:
        taken_back(args)
    own = passed_on(found, left)
    unseen = found["runtime"] != CLAUDE
    alive = found["session"] in holdings.council.live_sessions()
    if own:
        still_held(args, own, alive, unseen)
        return
    if left:
        raise record.Refused(f"no card, {some(left)} changed after its new owner confirmed; that one was told, so run this again once it confirmed anew")
    if unseen:
        print(f"nothing is open, and no program sees whether a window of {args.agent} still runs: there is no card, its last message told the operator")
        return
    if not alive:
        print(f"the session of {args.agent} is gone and nothing is open: there is nothing to do")
        return
    print(json.dumps({"tool": "window_request", "arguments": {"agent": args.agent, "look": look}}))


def parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--agent")
    shared.add_argument("--session")
    shared.add_argument("--folder", type=Path, action="append", default=[])
    shared.add_argument("--port", type=int)
    shared.add_argument("--as", dest="me")
    found = argparse.ArgumentParser(description="End an agent for good, with a successor for everything it holds.")
    steps = found.add_subparsers(dest="step", required=True)
    made = {step.__name__: steps.add_parser(name, parents=[shared]) for name, step in STEPS.items()}
    for step in STEPS.values():
        made[step.__name__].set_defaults(run=step)
    made["propose"].add_argument("--successor", required=True)
    made["start"].add_argument("--successor", required=True)
    made["start"].add_argument("--message", required=True)
    made["start"].add_argument("--answer", required=True)
    made["show"].add_argument("--json", action="store_true")
    made["hand"].add_argument("line", nargs="+")
    owner = made["hand"].add_mutually_exclusive_group(required=True)
    owner.add_argument("--to")
    owner.add_argument("--closed")
    made["answer"].add_argument("question", choices=record.QUESTIONS)
    made["answer"].add_argument("text")
    return found


STEPS = {
    "propose": propose, "start": start, "list": show, "hand": hand, "answer": answer, "confirm": confirm, "check": check, "finish": finish,
    "farewell": farewell, "window": window,
}


def main() -> int:
    args = parser().parse_args()
    try:
        args.agent = holdings.rasci.plain_agent(args.agent.strip()) if args.agent else own_name(args)
        args.places = holdings.Places(holdings.asked(PORT if args.port is None else args.port), tuple(args.folder))
        with record.held(args.agent):
            args.run(args)
    except record.Refused as error:
        print(f"signoff: {error}\nnext: only what this says goes on from here", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"signoff: {holdings.untrusted.escaped(error)}\nnext: repair what the line names, then run the same step again", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
