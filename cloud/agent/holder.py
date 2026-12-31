"""Who holds the draft now, and the hook of git that asks it before every push (requirement 458)."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

import door

DONE, SILENT, STOPPED, TAKEN = 0, 1, 3, 4
LINE = ("by", "commit", "since")
WHILE_STOPPED = ("read", "status", "wait")
WHILE_TAKEN = (*WHILE_STOPPED, "answer", "handover")
ALLOWED = {STOPPED: WHILE_STOPPED, TAKEN: WHILE_TAKEN}
REST = "stopped: put your work down, push nothing, and use `cloud-agent wait --minutes 9` until a go comes"
AWAY = "{by} took this draft over from commit {commit} on, since {since}: push nothing more. "
PACK = "Put what you have into your package, what is not pushed into its changes.patch, hand it in with `cloud-agent handover FOLDER` and end."
PACKED = "Your package is in: end here."
HOOK = Path(__file__).resolve().with_name("pre-push")
UNASKED = "{place} is not the hook of cloud-agent, so git asks nobody before a push: call `cloud-agent read` before each one and push only when it ends with 0"
UNKNOWN = "nothing was pushed: without an answer of GitHub nobody knows whether this draft is still yours. Your commits are safe here, push again later"
KEPT = "nothing was pushed"


def taken(notes: dict) -> dict | None:
    """Returns:
        {by, commit, since} of the newest take-over, None while the draft is
        this agent's own or nothing is open.
    """
    return (notes.get("status") or {}).get("taken")


def standing(held: dict) -> dict | None:
    """Args:
        held: the status comment an agent before this one left.

    Returns:
        The take-over it names, None without one of the known form.
    """
    found = held.get("taken")
    return {key: found[key] for key in LINE} if isinstance(found, dict) and all(isinstance(found.get(key), str) for key in LINE) else None


def code(notes: dict) -> int:
    if notes.get("stopped"):
        return STOPPED
    return TAKEN if taken(notes) else DONE


def shut(notes: dict, word: str) -> bool:
    """Returns:
        Whether a stop or a take-over keeps this word of the tool from acting.
    """
    found = code(notes)
    return found != DONE and word not in ALLOWED[found]


def ended(notes: dict) -> int:
    """Returns:
        The exit code of a call whose own work went well; stderr says what a
        stopped agent, or one whose draft was taken over, does next.
    """
    found = code(notes)
    if found == STOPPED:
        print(REST, file=sys.stderr)
    elif found == TAKEN:
        print(AWAY.format(**taken(notes)) + (PACKED if notes["status"]["state"] == "handed-over" else PACK), file=sys.stderr)
    return found


def hung() -> None:
    """Returns:
        Nothing; links HOOK into the repository. A hook that stands there
        already stays, as does a folder of hooks that is part of the work
        tree: then stderr says that the agent has to ask by itself.
    """
    hooks, own = (Path(door.git("rev-parse", "--path-format=absolute", *flags)) for flags in (("--git-path", "hooks"), ("--git-common-dir",)))
    place = hooks / HOOK.name
    if place.resolve() == HOOK:
        return
    if os.path.lexists(place) or not hooks.is_relative_to(own):
        print(UNASKED.format(place=place), file=sys.stderr)
        return
    hooks.mkdir(parents=True, exist_ok=True)
    place.symlink_to(HOOK)


def asked(read: Callable[[], int]) -> int:
    """Args:
        read: `cloud-agent read`: it looks below the pull request and gives
            its exit code.

    Returns:
        0 when the push goes on, else 1. A push of the tool itself goes on,
        for the tool has just asked. A silent GitHub keeps the push back.
    """
    if door.run(["git", "config", "--get", door.ASKED], None, door.SECONDS).stdout.strip() == "true":
        return 0
    for name in door.git("rev-parse", "--local-env-vars").split():
        os.environ.pop(name, None)
    found = read()
    if found:
        print(UNKNOWN if found == SILENT else KEPT, file=sys.stderr)
    return 1 if found else 0
