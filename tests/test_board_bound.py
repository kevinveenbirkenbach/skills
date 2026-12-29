"""Exercise what the chairman's key does not open, each beside the operator's passkey that does."""

from __future__ import annotations

import base64
import json
import secrets
import time
import unittest
from collections.abc import Callable
from typing import NamedTuple

import mcp_proxy
from _board_case import CHAIR, BoardCase
from cloud_support import listed, write_list
from hub_support import ASK, Key, signing, verifier
from kvb_orchestrator import wiplimit
from kvb_orchestrator.cloudordering import ORDERS_ROUTE
from test_hub_github_actions import HEAD, item, sample

INSTALL = "operator/install"


class Order(NamedTuple):
    """Args:
        sign: (route, body) that prepares the payload.
        send: (route, body) that carries it out, without its proof.
        held: what the hub holds of it, the same before and after a refusal.
        executor: the item the executor on the host checks the proof
            against, None where the hub itself checks it.
    """

    sign: tuple[str, dict]
    send: tuple[str, dict]
    held: Callable[[], object]
    executor: dict | None


def raw(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SessionKey(Key):
    """The key of a session's own MCP calls, used as if it were a passkey.

    Args:
        key: the session's private key.
        pinned: the credential id the operator's passkey is pinned under.
    """

    def __init__(self, key: object, pinned: str) -> None:
        self.alg, self.key, self.id = -8, key, pinned
        self.raw_id = raw(pinned)
        self.spki = raw(mcp_proxy.public_text(key))

    def sign(self, data: bytes) -> bytes:
        return self.key.sign(data)


class TestBound(BoardCase):
    def setUp(self):
        super().setUp()
        self.appoint("appoint", "", "s2")
        self.write_council({"rasci.json": {INSTALL: {
            "title": "make install", "workdir": str(self.council), "description": "installs the hub", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}, "status": "queued"}}})
        folder = self.kept / "github"
        folder.mkdir(exist_ok=True)
        (folder / "github.json").write_text(json.dumps(sample(HEAD, "SUCCESS")), encoding="utf-8")
        write_list(self.kept, [listed("one", pull={"number": 7, "title": "x", "url": "https://github.com/o/r/pull/7", "draft": True, "ci": "", "head": "a" * 40})], 0, "")

    def jobs(self) -> list[str]:
        return [job["id"] for job in self.httpd.hub.jobs.listed()]

    def signs(self, items: list[dict], route: str, body: dict, held: Callable[[], object]) -> Order:
        return Order(("/api/sign", {"items": items}), (route, body), held, None)

    def approval(self, kind: str, ident: str) -> Order:
        shown = next(row for row in self.snapshot()["inbox"] if row["id"] == ident)
        entry = [self.entry(kind, ident, "", shown.get("sha256", ""))]
        executor = self.httpd.hub.released(entry)[0]["signed"]
        return self.signs(entry, "/api/inbox/approve", {"items": entry}, list)._replace(executor=executor)

    def settings(self) -> Order:
        wanted = {**self.httpd.hub.settings.get(), "wip": {"per_session": 40, "hub": 120}}
        return Order(("/api/settings/sign", wanted), ("/api/settings", wanted), lambda: json.loads(self.get(wiplimit.WIP_ROUTE)[2])["setting"], None)

    def orders(self) -> dict[str, Order]:
        merge = [item("merge")]
        release = signing.cloud_item("say", [{"repo": "o/r", "number": 7, "topic": "one"}], "start the waiting list", secrets.token_hex(8))
        return {
            "a permission": self.approval("ask", self.create_ask(ASK)),
            "an approval": self.approval("review", self.request("feat: x", "")),
            "an installation": self.approval("operator", INSTALL),
            "a merge": self.signs(merge, "/api/github/actions", {"items": merge}, self.jobs),
            "the passkey setting": Order(("/api/signing/sign", {"passkey": "off"}), ("/api/signing", {"passkey": "off"}), lambda: self.httpd.hub.signing_view()["passkey"], None),
            "the limits per session": self.settings(),
            "an order to the cloud agents": self.signs([release], ORDERS_ROUTE, {"item": release}, self.jobs),
        }

    def opened(self, order: Order, signer: Key) -> bool:
        """Returns:
            Whether the order is carried out: the hub takes it and, where an
            executor checks the proof, the executor's own check passes.
        """
        before = order.held()
        status, asked = self.route(*order.sign)
        self.assertEqual(status, 200, asked)
        path, body = order.send
        proof = signer.proof(asked["payload"], self.origin)
        status = self.route(path, {**body, "proof": proof})[0]
        if order.executor is None:
            self.assertEqual(order.held() != before, status < 300)
            return status < 300
        self.assertEqual(status, 202)
        trust = verifier.Trust(approvers=self.approvers, replay=self.replay / "executor.json", origin=self.origin)
        try:
            verifier.check(proof, order.executor, "pass", trust, time.time())
        except signing.Refused:
            return False
        return True

    def chairman(self) -> SessionKey:
        return SessionKey(self.mcp_signer(CHAIR), self.signer.id)

    def test_the_key_that_changes_a_limit_opens_nothing_the_operator_signs(self):
        self.assertEqual(self.steer(CHAIR, {"column": "remote", "limit": 5})["limits"]["remote"], 5)
        chairman = self.chairman()
        for case, order in self.orders().items():
            with self.subTest(case):
                self.assertFalse(self.opened(order, chairman))

    def test_the_same_orders_without_any_signature_are_refused_at_once(self):
        for case, order in self.orders().items():
            with self.subTest(case):
                self.assertEqual(self.route(order.send[0], {**order.send[1], "proof": None})[0], 400)

    def test_negative_control_the_same_orders_go_through_with_the_passkey(self):
        for case, order in self.orders().items():
            with self.subTest(case):
                self.assertTrue(self.opened(order, self.signer))

    def test_the_tool_of_the_board_names_nothing_but_lanes_and_limits(self):
        for column in ("brake", "pause", "wip", "per_session", "hub", "passkey", "approve", "merge", "install", "orders"):
            with self.subTest(column):
                self.assertIn("error", self.steer(CHAIR, {"column": column, "limit": 5}))
        for arguments in ({"task": INSTALL, "status": "done"}, {"task": INSTALL, "lane": "done"}, {"task": INSTALL, "lane": "P1", "run": "true"}, {"task": "work/none", "lane": "P1"},
                          {"task": "--root", "lane": "P1"}, {"task": INSTALL}, {"column": "remote", "limit": 5, "proof": None}, {}):
            with self.subTest(str(arguments)):
                self.assertIn("error", self.steer(CHAIR, arguments))
        self.assertEqual((self.rows(), self.pin_of(INSTALL), self.jobs()), ([], None, []))

    def test_the_chairman_answers_no_question_of_the_operator(self):
        decision = self.decision("Wait")
        self.tool("decision_wait", {"id": decision, "timeout_seconds": 0}, CHAIR)
        self.assertIsNone(self.choice(decision))

    def test_the_chairman_signs_no_order_for_an_office_and_takes_no_change_back(self):
        chairman = self.chairman()
        office = signing.office_item("takeover", "chair", "s2", "s3", "x")
        proof = chairman.proof(self.prepare([office])["payload"], self.origin)
        self.assertEqual(self.route("/api/offices", {"items": [office], "proof": proof})[0], 400)
        self.assertEqual(list((self.offices / "jobs").iterdir()), [])
        self.assertEqual(json.loads((self.council / "chair" / "claim.json").read_text(encoding="utf-8"))["session"], "s2")
        self.set_limit("remote", 25, 4)
        change_id = self.board()["history"][0]["id"]
        asked = self.route("/api/board/back/sign", {"id": change_id})[1]["payload"]
        self.assertEqual(self.route("/api/board/back", {"id": change_id, "proof": chairman.proof(asked, self.origin)})[0], 400)
        self.assertEqual(self.board()["limits"]["remote"], 4)


if __name__ == "__main__":
    unittest.main()
