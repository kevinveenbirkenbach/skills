"""The folder of the sealed postbox on this host and the program that works in it (requirement 498)."""

from __future__ import annotations

import json
import math
import os
import subprocess
import time
from pathlib import Path
from typing import NamedTuple

POINTER = Path.home() / ".config" / "kvb-orchestrator" / "postbox.json"
ENTRY = "import sys; from dosentelefon.command.main import main; sys.exit(main())"
DONE, NOTHING_NEW, CARRIER_DOWN, NO_ANSWER = 0, 4, 5, 124
SAID = 200
HERE = f"{Path(__file__).parent}/"
SECONDS, LONG = 120, 320
PARCEL_BYTES = 64 << 20
GRACE = 10


class Answer(NamedTuple):
    code: int
    out: str
    trouble: str


def replaced(path: Path, text: str) -> None:
    """Writes text into path at once, open to its owner alone."""
    staged = path.with_name(f".{path.name}.new")
    staged.unlink(missing_ok=True)
    with os.fdopen(os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as held:
        held.write(text)
        held.flush()
        os.fsync(held.fileno())
    os.replace(staged, path)
    settled(path.parent)


def settled(folder: Path) -> None:
    """The names in folder outlive a loss of power."""
    held = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(held)
    finally:
        os.close(held)


def warned(raw: str) -> str:
    """Returns:
        What the program said beside its routine words.
    """
    lines = [line.removeprefix("dosentelefon: ").replace(HERE, "") for line in raw.splitlines()]
    return " ".join(line for line in lines if line != "nothing new" and not line.endswith(" is done"))[-SAID:]


def ended(done: subprocess.Popen) -> None:
    """Asks the program to stop, so that it ends what it started too."""
    done.terminate()
    try:
        done.communicate(timeout=GRACE)
    except subprocess.TimeoutExpired:
        done.kill()


class Box(NamedTuple):
    """Args:
        folder: holds the keys, the settings and the program; no agent of
            this host may read it.
        until: when time.monotonic() has come that far, the program is
            started no more.
    """

    folder: Path
    until: float

    @property
    def settings(self) -> Path:
        return self.folder / "host.toml"

    @property
    def owner(self) -> Path:
        return self.folder / "owner.key"

    @property
    def facts(self) -> dict[str, str]:
        """Returns:
            {owner, adds, reads, source}: the public key of the owner, the two
            links and the address the agents load the program from.
        """
        return json.loads((self.folder / "facts.json").read_text(encoding="utf-8"))

    def run(self, words: list[str], text: str, seconds: int, more: dict[str, str]) -> Answer:
        """Args:
            words: of the command dosentelefon.
            text: for its standard input.
            more: variables beside the few it needs.
        """
        env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()), "PYTHONPATH": str(self.folder / "program" / "src"), "PYTHONDONTWRITEBYTECODE": "1", **more}
        argv = [str(self.folder / "venv" / "bin" / "python"), "-P", "-c", ENTRY, *words]
        left = min(seconds, self.until - time.monotonic())
        if left <= 0:
            return Answer(NO_ANSWER, "", f"{words[0]} waits for the next run")
        with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", env=env, cwd=self.folder) as done:
            try:
                out, raw = done.communicate(text, timeout=left)
            except subprocess.TimeoutExpired:
                ended(done)
                return Answer(NO_ANSWER, "", f"{words[0]} took over {left:.0f} seconds")
        said = warned(raw)
        if done.returncode not in (DONE, NOTHING_NEW):
            return Answer(done.returncode, out, f"{words[0]} ended with {done.returncode}: {said}")
        return Answer(done.returncode, out, f"{words[0]}: {said}" if said else "")

    def ask(self, name: str, *words: str) -> Answer:
        return self.run([name, "--settings", str(self.settings), *words], "", SECONDS, {})

    def orders(self) -> list[dict]:
        """Returns:
            {role, topic, sha256, at, sent, invitation} of each agent that was
            invited: sha256 is of its order, <role>.zip beside the record.
        """
        return [json.loads(path.read_text(encoding="utf-8")) for path in sorted((self.folder / "orders").glob("r*.json"))]

    def waits(self, role: str) -> bool:
        """Returns:
            Whether the invitation of role still lets somebody in.
        """
        return (self.folder / "host" / "invited" / role).exists()

    def keep(self, order: dict) -> None:
        replaced(self.folder / "orders" / f"{order['role']}.json", json.dumps(order, sort_keys=True))


def found() -> Box | None:
    """Returns:
        The postbox of this host, None without one.
    """
    if not POINTER.exists():
        return None
    return Box(Path(json.loads(POINTER.read_text(encoding="utf-8"))["folder"]), math.inf)
