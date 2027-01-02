#!/usr/bin/env python3
"""
Args:
    signed: ask whether a receipt of a review from the cloud comes from a
        sender this laptop knows, before anything in it is read.
    --receipt: the receipt; its signature lies beside it as <receipt>.sig,
        made by `ssh-keygen -Y sign -n kvb-review-receipt`.

Returns:
    Exit 0 and `signed by <sender>`, or 1 and the reason on stderr. It
    writes nothing and never parses the receipt.

Attributes:
    SENDERS: the public keys of the known senders in the allowed-signers
        form of ssh-keygen(1), one `<sender> <key>` per line. Only the
        operator writes it; no repository and no receipt can name another.
    NAMESPACE: what a signature must be made for, so one given for a commit
        or a file of another kind never passes for a receipt.
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SENDERS = Path.home() / ".config" / "kvb-orchestrator" / "review-senders"
NAMESPACE = "kvb-review-receipt"
SUFFIX = ".sig"
RECEIPT_BYTES, SIGNATURE_BYTES = 2 * 1024 * 1024, 16 * 1024
TIMEOUT = 20


class Refused(Exception):
    pass


def content(path: Path, limit: int, what: str) -> bytes:
    """Args:
        path: a file somebody else wrote.
        limit: the most bytes it may hold.
        what: its name in the reason.

    Returns:
        Its bytes; Refused for a link, another kind of file, and one that is
        missing or larger.
    """
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as error:
        raise Refused(f"{what} cannot be opened: {error.strerror}") from error
    with open(handle, "rb") as file:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise Refused(f"{what} is no plain file")
        data = file.read(limit + 1)
    if len(data) > limit:
        raise Refused(f"{what} holds more than {limit} bytes")
    return data


def asked(program: str, words: list[str], data: bytes) -> list[str] | None:
    """Returns:
        The lines `ssh-keygen -Y` answers; None once it says no.
    """
    done = subprocess.run([program, "-Y", *words], input=data, capture_output=True, timeout=TIMEOUT, check=False)
    return done.stdout.decode("utf-8", "replace").splitlines() if done.returncode == 0 else None


def admitted(receipt: Path, senders: Path) -> tuple[str, bytes]:
    """Args:
        receipt: the receipt, its signature beside it.
        senders: the known senders, SENDERS on a laptop.

    Returns:
        The sender and the very bytes the signature covers, so that whoever
        parses them reads what was checked; Refused without a signature and
        for a sender who is not known, both before the receipt is opened, and
        for bytes that were changed.
    """
    program = shutil.which("ssh-keygen")
    if program is None:
        raise Refused("ssh-keygen is not installed, so no signature can be checked")
    known = content(senders, RECEIPT_BYTES, "the list of known senders")
    seal = content(receipt.with_name(receipt.name + SUFFIX), SIGNATURE_BYTES, "the signature of the receipt")
    with tempfile.TemporaryDirectory() as folder:
        allowed, signature = Path(folder, "senders"), Path(folder, "signature")
        allowed.write_bytes(known)
        signature.write_bytes(seal)
        place = ["-s", str(signature), "-f", str(allowed)]
        names = asked(program, ["find-principals", *place], b"")
        if not names:
            raise Refused("its signature is from nobody this laptop knows")
        data = content(receipt, RECEIPT_BYTES, "the receipt")
        for name in names:
            if asked(program, ["verify", *place, "-n", NAMESPACE, "-I", name], data) is not None:
                return name, data
    raise Refused("its signature does not fit the receipt")


def main() -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("signed", allow_abbrev=False).add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    try:
        sender, _ = admitted(args.receipt, SENDERS)
    except Refused as error:
        print(f"receipt refused: {error}; leave it unread, run review.py plan and review its lenses here. Only the operator can add a sender to {SENDERS}", file=sys.stderr)
        return 1
    print(f"signed by {sender}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
