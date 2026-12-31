"""The marker ~/.cloud-ready.json: what this machine has. README.md names its form."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from loading import (
    HERE,
    Refused,
    begun,
    core_part,
    ended,
    linked_release,
    listed,
    loadable,
    members,
    own_quality,
    programs,
    surroundings,
)

ANSWER = 15
ALL_ANSWERS = 45
NUMBER = re.compile(r"\d+(?:\.\d+)+[\w.+-]*")
UNLOADED = "the programs were not all loaded and asked"


def marker() -> Path:
    return Path.home() / ".cloud-ready.json"


def read() -> dict:
    """Returns:
        The marker.

    Raises:
        OSError: there is none, or it cannot be read.
        ValueError: it holds no JSON.
    """
    return json.loads(marker().read_text(encoding="utf-8"))


def earlier() -> dict:
    """Returns:
        The marker a setup or a load left, with a reason alone when none can
        be read.
    """
    try:
        return read()
    except (OSError, ValueError):
        return {"reason": "no setup left a marker"}


def write(facts: dict) -> None:
    """Args:
        facts: the whole marker but its norm and the time; it is replaced in
            one step.
    """
    entry = {**facts, "norm": 1, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    draft = marker().with_suffix(".new")
    draft.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    draft.replace(marker())


@contextlib.contextmanager
def doubted(earlier: dict) -> Iterator[None]:
    """Args:
        earlier: the marker as it is.

    Yields:
        Nothing, while a load runs. A marker that said ready says partial
        from here on, so a load that is killed leaves no wrong promise; one
        that was refused changed nothing and gets its word back.
    """
    if earlier.get("state") != "ready":
        yield
        return
    write({**earlier, "state": "partial", "reason": UNLOADED})
    try:
        yield
    except Refused:
        write(earlier)
        raise


def said(name: str, words: list[str], until: float) -> str | None:
    """Args:
        until: the time.monotonic() the answer has to be there at.

    Returns:
        What the program prints, None when it is missing, fails or is late.
    """
    path = shutil.which(name, path=surroundings()["PATH"])
    left = min(ANSWER, until - time.monotonic())
    if path is None or left <= 0:
        return None
    try:
        code, printed = ended([path, *words], left, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError:
        return None
    return printed.decode("utf-8", errors="replace") if code == 0 else None


def pinned(name: str) -> str | None:
    """Returns:
        The version the program has to answer with, None for a Quality that
        is not the one nix loaded last.
    """
    if name != "quality":
        return listed()["programs"][name]["version"]
    return linked_release() if own_quality() else None


def commit_of(group: str, until: float) -> str | None:
    """Returns:
        The commit the versions of this part of core come from, None while
        the part is not whole.
    """
    whole = said(sys.executable, ["-I", str(HERE / "core.py"), "ask", core_part(group)], until)
    return None if whole is None else listed()["core"]["commit"][:12]


def lies_there(name: str) -> str | None:
    """Returns:
        `present` for a program that tells no version; one the setup loads
        counts only where the setup puts it.
    """
    ours = listed()["programs"][name]["group"] in loadable()
    return "present" if shutil.which(name, path=str(programs()) if ours else surroundings()["PATH"]) else None


def version(name: str, until: float) -> str | None:
    """Returns:
        The version the program answers with, None when it is absent or
        answers with another one than its pin. A program of the image has no
        pin; one that tells no version counts as `present`. After a load that
        did not come through none of its group counts.
    """
    entry = listed()["programs"][name]
    if begun(entry["group"]).exists():
        return None
    if core_part(entry["group"]):
        return commit_of(entry["group"], until)
    if entry["asks"] is None:
        return lies_there(name)
    text = said(name, [entry["asks"]], until)
    if text is None:
        return None
    found = NUMBER.search(text)
    if entry["group"] not in loadable():
        return found.group(0) if found else "present"
    return found.group(0) if found and found.group(0) == pinned(name) else None


def silent(name: str, until: float) -> bool:
    """Returns:
        Whether the limit tools.json names for the program holds here: the
        data it needs is missing, or the command `fine` does not go through.
    """
    entry = listed()["programs"][name]
    if "limit" not in entry or "holds" in entry and (Path.home() / entry["holds"]).is_file():
        return False
    return "fine" not in entry or said(entry["fine"][0], entry["fine"][1:], until) is None


def elsewhere(installed: Iterable[str]) -> str:
    """Returns:
        The programs whose bare name leads this session to another program
        or to none, because of the order of its PATH.
    """
    return ", ".join(name for name in installed if shutil.which(name) is None or not os.path.samefile(shutil.which(name), shutil.which(name, path=surroundings()["PATH"])))


def limits(installed: dict[str, str], until: float) -> dict[str, str]:
    """Returns:
        Per program what it does not do on this machine.
    """
    known = listed()["programs"]
    found = {name: entry["limit"] for name, entry in known.items() if silent(name, until)}
    unseen = ", ".join(name for name, entry in known.items() if "medusa" in entry.get("of", ()) and name not in installed)
    texts = {
        "medusa": ("leaves out without a word what is missing: {}", unseen),
        "PATH": (f"call these as {programs()}/NAME, their bare name leads to another program or to none: {{}}", elsewhere(name for name in installed if not core_part(known[name]["group"]))),
    }
    return {**found, **{name: text.format(names) for name, (text, names) in texts.items() if names}}


def absent(name: str, failed: dict[str, str]) -> str:
    """Returns:
        Why the program does not count, and the command that loads it.
    """
    entry = listed()["programs"][name]
    group = listed()["groups"][entry["group"]]
    if "why" in group:
        return group["why"]
    cause = "its last load did not come to its end" if begun(entry["group"]).exists() else "no answer with its pinned version came in time"
    reasons = {entry["group"]: cause, **failed}
    return f"{reasons[entry['group']]}; run: cloud-ready load {entry['group']}"


def inspected(failed: dict[str, str], reason: str) -> dict:
    """Args:
        failed: per group why its command did not go through.
        reason: why the setup before it is not whole, else empty.

    Returns:
        The facts of the marker about the programs, asked from each of them.
        The state is ready once all the setup loads is there and no reason
        stands against it.
    """
    names, until = list(listed()["programs"]), time.monotonic() + ALL_ANSWERS
    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = zip(names, pool.map(lambda name: version(name, until), names), strict=True)
        installed = {name: found for name, found in answers if found}
    whole = all(name in installed for group in loadable() for name in members(group))
    left = {name: absent(name, failed) for name in names if name not in installed}
    return {"state": "ready" if whole and not reason else "partial", "reason": reason, "installed": installed, "left_out": left, "limits": limits(installed, until)}
