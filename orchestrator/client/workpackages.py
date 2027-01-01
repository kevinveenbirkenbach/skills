#!/usr/bin/env python3
"""Args:
    turn: writes the large tasks of the register into OpenProject and brings
        back what people say there, as far as the settings of the hub and
        its rules allow (requirement 453). The timer of openproject.py runs it.
    write --plan SHA256: the signed row of a card: writes exactly the plan
        the card showed.
    --out: the folder of openproject.json; tasks.json {version, t, error,
        url, tasks, cards, declined} is written beside it, and no token.
    --config: the host file of openproject_sources.py.
    --state, --council, --skills: the state folder of the hub, the council
        root and the installed skills.

Returns:
    Exit 0; 1 for a plan that is not written, with the reason.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

import cloud_agents
import cloudshelf
import openproject
import openproject_sources
import workboards
import workcards
import workdesk
import workfields
import workhand
import workreplies
import workwrite
from halclient import ApiError, Client, send_http, within

SELF = Path(__file__).resolve()
OUTPUT = "tasks.json"
LOCK = "tasks.lock"
VERSION = 1
NOTHING = {"version": VERSION, "t": None, "error": "", "url": "", "tasks": {}, "cards": {}, "declined": []}
SECONDS = 80
DECLINED_KEPT = 500
RASCI = Path("kvb-org-rasci") / "scripts" / "rasci.py"
OPERATOR = Path("kvb-org-operator") / "scripts" / "operator.py"
DETECTOR = Path("kvb-check-leaks") / "scripts" / "public_text.py"
GITHUB = "github"
BACKLOG = "backlog.json"
SAMPLE = "github.json"
SENDER = "openproject"
QUEUED = "queued"
PATHS = ("out", "config", "state", "council", "skills")


class Paths(NamedTuple):
    out: Path
    config: Path
    state: Path
    council: Path
    skills: Path


def named_repositories(paths: Paths, tasks: dict[str, dict]) -> frozenset[str]:
    """Returns:
        The repositories known here that nobody showed to be public.

    Raises:
        Unknown: the hub does not know yet which are public.
    """
    folder = paths.out.parent / GITHUB
    backlog, sample = openproject.read_json(folder / BACKLOG), openproject.read_json(folder / SAMPLE)
    if not isinstance(backlog, dict) or not isinstance(backlog.get("public"), list):
        raise workboards.Unknown("nobody knows yet which repositories are private; the backlog of the hub names them after its next look at GitHub")
    known = set(sample["repos"]) if isinstance(sample, dict) and isinstance(sample.get("repos"), dict | list) else set()
    known |= {"/".join(row["repo"].split("/")[-2:]) for row in tasks.values() if isinstance(row.get("repo"), str)}
    return frozenset(known - {*backlog["public"]})


def guarded(paths: Paths, tasks: dict[str, dict]) -> workfields.Guard:
    detector = cloudshelf.script(paths.skills, DETECTOR)
    if detector is None:
        raise workboards.Unknown(f"{DETECTOR} is not installed, so nobody can look for passwords")
    return workfields.Guard(detector.leaks, named_repositories(paths, tasks))


def register_of(paths: Paths, known: dict) -> tuple[object, dict[str, dict]]:
    """Args:
        known: the tasks that have a work package.

    Returns:
        (rasci.py, the register rows, those of known out of the archive too).
    """
    os.environ["AGENTS_COUNCIL_ROOT"] = str(paths.council)
    script = cloudshelf.script(paths.skills, RASCI)
    if script is None:
        raise workboards.Unknown(f"{RASCI} is not installed")
    try:
        rows, old = script.load(), script.load(script.ARCHIVE)
    except SystemExit as error:
        raise workboards.Unknown("the register does not read") from error
    shown = {**{task: row for task, row in old.items() if task in known}, **rows}
    return script, {task: {"status": QUEUED, **row} for task, row in shown.items()}


def agent_of(script: object, row: dict) -> str:
    """Returns:
        The agent the worker stands for, else the first that holds the R,
        else "".
    """
    agent = script.canonical_agent(row.get("worker"), {*script.agent_order(), *script.office_holders()})
    return agent if agent != script.UNASSIGNED else next(iter(workfields.holders(row, "R")), "")


def instance_of(paths: Paths, setting: dict) -> tuple[workwrite.Instance, dict[int, str]]:
    """Returns:
        (OpenProject as the agents' own user sees it, the names of its users).
    """
    config, problem = openproject.host_config(paths.config)
    url = config["url"]
    if problem or not url:
        raise workboards.Unknown(problem if problem else "no OpenProject is named; run the row of the OpenProject menu")
    try:
        token = openproject.looked_up(openproject_sources.agents_lookup_argv(url))
    except (OSError, subprocess.SubprocessError) as error:
        raise workboards.Unknown(f"the keyring does not answer: {type(error).__name__}; run secret-tool by hand and see") from error
    if not token:
        raise workboards.Unknown(f"the agents have no user of their own yet: run {openproject_sources.agents_store_command(url)}")
    api, sample = Client(url, token, within(send_http, SECONDS)), openproject.last_run(paths.out)
    statuses = sample["statuses"] if isinstance(sample.get("statuses"), list) else []
    names = {row["id"]: row["name"] for row in sample["users"]} if isinstance(sample.get("users"), list) else {}
    return workwrite.Instance(api, api.get("/users/me")["id"], workboards.people(paths.state), statuses, setting["columns"]), names


@contextlib.contextmanager
def alone(out: Path) -> Iterator[None]:
    held = os.open(out / LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        yield
    finally:
        os.close(held)


def kept_in(out: Path, url: str) -> dict:
    """Args:
        url: the OpenProject the hub writes to now, "" while none is named.

    Returns:
        What is known of the tasks there; the numbers of another OpenProject
        mean nothing here, so a book that names one is begun anew.
    """
    found = openproject.read_json(out / OUTPUT)
    if isinstance(found, dict) and found.get("version") == VERSION and url in ("", found["url"]):
        return found
    return {**json.loads(json.dumps(NOTHING)), "url": url}


def saved(out: Path, kept: dict) -> None:
    openproject.replace(out / OUTPUT, json.dumps({**kept, "declined": kept["declined"][-DECLINED_KEPT:]}, sort_keys=True), 0o600)


def desk_of(paths: Paths, setting: dict, kept: dict) -> tuple[workdesk.Desk, dict[int, str]]:
    """Raises:
        Unknown: something is missing, so nothing may be written.
    """
    script, tasks = register_of(paths, kept["tasks"])
    guard = guarded(paths, tasks)
    boards = workboards.Boards(setting, workboards.circles(paths.skills, paths.out.parent))
    instance, names = instance_of(paths, setting)
    return workdesk.Desk(tasks, lambda row: agent_of(script, row), guard, boards, instance, {}), names


def row_added(paths: Paths, slug: str, command: str, reason: str) -> str:
    """Returns:
        "" once the queue of the operator holds the row, else why not. The
        row names the sha256 of this very program.
    """
    argv = [sys.executable, str(paths.skills / OPERATOR), "add", slug, "--dir", "/", "--command", command, "--reason", reason, "--check", "manual", "--session", "Operator", "--kind", "operator", "--pin", f"{SELF}={hashlib.sha256(SELF.read_bytes()).hexdigest()}"]
    env = {"PATH": os.environ["PATH"], "HOME": str(Path.home()), "AGENTS_COUNCIL_ROOT": str(paths.council)}
    done = subprocess.run(argv, capture_output=True, text=True, timeout=60, check=False, env=env, stdin=subprocess.DEVNULL)
    return "" if done.returncode == 0 else f"operator.py add ended with {done.returncode}: {done.stderr.strip()[-200:]}"


def turn(paths: Paths, setting: dict, kept: dict) -> None:
    desk, names = desk_of(paths, setting, kept)
    post = workreplies.Post(lambda agent, text: cloud_agents.posted(paths.skills / cloud_agents.RADIO, paths.council, SENDER, (agent, text)), names)
    trouble = workreplies.brought_back(desk, kept["tasks"], post)
    saved(paths.out, kept)
    now, cards = workdesk.sorted_out(desk, kept["tasks"])
    workhand.written(desk, kept["tasks"], now, lambda: saved(paths.out, kept))
    words = [f"--{name}={value}" for name, value in zip(PATHS, paths, strict=True)]
    lost = {task for task, why in trouble.items() if why == workhand.LOST}
    counter = workcards.Counter(paths.out, ["python3", str(SELF), "write", *words, "--plan"], desk.tasks, lambda *row: row_added(paths, *row))
    workcards.asked(counter, kept, [one for one in cards if one.task not in lost])
    for task, why in trouble.items():
        if task in lost or not kept["tasks"][task]["reason"]:
            workdesk.noted(kept["tasks"], task, why)


def planned(paths: Paths, setting: dict, kept: dict, digest: str) -> list[str]:
    """Returns:
        The tasks of the plan that were not written.
    """
    plan = workcards.planned(paths.out, digest, kept["url"])
    desk, _ = desk_of(paths, setting, kept)
    book, late = kept["tasks"], []
    for writing in plan:
        found = workdesk.considered(desk, book, writing.task) if writing.task in desk.tasks else None
        same = isinstance(found, workdesk.Writing) and found.mark() == writing.mark() and desk.boards.right(found.agent, found.project, found.act) != workboards.NEVER
        if not same or not workhand.write(desk, book, found, lambda: saved(paths.out, kept)):
            late.append(writing.task)
    return late


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("act", choices=("turn", "write"))
    for name in PATHS:
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--plan")
    args = parser.parse_args(argv)
    paths = Paths(*(getattr(args, name) for name in PATHS))
    try:
        setting = workboards.held(paths.state)
        if setting["on"] is not True or not paths.out.is_dir():
            return 0
        with alone(paths.out):
            return acted(paths, setting, args.plan)
    except workboards.Unknown as error:
        print(f"workpackages: {error}; see Controls, Circles in the hub", file=sys.stderr)
        return 1 if args.plan else 0


def acted(paths: Paths, setting: dict, plan: str | None) -> int:
    """Args:
        plan: the digest of a signed plan, None for a turn.
    """
    kept, late, error = kept_in(paths.out, openproject.host_config(paths.config)[0]["url"]), [], ""
    try:
        if plan is None:
            turn(paths, setting, kept)
        else:
            late = planned(paths, setting, kept, plan)
    except (workboards.Unknown, ApiError, ValueError) as found:
        error = str(found)
    saved(paths.out, {**kept, "t": int(time.time()), "error": error})
    if plan is None:
        return 0
    if error:
        print(f"workpackages: {error}; see Controls, Circles in the hub", file=sys.stderr)
    if late:
        print(f"workpackages: {', '.join(late)}: not written: it changed since the card was made, its rule did, or OpenProject refused it; see the task in the hub", file=sys.stderr)
    return 1 if error or late else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
