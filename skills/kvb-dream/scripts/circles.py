#!/usr/bin/env python3
"""Args:
    circle ID --name NAME [--agent NAME]... [--person ID]... [--circle ID]...:
        the circle ID with exactly these members.
    drop ID: the circle ID is gone.
    release COMMIT NOTE all, release COMMIT NOTE repository OWNER/NAME: the
        text of NOTE at COMMIT of the history reaches every agent, or those
        that work in that repository, in the cloud as well; 2 with the reason
        when the leak check finds something in it, or it holds a sign that
        hides or reorders text.
    recall NOTE: no text of NOTE is released any more.
    handing on|off: hand.py hands out notes, or does not.
    order ID...: the circles in their rank, the first one first; the tasks of
        a circle rank before those of the ones behind it (requirement 380).

Returns:
    Only the runner calls it, once the operator's passkey signed the argv.
    What it keeps lies in the durable council root, which no sandbox may
    write: memory-circles.json, memory-circle-order.json,
    memory-releases.json and, while notes are handed out, the empty file
    memory-handing.on.
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import sys
import time
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import ModuleType

HERE = Path(__file__).resolve().parent
UNTRUSTED = HERE.parents[1] / "kvb-org-radio" / "scripts" / "untrusted.py"
SHOWN = "\t "
CIRCLES = "memory-circles.json"
ORDER = "memory-circle-order.json"
RELEASES = "memory-releases.json"
HANDING = "memory-handing.on"
MEMBERS = ("agent", "person", "circle")
ON, OFF = "on", "off"
UNKNOWN_CIRCLE = "there is no circle {}"
FOUND = "the leak check finds {} in line {} of it"
NOT_RELEASED = "{} is not released"
NO_TEXT = "{} is no UTF-8 text"
UNPRINTABLE = "{!r} holds a sign that cannot be printed"
UNSEEN = "{} holds U+{:04X} in line {}, which hides or reorders text; take it out of the note and release the new version"


@functools.cache
def sibling(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_dream_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def unseen(text: str) -> tuple[int, int] | None:
    """Returns:
        The code point and the line of the first sign of text no page shows
        as itself, a bidi control, a zero-width sign, a carriage return or a
        space other than the space, None without one.
    """
    untrusted = sibling("history").loaded(UNTRUSTED)
    signs = ((sign, number) for number, line in enumerate(text.split("\n"), 1) for sign in line if sign not in SHOWN)
    return next(((ord(sign), number) for sign, number in signs if unicodedata.category(sign) in untrusted.HIDDEN or unicodedata.category(sign)[0] == "Z" or ord(sign) in untrusted.IGNORABLE), None)


class Ledger:
    """Args:
        history: history.History over the notes these circles share.
    """

    def __init__(self, history: object) -> None:
        self.history = history

    def circles(self) -> dict[str, dict]:
        """Returns:
            Per circle {"name", "agents", "people", "circles"}.
        """
        return self.history.read(CIRCLES)

    def releases(self) -> dict[str, dict]:
        """Returns:
            Per released note {"commit", "blob", "level", "repository",
            "at", "text", "written", "agent"}: which text of it, for whom and
            since when, the text itself, and when and by whom it was written.
        """
        return self.history.read(RELEASES)

    def handing(self) -> bool:
        return (self.history.folder / HANDING).is_file()

    def keep_circle(self, circle: str, name: str, members: dict[str, list[str]]) -> None:
        row = {"name": name, "agents": members["agent"], "people": members["person"], "circles": members["circle"]}
        self.history.keep(CIRCLES, {**self.circles(), circle: row})

    def drop(self, circle: str) -> None:
        circles = self.circles()
        if circle not in circles:
            raise LookupError(UNKNOWN_CIRCLE.format(circle))
        del circles[circle]
        self.history.keep(CIRCLES, circles)

    def order(self) -> list[str]:
        """Returns:
            The circles the operator ranked, the first one first, without
            those that are gone.
        """
        circles = self.circles()
        return [circle for circle in self.history.read(ORDER).get("order", []) if circle in circles]

    def rank(self, order: list[str]) -> None:
        missing = next((circle for circle in order if circle not in self.circles()), None)
        if missing:
            raise LookupError(UNKNOWN_CIRCLE.format(missing))
        self.history.keep(ORDER, {"order": order})

    def release(self, commit: str, note: str, level: str, repository: str) -> None:
        """Raises:
            LookupError: from keep_release(), or the leak check finds
                something in the text, or it holds an unseen() sign.
        """
        data = self.history.text(commit, note)
        found = self.history.held(note, data)
        if found:
            raise LookupError(f"{note}: {FOUND.format(found[0]['name'], found[0]['line'])}")
        hidden = unseen(data.decode("utf-8", "replace"))
        if hidden:
            raise LookupError(UNSEEN.format(note, *hidden))
        self.keep_release(commit, note, level, repository)

    def keep_release(self, commit: str, note: str, level: str, repository: str) -> None:
        """Raises:
            LookupError: the history holds no such text, it is no UTF-8, or
                the path of the note holds a sign that cannot be printed.
        """
        if not note.isprintable():
            raise LookupError(UNPRINTABLE.format(note))
        data = self.history.text(commit, note)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise LookupError(NO_TEXT.format(note)) from None
        written, _, agent = self.history.git("log", "-1", "--format=%ct %an", commit, "--", note).decode("utf-8", "replace").strip().partition(" ")
        row = {"commit": commit, "blob": self.history.tree(commit)[note], "level": level, "repository": repository, "at": int(time.time()), "text": text, "written": int(written), "agent": agent}
        self.history.keep(RELEASES, {**self.releases(), note: row})

    def recall(self, note: str) -> None:
        releases = self.releases()
        if note not in releases:
            raise LookupError(NOT_RELEASED.format(note))
        del releases[note]
        self.history.keep(RELEASES, releases)

    def hand(self, state: str) -> None:
        switch = self.history.folder / HANDING
        if state == ON:
            switch.touch(mode=0o600)
        else:
            switch.unlink(missing_ok=True)

    def released(self, repository: str) -> dict[str, bytes]:
        """Args:
            repository: owner/name of a repository, "" for none.

        Returns:
            Per note released for it or for all exactly the text that was
            released, whatever the note says by now.
        """
        levels = sibling("levels")
        return {note: row["text"].encode() for note, row in self.releases().items() if levels.released_to(row, repository)}


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Keep the circles of the agents and the released notes.")
    commands = parser.add_subparsers(dest="command", required=True)
    circle = commands.add_parser("circle")
    circle.add_argument("id")
    circle.add_argument("--name", required=True)
    for kind in MEMBERS:
        circle.add_argument(f"--{kind}", action="append", default=[])
    commands.add_parser("drop").add_argument("id")
    release = commands.add_parser("release")
    release.add_argument("commit")
    release.add_argument("note", type=Path)
    levels = release.add_subparsers(dest="level", required=True)
    levels.add_parser(sibling("levels").EVERYONE).set_defaults(repository="")
    levels.add_parser(sibling("levels").REPOSITORY).add_argument("repository")
    commands.add_parser("recall").add_argument("note", type=Path)
    commands.add_parser("order").add_argument("ids", nargs="+")
    commands.add_parser("handing").add_argument("state", choices=(ON, OFF))
    return parser.parse_args(argv)


def carried_out(ledger: Ledger, args: argparse.Namespace) -> str:
    """Returns:
        What was done, in one line.
    """
    note = ledger.history.note(args.note) if "note" in args else ""
    if args.command == "circle":
        ledger.keep_circle(args.id, args.name, {kind: getattr(args, kind) for kind in MEMBERS})
        return f"circle {args.id} is set"
    if args.command == "drop":
        ledger.drop(args.id)
        return f"circle {args.id} is gone"
    if args.command == "order":
        ledger.rank(args.ids)
        return f"the circles rank {', '.join(args.ids)}"
    if args.command == "release":
        ledger.release(args.commit, note, args.level, args.repository)
        return f"{note} is released to {args.repository or args.level}"
    if args.command == "recall":
        ledger.recall(note)
        return f"{note} is no longer released"
    ledger.hand(args.state)
    return f"handing notes to agents is {args.state}"


def main(argv: list[str]) -> int:
    args = parsed(argv)
    history = sibling("history")
    notes = history.History(Path.home(), history.loaded(history.ORGANIZE / "councilroot.py").durable())
    try:
        with notes.locked():
            print(carried_out(Ledger(notes), args))
    except (LookupError, ChildProcessError, OSError) as error:
        print(f"circles: {error}; put that right, then sign the change on the hub again to run it", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
