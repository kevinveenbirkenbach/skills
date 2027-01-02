#!/usr/bin/env python3
"""
Args:
    propose ROUND: print ROUND of cloud_round.py as a waiting list: each lane
        with task, the task of the register or "", session, the finished
        session that knows it best or "" for a new one, and why, the reason
        in one sentence. Whoever orders the work may change the three.
    approve LIST --claude PATH: put every lane of LIST on the approved list;
        a row of the operator that pins LIST runs it, never an agent. A topic
        that waits already takes the new text.
    withdraw TOPIC: take a task off the approved list; what works goes on. A
        start without a sign of life gives its place back, which only a row
        of the operator does: somebody looked for its session before.
    fill --board FILE --claude-seconds S --within S: start waiting tasks as
        long as places are free and WITHIN has not passed. FILE is what the
        hub keeps of the board, its limits and lanes. One start may take
        CLAUDE-SECONDS.
    measure LABEL: note the use of the account LABEL out of the JSON on stdin
        that Claude Code gives its status line.
    show: print the approved list as it stands.

Output:
    fill and show print one line per task: state, topic, reason. The same
    stands in cloud-queue.json for the hub.

Exit codes:
    0 done, 2 refused or usage error, 3 a start failed.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import signal
import sys
import time
from pathlib import Path

import cloud_door as door
import cloud_reuse
import cloud_round as rounds
import package_settings
import startlog
import waitingapproval as approval
import waitingfacts
import waitinglist as waiting

SHOWN = ("topic", "task", "repository", "branch", "account", "model", "session", "why", "owner", "goal", "folder", "sha256")
FAILED_START = 3


def sessions(home: Path) -> list[dict]:
    """Returns:
        The finished sessions of every round; it only reads, so an agent of
        the line may ask too.
    """
    return cloud_reuse.finished_sessions(sorted(waitingfacts.council().glob(waitingfacts.ROUNDS)), waitingfacts.listed_in(home), door.packages_in(home))


def fits(task: dict, ledger: dict, known: dict[str, dict], facts: waiting.Facts) -> None:
    """Args:
        known: the finished sessions by address.

    Raises:
        Refused: the topic works already, had a session before, or names one
            that has not ended or belongs to another repository.
    """
    topic, session = task["topic"], task["session"]
    if topic in ledger["starts"] and waiting.unended(topic, ledger["starts"][topic], facts):
        start = waiting.settled(topic, ledger["starts"][topic], facts)
        raise rounds.Refused(f"{topic}: {waiting.silence_of(start)}" if start["silent"] else f"{topic} works already")
    if session and (session not in known or known[session]["repository"].lower() != task["repository"].lower()):
        raise rounds.Refused(f"{topic}: {session} is no finished session of a round in {task['repository']}")
    if not session and (waiting.known_before(task, facts) or startlog.session_in(approval.log_of(task))):
        raise rounds.Refused(f"{topic} had a session before; name it as session or give the new work another topic")


def is_over(task: dict, ledger: dict, facts: waiting.Facts) -> bool:
    at = waiting.start_of(task, ledger["starts"])["at"]
    return at is not None and waiting.ended_since(task["topic"], at, facts) != ""


def cmd_propose(args: argparse.Namespace) -> int:
    raw = json.loads(args.round.read_text(encoding="utf-8"))
    _, _, lanes = rounds.round_of(raw, args.round)
    known = sessions(door.home())
    found = [dict(zip(("session", "why"), cloud_reuse.nearest(lane, cloud_reuse.files_in(lane["text"]), known), strict=True)) for lane in lanes]
    print(json.dumps({**raw, "lanes": [{**lane, "task": "", **near} for lane, near in zip(raw["lanes"], found, strict=True)]}, indent=2, ensure_ascii=False))
    return 0


def joined(home: Path, tasks: list[dict], claude: str, now: float) -> int:
    """Puts tasks on the approved list after those that wait there; one that is over leaves it.

    Returns:
        How many tasks the list holds now.
    """
    with door.alone(home):
        ledger, facts = door.ledger_in(home), waitingfacts.facts_in(home, {task["account"] for task in tasks}, {}, now)
        known = {session["session"]: session for session in sessions(home)}
        for task in tasks:
            fits(task, ledger, known, facts)
        topics = {task["topic"] for task in tasks}
        before = [task for task in approval.held_list(home)["tasks"] if task["topic"] not in topics and not is_over(task, ledger, facts)]
        whole = approval.lined_up(before, tasks, now)
        door.write(home / approval.LIST, {"v": 1, "claude": claude, "tasks": whole})
    return len(whole)


def cmd_approve(args: argparse.Namespace) -> int:
    door.by_operator("approves a waiting list")
    tasks = approval.planned(args.list)
    print(f"{len(tasks)} tasks approved, {joined(door.home(), tasks, rounds.program_of(args.claude), time.time())} on the list")
    return 0


def quiet(home: Path, topic: str, ledger: dict) -> bool:
    """Returns:
        Whether a start of topic stands without a sign of life, on the list
        or not, also one of a round that showed no session address.
    """
    start = ledger["starts"].get(topic)
    return start is not None and start["at"] is not None and waiting.quiet(topic, start, waitingfacts.facts_in(home, set(), {}, time.time()))


def released(home: Path, topic: str, ledger: dict) -> None:
    """Gives back the place of a start somebody looked for, so that its topic can be approved anew."""
    start = ledger["starts"].pop(topic)
    ledger["working"] = [name for name in ledger["working"] if name != topic]
    door.write(home / door.QUEUE, ledger)
    door.freed(home, topic)
    set_aside({"folder": start["folder"], "topic": topic}, int(start["at"]))


def ended_run(folder: Path) -> contextlib.AbstractContextManager:
    """Returns:
        The round in folder held for this program alone, so that no run of it
        is still about to start what is withdrawn; nothing for one that is gone.
    """
    return rounds.alone(folder, fcntl.LOCK_EX) if folder.is_dir() else contextlib.nullcontext()


def cmd_withdraw(args: argparse.Namespace) -> int:
    home = door.home()
    with door.alone(home):
        held, ledger = approval.held_list(home), door.ledger_in(home)
        left = [task for task in held["tasks"] if task["topic"] != args.topic]
        off = len(left) == len(held["tasks"])
        try:
            silent = quiet(home, args.topic, ledger)
        except door.Closed:
            if off:
                raise
            silent = False
        if silent:
            door.by_operator("frees the place of a start without a sign of life")
        elif off:
            raise rounds.Refused(f"{args.topic} is not on the approved list and no start of it is without a sign of life")
        with ended_run(Path(ledger["starts"][args.topic]["folder"])) if silent else contextlib.nullcontext():
            door.write(home / approval.LIST, {**held, "tasks": left})
            if silent:
                released(home, args.topic, ledger)
    print(f"{args.topic} is off the list{', its place is free with the next list of the agents' if silent else ''}")
    return 0


def standing(task: dict, start: dict, facts: waiting.Facts) -> tuple[str, str]:
    """Returns:
        waitinglist.state_of() of the task; one that waits is held by a
        changed text and by a session its start log names, and one on its way
        to a finished session says when its text changed.
    """
    state, reason = waiting.state_of(task, start, facts)
    if state == waiting.STARTS and task["session"]:
        return state, approval.text_of(task)[1] or reason
    if state != waiting.WAITS:
        return state, reason
    if changed := approval.text_of(task)[1]:
        return waiting.CHANGED, changed
    return (state, reason) if task["session"] else logged(task, reason)


def logged(task: dict, reason: str) -> tuple[str, str]:
    """Returns:
        (state, reason) of a task that waits for a new session, by its log.
    """
    try:
        earlier = startlog.session_in(approval.log_of(task))
    except OSError as error:
        return waiting.CHANGED, f"its start log cannot be read, so it alone does not start: {error}"
    return (waiting.BEFORE, "its start log names a session already") if earlier else (waiting.WAITS, reason)


def row_of(task: dict, start: dict, facts: waiting.Facts, said: tuple[str, str]) -> dict:
    """Args:
        said: (state, reason) of the task.

    Returns:
        What the hub shows of the task; holds says whether its start takes a
        place, also one nobody hears of.
    """
    state, reason = said
    return {
        **{name: task[name] for name in SHOWN}, "place": task["place"], "approved": task["approved"], "lane": waiting.lane_of(waiting.pin_of(task, facts.pins)),
        "state": state, "reason": reason, "started": start["at"], "url": start["url"], "holds": waiting.stands(task["topic"], start, facts),
    }


def looked(tasks: list[dict], starts: dict[str, dict], facts: waiting.Facts) -> list[dict]:
    """Args:
        starts: settled() of each task.

    Returns:
        row_of() each task, those that wait in the order they start in.
    """
    rows = [row_of(task, starts[task["topic"]], facts, standing(task, starts[task["topic"]], facts)) for task in tasks]
    return sorted(rows, key=lambda row: waiting.order_of(row, facts.pins))


def taken_off(tasks: list[dict], starts: dict[str, dict], facts: waiting.Facts) -> list[dict]:
    """Returns:
        row_of() each start without a sign of its end that is no task of the
        list: withdrawn at work, or of a round.
    """
    rows = []
    for topic in sorted(starts.keys() - {task["topic"] for task in tasks}):
        task, start = {**dict.fromkeys(SHOWN, ""), "topic": topic, "folder": starts[topic]["folder"], "place": 0, "approved": None}, starts[topic]
        state, reason = waiting.state_of(task, start, facts)
        why = reason if reason or start["approved"] is None else "it is not on the list and holds a place"
        rows.append({**row_of(task, start, facts, (state, why)), "task": topic})
    return rows


def busy_in(rows: list[dict], starts: dict[str, dict], facts: waiting.Facts) -> set[str]:
    """Returns:
        Every session a start works in, also one that is off the list.
    """
    named = {row["session"] for row in rows if row["session"] and row["state"] in waiting.AT_WORK}
    return named | {start["url"] for topic, start in starts.items() if start["url"] and waiting.unended(topic, start, facts)}


def chosen(rows: list[dict], starts: dict[str, dict], facts: waiting.Facts) -> dict | None:
    """Gives each waiting row the reason it waits for.

    Returns:
        The first one that can take a free place, None without one.
    """
    busy = busy_in(rows, starts, facts)
    first = None
    for row in rows:
        if row["state"] != waiting.WAITS:
            continue
        row["reason"] = waiting.held_back(row, starts[row["topic"]], busy, facts) or row["reason"]
        if first is None and not waiting.held_back(row, starts[row["topic"]], busy, facts):
            first = row
    return first


def grown(home: Path, limit: int, silent: bool, now: float) -> dict:
    places = door.grown(door.places_in(home), limit, now)
    if silent:
        places = door.pushed_back(places, now)
    door.write(home / door.LIMIT, places)
    return places


def lanes_in(facts: waiting.Facts) -> dict[str, str]:
    """Returns:
        The lane of each agent of the host's list.
    """
    return {topic: waiting.lane_of(waiting.pin_of({"task": "", "topic": topic}, facts.pins)) for topic in facts.agents}


def off_list(tasks: list[dict], starts: dict[str, dict]) -> dict[str, dict]:
    """Returns:
        Each start of a topic that is no task of the list.
    """
    listed = {task["topic"] for task in tasks}
    return {topic: start for topic, start in starts.items() if topic not in listed and start["at"] is not None}


def settle(tasks: list[dict], starts: dict[str, dict], facts: waiting.Facts) -> tuple[dict[str, dict], bool]:
    """Returns:
        (waitinglist.settled() of every task, whether a start fell silent
        since the last look). A start that is no task of the list stays until
        a sign of its end, also without a place: nothing starts beside it.
    """
    off = off_list(tasks, starts)
    before = {**{task["topic"]: waiting.start_of(task, starts) for task in tasks}, **off}
    now = {topic: waiting.settled(topic, start, facts) for topic, start in before.items()}
    fell = any(start["silent"] and not before[topic]["silent"] for topic, start in now.items())
    return {topic: start for topic, start in now.items() if topic not in off or waiting.unended(topic, start, facts)}, fell


def look(home: Path, board: object, ledger: dict, now: float) -> dict | None:
    """Brings ledger up to date and writes it, for the door counts by it; whoever calls it holds the door.

    Returns:
        The row of the task that can take the next place, None without one.

    Raises:
        door.Closed: a source is silent, so nothing may start; what was
            learned before stands in ledger.
    """
    tasks = approval.held_list(home)["tasks"]
    facts = waitingfacts.facts_in(home, {task["account"] for task in tasks}, {}, now)
    starts, silent = settle(tasks, ledger["starts"], facts)
    ledger |= {"starts": starts, "working": sorted(topic for topic, start in starts.items() if waiting.stands(topic, start, facts))}
    facts = facts._replace(pins=waitingfacts.pins_in(board))
    rows = looked(tasks, starts, facts)
    ledger |= {"tasks": [*rows, *taken_off(tasks, starts, facts)], "accounts": sorted(facts.use.values(), key=lambda row: row["label"]), "lanes": lanes_in(facts)}
    row = chosen(rows, starts, facts)
    places = grown(home, waitingfacts.limit_in(board), silent, now)
    ledger |= {"limit": places["limit"], "places": places["places"]}
    door.write(home / door.QUEUE, ledger)
    return row


def take(home: Path, board: object, taking: bool) -> dict | None:
    """Looks at every task once and takes the place of the next one, all under the door's lock.

    Args:
        board: waitingfacts.board_in().
        taking: False to look and write down what stands, True to start.

    Returns:
        The task to start with its text, None when none can.
    """
    with door.alone(home):
        now, ledger, reason, task = time.time(), door.ledger_in(home), "", None
        try:
            row = look(home, board, ledger, now)
            if row is not None and not taking:
                door.room(home, row["topic"], now)
            elif row is not None:
                task = approved(home, row["topic"])
                door.admitted(home, row["topic"], now)
                row |= {"state": waiting.STARTS, "reason": "", "started": now}
                ledger["starts"][row["topic"]] |= {"folder": task["folder"], "at": now, "clock": door.clock(), "aged": 0, "url": "", "reason": ""}
                ledger["working"] = sorted({*ledger["working"], row["topic"]})
        except door.Closed as error:
            task, reason = None, str(error)
        door.write(home / door.QUEUE, {**ledger, "v": 1, "at": now, "reason": reason})
        return task


def approved(home: Path, topic: str) -> dict:
    """Returns:
        The task topic of the approved list with its text as approved.

    Raises:
        door.Closed: the text changed since the look.
    """
    held = approval.held_list(home)
    task = next(task for task in held["tasks"] if task["topic"] == topic)
    lane, changed = approval.text_of(task)
    if changed:
        raise door.Closed(f"{topic}: {changed}")
    return {**task, **lane, "claude": held["claude"]}


def set_aside(task: dict, at: int) -> None:
    """Keeps the log of a withdrawn start under another name; one that stays holds its task alone."""
    log = approval.log_of(task)
    with contextlib.suppress(OSError):
        if log.is_file() and not log.is_symlink():
            log.rename(log.with_name(f"{task['topic']}.withdrawn-{at}.log"))


def failed(home: Path, topic: str, trouble: str) -> None:
    """Writes into the ledger that a start brought no session; its place is free again."""
    door.given_back(home, topic, lambda start: waiting.failed(start, trouble, time.time()))


def started(task: dict, args: argparse.Namespace) -> str:
    """Returns:
        The address of the session the task works in: a new one, or the
        finished one it goes to, whose line the hub's timer calls.

    Raises:
        rounds.Failed: no session came of it.
        rounds.Refused: a run of cloud_round.py holds the folder, or the
            repository is private since the approval and the task may be an
            audit or a review of it.
        OSError: a link or a pipe lies in place of the log.
    """
    folder, log = Path(task["folder"]), approval.log_of(task)
    rounds.lanerules.stays_here(task)
    with rounds.alone(folder, fcntl.LOCK_SH):
        startlog.begun(log, task["account"], task)
        if task["session"]:
            door.nofollow().append(folder, log, f"{task['session']}\n", 0o644)
            return task["session"]
        with rounds.clones() as root:
            return rounds.start(task, root, log, argparse.Namespace(claude=task["claude"], seconds=args.claude_seconds))


def filled(home: Path, board: object, args: argparse.Namespace) -> int:
    """Returns:
        FAILED_START once a start failed: the platform or the host has a
        trouble the next task may meet too; the next run goes on. 0 else.
    """
    until = time.monotonic() + args.within
    while time.monotonic() < until and (task := take(home, board, True)) is not None:
        try:
            url = started(task, args)
        except rounds.Unclear as error:
            door.noted(home, task["topic"], {"reason": str(error)})
            return FAILED_START
        except (OSError, ValueError, rounds.Failed, rounds.Refused) as error:
            failed(home, task["topic"], str(error))
            return FAILED_START
        door.noted(home, task["topic"], {"url": url, "failed": 0})
    return 0


def standings(home: Path, ledger: dict) -> list[dict]:
    """Returns:
        The rows of the last look that still count, and one for each task
        approved since.
    """
    tasks = {task["topic"]: task["approved"] for task in approval.held_list(home)["tasks"]}
    rows = [row for row in ledger.get("tasks") or [] if tasks.get(row["topic"]) == row["approved"]]
    new = tasks.keys() - {row["topic"] for row in rows}
    return [*rows, *({"topic": topic, "state": waiting.WAITS, "reason": "nobody looked at it since its approval"} for topic in tasks if topic in new)]


def said(home: Path) -> None:
    ledger = door.ledger_in(home)
    if ledger.get("reason"):
        print(ledger["reason"])
    for row in standings(home, ledger):
        print(f"{row['state']}: {row['topic']}{': ' if row['reason'] else ''}{row['reason']}")


def cmd_fill(args: argparse.Namespace) -> int:
    signal.signal(signal.SIGTERM, lambda number, _: sys.exit(128 + number))
    package_settings.held(Path(door.helper("councilroot").root()))
    board, home = waitingfacts.board_in(args.board), door.home()
    code = filled(home, board, args)
    take(home, board, False)
    said(home)
    return code


def cmd_measure(args: argparse.Namespace) -> int:
    if not rounds.ACCOUNT.fullmatch(args.label):
        raise rounds.Refused("LABEL is a label such as account-1, never an address")
    waitingfacts.measured(door.home(), args.label, waitingfacts.answered(sys.stdin.read()), time.time())
    return 0


def cmd_show(_args: argparse.Namespace) -> int:
    said(door.home())
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="cloud_waiting.py", description="The waiting list of cloud agents: one approval, starts as places get free (requirement 480).")
    commands = parser.add_subparsers(required=True)
    for name, command, words in (("propose", cmd_propose, ("round",)), ("approve", cmd_approve, ("list",)), ("withdraw", cmd_withdraw, ("topic",)), ("fill", cmd_fill, ()), ("measure", cmd_measure, ("label",)), ("show", cmd_show, ())):
        sub = commands.add_parser(name)
        sub.set_defaults(command=command)
        for word in words:
            sub.add_argument(word, type=Path if word in ("round", "list") else str)
        if name == "approve":
            sub.add_argument("--claude", required=True)
        if name == "fill":
            sub.add_argument("--board", type=Path, required=True)
            sub.add_argument("--claude-seconds", type=float, required=True)
            sub.add_argument("--within", type=float, required=True)
    args = parser.parse_args(argv)
    try:
        return args.command(args)
    except (OSError, ValueError, door.Closed, rounds.Refused) as error:
        print(f"cloud_waiting: refused: {error}; see cloud_waiting.py --help", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
