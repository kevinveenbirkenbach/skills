"""The door of cloud_round.py: how many cloud agents may be open at once, none while the stop is on
(requirements 442 and 440). Everything lies in home(), which no sandboxed agent can write: STEP of
the operator, STARTS the list does not show yet, and AGENTS and RULES of the host's timer.
"""

from __future__ import annotations

import contextlib
import fcntl
import importlib.util
import json
import os
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

ROOTS = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "councilroot.py"
STEP = "cloud-step.json"
STARTS = "cloud-starts.json"
AGENTS = "cloud-agents.json"
RULES = "cloud-rules.json"
LOCK = "cloud-door.lock"
STEPS = {"one": 1, "five": 5, "all": None}
CLOSED = "one"
STOPPED = ("on", "partly")
OVER = frozenset({"merged", "closed", "done", "handed-over", "handed over", "failed", "start failed", "not started", "wrong-user", "wrong user"})
AGENT_MARKERS = ("CLAUDECODE", "SANDBOX_RUNTIME")
DAY = 86400
STARTING = 180


class Closed(Exception):
    pass


def home() -> Path:
    spec = importlib.util.spec_from_file_location("kvb_cloud_door_roots", ROOTS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return Path(module.durable()) / "github"


def held(file: Path) -> dict:
    """Returns:
        The JSON object in file, {} for a missing or broken one.
    """
    try:
        found = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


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


def set_step(folder: Path, word: str) -> None:
    """Raises:
        Closed: an agent asks; only a row of the operator changes the step.
    """
    if any(os.environ.get(name) for name in AGENT_MARKERS):
        raise Closed("only a row of the operator changes the step, never an agent")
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


def running(agent: dict) -> bool:
    status = agent.get("status")
    said = status.get("state") if isinstance(status, dict) else None
    return agent["state"] not in OVER and said not in OVER


def open_agents(listed: dict, starts: dict, topic: str) -> int:
    """Args:
        listed: the list of the host's timer.
        starts: when each topic started, by topic.
        topic: the lane that wants to start; its own earlier try is no agent.

    Returns:
        How many agents are open: those of the list, and every start the list
        is too old to know, does not name or saw before it had a session.
    """
    agents = [agent["topic"] for agent in listed["lanes"] if running(agent)]
    named = {agent["topic"] for agent in listed["lanes"]} | set(listed["over"])
    unseen = {name for name, at in starts.items() if name != topic and (at > listed["checked"] - STARTING or name not in named)}
    return len(agents) + len(unseen - set(agents))


def enter(folder: Path, topic: str) -> None:
    """Takes a place for the lane topic.

    Raises:
        Closed: the stop is on, the step has no place left, or nobody knows
            how many agents are open.
    """
    with alone(folder):
        if reason := stop_of(folder):
            raise Closed(reason)
        now, step = time.time(), step_of(folder)
        starts = {name: at for name, at in held(folder / STARTS).items() if isinstance(at, (int, float)) and now - at < DAY}
        limit = STEPS[step]
        if limit is not None:
            try:
                count = open_agents(held(folder / AGENTS), starts, topic)
            except (KeyError, TypeError, AttributeError) as error:
                raise Closed(f"the opening is at step {step}, and {folder / AGENTS} does not say how many agents are open; the timer kvb-orchestrator-github writes it") from error
            if count >= limit:
                raise Closed(f"the opening is at step {step}, which allows {limit}, and {count} open already")
        write(folder / STARTS, {**starts, topic: now})


def leave(folder: Path, topic: str) -> None:
    """Gives back the place of a lane that got no session."""
    with alone(folder):
        write(folder / STARTS, {name: at for name, at in held(folder / STARTS).items() if name != topic})
