#!/usr/bin/env python3
"""
Args:
    stdin: one message of a cloud agent as JSON; dosentelefon handle calls this.
    KVB_POSTBOX_OUT: the directory of the timer, which gets the packages and the texts.

Returns:
    0 the message is filed; anything else and it comes again.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from glyphs import unseen
from postbox import box

PACKAGES, TEXTS = "postbox-packages", "postbox-texts"
FILE = "cloud-postbox.json"
OUT = "KVB_POSTBOX_OUT"
PARCEL = "parcel"
KIND = re.compile(r"[a-z][a-z-]{0,31}")
MOST_PACKAGES, MOST_BYTES, MOST_TEXTS = 20, 512 << 20, 200


def stamp(at: int) -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime(at))


def free(folder: Path, topic: str, at: int) -> Path:
    """Returns:
        The first name for a package from the second at on that nothing has.
    """
    while (path := folder / f"{topic}-{stamp(at)}.zip").exists():
        at += 1
    return path


def packages(folder: Path, topic: str) -> list[Path]:
    return [path for path in folder.glob("*.zip") if path.name.rsplit("-", 2)[0] == topic]


def label(message: dict) -> str:
    """Returns:
        The number and the kind of message for the name of its file; the
        digest of its text instead when one of them could lead elsewhere.
    """
    number, kind = message["number"], str(message["kind"])
    if KIND.fullmatch(kind) and type(number) is int and number >= 0:
        return f"{number}-{kind}"
    return f"unnamed-{hashlib.sha256(message['text'].encode()).hexdigest()[:16]}"


def place(out: Path, topic: str, message: dict) -> tuple[Path, bool]:
    """Returns:
        (where the message goes, whether an earlier try filed it already): the
        text of a parcel begins with its sha256.
    """
    if message["kind"] != PARCEL:
        path = out / TEXTS / topic / f"{stamp(message['time'])}-{label(message)}.txt"
        return path, path.exists() and path.read_text(encoding="utf-8") == plain(message["text"])
    folder, digest = out / PACKAGES, message["text"].partition(" ")[0]
    there = any(hashlib.sha256(path.read_bytes()).hexdigest() == digest for path in packages(folder, topic))
    return free(folder, topic, message["time"]), there


def handed_in(order: dict, message: dict, now: float) -> float:
    """Returns:
        When the agent wrote the message, by its own clock but never before
        its invitation or after now: a package that travelled for long does
        not count as one of the next agent of the topic.
    """
    return min(max(message["time"], order["at"]), now)


def full(folder: Path, topic: str, kind: str) -> bool:
    """Returns:
        Whether folder has no room for one more of topic, even the largest,
        so that no agent fills the disk.
    """
    if kind != PARCEL:
        return len(os.listdir(folder)) >= MOST_TEXTS
    sizes = [path.stat().st_size for path in packages(folder, topic)]
    return len(sizes) >= MOST_PACKAGES or sum(sizes) > MOST_BYTES - box.PARCEL_BYTES


def plain(text: str) -> str:
    """Returns:
        text without a character that steers a terminal or hides others.
    """
    return "".join("?" if unseen(one) and one not in "\n\t" else one for one in text)


def known(held: box.Box, message: dict) -> str:
    """Returns:
        Why a message that is filed already cannot end, "" once it can: an
        agent can send the same package twice, and dosentelefon gives a parcel
        again that nobody took or confirmed.
    """
    if message["kind"] != PARCEL:
        return ""
    done = held.run(["confirm", "--settings", str(held.settings), message["sender"], message["id"]], "", box.SECONDS, {})
    return "" if done.code == box.DONE else done.trouble


def filed(held: box.Box, out: Path, message: dict) -> str:
    """Returns:
        Why the message is not filed, "" once it is.
    """
    order = {order["role"]: order for order in held.orders()}.get(message["sender"])
    if order is None:
        return f"no order names the role {message['sender']}"
    topic, at = order["topic"], handed_in(order, message, time.time())
    path, there = place(out, topic, message)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if there:
        box.settled(path.parent)
        return known(held, message)
    if full(path.parent, topic, message["kind"]):
        return f"{topic} handed in more than this host keeps in 14 days; the rest waits in the postbox until it expires"
    if message["kind"] != PARCEL:
        box.replaced(path, plain(message["text"]))
        return ""
    with tempfile.TemporaryDirectory(prefix=".take-", dir=path.parent) as name:
        staged = Path(name) / "package.zip"
        done = held.run(["take", "--settings", str(held.settings), message["sender"], message["id"], str(staged)], "", box.LONG, {})
        if done.code != box.DONE:
            return done.trouble
        os.utime(staged, (at, at))
        os.rename(staged, path)
        box.settled(path.parent)
    return ""


def main() -> int:
    held = box.found()
    if held is None:
        print("this host has no postbox; run prepare.py first", file=sys.stderr)
        return 1
    trouble = filed(held, Path(os.environ[OUT]), json.load(sys.stdin))
    if trouble:
        print(trouble, file=sys.stderr)
    return 1 if trouble else 0


if __name__ == "__main__":
    sys.exit(main())
