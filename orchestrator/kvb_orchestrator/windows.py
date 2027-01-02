"""A card says that the window of an agent can be closed (requirement 552)."""

from __future__ import annotations

import datetime
import functools
import hashlib
import json
import re
import shlex
import time
from typing import NamedTuple

from .choosing import decision_status
from .closers import AGENT_ID_LIMIT
from .council import agent
from .errors import ToolError
from .fields import expect, field
from .presence import BUSY, fresh_snapshot, status_time
from .rebinding import alike
from .records import iso_epoch
from .sharedfiles import shared_bytes

WINDOW_TOOL = "window_request"
FOLDER = "signoff"
LOOK, PAGE = ".look.json", ".md"
LOOK_KEYS = {"agent", "session", "order", "at", "finished", "went", "open", "read", "page"}
UNSAFE = re.compile(r"[^a-z0-9]+")
ORDER, ORDERED = re.compile(r"Sign (.+) off for good, with .+ as successor\?"), "Sign off"
LOOK_SECONDS = 120
LOOK_BYTES = 400_000
ALIVE_SECONDS = 600
CLOSED, STAYS = "Closed", "It stays open"
TITLE = 80
NEXT = "the chair runs signoff.py window --agent {0} of kvb-agent-signoff and sends the call it prints"


class Window(NamedTuple):
    """Args:
        name: the agent whose window it is, as the hub knows it.
        session: the id of the session that signed off.
        title: what the operator reads on the window.
        quiet: since when it did not work, in epoch seconds.
        keys: the session keys "Closed" ends.
    """

    name: str
    session: str
    title: str
    quiet: float
    keys: list[str]


def window_tool() -> dict:
    """Returns:
        The tool as tools/list shows it.
    """
    return {
        "name": WINDOW_TOOL,
        "description": "Ask the operator whether the window of an agent that signed off is closed. Only the holder of the chair can send it, right after signoff.py window of kvb-agent-signoff found nothing open. "
                       "While a card for that window waits, its id comes back and no second one is made. Read the answer with decision_wait.",
        "inputSchema": {"type": "object", "properties": {
            "agent": {"type": "string", "description": "The name of the agent that signed off, as the hub knows it."},
            "look": {"type": "string", "description": "The sha256 of the look, as signoff.py window prints it."},
        }, "required": ["agent", "look"], "additionalProperties": False},
    }


def clock(when: float) -> str:
    return f"{datetime.datetime.fromtimestamp(when, datetime.UTC):%Y-%m-%d %H:%M} UTC"


def options(name: str, ends: bool, bound: bool) -> list[dict]:
    """Args:
        name: the agent that signed off.
        ends: whether a session key that "Closed" ends is still bound.
        bound: whether any session key is bound to the name now.
    """
    closed = f"The name {name} ends in the hub for the session that signed off." if ends else "In the hub nothing is left to end."
    stays = "" if bound else f" {name} holds no name in the hub: it can send you no card until it asks for its name anew and you sign that."
    return [
        {"label": CLOSED, "description": f"You closed it yourself. {closed}"},
        {"label": STAYS, "description": f"Nothing ends.{stays} A new card for this window comes only after {name} worked and finished anew."},
    ]


def went_words(went: dict[str, int]) -> str:
    return ", ".join(f"{count} to {agent(name)}" for name, count in sorted(went.items())) if went else "nothing was open"


def receivers(went: object) -> bool:
    """Returns:
        Whether went counts lines per short name, each on one line.
    """
    return isinstance(went, dict) and all(0 < len(name) <= AGENT_ID_LIMIT and name.isprintable() and isinstance(count, int) for name, count in went.items())


def sign_off(record: dict, name: str) -> bool:
    """Returns:
        Whether the record is the operator's signed yes to the card with
        which the agent itself asked to sign off.
    """
    asked = ORDER.match(record["question"])
    return record["choice"] == ORDERED and bool(record.get("message")) and asked is not None and {alike(asked.group(1)), alike(record["agent"])} == {alike(name)}


def read_look(data: bytes) -> dict | None:
    """Returns:
        The look signoff.py wrote, None for a file of another form.
    """
    try:
        look = json.loads(data)
    except ValueError:
        return None
    formed = isinstance(look, dict) and look.keys() == LOOK_KEYS and all(isinstance(look[name], str) for name in ("agent", "session", "order")) and receivers(look["went"]) and isinstance(look["open"], list)
    return look if formed and all(isinstance(look[name], int | float) for name in ("at", "finished")) else None


def running(known: dict[str, dict], name: str, session: str) -> dict | None:
    """Returns:
        What the hub knows of the session, None where it ended or carries the
        name of somebody else.
    """
    record = known.get(session, {})
    return record if record.get("running") is True and alike(agent(record.get("name"))) == alike(name) else None


def quiet_since(record: dict, name: str) -> float:
    """Raises:
        ToolError: the session works, or nobody can say since when it does
            not.
    """
    if record.get("status") == BUSY:
        raise ToolError(f"{name} works right now: ask again once its session is quiet")
    since = status_time(record)
    if not since:
        raise ToolError(f"nobody can say since when {name} is quiet: try again in a minute")
    return since


def unseen(record: dict) -> bool:
    """Returns:
        Whether the operator called this window closed and nobody looked at
        its session since.
    """
    mark = record.get("window")
    return bool(mark) and record["choice"] == CLOSED and mark["alive"] is None


class Windows:
    @functools.cached_property
    def called_closed(self) -> set[str]:
        """Returns:
            The unseen() cards, by their ids: read once from all decisions,
            window_answered() adds each that comes later.
        """
        return {record["id"] for record in self.decisions.rows() if unseen(record)}

    def order_stands(self, name: str, message: str) -> float:
        """Args:
            message: the one that began the sign-off the look was made at; an
                order of an earlier sign-off of the name counts for no other.

        Returns:
            When the operator signed that order to sign the agent off.

        Raises:
            ToolError: the operator signed no such order, or called the
                window closed since.
        """
        orders = [iso_epoch(record["decided"]) for record in self.decisions.rows() if sign_off(record, name) and record["message"] == message]
        closed = [record["window"]["answered"] for record in self.window_cards(name) if record["choice"] == CLOSED]
        if not orders or max(closed, default=0) > orders[0]:
            raise ToolError(f"no order of the operator to sign {name} off stands: {name} asks for one with signoff.py propose of kvb-agent-signoff")
        return orders[0]

    def looked_at(self, name: str, sha256: str) -> tuple[dict, str]:
        """Args:
            sha256: the one of the look the chair made itself: every agent
                may write into the shared folder.

        Returns:
            What signoff.py wrote down about the agent, and the page of its
            successors.

        Raises:
            ToolError: nobody looked just now, or a point is still open.
        """
        place = self.council / FOLDER / UNSAFE.sub("-", name.casefold()).strip("-")
        again = NEXT.format(shlex.quote(name))
        data = shared_bytes(self.council, f"{place}{LOOK}", "the look", LOOK_BYTES)
        look = read_look(data)
        if look is None or alike(look["agent"]) != alike(name) or hashlib.sha256(data).hexdigest() != sha256:
            raise ToolError(f"the look at {name} is not the one of this call: {again}")
        if not 0 <= time.time() - look["at"] <= LOOK_SECONDS:
            raise ToolError(f"the look at {name} is older than {LOOK_SECONDS} s: {again}")
        if look["open"]:
            raise ToolError(f"no card, {name} still holds {', '.join(map(str, look['open']))}: it hands each over or ends it first")
        page = shared_bytes(self.council, f"{place}{PAGE}", "the hand-over", LOOK_BYTES)
        if hashlib.sha256(page).hexdigest() != look["page"]:
            raise ToolError(f"the hand-over of {name} changed after the look: {again}")
        return look, page.decode("utf-8", "replace")

    def window_of(self, name: str, session: str, order: float) -> Window:
        """Args:
            session: the one that signed off. Another of that name belongs to
                an agent that came later.
            order: when the operator signed for the sign-off.

        Raises:
            ToolError: the hub does not know its sessions now, this one ended,
                or it still works.
        """
        known = fresh_snapshot(self.agent_sessions, time.time())
        if known is None:
            raise ToolError("the hub does not know now which sessions run: try again in a minute")
        record = running(known, name, session)
        if record is None:
            raise ToolError(f"the session of {name} that signed off runs no more, so there is no window to close and no card")
        return Window(agent(record["name"]), session, " ".join(record["name"].split())[:TITLE], quiet_since(record, name), self.keys_of(name, order))

    def window_cards(self, name: str) -> list[dict]:
        """Returns:
            The cards for the window of the agent, the newest last.
        """
        found = [record for record in self.decisions.rows() if record.get("window") and alike(record["window"]["agent"]) == alike(name)]
        return sorted(found, key=lambda record: record["created_ts"])

    def kept_open(self, name: str, finished: float) -> str:
        """Args:
            finished: when the agent last finished its sign-off.

        Returns:
            Why no new card comes: the operator answered after that. "" for
            an agent that finished anew or was never asked about.
        """
        answered = [record for record in self.window_cards(name) if record["window"]["answered"] is not None]
        if not answered or answered[-1]["window"]["answered"] < finished:
            return ""
        last = answered[-1]
        return f"the operator answered \"{last['choice']}\" at {clock(last['window']['answered'])}: a new card comes only after {name} worked and finished anew"

    def window_card(self, asker: str, window: Window, lines: list[str], documents: list[dict]) -> dict:
        bound = self.keys_of(window.name, time.time())
        offered = options(window.name, not set(bound).isdisjoint(window.keys), bool(bound))
        made = self.decision_request({"question": "\n".join(lines), "options": offered, "agent": asker, "recommended": "", "documents": documents}, "")
        self.decisions.change(made["id"], {"window": {"agent": window.name, "title": window.title, "session": window.session, "keys": window.keys, "answered": None, "alive": None}})
        return made

    def window_request(self, arguments: dict, caller: dict | None) -> dict:
        """Args:
            arguments: agent, whose window it is, and look, the sha256 of
                what the chair's own look at it wrote.
            caller: mcp_caller() of the call, past caller_gate().

        Returns:
            What decision_request returns, of the card that waits already
            where there is one.
        """
        expect(arguments, ("agent", "look"))
        refusal = self.chair_refusal(caller)
        if refusal:
            raise ToolError(f"only who holds the chair sends this card: {refusal}")
        name = agent(field(arguments, "agent"))
        with self.decisions.changed:
            waiting = [record for record in self.window_cards(name) if decision_status(record, time.time()) == "pending"]
            if waiting:
                return {"id": waiting[-1]["id"], "status": "pending", "url": self.url()}
            look, page = self.looked_at(name, arguments["look"])
            order = self.order_stands(name, look["order"])
            kept = self.kept_open(name, look["finished"])
            if kept:
                raise ToolError(kept)
            window = self.window_of(name, look["session"], order)
            lines = [f"Close the window \"{window.title}\"?", f"- {window.name} signed off: {went_words(look['went'])}.", f"- Quiet since {clock(window.quiet)}."]
            return self.window_card(caller["agent"], window, lines, [{"path": "hand-over.md", "text": page}])

    def window_answered(self, record: dict, label: str) -> None:
        """Args:
            record: a decision the operator just answered with label.

        Returns:
            Nothing. "Closed" ends the name in the hub, every other answer
            only is remembered; no session, window or process is ended.
        """
        mark = record.get("window")
        if not mark:
            return
        self.decisions.change(record["id"], {"window": {**mark, "answered": time.time()}})
        if label == CLOSED:
            self.end_name(mark["agent"], mark["keys"])
            if mark["alive"] is None:
                self.called_closed.add(record["id"])

    def remind_windows(self) -> None:
        """Returns:
            Nothing. A window the operator called closed whose session still
            runs ALIVE_SECONDS later gets one more card, and only one.
        """
        now = time.time()
        with self.decisions.changed:
            due = [record for record in map(self.decisions.get, sorted(self.called_closed)) if record["window"]["answered"] + ALIVE_SECONDS <= now]
            known = fresh_snapshot(self.agent_sessions, now) if due else None
            if known is None:
                return
            for record in due:
                mark = record["window"]
                alive = running(known, mark["agent"], mark["session"]) is not None
                self.decisions.change(record["id"], {"window": {**mark, "alive": alive}})
                self.called_closed.discard(record["id"])
                if alive:
                    self.remind_window(record["agent"], Window(mark["agent"], mark["session"], mark["title"], mark["answered"], mark["keys"]))

    def remind_window(self, asker: str, window: Window) -> None:
        """Args:
            window: as it stood on the first card, quiet its answer's time.
        """
        made = self.window_card(asker, window, [f"The window \"{window.title}\" still runs. Is it closed?", f"- You answered \"{CLOSED}\" at {clock(window.quiet)}.", "- Nothing was ended, and no further card reminds you."], [])
        mark = self.decisions.get(made["id"])["window"]
        self.decisions.change(made["id"], {"window": {**mark, "alive": True}})
