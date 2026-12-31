"""Args:
    The host runner's part of the live numbers on a merge card (requirement
    457): the pull requests the hub lists at WANTED, read with the operator's
    gh, and the counts posted to RECORD.

Returns:
    Reader, whose step() the runner's loop calls. Reads GitHub only.
"""

from __future__ import annotations

import functools
import json
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import github_waits
import runnercall

WANTED = "/api/checks/wanted"
RECORD = "/api/runner/checks"
PULL = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]{0,38}/(?!\.{1,2}#)[A-Za-z0-9._-]{1,100})#([1-9][0-9]{0,6})")
PULLS_LIMIT = 12
SIDE_BY_SIDE = 4
LOST = "a merge card gets no checks of now"
NO_GH = "the runner of this host has no gh"
Gh = Callable[[list[str], str | None], tuple[int, str, str]]


def answered(gh: Gh, argv: list[str]) -> tuple[object, str]:
    """Args:
        gh: github_actions.gh_runner().

    Returns:
        (parsed JSON, "") of one read, else (None, why).
    """
    code, out, error = gh(argv, None)
    if code:
        said = error.strip().splitlines()
        return None, said[0] if said else f"gh exited {code}"
    try:
        return json.loads(out), ""
    except ValueError:
        return None, "gh printed no JSON"


def checks_of(gh: Gh | None, pull: str) -> dict:
    """Returns:
        {pull, green, skipped, running, red} of its newest commit, or {pull,
        error}.
    """
    if gh is None:
        return {"pull": pull, "error": NO_GH}
    slug, number = PULL.fullmatch(pull).groups()
    found, failure = github_waits.tallied({"slug": slug, "run": None, "pull": number}, functools.partial(answered, gh))
    return {"pull": pull, "error": failure} if found is None else {"pull": pull, "skipped": found[github_waits.IDLE], **{word: found[state] for state, word in github_waits.WORDS.items()}}


class Reader:
    def __init__(self) -> None:
        self.thread: threading.Thread | None = None

    def step(self, base: str, gh: Gh | None, steps: runnercall.Steps) -> None:
        """Read what the hub wants in a thread of its own.

        Args:
            base: the hub's address.
            gh: how GitHub is asked; one that does not answer holds up no
                row, for the next step only waits for the end of the thread.
            steps: names a fault of the reading once.
        """
        if self.thread is not None and self.thread.is_alive():
            return
        listed = runnercall.call(base, WANTED, None).get("pulls")
        pulls = [pull for pull in (listed if isinstance(listed, list) else []) if isinstance(pull, str) and PULL.fullmatch(pull)][:PULLS_LIMIT]
        if pulls:
            self.thread = threading.Thread(target=steps.run, args=(LOST, functools.partial(self.read, base, gh, pulls)), daemon=True)
            self.thread.start()

    def read(self, base: str, gh: Gh | None, pulls: list[str]) -> None:
        with ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
            for row in pool.map(functools.partial(checks_of, gh), pulls):
                runnercall.call(base, RECORD, {"checks": [row]})

    def join(self) -> None:
        if self.thread is not None:
            self.thread.join()
