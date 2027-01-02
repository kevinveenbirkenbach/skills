"""One signed message reaches everyone in a channel's circles on every way it binds (373, 374)."""

from __future__ import annotations

import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

from .channelbook import (
    MAIL,
    MATRIX,
    MIRRORED,
    NO_CHANNEL,
    NO_CIRCLE,
    RADIO,
    ChannelBook,
    Member,
    reach,
)
from .council import NEWS
from .errors import Missing, ToolError
from .fields import decode, expect, message_text, single
from .ledger import Ledger
from .mailmessages import MAIL_FILE, MailMessages
from .messaging import DIRECT
from .openproject import OPENPROJECT
from .people import PEOPLE_DB
from .projectgroups import project_groups
from .records import epoch
from .sharedrows import read_rows
from .signed import channelitems, matrix_shapes, notes, signing
from .threads import (
    DELIVERED,
    READ,
    REPLIED,
    SENT,
    THREADS_DB,
    Recipient,
    ThreadBook,
    fresh_reference,
)

CHANNELS_ROUTE = "/api/channels"
SIGN_ROUTE = "/api/channels/sign"
MESSAGE_ROUTE = "/api/channels/message"
MESSAGE_SIGN = "/api/channels/message/sign"
THREADS_ROUTE = "/api/threads"
CHANNELS_READS = {CHANNELS_ROUTE: "channels_view", THREADS_ROUTE: "thread_view"}
CHANNEL_ACTIONS = {SIGN_ROUTE: "sign_channels", CHANNELS_ROUTE: "save_channels", MESSAGE_SIGN: "sign_channel_message", MESSAGE_ROUTE: "send_channel_message"}
CHANGES_LIMIT = 50
REASON = 300
MESSAGE = ("channel", "class", "text", "thread")
NOBODY = "nobody in the circles of this channel can be reached on the ways it binds"
USED = "this message was sent already; reload the page to write another one"
NOT_READY = "{}: {}"
NOT_STORED = "the radio did not store it"
NO_MAIL = "a mail goes out with the message of a channel"
MEMBERS_LIMIT = 1000


def dropped(items: list[dict]) -> list[str]:
    return [item["argv"][1] for item in items if item["argv"][0] == notes.DROP]


def a_member(row: object) -> bool:
    return isinstance(row, dict) and set(row) == {"member", "name"} and matrix_shapes.matrix_user(row["member"]) and isinstance(row["name"], str) and len(row["name"]) <= notes.NAME_LENGTH


def checked_members(raw: object) -> list[dict] | None:
    """Args:
        raw: the members of a room as the Matrix client posts them.

    Returns:
        [{"member", "name"}], None for anything else.
    """
    if not isinstance(raw, list) or len(raw) > MEMBERS_LIMIT or not all(map(a_member, raw)):
        return None
    return raw if len({row["member"] for row in raw}) == len(raw) else None


def change_problem(item: object, circles: dict[str, dict], channels: dict[str, dict]) -> str | None:
    """Args:
        item: one change of channel_changes().
        circles: CircleBook.listed().
        channels: ChannelBook.listed().

    Returns:
        Why it cannot be signed, None when it can.
    """
    problem = channelitems.problem(item)
    if problem:
        return problem
    if item["kind"] == channelitems.MAIL_KIND:
        return NO_MAIL
    if item.get("action") == channelitems.DROP:
        return None if item["channel"] in channels else NO_CHANNEL.format(item["channel"])
    named = item["circles"] if item["kind"] == channelitems.CHANNEL_KIND else [item["circle"]]
    return next((NO_CIRCLE.format(circle) for circle in named if circle not in circles), None)


def heard(seen: dict | None, agent: str) -> list[tuple[str, float | None]]:
    """Args:
        seen: who read one message of the radio and who acknowledged it, None
            for nobody yet.
        agent: whom it went to, as the message calls them.

    Returns:
        (mark, when) of READ, and of REPLIED where the same session
        acknowledged it.
    """
    mine = [] if seen is None else [reader for reader in seen["readers"] if reader["name"] == agent]
    return [(READ, reader["read"]) for reader in mine] + [(REPLIED, reader["read"]) for reader in mine if reader["session"] in seen["acks"]]


class ChannelDesk(NamedTuple):
    """Args:
        book: the channels and what each mapped circle mirrors.
        threads: the messages that went out to a channel, and their marks.
        mails: the mails that wait for the host client or went out.
    """

    book: ChannelBook
    threads: ThreadBook
    mails: Ledger

    @classmethod
    def kept(cls, state: Path) -> ChannelDesk:
        return cls(ChannelBook(state / PEOPLE_DB), ThreadBook(state / THREADS_DB), Ledger(state / MAIL_FILE))


class Channels(MailMessages):
    @property
    def channel_book(self) -> ChannelBook:
        return self.channel_desk.book

    @property
    def threads(self) -> ThreadBook:
        return self.channel_desk.threads

    @property
    def mails(self) -> Ledger:
        return self.channel_desk.mails

    def channel_changes(self, raw: object) -> list[dict]:
        """Args:
            raw: channel_item() and source_item() of one signature.

        Raises:
            ToolError: one is malformed, names a circle that is not there, or
                maps a room while the Matrix client cannot read one: it takes
                a mapping within the life of its signature.
        """
        if not isinstance(raw, list) or not 1 <= len(raw) <= CHANGES_LIMIT:
            raise ToolError(f"items must be a list of 1 to {CHANGES_LIMIT} changes")
        circles, channels = self.circle_book.listed(), self.channel_book.listed()
        problem = next(filter(None, (change_problem(item, circles, channels) for item in raw)), None)
        if problem:
            raise ToolError(problem)
        if any(item.get("source") == MATRIX for item in raw):
            self.sends((MATRIX,))
        return raw

    def sends(self, ways: Iterable[str]) -> None:
        """Raises:
            ToolError: the host client of one of ways cannot send now.
        """
        for way, status in ((MATRIX, self.matrix_status), (MAIL, self.mail_status)):
            if way in ways and not (found := status())["ready"]:
                raise ToolError(NOT_READY.format(way, found["reason"]))

    def sign_channels(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("items",))
        return self.challenge_for(self.channel_changes(payload["items"]))

    def save_channels(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, ("items", "proof"))
        items = self.channel_changes(payload["items"])
        self.channel_book.take(items, self.proven(payload["proof"], items), time.time())
        return {"saved": len(items)}

    def kept_by_channels(self, items: list[dict]) -> None:
        """Args:
            items: circles.of_circles() of one signature.

        Raises:
            ToolError: one drops a circle a channel reaches, or a mapped one.
        """
        self.channel_book.holds(dropped(items))

    def forget_person(self, person: str) -> None:
        """Args:
            person: the id of a record that goes next, so a removal that
                broke off is signed once more: the mails and Matrix messages
                to and from them go, and what the threads hold of them.
        """
        for ledger in (self.mails, self.matrix):
            ledger.keep(lambda record: record["person"] != person)
        self.threads.forget(person)

    def mirrored_of(self) -> dict[str, dict]:
        """Returns:
            Per mapped circle {"source", "target", "problem", "members"}:
            each member {"member", "name", "person"}, person the record that
            holds this identity, "" for one nobody confirmed. OpenProject's
            come from what its host client wrote last.
        """
        holders = {kind: {row["value"].lower(): person["id"] for person in self.humans.listed() for row in person["identities"] if row["kind"] == kind} for kind in MIRRORED.values()}
        groups = project_groups(self.kept / OPENPROJECT)
        found = {}
        for circle, row in self.channel_book.sources().items():
            target = row["target"]
            members, problem = (row["members"], row["problem"]) if row["source"] == MATRIX else (groups.members(target), groups.problem_of(target))
            held = holders[MIRRORED[row["source"]]]
            found[circle] = {"source": row["source"], "target": target, "problem": problem, "members": [{**one, "person": held.get(one["member"].lower(), "")} for one in members]}
        return found

    def channel_reach(self, mirrored: dict[str, dict]) -> dict[str, list[Member]]:
        """Args:
            mirrored: mirrored_of().

        Returns:
            Per channel everyone it reaches, once (channelbook.reach()).
        """
        outside = {circle: [one["person"] for one in row["members"] if one["person"]] for circle, row in mirrored.items()}
        circles = {circle: {**row, "people": [*row["people"], *outside.get(circle, [])]} for circle, row in self.circle_book.listed().items()}
        people = {person["id"]: person for person in self.humans.listed()}
        folded = self.radio_names().folded
        return {channel: reach(circles, row["circles"], people, folded) for channel, row in self.channel_book.listed().items()}

    def channels_view(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {"channels", "circles", "sources", "groups", "ready", "threads",
            "older"}: per channel its circles, its ways and everyone it
            reaches as {"kind", "id", "name", "ends"}; the circles to pick
            from; what each mapped circle mirrors; the groups OpenProject
            has; why Matrix or mail cannot send, "" when they can; the newest
            threads, and whether there are older ones.
        """
        expect(query, ())
        threads, older = self.threads.newest()
        mirrored = self.mirrored_of()
        reached = self.channel_reach(mirrored)
        ready = {way: "" if status["ready"] else status["reason"] for way, status in ((MATRIX, self.matrix_status()), (MAIL, self.mail_status()))}
        return {"channels": [{"id": channel, **row, "reach": [member._asdict() for member in reached[channel]]} for channel, row in self.channel_book.listed().items()],
                "circles": [{"id": circle, "name": row["name"]} for circle, row in self.circle_book.listed().items()],
                "sources": [{"circle": circle, **row} for circle, row in mirrored.items()],
                "groups": [{"id": group, "name": row["name"]} for group, row in project_groups(self.kept / OPENPROJECT).groups.items()],
                "ready": {RADIO: "", **ready}, "threads": threads, "older": older}

    def composed_channel(self, payload: dict) -> tuple[dict, list[tuple[dict, Member, str]]]:
        """Args:
            payload: MESSAGE: the channel, the radio class, the text and the
                thread's id the page made.

        Returns:
            The channel, and per message that goes out (item, member,
            transport), the radio's first, then Matrix, then mail.

        Raises:
            ToolError: no such channel, a used thread, a text the radio
                refuses, a way that is not set up, or nobody to reach.
        """
        channel = self.channel_book.listed().get(payload["channel"]) if isinstance(payload["channel"], str) else None
        if channel is None:
            raise ToolError(NO_CHANNEL.format(str(payload["channel"])[:REASON]))
        if not matrix_shapes.thread_id(payload["thread"]) or self.threads.known(payload["thread"]):
            raise ToolError(USED)
        if payload["class"] not in DIRECT:
            raise ToolError(f"class must be one of {', '.join(DIRECT)}")
        text = message_text(payload, "text")
        self.sends(channel["transports"])
        if RADIO in channel["transports"]:
            self.fits(payload["class"], text, None, None)
        out = list(self.channel_items(channel, self.channel_reach(self.mirrored_of())[payload["channel"]], {**payload, "text": text}))
        if not out:
            raise ToolError(NOBODY)
        return channel, out

    @staticmethod
    def channel_items(channel: dict, members: list[Member], message: dict) -> Iterator[tuple[dict, Member, str]]:
        for way in channel["transports"]:
            for place, member in enumerate(one for one in members if way in one.ends):
                end = member.ends[way]
                if way == RADIO:
                    item = signing.message_item(end, message["class"], message["text"], "", "", "")
                elif way == MATRIX:
                    item = matrix_shapes.matrix_item(member.id, end, message["text"], message["thread"])
                else:
                    item = channelitems.mail_item(member.id, end, channel["name"], message["text"], (message["thread"], place))
                yield item, member, way

    def sign_channel_message(self, body: bytes) -> dict:
        payload = decode(body)
        expect(payload, MESSAGE)
        return self.challenge_for([item for item, _, _ in self.composed_channel(payload)[1]])

    def send_channel_message(self, body: bytes) -> dict:
        """Args:
            body: MESSAGE and the proof over every item of
                composed_channel().

        Returns:
            {"thread", "sent", "unreached", "ok"}: the thread, how many
            messages went out, who of the channel has no address on one of its
            ways as [{"name", "transport"}], and whether the radio took all of
            its own.
        """
        payload = decode(body)
        expect(payload, (*MESSAGE, "proof"))
        channel, out = self.composed_channel(payload)
        items = [item for item, _, _ in out]
        proof, now = self.proven(payload["proof"], items), time.time()
        senders = {RADIO: self.stored_radio, MATRIX: self.stored_matrix, MAIL: self.stored_mail}
        kept = [(senders[way](item, proof, member), member, way) for item, member, way in out]
        places = dict.fromkeys(channel["transports"], 0)
        rows = []
        for message, member, way in kept:
            rows.append(Recipient(member.id, way, places[way], member.name, member.ends[way], message["id"], message["reference"] if way == MAIL else "", ""))
            places[way] += 1
        self.threads.open({"id": payload["thread"], "channel": payload["channel"], "title": channel["name"], "text": payload["text"], "ts": now}, rows)
        ran = [self.radioed_thread(message, DIRECT[payload["class"]], payload["thread"]) for message, _, way in kept if way == RADIO]
        members = self.channel_reach(self.mirrored_of())[payload["channel"]]
        unreached = [{"name": member.name, "transport": way} for way in channel["transports"] for member in members if way not in member.ends]
        self.log.add({"kind": "channel", "title": f"Message to the channel {channel['name']} signed", "text": payload["text"][:REASON], "ref": {"id": payload["thread"], "channel": payload["channel"]}})
        return {"thread": payload["thread"], "sent": len(kept), "unreached": unreached, "ok": all(ran)}

    def stored_radio(self, item: dict, proof: dict, _: Member) -> dict:
        return self.stored_message(item, proof, None)

    def stored_matrix(self, item: dict, proof: dict, _: Member) -> dict:
        return self.matrix.add({"direction": "out", "person": item["person"], "user": item["user"], "text": item["text"], "item": item, "proof": proof, "status": "queued", "output": "", "created_ts": time.time()})

    def stored_mail(self, item: dict, proof: dict, _: Member) -> dict:
        return self.mails.add({"person": item["person"], "item": item, "proof": proof, "reference": fresh_reference(), "status": "queued", "output": "", "created_ts": time.time()})

    def radioed_thread(self, record: dict, command: list[str], thread: str) -> bool:
        """Returns:
            Whether the radio stored the message; its row carries the thread.
        """
        begun = time.time()
        run = self.radioed(record, [*command, "--thread", thread])
        stored = self.messages.get(record["id"]).get("relay_ts") if run["code"] == 0 else None
        if stored is None:
            self.threads.told(record["id"], RADIO, "", run["stderr"].strip()[:REASON] or NOT_STORED)
            return False
        self.threads.marked(record["id"], RADIO, SENT, begun)
        self.threads.marked(record["id"], RADIO, DELIVERED, stored)
        return True

    def thread_view(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            ThreadBook.page() of the thread the query names, after the marks
            of the radio's own receipts (requirement 005) are in it.
        """
        expect(query, ("id",))
        thread = single(query, "id")
        page = self.threads.page(thread)
        if page is None:
            raise Missing(str(thread))
        self.radio_marks(page, time.time())
        return self.threads.page(thread)

    def radioed_rows(self, page: dict) -> Iterator[tuple[dict, float]]:
        """Yields:
            (recipient, when the radio stored its message) for each one of
            page that still misses a mark.
        """
        for row in page["recipients"]:
            if row["transport"] == RADIO and not {READ, REPLIED} <= set(row["marks"]):
                moment = epoch((self.messages.get(row["message"]) or {}).get("relay_ts"))
                if moment is not None:
                    yield row, moment

    def radio_marks(self, page: dict, now: float) -> None:
        """Args:
            page: ThreadBook.page(): each radio message in it that an agent
                read or acknowledged since gets the mark with the time the
                receipts give it.
        """
        times = list(self.radioed_rows(page))
        if not times:
            return
        found = self.inlined(read_rows(self.council / NEWS), (min(moment for _, moment in times), now), now)
        for row, moment in times:
            for mark, ts in heard(found.get(moment), row["endpoint"]):
                self.threads.mark((page["id"], row["recipient"], RADIO), mark, ts or now)
