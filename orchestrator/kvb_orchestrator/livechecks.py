"""Returns:
    The checks of a pull request at the moment its merge card is opened
    (requirement 457): the page asks for them (LiveChecking.want_checks()),
    the host runner reads them on GitHub (client/livechecks.py) and the page
    shows them with the time of reading (LiveChecking.live_checks()).
"""

from __future__ import annotations

import re
import threading
import time

from .errors import ToolError
from .fields import decode, expect
from .prdiffs import pr_refs

CHECKS_ROUTE = "/api/checks"
WANTED_ROUTE = "/api/checks/wanted"
CHECK_ACTIONS = {"/api/checks/want": "want_checks"}
MERGES = re.compile(r"(?:^|\s)merge\s")
PULLS_LIMIT = 12
WANT_SECONDS = 60
KEPT_LIMIT = 200
FAULT_TEXT = 200
COUNTS = ("green", "skipped", "running", "red")


def commands_of(card: dict) -> list[tuple[object, object]]:
    """Returns:
        (command, directory) of the card and of each row its options add.
    """
    options = card["options"] if isinstance(card.get("options"), list) else []
    rows = [option["row"] for option in options if isinstance(option, dict) and isinstance(option.get("row"), dict)]
    return [(card.get("command"), card.get("directory")), *((row.get("command"), row.get("dir")) for row in rows)]


def merged_pulls(card: dict) -> list[str]:
    """Returns:
        "owner/repo#7" of every pull request a command of the card merges, at
        most PULLS_LIMIT.
    """
    found: dict[str, None] = {}
    for command, directory in commands_of(card):
        merging = [segment for segment in pr_refs.SEPARATOR.split(command if isinstance(command, str) else "") if MERGES.search(segment)]
        found.update(dict.fromkeys(ref["slug"] for ref in pr_refs.refs(merging, directory) if pr_refs.fetchable(ref["owner"], ref["repo"])))
    return list(found)[:PULLS_LIMIT]


def count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def reading(raw: object) -> dict | None:
    """Args:
        raw: one row of the runner: {pull, green, skipped, running, red}, one
            of a runner before today without skipped, or {pull, error} when
            GitHub did not tell all of them.

    Returns:
        It with its known fields alone, None for anything else.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("pull"), str):
        return None
    if isinstance(raw.get("error"), str) and raw["error"]:
        return {"pull": raw["pull"], "error": raw["error"][:FAULT_TEXT]}
    told = {"skipped": 0, **raw}
    if not all(count(told.get(word)) for word in COUNTS):
        return None
    return {"pull": raw["pull"], "error": "", **{word: told[word] for word in COUNTS}}


class LiveChecks:
    """Args:
        What the pages asked for and what the runner read, in memory alone: a
        restarted hub forgets both and the next opening asks again.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.asked: dict[str, float] = {}
        self.found: dict[str, dict] = {}

    def want(self, pulls: list[str], now: float) -> None:
        with self.lock:
            self.asked = {pull: at for pull, at in [*self.asked.items(), *((pull, now) for pull in pulls)] if now - at < WANT_SECONDS}

    def due(self, now: float) -> list[str]:
        """Returns:
            The pull requests asked for in the last WANT_SECONDS that the
            runner did not try since.
        """
        with self.lock:
            return [pull for pull, at in self.asked.items() if now - at < WANT_SECONDS and (pull not in self.found or self.found[pull]["tried"] < at)]

    def record(self, rows: list[dict], now: float) -> int:
        """Args:
            rows: reading() of the runner's rows; one with an error keeps the
                numbers read before it and their time.
        """
        with self.lock:
            taken = [row for row in rows if row["pull"] in self.asked]
            for row in taken:
                numbers = {"t": now, **{word: row[word] for word in COUNTS}} if not row["error"] else {key: value for key, value in self.found.get(row["pull"], {}).items() if key in ("t", *COUNTS)}
                self.found[row["pull"]] = {**numbers, "error": row["error"], "tried": now}
            self.found = dict(sorted(self.found.items(), key=lambda pair: pair[1]["tried"])[-KEPT_LIMIT:])
            return len(taken)

    def shown(self) -> dict[str, dict]:
        with self.lock:
            return {pull: dict(row) for pull, row in self.found.items()}


class LiveChecking:
    def want_checks(self, body: bytes) -> dict:
        """Args:
            body: {"pulls"}: merges of the card the operator opened.

        Returns:
            {"asked"}: the epoch second a reading must be newer than.
        """
        payload = decode(body)
        expect(payload, ("pulls",))
        pulls, now = payload["pulls"], time.time()
        named = {pull for card in self.match_served(False)["cards"] for pull in card.get("merges", [])}
        if not isinstance(pulls, list) or not pulls or len(pulls) > PULLS_LIMIT or not all(isinstance(pull, str) and pull in named for pull in pulls):
            raise ToolError(f"pulls must name at most {PULLS_LIMIT} pull requests that an open card merges")
        self.checks_now.want(pulls, now)
        return {"asked": now}

    def checks_wanted(self) -> dict:
        return {"pulls": self.checks_now.due(time.time())}

    def record_checks(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("checks",))
        raws = payload["checks"] if isinstance(payload["checks"], list) else []
        return {"recorded": self.checks_now.record([row for raw in raws[:PULLS_LIMIT] if (row := reading(raw)) is not None], time.time())}

    def live_checks(self) -> dict:
        """Returns:
            {"checks"}: per pull request {t, green, running, red, error, tried}:
            the newest numbers and when they were read, and why the last
            reading at tried brought none, "" when it did; without numbers
            while GitHub never answered.
        """
        return {"checks": self.checks_now.shown()}
