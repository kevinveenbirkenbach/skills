"""The one door of cloud_round.py and cloud_waiting.py: how many cloud agents may be open."""

from __future__ import annotations

import contextlib
import fcntl
import functools
import importlib.util
import json
import os
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

ORGANIZE = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts"
ROOTS = ORGANIZE / "councilroot.py"
STEP = "cloud-step.json"
STARTS = "cloud-starts.json"
AGENTS = "cloud-agents.json"
RULES = "cloud-rules.json"
LIMIT = "cloud-limit.json"
MOST = 25
PACKAGES = "cloud-store.json"
QUEUE = "cloud-queue.json"
LOCK = "cloud-door.lock"
STEPS = {"one": 1, "five": 5, "all": None}
CLOSED = "one"
STOPPED = ("on", "partly")
OVER = frozenset({"merged", "closed", "done", "handed over", "failed", "start failed", "not started", "wrong user"})
UNSTARTED = frozenset({"not started", "start failed"})
FRESH = {"approved": None, "folder": "", "at": None, "clock": None, "aged": 0, "url": "", "silent": False, "failed": 0, "again": 0, "reason": ""}
NUMBER = (int, float)
START_FORM = {"approved": (*NUMBER, type(None)), "folder": str, "at": (*NUMBER, type(None)), "clock": (*NUMBER, type(None)), "aged": NUMBER, "url": str, "silent": bool, "failed": int, "again": NUMBER, "reason": str}
AGENT_MARKERS = ("CLAUDECODE", "SANDBOX_RUNTIME", "CODEX_SESSION_ID", "GEMINI_CLI")
DAY = 86400
STARTING = 180
BEHIND = 2
GROW = 600


class Closed(Exception):
    pass


def clock() -> float:
    """Returns:
        The seconds this machine runs, asleep too where the system counts
        that; no change of the wall clock moves it, a restart begins it anew.
    """
    return time.clock_gettime(time.CLOCK_BOOTTIME if hasattr(time, "CLOCK_BOOTTIME") else time.CLOCK_MONOTONIC)


def helper(name: str) -> ModuleType:
    """Returns:
        The module name of kvb-org-organize.
    """
    spec = importlib.util.spec_from_file_location(f"kvb_cloud_door_{name}", ORGANIZE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.cache
def nofollow() -> ModuleType:
    return helper("nofollow")


def home() -> Path:
    """Returns:
        The folder no sandboxed agent can write: STEP of the operator, STARTS
        the list does not show yet, LIMIT of the waiting list, and AGENTS,
        PACKAGES and RULES of the host's timer.
    """
    return Path(helper("councilroot").durable()) / "github"


def read(file: Path) -> dict | None:
    """Returns:
        The JSON object in file, None for a missing or broken one and for a
        link or a pipe in its place.
    """
    try:
        found = json.loads(nofollow().read_text(file.parent.resolve(), file.parent.resolve() / file.name))
    except (OSError, ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def held(file: Path) -> dict:
    return read(file) or {}


def write(file: Path, data: dict) -> None:
    staged = file.with_name(f".{file.name}.{os.getpid()}")
    staged.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
    os.replace(staged, file)


@contextlib.contextmanager
def alone(folder: Path) -> Iterator[None]:
    """Holds the door for one look, so two rounds never both take the last place."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / LOCK).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def step_of(folder: Path) -> str:
    """Returns:
        The step of the opening; CLOSED for a missing or broken file.
    """
    word = held(folder / STEP).get("step")
    return word if isinstance(word, str) and word in STEPS else CLOSED


def by_operator(deed: str) -> None:
    """Raises:
        Closed: an agent asks for what only a row of the operator does.
    """
    if any(os.environ.get(name) for name in AGENT_MARKERS):
        raise Closed(f"only a row of the operator {deed}, never an agent")


def set_step(folder: Path, word: str) -> None:
    by_operator("changes the step")
    with alone(folder):
        write(folder / STEP, {"v": 1, "step": word, "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")})


def stop_of(folder: Path) -> str:
    """Returns:
        Why the stop keeps every round shut, "" when it does not. Without a
        file nobody ever stopped the agents; a broken one may hide a stop.
    """
    if not (folder / RULES).exists():
        return ""
    word = held(folder / RULES).get("stop")
    if word in STOPPED:
        return f"the emergency stop is {word}"
    return "" if word == "off" else f"{folder / RULES} does not say whether the emergency stop is on"


def states_of(agent: dict) -> set[str]:
    """Returns:
        The state the list shows of an agent and the one its status tells,
        which an open question hides.
    """
    status = agent.get("status")
    said = status.get("state") if isinstance(status, dict) else None
    return {agent["state"], *([said.replace("-", " ")] if isinstance(said, str) else [])}


def running(agent: dict) -> bool:
    return not states_of(agent) & OVER


def grown(before: dict, limit: int, now: float) -> dict:
    """Args:
        before: what LIMIT held, {} for the first look.
        limit: the limit of the column Remote.

    Returns:
        {limit, places, at}: how many remote agents may be open now. They
        begin BEHIND the limit and get one more every GROW seconds, because
        the platform refuses starts near its bound; places that stood at the
        limit follow a raise by one at once.
    """
    first = max(min(limit, 1), limit - BEHIND)
    if not before:
        return {"limit": limit, "places": first, "at": now}
    full = before["places"] >= before["limit"]
    steps = int(limit > before["limit"]) if full else max(0, int((now - before["at"]) // GROW))
    places = min(limit, max(first, before["places"] + steps))
    if places == before["places"]:
        return {"limit": limit, "places": places, "at": before["at"]}
    return {"limit": limit, "places": places, "at": now if full or places != before["places"] + steps else before["at"] + steps * GROW}


def pushed_back(places: dict, now: float) -> dict:
    """Returns:
        places after a refused start: one less, and the next one comes back
        after GROW seconds.
    """
    first = max(min(places["limit"], 1), places["limit"] - BEHIND)
    return {**places, "places": max(first, places["places"] - 1), "at": now}


def packages_in(folder: Path) -> dict[str, dict]:
    """Returns:
        The newest package of each topic, none before the first look.
    """
    return held(folder / PACKAGES).get("packages") or {}


def handed_in(packages: dict, topic: str, since: float | None) -> bool:
    """Args:
        packages: packages_in().
        since: the start of the agent, None while nobody knows it.

    Returns:
        Whether the agent handed in its last package: its place is free.
    """
    package = packages.get(topic)
    return package is not None and package["finished"] and (since is None or package["at"] >= since)


def at_work(listed: dict, packages: dict) -> set[str]:
    return {agent["topic"] for agent in listed["lanes"] if running(agent) and not handed_in(packages, agent["topic"], agent.get("start"))}


def open_agents(listed: dict, starts: dict, packages: dict) -> set[str]:
    """Args:
        listed: the list of the host's timer.
        starts: when each topic started, by topic.
        packages: as handed_in() takes them.

    Returns:
        The topics of the open agents: those of the list, and every start
        the list is too old to know, does not name or saw before it had a
        session. A silent one counts, one whose last package is there does not.
    """
    named = {agent["topic"] for agent in listed["lanes"]} | set(listed["over"])
    unseen = {name for name, at in starts.items() if not handed_in(packages, name, at) and (at > listed["checked"] - STARTING or name not in named)}
    return at_work(listed, packages) | unseen


def whole(ledger: dict) -> bool:
    """Returns:
        Whether ledger names the topics at work and each start with every
        field of FRESH in its form.
    """
    starts, working = ledger.get("starts"), ledger.get("working")
    if not isinstance(starts, dict) or not isinstance(working, list) or not all(isinstance(topic, str) for topic in working):
        return False
    return all(isinstance(start, dict) and all(name in start and isinstance(start[name], form) for name, form in START_FORM.items()) for start in starts.values())


def clocked(starts: object) -> object:
    """Returns:
        starts, each one an earlier version wrote without its clock with None
        and no age.
    """
    return {topic: {"clock": None, "aged": 0, **start} if isinstance(start, dict) else start for topic, start in starts.items()} if isinstance(starts, dict) else starts


def aged(start: dict) -> dict:
    """Returns:
        start, begun now at the latest, with the seconds since its last look
        added to its age by clock(); what passed between that look and a
        restart of the machine counts nothing.
    """
    if start["at"] is None:
        return start
    now = clock()
    return {**start, "at": min(start["at"], time.time()), "clock": now, "aged": start["aged"] + max(0, now - (now if start["clock"] is None else start["clock"]))}


def ledger_in(folder: Path) -> dict:
    """Returns:
        What is known of each start, {starts, working} at least: by topic
        what FRESH names, and every topic whose start holds a place, also one
        without a sign of life, whose session may run; each start aged().

    Raises:
        Closed: the ledger is there and cannot be read: a start it holds
            would happen twice.
    """
    file = folder / QUEUE
    if not os.path.lexists(file):
        return {"starts": {}, "working": []}
    ledger = held(file)
    ledger |= {"starts": clocked(ledger.get("starts"))}
    if not whole(ledger):
        raise Closed(f"{file} cannot be read, so nobody knows which starts hold a place and nothing new starts")
    return ledger | {"starts": {topic: aged(start) for topic, start in ledger["starts"].items()}}


def counted(folder: Path, starts: dict) -> set[str]:
    """Returns:
        open_agents() and the starts at work by the ledger, which knows of
        some the list of the timer calls over, as those of a round nobody saw
        the address of; one without a sign of life for longer than it holds
        its place is none, though the list shows it.
    """
    ledger = ledger_in(folder)
    working = set(ledger["working"]) | {topic for topic, start in ledger["starts"].items() if topic in starts and start["approved"] is None and not start["url"]}
    given_up = {topic for topic, start in ledger["starts"].items() if start["silent"]} - working
    return (open_agents(held(folder / AGENTS), starts, packages_in(folder)) - given_up) | working


def places_in(folder: Path) -> dict:
    """Returns:
        {limit, places, at} as grown() wrote it, {} for a file that does not
        hold three numbers, so that it bounds nothing by itself.
    """
    found = held(folder / LIMIT)
    whole = all(isinstance(found.get(name), int) and not isinstance(found[name], bool) for name in ("limit", "places"))
    return found if whole and isinstance(found.get("at"), (int, float)) else {}


def bound_of(folder: Path) -> tuple[int, str]:
    """Returns:
        (how many agents may be open, whose word that is): the smaller one of
        the step of the opening, the places of the waiting list and MOST,
        which counts also while no file bounds them (480).
    """
    step, places = step_of(folder), places_in(folder)
    bounds = [(STEPS[step], f"the opening is at step {step}, which allows {STEPS[step]}")] if STEPS[step] is not None else []
    if places:
        bounds.append((places["places"], f"{places['places']} places are free to use below the limit {places['limit']} of Remote"))
    return min([*bounds, (MOST, f"at most {MOST} remote agents work at once (requirement 480)")], key=lambda bound: bound[0])


def recent(folder: Path, now: float) -> dict[str, float]:
    """Returns:
        The starts of the last DAY by the wall clock or by their age.
    """
    young = {name for name, start in ledger_in(folder)["starts"].items() if start["at"] is not None and start["aged"] < DAY}
    return {name: at for name, at in held(folder / STARTS).items() if isinstance(at, (int, float)) and (now - at < DAY or name in young)}


def room(folder: Path, topic: str, now: float) -> dict[str, float]:
    """Args:
        topic: the lane that wants a place, whose own earlier try is no
            agent; whoever asks holds the door with alone().

    Returns:
        recent(), once a place is free for topic.

    Raises:
        Closed: the stop is on, no place is left, or nobody knows how many
            agents are open.
    """
    if reason := stop_of(folder):
        raise Closed(reason)
    starts = recent(folder, now)
    limit, word = bound_of(folder)
    try:
        count = len(counted(folder, starts) - {topic})
    except (KeyError, TypeError, AttributeError) as error:
        raise Closed(f"{word}, and {folder / AGENTS} does not say how many agents are open; the timer kvb-orchestrator-github writes it") from error
    if count >= limit:
        raise Closed(f"{word}, and {count} open already")
    return starts


def admitted(folder: Path, topic: str, now: float) -> None:
    """Takes the place room() finds for topic."""
    write(folder / STARTS, {**room(folder, topic, now), topic: now})


def unended(ledger: dict, topic: str) -> bool:
    """Returns:
        Whether ledger knows a start of topic and no end of it: one at work,
        one without a sign of life or one of a round, which leaves the
        ledger with its end.
    """
    start = {topic: FRESH, **ledger["starts"]}[topic]
    return topic in ledger["working"] or (start["at"] is not None and (start["silent"] or start["approved"] is None))


def enter(folder: Path, topic: str, lanes: Path) -> dict | None:
    """Takes a place for a lane of a round and writes its start down before it begins.

    Args:
        lanes: the folder of the round.

    Returns:
        What the ledger held of topic before, None for nothing; given_back()
        puts it back.

    Raises:
        Closed: as room() does, or a start of topic has no end yet.
    """
    with alone(folder):
        now, ledger = time.time(), ledger_in(folder)
        if unended(ledger, topic):
            raise Closed(f"a start of {topic} has no end yet: wait for it, or look for its session and withdraw it with cloud_waiting.py")
        admitted(folder, topic, now)
        before = ledger["starts"].get(topic)
        ledger["starts"][topic] = {**FRESH, "folder": str(lanes), "at": now, "clock": clock()}
        write(folder / QUEUE, ledger)
    return before


def noted(folder: Path, topic: str, change: dict) -> None:
    """Writes into the ledger what became of a start."""
    with alone(folder):
        ledger = ledger_in(folder)
        ledger["starts"][topic] |= change
        write(folder / QUEUE, ledger)


def given_back(folder: Path, topic: str, left: Callable[[dict], dict | None]) -> None:
    """Gives back the place of a start that surely brought no session.

    Args:
        left: names what the ledger holds of topic from now on by what it
            held of the start, None for nothing.
    """
    with alone(folder):
        ledger = ledger_in(folder)
        known = left(ledger["starts"].pop(topic))
        ledger["starts"] |= {} if known is None else {topic: known}
        ledger["working"] = [name for name in ledger["working"] if name != topic]
        write(folder / QUEUE, ledger)
        freed(folder, topic)


def freed(folder: Path, topic: str) -> None:
    """Gives back the place of topic; whoever calls it holds the door with alone()."""
    write(folder / STARTS, {name: at for name, at in held(folder / STARTS).items() if name != topic})
