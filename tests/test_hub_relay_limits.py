from __future__ import annotations

import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import ASK, OPTIONS, signing
from kvb_orchestrator import batches, choosing, denying, skill_scripts


class TestRelayLimitsBeforeSigning(HubCase):
    def limit(self) -> int:
        return self.httpd.hub.radio_untrusted().LIMIT

    def capped(self):
        """Returns:
            A patch of the radio limit down to what the hub takes as a
            denial reason, so a reason can fill the room the denial leaves.
        """
        radio = self.httpd.hub.radio_untrusted()
        return mock.patch.object(radio, "LIMIT", min(radio.LIMIT, denying.REASON_LIMIT))

    def sign(self, items: list[dict]) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/sign", {"items": items}, self.guard(self.host))
        return status, body

    def radio(self) -> list[list[str]]:
        return [args for script, args in self.scripts.calls if script == skill_scripts.RADIO]

    def room(self, text: str) -> int:
        """Returns:
            How many characters the radio takes in place of the last one of
            text in the hub's relay of it.
        """
        hub = self.httpd.hub
        return self.limit() - len(hub.relay_text({"id": hub.messages.fresh(), "text": text, "upload": None, "voice": None})) + 1

    def denial(self, kind: str, ident: str, reason: str, to: str) -> dict:
        return {**self.entry(kind, ident, "", ""), "verb": "reject", "channel": "call", "reason": reason, "to": to}

    def asked(self) -> tuple[str, str, int]:
        """Returns:
            The id of an ask of session s1, claimed as Skills, the requester
            its inbox item shows and the room its denial leaves a reason.
        """
        self.claim("s1", "Skills session")
        ask_id = self.create_ask(ASK)
        shown = next(item["to"] for item in self.snapshot()["inbox"] if item["id"] == ask_id)
        return ask_id, shown, self.room(denying.denial_text(denying.denied_what("ask", self.httpd.hub.asks.get(ask_id), ""), shown, "r"))

    def test_a_denial_the_radio_would_refuse_is_refused_before_any_signature(self):
        with self.capped():
            ask_id, shown, room = self.asked()
        for reason, status in (("r" * room, 200), ("r" * (room + 1), 400)):
            with self.subTest(status=status), self.capped():
                answer, body = self.sign([self.denial("ask", ask_id, reason, shown)])
                self.assertEqual(answer, status, body[:300])
                self.assertEqual(b"nothing was signed" in body, status == 400)
        self.assertEqual(self.radio(), [])

    def test_the_denial_text_sized_at_signing_is_relayed_after_a_reclaim_under_a_longer_name(self):
        with self.capped():
            self.relayed_after_a_reclaim()

    def relayed_after_a_reclaim(self):
        ask_id, shown, room = self.asked()
        entry = self.denial("ask", ask_id, "r" * room, shown)
        longer = f"{shown}{'x' * 300}"
        with mock.patch.object(batches, "UNDO", 1.0):
            self.assertEqual(self.approve([entry], self.signed([entry], self.pin()))[0], 202)
            self.claim("s1", f"{longer} session")
            self.assertEqual(self.httpd.hub.addressee("s1")[0], longer)
            self.settle(lambda: bool(self.radio()))
        relayed = self.radio()[0][-1]
        self.assertEqual((len(relayed), f"(from {shown})" in relayed, longer in relayed), (self.limit(), True, False))

    def test_a_rule_request_with_a_long_pattern_and_scope_is_denied_with_both_cut(self):
        self.claim("s1", "Skills session")
        rule = {"kind": "ask", "tool": "Bash", "pattern": f"make {'p' * 3000}*", "scope": f"/repo/{'s' * 3000}*", "expires": int(time.time()) + 86400, "agent": "Skills", "why": "a long rule"}
        result = self.tool("rule_request", rule)
        self.assertFalse(result["isError"], result)
        entry = self.denial("rule", result["structuredContent"]["id"], "", "Skills")
        for what, status in ((denying.WHAT, 200), (len(rule["scope"]), 400)):
            with self.subTest(what=what), mock.patch.object(denying, "WHAT", what):
                answer, body = self.sign([entry])
                self.assertEqual(answer, status, body[:300])

    def test_an_answer_up_to_the_other_limit_to_the_longest_shown_question_is_signed_and_an_escaped_one_over_the_radio_limit_is_not(self):
        result = self.tool("decision_request", {"question": "q" * (2 * signing.QUESTION_SHOWN), "options": OPTIONS, "agent": "Skills", "recommended": ""})
        self.assertFalse(result["isError"], result)
        decision_id = result["structuredContent"]["id"]
        cases = (("x" * choosing.OTHER_LIMIT, 200, False), ("x" * (choosing.OTHER_LIMIT + 1), 400, False), ("<" * choosing.OTHER_LIMIT, 400, True))
        for label, status, refused in cases:
            with self.subTest(label=f"{label[0]} x {len(label)}"):
                answer, body = self.sign([self.entry("decision", decision_id, label, "")])
                self.assertEqual((answer, b"nothing was signed" in body), (status, refused), body[:300])
        self.assertEqual(self.radio(), [])


if __name__ == "__main__":
    unittest.main()
