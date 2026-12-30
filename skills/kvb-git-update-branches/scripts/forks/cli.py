#!/usr/bin/env python3
"""Compare forks with their pinned upstreams, bring them forward and start work from there.

Args:
    --config FILE: the pins and settings, in the form forks.md shows.
    check PROJECT | --all: how the default branches stand: current, behind,
        ahead, diverged or unreadable. It changes nothing but the state file.
    sync PROJECT | --all: bring a default branch that is only behind forward;
        for one that diverged open a pull request inside the fork and list
        the conflicts. No force, no merge, no local clone, no upstream.
    --schedule (check, sync): print one line for problems nobody was told of,
        else {"wakeAgent": false}, and exit 0 for both.
    start PROJECT --clone DIR --branch NAME --path DIR: sync a fork that is
        only behind, then add a worktree of the clone with a new branch at
        the verified upstream commit.
    use PROJECT --commit SHA --current SHA --area AREA: decide whether the
        commit may be used. It installs nothing.

Environment:
    GITHUB_TOKEN: the token of the account that owns the forks.

Returns:
    Exit 0 done or yes, 1 a fork needs a person or the answer is no, 2
    refused, 3 the answer needs the operator.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from begin import Place, begun
from hub import Hub
from ledger import recorded
from moves import synced
from pins import Refused, Settings, load, need
from standing import BEHIND, DIVERGED, UNREADABLE, Standing, active, judged
from usable import AREAS, ASK, NO, YES, Wish, decided

OK, ATTENTION, REFUSED, OPERATOR = 0, 1, 2, 3
SHA = re.compile(r"[0-9a-f]{40}")


def show(data: object) -> None:
    print(json.dumps(data, indent=1, ensure_ascii=False))


def stuck(row: Standing, moved: bool) -> bool:
    return row.status in (DIVERGED, UNREADABLE) or (moved and row.status == BEHIND)


def look(hub: Hub, settings: Settings, args: argparse.Namespace) -> int:
    now = datetime.now(UTC)
    forks, others, listing = active(hub, settings, now) if args.all else ([settings.fork(args.project)], [], None)
    step = (lambda fork: judged(hub, fork)) if args.command == "check" else (lambda fork: synced(hub, settings, fork))
    seen = [step(fork) for fork in forks] + others
    lines = recorded(settings, seen, now, args.schedule, listing)
    if args.schedule:
        print("; ".join(lines) if lines else json.dumps({"wakeAgent": False}))
        return OK
    show([row._asdict() for row in seen])
    return ATTENTION if any(stuck(row, args.command == "sync") for row in seen) else OK


def start(hub: Hub, settings: Settings, args: argparse.Namespace) -> int:
    place = Place(args.clone.resolve(), args.branch, args.path.absolute())
    seen, work = begun(hub, settings, settings.fork(args.project), place)
    recorded(settings, [seen], datetime.now(UTC), False)
    show(work)
    return OK


def use(hub: Hub, settings: Settings, args: argparse.Namespace) -> int:
    for commit in (args.commit, args.current):
        need(bool(SHA.fullmatch(commit)), f"{commit!r} is no full commit id")
    answer = decided(hub, settings.fork(args.project), Wish(args.commit, args.current, args.area))
    show(answer)
    return {YES: OK, NO: ATTENTION, ASK: OPERATOR}[answer["answer"]]


def parsed() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "sync"):
        command = commands.add_parser(name)
        which = command.add_mutually_exclusive_group(required=True)
        which.add_argument("project", nargs="?")
        which.add_argument("--all", action="store_true")
        command.add_argument("--schedule", action="store_true")
        command.set_defaults(run=look)
    begin = commands.add_parser("start")
    begin.add_argument("project")
    begin.add_argument("--clone", type=Path, required=True)
    begin.add_argument("--branch", required=True)
    begin.add_argument("--path", type=Path, required=True)
    begin.set_defaults(run=start)
    decide = commands.add_parser("use")
    decide.add_argument("project")
    decide.add_argument("--commit", required=True)
    decide.add_argument("--current", required=True)
    decide.add_argument("--area", choices=AREAS, required=True)
    decide.set_defaults(run=use)
    return parser.parse_args()


def main() -> int:
    args = parsed()
    try:
        settings = load(args.config)
        token = os.environ.get("GITHUB_TOKEN")
        need(bool(token), "GITHUB_TOKEN is not set")
        return args.run(Hub(settings, token), settings, args)
    except (Refused, OSError) as error:
        print(f"forks: {error}; put that right and run the command again", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
