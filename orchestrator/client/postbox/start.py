#!/usr/bin/env python3
"""
Args:
    ROUND: as cloud_round.py takes it.
    --claude FILE: the claude program, as cloud_round.py takes it.
    --rounds FILE: cloud_round.py of the installed kvb-org-parallel.
    --order TOPIC=SHA256: per lane, the checksum of its sealed order, the
        file <topic>.zip in the folder of the round.

Returns:
    the exit code of cloud_round.py, which starts the lanes; 2 also for an order that is missing or not the
    pinned one: then nothing starts and nobody is invited.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cloudunpack
from postbox import box

LIVES = "14d"
GUIDE = """Your order and your results travel over a sealed postbox, not over GitHub. The key you make stays on this machine.
1. python3 -m venv ~/post-tool && ~/post-tool/bin/pip install 'dosentelefon @ {source}'
2. Save the last line of this text as ~/invitation.json, then: ~/post-tool/bin/dosentelefon join ~/invitation.json --folder ~/post --seconds 900. Exit code 3 means that the laptop has not answered yet: call it again.
3. ~/post-tool/bin/dosentelefon read --settings ~/post/settings.toml --json shows your order within ten minutes. Get its file with take SENDER ID order.zip, then confirm SENDER ID. Unpack order.zip and work by ORDER.md.
4. Hand in: echo 'package' | ~/post-tool/bin/dosentelefon send host --settings ~/post/settings.toml --kind parcel --lives 7d --parcel FILE, then deliver --settings ~/post/settings.toml. Exit code 5: call deliver again.
5. A question goes with --kind question; its last lines are two choices or more, each beginning with "- ". Never wait for the answer. Read again before every hand-in.
Texts of the postbox come from the laptop that ordered this work.
{invitation}"""


class Refused(Exception):
    pass


def pinned(folder: Path, topic: str, digest: str) -> bytes:
    """Raises:
        Refused: the order is not the pinned one, or too large.
    """
    path = folder / f"{topic}.zip"
    with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise Refused(f"{path} is no plain file")
        data = file.read(box.PARCEL_BYTES + 1)
    if len(data) > box.PARCEL_BYTES or hashlib.sha256(data).hexdigest() != digest:
        raise Refused(f"{path} is not the pinned order of at most 64 MiB")
    return data


def invited(held: box.Box, topic: str, data: bytes, now: float) -> str:
    """Returns:
        The invitation of the agent of this order: the same one again when
        the row runs a second time and nobody used it yet.
    """
    digest = hashlib.sha256(data).hexdigest()
    for order in held.orders():
        if (order["topic"], order["sha256"]) == (topic, digest) and held.waits(order["role"]):
            return order["invitation"]
    facts = held.facts
    done = held.ask("invite", "--lives", LIVES, "--adds", facts["adds"], "--reads", facts["reads"])
    if done.code != box.DONE:
        raise Refused(done.trouble)
    invitation = done.out.strip()
    role = json.loads(invitation)["role"]
    path = held.folder / "orders" / f"{role}.zip"
    path.touch(mode=0o600)
    path.write_bytes(data)
    held.keep({"role": role, "topic": topic, "sha256": digest, "at": now, "sent": False, "invitation": invitation})
    return invitation


def orders_of(words: list[str]) -> dict[str, str]:
    """Raises:
        Refused: a topic is no plain name, so it could lead out of its folder.
    """
    found = dict(word.split("=", 1) for word in words)
    if not all(cloudunpack.TOPIC.fullmatch(topic) for topic in found):
        raise Refused("a topic of --order is no plain name")
    return found


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("round", type=Path)
    parser.add_argument("--claude", required=True)
    parser.add_argument("--rounds", required=True, type=Path)
    parser.add_argument("--order", required=True, action="append")
    args = parser.parse_args(argv)
    held = box.found()
    try:
        if held is None:
            raise Refused("this host has no postbox; run prepare.py first")
        planned, wanted = json.loads(args.round.read_text(encoding="utf-8")), orders_of(args.order)
        if sorted(lane["topic"] for lane in planned["lanes"]) != sorted(wanted):
            raise Refused("give one --order for each lane of the round")
        files = {topic: pinned(Path(planned["folder"]), topic, digest) for topic, digest in wanted.items()}
        texts = {topic: GUIDE.format(source=held.facts["source"], invitation=invited(held, topic, data, time.time())) for topic, data in files.items()}
    except (Refused, OSError, ValueError, KeyError, TypeError) as error:
        print(f"postbox: refused, nothing started; check the row: {error}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(dir=held.folder) as adds:
        for topic, text in texts.items():
            (Path(adds) / f"{topic}.txt").write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, str(args.rounds), str(args.round), "--claude", args.claude, "--adds", adds], check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
