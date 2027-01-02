"""The command line of radio.py."""

from __future__ import annotations

import argparse
import re
from collections.abc import Callable

SEND = ("call", "broadcast", "security", "pan-pan", "mayday", "direct")
FEEDBACKS = ("post", "call")
DURATION = re.compile(r"(\d+)([smhd])")
THREAD = re.compile(r"thr-[a-z2-7]{26}")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

Run = Callable[[argparse.Namespace], int]
Named = Callable[[str], list[str]]


def duration(text: str) -> int:
    match = DURATION.fullmatch(text)
    if match is None:
        raise argparse.ArgumentTypeError(f"{text!r} is no duration like 30m, 2h or 1d")
    return int(match[1]) * UNITS[match[2]]


def thread(text: str) -> str:
    if THREAD.fullmatch(text) is None:
        raise argparse.ArgumentTypeError(f"{text!r} is no id of a thread")
    return text


def message(parser: argparse.ArgumentParser, named: Named) -> None:
    parser.add_argument("text")
    parser.add_argument("--to", action="extend", type=named)
    parser.add_argument("--once-since", type=float)
    parser.add_argument("--session")
    parser.add_argument("--principal")
    parser.add_argument("--thread", type=thread)


def feedback(sub: argparse._SubParsersAction, run: dict[str, Run], named: Named) -> None:
    p = sub.add_parser("set")
    p.add_argument("channel", choices=FEEDBACKS)
    p.add_argument("--session")
    p.set_defaults(func=run["feedback set"])
    p = sub.add_parser("show")
    p.add_argument("--session")
    p.set_defaults(func=run["feedback show"])
    p = sub.add_parser("send")
    p.add_argument("text")
    p.add_argument("--to", action="extend", type=named, required=True)
    p.add_argument("--sid")
    p.add_argument("--session")
    p.set_defaults(func=run["feedback send"])


def parsed(about: str, hooks: dict[str, Run], run: dict[str, Run], named: Named) -> argparse.Namespace:
    """Args:
        about: the first line of the help.
        hooks: each command a hook calls, with what runs it.
        run: each other command, one of a group behind the name of the group.
        named: reads one --to as the names it holds.

    Returns:
        The arguments of this call; func holds what runs its command.
    """
    parser = argparse.ArgumentParser(description=about)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("send")
    p.add_argument("cls", metavar="class", choices=SEND)
    message(p, named)
    p.add_argument("--wake", action="store_true")
    p.add_argument("--sid")
    p.add_argument("--no-silence", action="store_true")
    p.set_defaults(func=run["send"])
    p = sub.add_parser("post")
    message(p, named)
    p.add_argument("--order")
    p.set_defaults(func=run["post"])
    p = sub.add_parser("clear")
    p.add_argument("--force", action="store_true")
    p.add_argument("--session")
    p.set_defaults(func=run["clear"])
    p = sub.add_parser("assist")
    p.add_argument("--session")
    p.set_defaults(func=run["assist"])
    sub.add_parser("wake").set_defaults(func=run["wake"])
    for name, func in hooks.items():
        sub.add_parser(name).set_defaults(func=func)
    p = sub.add_parser("show")
    p.add_argument("--all", action="store_true")
    p.add_argument("--since", type=duration)
    p.add_argument("--summary", action="store_true")
    p.add_argument("--full", action="store_true")
    p.add_argument("--session")
    p.set_defaults(func=run["show"])
    feedback(sub.add_parser("feedback").add_subparsers(dest="action", required=True), run, named)
    return parser.parse_args()
