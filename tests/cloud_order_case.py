from __future__ import annotations

import itertools
import json
import sys
import threading
from pathlib import Path
from unittest import mock

from cloud_support import listed, write_list
from hub_case import HubCase
from hub_support import runner, signing
from kvb_orchestrator.cloudordering import ORDERS_ROUTE
from stubs import stub

LOGIN = "cloud-user"
OWNER = "the-owner"
SECRET = "hunter2-hunter2"
TOPICS = {"walle-tv": 7, "core-perf": 8, "gui-look": 9}


class Sender:
    """Stand in for cloudsend.py: nothing leaves this process.

    Args:
        silent: pull requests GitHub gives no answer for.
        failing: pull requests that refuse a comment.
        reached: set once a comment is about to go out.
        gate: every comment waits until it is set, but those of a kind in
            passing.
    """

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str, str]] = []
        self.tried: list[str] = []
        self.silent: set[str] = set()
        self.failing: set[str] = set()
        self.reached = threading.Event()
        self.gate = threading.Event()
        self.gate.set()
        self.passing: set[str] = set()
        self.ids = itertools.count()

    def signed_body(self, kind: str, text: str, answers: str | None) -> tuple[str, str]:
        return f"m-{next(self.ids):012x}", f"{kind} {answers}\n{text}"

    def composed(self, kind: str, sender: str, text: str, answers: str | None) -> tuple[str, str]:
        if sender == "Operator":
            raise ValueError(sender)
        return self.signed_body(kind, text, answers)

    def read(self, _ledger: Path) -> list[dict]:
        return []

    def leaks(self, text: str) -> list[str]:
        return ["line 1, characters 1 to 15: a password"] if SECRET in text else []

    def refusal(self, message: dict, _pull: dict, _ledger: Path, _now: float) -> str:
        found = self.leaks(message["text"])
        if found:
            return f"the text would publish a secret: {found[0]}"
        return "30 messages within an hour" if len([row for row in self.sent if row[2] == message["sender"]]) >= 30 else ""

    def send(self, messages: list[dict], _tools: object, _ledger: Path) -> list[dict]:
        return [self.one(message) for message in messages]

    def one(self, message: dict) -> dict:
        key = f"{message['repo']}#{message['number']}"
        self.tried.append(key)
        self.reached.set()
        if message["kind"] not in self.passing:
            self.gate.wait(20)
        if key in self.silent:
            return {"result": "unknown", "reason": "gh did not answer within 60 s"}
        if key in self.failing:
            return {"result": "failed", "reason": "Not Found\n(HTTP 404)"}
        self.sent.append((key, message["kind"], message["sender"], message["text"]))
        return {"result": "sent", "reason": ""}


class OrderCase(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.sender = Sender()
        for patch in (mock.patch.dict(sys.modules, {"cloudsend": self.sender}), mock.patch.object(runner.cloudorders, "PAUSE", 0.05), mock.patch.object(runner.cloudorders.cloudswitch, "BEAT", 0.02), mock.patch.object(runner.cloudlane, "ENDING_PAUSE", 0.05)):
            patch.start()
            self.addCleanup(patch.stop)
        skills = self.state.parent / "skills"
        self.rasci = skills / "kvb-org-rasci" / "scripts" / "rasci.py"
        self.rules = stub("cloud/rules.py", skills / "kvb-org-parallel" / "scripts" / "cloud_rules.py").parent
        (skills / "kvb-org-parallel" / "cloud-repositories.json").write_text(json.dumps({"v": 1, "operator": {"login": OWNER, "id": 1}, "cloud_login": LOGIN, "repositories": [{"name": "o/r"}]}), encoding="utf-8")
        self.pulls = {number: {"state": "open", "user": {"login": LOGIN}} for number in TOPICS.values()}
        self.write(*TOPICS)
        self.replay.mkdir(mode=0o700, exist_ok=True)
        self.trust = runner.verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)
        self.lane = self.new_lane()

    def write(self, *topics: str) -> None:
        pulls = {topic: {"number": TOPICS[topic], "url": f"https://github.com/o/r/pull/{TOPICS[topic]}", "draft": True, "checks": "none"} for topic in topics}
        write_list(self.kept, [listed(topic, pull=pulls[topic]) for topic in topics], 0, "")

    def gh(self, argv: list[str], _stdin: str | None) -> tuple[int, str, str]:
        return 0, json.dumps(self.pulls[int(argv[1].rsplit("/", 1)[1])]), ""

    def new_lane(self) -> object:
        """Returns:
            The lane a fresh runner process would hold; its threads end with
            the test.
        """
        forged = runner.Forge(sample=self.kept / "github" / "github.json", gh=None, audit=self.state / runner.AUDIT, sources=None, confirm=runner.github_actions.notifier(None, runner.CONFIRM_SECONDS))
        scripts = runner.Scripts(register=runner.Register(self.rasci, self.council), gates=None, queue=None, schedules=None, radio=None, notes=None)
        host = runner.Host(shell=str(self.shell), operator=None, council=self.council, markers=self.state / runner.MARKERS, session=dict, drain=self.replay)
        lane = runner.cloud_lane(runner.hub_api.base_url(self.port), self.trust, host, forged, scripts)
        lane.desk = lane.desk._replace(gh=self.gh)
        self.addCleanup(lane.close)
        return lane

    def item(self, action: str, text: str, *topics: str) -> dict:
        targets = [{"repo": "o/r", "number": TOPICS[topic], "topic": topic} for topic in topics]
        return signing.cloud_item(action, targets, text, f"{next(self.ids):016x}")

    def order(self, item: dict, proof: dict | None) -> tuple[int, dict | str]:
        status, _, body = self.post_json(ORDERS_ROUTE, {"item": item, "proof": proof}, self.guard(self.host))
        return status, json.loads(body) if body.startswith(b"{") else body.decode("utf-8")

    def ordered(self, action: str, text: str, *topics: str) -> str:
        """Returns:
            The id of the runner job of an order the operator signed.
        """
        item = self.item(action, text, *topics)
        status, answer = self.order(item, self.signed([item], self.signer))
        self.assertEqual(status, 200, answer)
        return answer["job"]

    def view(self) -> dict:
        status, _, body = self.get(ORDERS_ROUTE)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def shown(self, job: str) -> dict:
        return next(order for order in self.view()["orders"] if order["job"] == job)

    def ended(self, job: str) -> dict:
        """Returns:
            The order as the page gets it, once it left the runner.
        """
        self.settle(lambda: self.shown(job)["status"] not in ("queued", "running"))
        return self.shown(job)

    def words(self) -> list[str]:
        log = self.rules / "words.log"
        return log.read_text(encoding="utf-8").split() if log.exists() else []
