#!/usr/bin/env python3
"""
Args:
    stdin: one message of a cloud agent as JSON; dosentelefon handle calls this.
    KVB_POSTBOX_OUT: the directory of the timer, which gets the packages and the texts.

Returns:
    0 the message is filed; anything else and it comes again.
"""

from __future__ import annotations

import json
import os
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


def full(folder: Path, topic: str, kind: str) -> bool:
    """Returns:
        Whether folder holds as much of topic as this host keeps, so that no
        agent fills the disk.
    """
    if kind != PARCEL:
        return len(os.listdir(folder)) >= MOST_TEXTS
    sizes = [path.stat().st_size for path in folder.glob("*.zip") if path.name.rsplit("-", 2)[0] == topic]
    return len(sizes) >= MOST_PACKAGES or sum(sizes) >= MOST_BYTES


def plain(text: str) -> str:
    """Returns:
        text without a character that steers a terminal or hides others.
    """
    return "".join("?" if unseen(one) and one not in "\n\t" else one for one in text)


def filed(held: box.Box, out: Path, message: dict) -> str:
    """Returns:
        Why the message is not filed, "" once it is.
    """
    topics = {order["role"]: order["topic"] for order in held.orders()}
    topic = topics.get(message["sender"])
    if topic is None:
        return f"no order names the role {message['sender']}"
    folder = out / PACKAGES if message["kind"] == PARCEL else out / TEXTS / topic
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if full(folder, topic, message["kind"]):
        return f"{topic} handed in more than this host keeps in 14 days; the rest waits in the postbox"
    if message["kind"] != PARCEL:
        box.replaced(folder / f"{stamp(message['time'])}-{message['number']}-{message['kind']}.txt", plain(message["text"]))
        return ""
    with tempfile.TemporaryDirectory(prefix=".take-", dir=folder) as name:
        staged = Path(name) / "package.zip"
        done = held.run(["take", "--settings", str(held.settings), message["sender"], message["id"], str(staged)], "", box.LONG, {})
        if done.code != box.DONE:
            return done.trouble
        os.rename(staged, free(folder, topic, message["time"]))
        box.settled(folder)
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
