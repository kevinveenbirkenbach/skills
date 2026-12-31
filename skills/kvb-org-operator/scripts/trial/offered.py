"""Returns:
    offers(): whether a script offers `--check`, a run of it that only reads.
    given(): the variables a row gives a script.
    asked(): what the check of each such script a row runs says
    (requirement 455).
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

FLAG = "--check"
OFFER = re.compile(r"^[ \t]*#+[ \t]*--check:[ \t]+\S", re.MULTILINE)
GIVEN = "KVB_CHECK_GIVEN"
TEXT_LIMIT = 1 << 20
SECONDS = 30
SHOWN = 4000
UNSURE = re.compile(r"[$`*?\[\]{}]")
UNSURE_VALUE = re.compile(r"[$`]")
HOME = re.compile(r"[=:]~")
UNREAD = "{script} offers --check, which did not run: the shell writes a word of its call first"
UNBOXED = "{script} offers --check, which did not run: this machine has no sandbox to keep it from writing"
TOOK = "{script} --check gave no answer in {seconds} s"
SAID_NO = "{script} --check says no: exit {code}"
REFUSED = "{script} offers --check, which did not run: it does not know this call (exit {code})"
UNSTARTED = "{script} offers --check, which did not run: the sandbox could not start it"
BOX = "readonly: "


class Call(NamedTuple):
    """Args:
        script: the script's absolute path.
        argv: the call with FLAG right behind the script.
        at: where the script stands in argv.
        directory: the folder it starts in.
        given: what given() says, None too when the shell writes a word of
            argv.
        sure: whether a no refuses the row, as no earlier step may still turn
            it into a yes.
    """

    script: str
    argv: list[str]
    at: int
    directory: str
    given: dict[str, str] | None
    sure: bool


def offers(text: str) -> bool:
    """Returns:
        Whether the script says in a comment line of its own what its FLAG
        looks at, as `# --check: the lock is free`. A --check without that
        line is no offer: in many scripts it exits 1 when there is something
        to do.
    """
    return OFFER.search(text) is not None


def given(front: list[str], command: str, watch: ModuleType) -> dict[str, str] | None:
    """Args:
        front: the words of a step in front of its program.
        command: the row as it is written.
        watch: the kvb-org-organize watch module, which reads the shell.

    Returns:
        The variables these words give the program, each ~ written out; None
        when only the shell knows a value: one with a $, a ` or a command
        watch took out, one with a ~ that is quoted, and behind a program
        such as env any UNSURE one.
    """
    first = next((at for at, word in enumerate(front) if not watch.ASSIGNMENT.fullmatch(word)), len(front))
    bare, found = command.split(), {}
    for at, word in enumerate(front):
        if not watch.ASSIGNMENT.fullmatch(word):
            continue
        if (UNSURE_VALUE if at < first else UNSURE).search(word) or watch.PLACEHOLDER in word or (HOME.search(word) and word not in bare):
            return None
        name, value = word.split("=", 1)
        found[name] = ":".join(map(os.path.expanduser, value.split(":")))
    return found


def text_of(path: str, digest: str | None, pins: ModuleType) -> bytes | None:
    """Returns:
        The bytes of the script, those its pin names when it has one, None
        for no readable file or one over TEXT_LIMIT.

    Raises:
        pins.Refused: the file differs from its pin.
    """
    if digest is not None:
        return pins.read_pinned(path, digest)
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > TEXT_LIMIT:
            return None
        return Path(path).read_bytes()
    except OSError:
        return None


def answer(call: Call, pinned: bytes | None, box: Path, ended: Callable[..., tuple[int | None, str]]) -> tuple[bool, str] | None:
    """Args:
        pinned: the checked bytes of a pinned script; a private copy of them
            runs as pins.py runs the row, so no change of the file after its
            reading starts instead; None runs the file itself.
        box: readonly.py, which reads GIVEN.
        ended: childrun.ended().

    Returns:
        (True, why the check refuses the row), its output printed to stderr;
        (False, why it did not run) for exit 2 of a script that does not know
        the call, and for BOX in front of 125, no sandbox, or of 126, which
        the shell may start but pins.py not; None when it exits 0.
    """
    name = Path(call.script).name
    with tempfile.TemporaryDirectory(prefix="kvb-check-") as folder:
        argv = list(call.argv)
        if pinned is not None:
            copy = Path(folder) / name
            copy.write_bytes(pinned)
            copy.chmod(0o700)
            argv[call.at] = str(copy)
        code, output = ended([sys.executable, "-I", "-B", str(box), *argv], call.directory, {**os.environ, GIVEN: json.dumps(call.given)}, SECONDS)
    if output and code != 0:
        print(output[-SHOWN:].rstrip(), file=sys.stderr)
    if code is None:
        return True, TOOK.format(script=name, seconds=SECONDS)
    if output.startswith(BOX) and code in ({125} if pinned else {125, 126}):
        return False, UNSTARTED.format(script=name)
    return (code != 2, (REFUSED if code == 2 else SAID_NO).format(script=name, code=code)) if code else None


def called(call: Call, pinned: bytes | None, readonly: ModuleType, childrun: ModuleType) -> Iterator[tuple[bool, str]]:
    """Yields:
        As asked() of the one call whose script offers a check.
    """
    name = Path(call.script).name
    if call.given is None or UNSURE.search(" ".join(call.argv)):
        yield False, UNREAD.format(script=name)
    elif not readonly.available():
        yield False, UNBOXED.format(script=name)
    elif said := answer(call, pinned, Path(readonly.__file__), childrun.ended):
        yield said[0] and call.sure, said[1]


def asked(calls: list[Call], held: dict[str, str], pins: ModuleType, readonly: ModuleType, childrun: ModuleType) -> Iterator[tuple[bool, str]]:
    """Args:
        calls: one Call per script the row runs.
        held: the row's pins, path to sha256.
        pins: the pins module.
        readonly: the module of the sandbox the check runs in.
        childrun: the module whose ended() runs it.

    Yields:
        (True, why the row is refused) for a check that fails or writes, and
        (False, why) for one that could not be tried or whose no an earlier
        step may still change. The same call runs once, however often the row
        makes it.
    """
    seen = set()
    for call in calls:
        key = (*call.argv, call.directory, str(call.given))
        if key in seen:
            continue
        seen.add(key)
        try:
            data = text_of(call.script, held.get(call.script), pins)
        except pins.Refused as refusal:
            yield True, str(refusal)
            continue
        if data is None or not offers(data.decode(errors="replace")):
            continue
        yield from called(call, data if call.script in held else None, readonly, childrun)
