"""A hub with the real radio, a made-up homeserver and made-up mail servers."""

from __future__ import annotations

import contextlib
import io
import json
import time
import urllib.parse
from collections.abc import Callable

import _mail_stub
import channelitems
import mail
import mailservers
from hub_case import HubCase
from hub_support import REPO_ROOT, key, signing, verifier
from kvb_orchestrator import threads
from kvb_orchestrator.skill_scripts import Scripts
from test_hub_matrix import ME, TOKEN, Stub, matrix

ALICE, CAROL = "@alice:hs.test", "@carol:hs.test"
ROOMS = {ALICE: "!alice:hs.test", CAROL: "!carol:hs.test"}
TEAM_ROOM = "!team:hs.test"
WORDS = "Release on Monday, see https://example.org/plan"


class Homeserver(Stub):
    """Args:
        events: the timeline events /sync returns, by their room.
        receipts: the contents of its m.receipt events, by their room.
        joined: the members of TEAM_ROOM, {user: name}, None while its
            account is not in there.
        broken: what it answers to the routes that hold the key, a status
            and a body, None for no answer at all.
    """

    def __init__(self) -> None:
        super().__init__()
        self.direct = {user: [room] for user, room in ROOMS.items()}
        self.events: dict[str, list[dict]] = {}
        self.receipts: dict[str, list[dict]] = {}
        self.joined: dict[str, str] | None = {}
        self.broken: dict[str, tuple[int, dict] | None] = {}
        self.sends = 0

    def answer(self, method: str, path: str, body: dict | None) -> tuple[int, dict]:
        route = urllib.parse.unquote(path).removeprefix(matrix.API)
        part = next((part for part in self.broken if part in route), None)
        if part is not None:
            return self.failed(self.broken[part])
        if "/send/m.room.message/" in route:
            self.sends += 1
            return 200, {"event_id": f"$sent{self.sends}"}
        if route == f"/rooms/{TEAM_ROOM}/joined_members":
            return self.members()
        if route == "/sync":
            return 200, {"next_batch": "s2", "rooms": {"join": self.timelines()}}
        return super().answer(method, path, body)

    def members(self) -> tuple[int, dict]:
        if self.joined is None:
            return 403, {"errcode": "M_FORBIDDEN"}
        return 200, {"joined": {user: {"display_name": name} for user, name in self.joined.items()}}

    def timelines(self) -> dict[str, dict]:
        return {room: {"timeline": {"events": self.events.get(room, [])}, "ephemeral": {"events": [{"type": "m.receipt", "content": content} for content in self.receipts.get(room, [])]}} for room in {*ROOMS.values(), *self.events}}

    @staticmethod
    def failed(given: tuple[int, dict] | None) -> tuple[int, dict]:
        if given is None:
            raise TimeoutError
        return given

    def posted(self) -> list[tuple[str, dict]]:
        """Returns:
            (room, content) of each message a client sent.
        """
        return [(urllib.parse.unquote(call[1]).split("/rooms/")[1].split("/send/")[0], call[2]) for call in self.calls if "/send/m.room.message/" in call[1]]


class ChannelsCase(HubCase):
    def open_server(self) -> object:
        self.scripts = Scripts(REPO_ROOT / "skills", self.council, self.state)
        return super().open_server()

    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.pair = self.pair_host(self.signer)
        self.homeserver = Homeserver()
        self.box = _mail_stub.MailBox()
        self.addCleanup(self.box.close)
        self.base = f"http://127.0.0.1:{self.port}"
        self.council.mkdir(parents=True, exist_ok=True)
        self.matrix_runs()

    def signed(self, sign: str, route: str, payload: dict) -> tuple[int, dict]:
        """Returns:
            What route answers to payload once the operator signed what sign
            asks for it; the refusal of sign when it asks for nothing.
        """
        status, found = self.route(sign, payload)
        if status != 200:
            return status, found
        return self.route(route, {**payload, "proof": self.signer.proof(found["payload"], self.origin)})

    def person(self, name: str, matrix_id: str, **identities: str) -> str:
        fields = {"action": "add", "id": "", "name": name, "github": name.lower(), "openproject": "", "matrix": matrix_id}
        status, found = self.signed("/api/humans/sign", "/api/humans", fields)
        self.assertEqual(status, 200, found)
        for kind, value in identities.items():
            status, mapped = self.signed("/api/humans/identities/sign", "/api/humans/identities", {"action": "assign", "identity": kind, "value": value, "person": found["id"]})
            self.assertEqual(status, 200, mapped)
        return found["id"]

    def circle(self, circle: str, *members: str) -> tuple[int, dict]:
        items = [{"kind": "notes", "argv": ["circle", circle, "--name", circle.title(), *members]}]
        return self.signed("/api/sign", "/api/notes", {"items": items})

    def changed(self, *items: dict) -> tuple[int, dict]:
        return self.signed("/api/channels/sign", "/api/channels", {"items": list(items)})

    def channel(self, channel: str, circles: list[str], transports: list[str]) -> tuple[int, dict]:
        return self.changed(channelitems.channel_item("set", channel, channel.title(), circles, transports))

    def said(self, channel: str, thread: str) -> tuple[int, dict]:
        return self.worded(channel, thread, WORDS)

    def worded(self, channel: str, thread: str, text: str) -> tuple[int, dict]:
        return self.signed("/api/channels/message/sign", "/api/channels/message", {"channel": channel, "class": "post", "text": text, "thread": thread})

    def view(self) -> dict:
        return self.read("/api/channels")

    def thread(self, thread: str) -> dict:
        return self.read(f"/api/threads?id={thread}")

    def read(self, path: str) -> dict:
        status, _, body = self.get(path)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def mail_id(self, thread: str, name: str) -> str:
        """Returns:
            The Message-ID of the mail that thread sent to the person called
            name.
        """
        message = next(row["message"] for row in self.thread(thread)["recipients"] if (row["name"], row["transport"]) == (name, "mail"))
        return f"<{thread}-{self.httpd.hub.mails.get(message)['reference']}@example.org>"

    def news(self) -> list[dict]:
        file = self.council / "news.jsonl"
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def trust(self, name: str) -> verifier.Trust:
        return verifier.Trust(approvers=self.approvers, replay=self.replay / f"{name}.json", origin=self.origin)

    def matrix_runs(self) -> None:
        server = matrix.Homeserver(base="https://hs.test", token=TOKEN, send=self.homeserver.send)
        matrix.cycle(matrix.Hub(self.base, self.pair), server, "", self.trust("matrix"), self.replay / "matrix-sync" / "state.json")

    def mail_runs(self) -> None:
        self.mail_run(_mail_stub.PASSWORD)

    def mail_run(self, password: str) -> None:
        config = self.outside / "mail.json"
        config.write_text(json.dumps(self.box.config()), encoding="utf-8")
        account, reason = mailservers.account_of(config, password)
        mail.cycle(mail.Hub(self.base, self.pair), account, reason, self.trust("mail"), self.replay / "mail-sync" / "state.json")

    def forged(self, item: dict) -> dict:
        request = signing.approval_payload([signing.item_hash(item)], "0" * 32, int(time.time()) + 100)
        return key(-7, "other").proof(request, self.origin)


class ThreadsCase(ChannelsCase):
    def setUp(self):
        super().setUp()
        self.alice = self.person("Alice", ALICE, email="alice@example.org")
        self.carol = self.person("Carol", CAROL, email="carol@example.org")
        self.circle("team", "--agent", "Ada", "--agent", "Bo", "--person", self.alice, "--person", self.carol)
        self.channel("all", ["team"], ["radio", "matrix", "mail"])
        self.both()

    def both(self) -> None:
        self.matrix_runs()
        self.mail_runs()

    def sent(self) -> str:
        thread = threads.fresh_id()
        status, found = self.said("all", thread)
        self.assertEqual(status, 200, found)
        return thread

    def delivered(self) -> tuple[str, dict[str, str]]:
        """Returns:
            A thread that went out on every way, and the header of a mail
            that answers the one Alice got.
        """
        thread = self.sent()
        self.both()
        return thread, {"In-Reply-To": self.mail_id(thread, "Alice")}

    def event_to(self, user: str) -> str:
        """Returns:
            The event of the newest message that went to user's room.
        """
        return [f"$sent{at}" for at, (room, _) in enumerate(self.homeserver.posted(), 1) if room == ROOMS[user]][-1]

    def words(self, thread: str) -> list[str]:
        return [row["words"] for row in self.thread(thread)["replies"]]

    def logged(self, run: Callable[[], None]) -> str:
        """Returns:
            What a run of a host client wrote into its log.
        """
        with contextlib.redirect_stderr(io.StringIO()) as log:
            run()
        return log.getvalue()


def told(page: dict) -> dict[tuple[str, str], list[str]]:
    """Returns:
        Per name and way of a thread's page the marks it has.
    """
    return {(row["name"], row["transport"]): sorted(row["marks"]) for row in page["recipients"]}


__all__ = ["ALICE", "CAROL", "ME", "ROOMS", "TEAM_ROOM", "WORDS", "ChannelsCase", "ThreadsCase", "channelitems", "mail", "mailservers", "told"]
