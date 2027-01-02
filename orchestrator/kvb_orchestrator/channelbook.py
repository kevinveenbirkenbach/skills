"""The channels of the operator and the circles that mirror a group of another service (373)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from .errors import ToolError
from .signed import channelitems
from .sqlitedb import Database

SQL = {path.stem: path.read_text(encoding="utf-8") for path in (Path(__file__).parent / "sql" / "channels").rglob("*.sql")}
SCHEMA = tuple(part for part in SQL["schema"].split(";\n") if part.strip())
RADIO, MATRIX, MAIL = channelitems.TRANSPORTS
IDENTITY = {RADIO: "radio", MATRIX: "matrix", MAIL: "email"}
MIRRORED = {channelitems.MATRIX: "matrix", channelitems.OPENPROJECT: "openproject"}
AGENT, PERSON = "agent", "person"
IN_CHANNEL = "the channel {} reaches circle {}; take it out of the channel first"
IS_MAPPED = "circle {} mirrors a group of another service; end that first"
NO_CHANNEL = "there is no channel {}"
NO_CIRCLE = "there is no circle {}"


class Member(NamedTuple):
    """Args:
        kind: AGENT or PERSON.
        id: the radio name of an agent, the record id of a person.
        name: what people read.
        ends: per transport of channelitems.TRANSPORTS the address that
            reaches them there; a transport that reaches them not is missing.
    """

    kind: str
    id: str
    name: str
    ends: dict[str, str]


def nested(circles: dict[str, dict], names: list[str]) -> list[str]:
    """Args:
        circles: CircleBook.listed().
        names: the circles to start from.

    Returns:
        They and every circle they hold, each once.
    """
    found: dict[str, None] = {}
    waiting = list(names)
    while waiting:
        circle = waiting.pop(0)
        if circle in circles and circle not in found:
            found[circle] = None
            waiting += circles[circle]["circles"]
    return list(found)


def endpoints(person: dict) -> dict[str, str]:
    """Args:
        person: a record of People.listed().

    Returns:
        Per transport the first identity that reaches the person there.
    """
    first = {way: next((row["value"] for row in person["identities"] if row["kind"] == kind), "") for way, kind in IDENTITY.items()}
    return {way: value for way, value in first.items() if value}


def called_once(ends: dict[str, dict[str, str]], taken: set[str], folded: Callable[[str], str]) -> dict[str, dict[str, str]]:
    """Args:
        ends: endpoints() by person.
        taken: the folded radio names the channel calls already.

    Returns:
        ends, each radio name left out that somebody before answers to.
    """
    found = {}
    for person, row in ends.items():
        name = folded(row[RADIO]) if RADIO in row else None
        found[person] = {way: end for way, end in row.items() if way != RADIO or name not in taken}
        taken.add(name)
    return found


def reach(circles: dict[str, dict], names: list[str], people: dict[str, dict], folded: Callable[[str], str]) -> list[Member]:
    """Args:
        circles: CircleBook.listed(), the people of each with those a mapped
            circle mirrors.
        names: the circles of a channel.
        people: the records of People.listed() by their id.
        folded: the radio's own rule which two names are one.

    Returns:
        Everyone the channel reaches, once: the agents by their radio name,
        then the people. A person whose radio name is that of an agent in the
        channel is not called a second time there.
    """
    inside = nested(circles, names)
    agents = {folded(agent): agent for circle in reversed(inside) for agent in reversed(circles[circle]["agents"])}
    persons = dict.fromkeys(person for circle in inside for person in circles[circle]["people"] if person in people)
    members = [Member(AGENT, agent, agent, {RADIO: agent}) for agent in sorted(agents.values())]
    return [*members, *(Member(PERSON, person, people[person]["name"], ends) for person, ends in called_once({person: endpoints(people[person]) for person in persons}, set(agents), folded).items())]


class ChannelBook(Database):
    """Args:
        file: the people database, whose tables of channels this writes.
    """

    def __init__(self, file: Path) -> None:
        super().__init__(file, SCHEMA)

    def listed(self) -> dict[str, dict]:
        """Returns:
            Per channel {"name", "circles", "transports"}, in the order of
            their names.
        """
        with self.reading() as db:
            found = {row["id"]: {"name": row["name"], "circles": [], "transports": []} for row in db.execute(SQL["channels"])}
            for row in db.execute(SQL["circles"]):
                found[row["channel"]]["circles"].append(row["circle"])
            for row in db.execute(SQL["transports"]):
                found[row["channel"]]["transports"].append(row["transport"])
        return found

    def sources(self) -> dict[str, dict]:
        """Returns:
            Per mapped circle {"source", "target", "problem", "members"}: why
            the last look at the other service failed, "" when it did not,
            and the members as [{"member", "name"}] of the last one that
            worked.
        """
        with self.reading() as db:
            return {row["circle"]: {"source": row["source"], "target": row["target"], "problem": row["problem"], "members": [dict(one) for one in db.execute(SQL["mirrored"], (row["source"], row["target"]))]} for row in db.execute(SQL["sources"])}

    def mapped(self, source: str) -> list[dict]:
        """Returns:
            {"item", "proof"} of each mapping to source as it was signed.
        """
        with self.reading() as db:
            return [{"item": json.loads(row["item"]), "proof": json.loads(row["proof"])} for row in db.execute(SQL["mapped"], (source,))]

    def take(self, items: list[dict], proof: dict, ts: float) -> None:
        """Args:
            items: channel_item() and source_item() of one signature; all of
                them are written, or none.
        """
        with self.transaction() as db:
            for item in items:
                write = self.write_channel if item["kind"] == channelitems.CHANNEL_KIND else self.write_source
                write(db, item, (json.dumps(item), json.dumps(proof), ts))

    @staticmethod
    def write_channel(db: sqlite3.Connection, item: dict, signed: tuple[str, str, float]) -> None:
        db.execute(SQL["drop"], (item["channel"],))
        if item["action"] == channelitems.SET:
            db.execute(SQL["make"], (item["channel"], item["name"], *signed))
            db.executemany(SQL["reach"], [(item["channel"], circle, place) for place, circle in enumerate(item["circles"])])
            db.executemany(SQL["bind"], [(item["channel"], transport, place) for place, transport in enumerate(item["transports"])])

    @staticmethod
    def write_source(db: sqlite3.Connection, item: dict, signed: tuple[str, str, float]) -> None:
        """Args:
            item: channelitems.source_item(). The names of a group no circle
                mirrors any more go with it.
        """
        db.execute(SQL["unmap"], (item["circle"],))
        if item["source"]:
            db.execute(SQL["map"], (item["circle"], item["source"], item["target"], *signed))
        db.execute(SQL["sweep"])

    def unread(self, source: str, target: str, problem: str) -> None:
        """Args:
            problem: why the group cannot be read.
        """
        with self.transaction() as db:
            db.execute(SQL["unread"], (problem, source, target))

    def mirror(self, source: str, target: str, members: list[dict]) -> None:
        """Args:
            members: [{"member", "name"}] as the other service lists them now;
                they take the place of the ones before, and its problem ends.
        """
        with self.transaction() as db:
            db.execute(SQL["unread"], ("", source, target))
            db.execute(SQL["forget"], (source, target))
            db.executemany(SQL["mirror"], [(source, target, row["member"], row["name"], place) for place, row in enumerate(members)])

    def holds(self, circles: list[str]) -> None:
        """Args:
            circles: the circles a change drops.

        Raises:
            ToolError: a channel reaches one of them, or one is mapped.
        """
        mapped = self.sources()
        for circle in circles:
            channel = next((row["name"] for row in self.listed().values() if circle in row["circles"]), None)
            if channel is not None:
                raise ToolError(IN_CHANNEL.format(channel, circle))
            if circle in mapped:
                raise ToolError(IS_MAPPED.format(circle))
