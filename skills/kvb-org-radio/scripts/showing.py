from __future__ import annotations

import argparse
import time
from types import ModuleType


def unread(radio: ModuleType, sid: str, state: dict) -> list[dict]:
    names = radio.names_of(sid)
    return radio.pending(sid, names, state, "radio") + radio.pending(sid, names, state, "mail")


def looked(radio: ModuleType, sid: str, whole: list[dict], since: float | None) -> None:
    """Keep that a session looked, and what it read.

    Args:
        whole: the rows it says it read, so that no hook hands them over
            again.
        since: when show looked at everything that waits; None for a part.
    """
    times = {row["ts"] for row in whole}
    with radio.session(sid) as state:
        fresh = [row for row in unread(radio, sid, state) if row["ts"] in times] if times else []
        radio.readmarks.add(state, fresh, time.time() - radio.WINDOW)
        radio.save(sid, state if since is None else {**state, "shown": since})
    radio.acknowledge(sid, fresh)


def waiting(radio: ModuleType, sid: str) -> list[dict]:
    with radio.session(sid) as state:
        return radio.ordered(unread(radio, sid, state) + radio.missed(sid, radio.names_of(sid), state))


def printed(radio: ModuleType, lines: list[str]) -> None:
    active = radio.silence()
    head = [radio.untrusted.silence_line(active, radio.sibling("acl").mark(active))] if active else []
    for text in radio.untrusted.framed([*head, *lines]):
        print(text)


def chosen(radio: ModuleType, args: argparse.Namespace, sid: str | None, now: float) -> list[dict]:
    since = radio.NEVER if args.since is None else now - args.since
    return [row for row in (radio.items() if args.all else waiting(radio, sid)) if row["ts"] >= since]


def cmd_show(radio: ModuleType, args: argparse.Namespace) -> int:
    """Returns:
        0. Only --full without --all counts as read what it prints whole: the
        output of any other call may be cut by a pipe nobody sees here.
    """
    now, sid = time.time(), None if args.all else radio.council().caller(args.session)[0]
    rows = chosen(radio, args, sid, now)
    if args.all and not args.full:
        printed(radio, radio.sibling("summary").summary(radio, rows))
        return 0
    lines = [radio.untrusted.rendered(radio.line, row) for row in rows]
    printed(radio, lines)
    if sid:
        whole = radio.readmarks.whole(rows, lines, radio.untrusted.LIMIT, radio.untrusted.escaped) if args.full else []
        looked(radio, sid, whole, None if args.since is not None else now)
    return 0


COMMANDS = {"show": cmd_show}
