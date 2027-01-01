"""What the hub tells the host about the packages (requirement 464)."""

from __future__ import annotations

import contextlib
import json
import threading
from collections.abc import Iterator
from pathlib import Path

from .errors import Unavailable
from .records import read_json, write_atomic

LINES_FILE = "cloud-lines.json"
KEPT_ANSWERS = 200
NOTHING = {"stopped": False, "released": {}, "standing": {}, "answers": []}
BROKEN = f"{LINES_FILE} in the hub's state folder does not read, so nobody knows whether the answers are stopped: put a copy back, or remove the file to start anew"


class LineBook:
    """Args:
        file: the hub's own file {stopped, released, standing, answers} the
            host's timer reads: whether the operator stopped the answers of
            the lines, the decision that lifted the hold of a package by its
            fingerprint, {fingerprint, version, state, by, at, reason} by
            topic, and the last KEPT_ANSWERS {id, topic, order, question,
            text, by, at, decision}.
    """

    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.RLock()

    def read(self) -> dict:
        """Raises:
            Unavailable for a file that does not read.
        """
        if not self.file.exists():
            return json.loads(json.dumps(NOTHING))
        found = read_json(self.file)
        if not isinstance(found, dict) or any(not isinstance(found.get(name), type(empty)) for name, empty in NOTHING.items()):
            raise Unavailable(BROKEN)
        return found

    @contextlib.contextmanager
    def changed(self) -> Iterator[dict]:
        """Yields:
            What the file holds; it is written once the caller is done with it.
        """
        with self.lock:
            book = self.read()
            yield book
            book["answers"] = book["answers"][-KEPT_ANSWERS:]
            write_atomic(self.file, json.dumps(book, sort_keys=True).encode())


def given(book: dict, topic: str, order: str) -> int:
    """Returns:
        How many answers the line gave the agent of this order without a
        click of the operator.
    """
    return sum(row["topic"] == topic and row["order"] == order and not row["decision"] for row in book["answers"])
