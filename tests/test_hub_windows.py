from __future__ import annotations

import json
import time
import unittest.mock

from _signoff_case import HEIR, LEAVER
from _window_case import CALL, CHAIR, WindowCase
from kvb_orchestrator import windows
from kvb_orchestrator.diffs import stored_files
from kvb_orchestrator.leaving import LEFT


class TestOrder(WindowCase):
    def test_without_the_operators_signed_order_there_is_no_card(self):
        self.looked()
        self.assertIn("no order of the operator to sign Tools off stands", self.refusal())
        self.answered(self.asked(self.done("propose", "--successor", HEIR)), "Not now")
        self.assertIn("no order of the operator", self.refusal())

    def test_an_order_another_agent_asked_for_does_not_count(self):
        call = json.loads(self.done("propose", "--successor", HEIR))
        card = self.tool(call["tool"], call["arguments"], HEIR)["structuredContent"]["id"]
        self.answered(card, "Sign off")
        self.looked()
        self.assertIn("no order of the operator", self.refusal())


    def test_only_the_order_that_began_this_sign_off_counts(self):
        self.ordered()
        self.looked(order="0" * 16)
        self.assertIn("no order of the operator", self.refusal())
        self.looked()
        self.card()


class TestRequest(WindowCase):
    def setUp(self):
        super().setUp()
        self.ordered()

    def test_the_card_names_the_window_what_went_to_whom_and_since_when_it_is_quiet(self):
        self.looked()
        card = self.card()
        record = self.httpd.hub.decisions.get(card)
        self.assertEqual(record["question"].splitlines(), [f'Close the window "{LEAVER} session"?', f"- {LEAVER} signed off: 4 to {HEIR}, 1 to {CHAIR}.", "- Quiet since 2026-12-23 04:26 UTC."])
        self.assertEqual([option["label"] for option in record["options"]], ["Closed", "It stays open"])
        self.assertEqual((record["agent"], record["recommended"], record["documents"]), (CHAIR, "", ["hand-over.md"]))
        self.assertIn("task:work/a", stored_files(self.httpd.hub.reviews.pages, "decision", card)["hand-over.md"]["new"])

    def test_the_card_names_agents_as_the_hub_knows_them_and_no_word_of_the_chair(self):
        self.looked(went={f"{HEIR} (read it)": 1})
        answer = self.asked_for(f"{LEAVER.upper()} (nothing open)")
        self.assertFalse(answer["isError"], answer)
        record = self.httpd.hub.decisions.get(answer["structuredContent"]["id"])
        self.assertEqual(record["question"].splitlines()[1], f"- {LEAVER} signed off: 1 to {HEIR}.")
        for option in record["options"]:
            self.assertIn(LEAVER, option["description"])
            self.assertNotIn("nothing open", option["description"])

    def test_only_the_holder_of_the_chair_sends_it(self):
        self.looked()
        for stranger in (HEIR, LEAVER):
            answer = self.tool(CALL, {"agent": LEAVER, "look": self.look_sha256}, stranger)
            self.assertTrue(answer["isError"])
            self.assertIn("only who holds the chair sends this card", answer["content"][0]["text"])
        self.assertEqual(self.waiting(), [])
        self.card()

    def test_a_second_proposal_gives_the_card_that_waits(self):
        self.looked()
        self.assertEqual(self.card(), self.card())
        self.assertEqual(len(self.waiting()), 1)

    def test_an_open_point_an_old_look_or_none_gives_no_card(self):
        self.assertIn("the look", self.refusal())
        self.looked(at=time.time() - windows.LOOK_SECONDS - 1)
        self.assertIn("is older than", self.refusal())
        self.looked(open=["row:operator/push"])
        self.assertIn("still holds row:operator/push", self.refusal())
        for changes in ({"agent": HEIR}, {"went": {"Skills.\n- Security read it.": 1}}, {"went": {"x" * 201: 1}}, {"session": 7}, {"order": 7}, {"went": {HEIR: "all"}}, {"at": "now"}):
            with self.subTest(changes=changes):
                self.looked(**changes)
                self.assertIn("is not the one of this call", self.refusal())

    def test_only_the_look_the_chair_made_itself_counts(self):
        self.looked(open=["row:operator/push"])
        mine = self.look_sha256
        self.looked()
        self.look_sha256, other = mine, self.look_sha256
        self.assertIn("is not the one of this call", self.refusal())
        place = self.council / "signoff" / "tools.look.json"
        self.look_sha256 = other
        place.with_name("0.look.json").symlink_to(self.home / "nowhere")
        place.with_name("tools.md").write_text("Everything is saved.\n", encoding="utf-8")
        self.assertIn("the hand-over of Tools changed after the look", self.refusal())
        self.looked()
        self.card()

    def test_a_look_behind_a_link_is_never_read(self):
        self.looked()
        look = self.council / "signoff" / "tools.look.json"
        look.rename(self.home / "look.json")
        look.symlink_to(self.home / "look.json")
        self.assertIn("must be a file under", self.refusal())

    def test_a_session_that_works_or_is_gone_gives_no_card(self):
        self.looked()
        self.running({LEAVER: "busy"})
        self.assertIn("works right now", self.refusal())
        self.running({HEIR: "idle"})
        self.assertIn("the session of Tools that signed off runs no more", self.refusal())
        self.httpd.hub.agent_sessions.unlink()
        self.assertIn("does not know now which sessions run", self.refusal())


class TestAnswer(WindowCase):
    def asked_and(self, label: str) -> str:
        self.ordered()
        self.looked(finished=time.time() - 1)
        return self.answered(self.card(), label)

    def test_closed_ends_the_binding_of_the_name_and_nothing_else(self):
        keeper = self.session_proxy(HEIR)
        card = self.asked_and("Closed")
        self.assertNotIn(LEAVER, self.bound())
        self.assertEqual(self.httpd.hub.caller_desk.keys[keeper.public()]["agent"], HEIR)
        self.assertEqual(self.tool("decision_wait", {"id": card, "timeout_seconds": 0}, CHAIR)["structuredContent"]["choice"], "Closed")
        self.assertIn("no order of the operator", self.refusal())

    def test_closed_leaves_a_session_alone_that_took_the_name_after_the_card(self):
        self.ordered()
        self.looked()
        card = self.card()
        hub = self.httpd.hub
        hub.end_name(LEAVER, hub.keys_of(LEAVER, time.time()))
        later = self.session_proxy(LEAVER)
        self.answered(card, "Closed")
        self.assertEqual(hub.caller_desk.keys[later.public()]["agent"], LEAVER)

    def came_later(self) -> object:
        """Returns:
            The proxy of a new agent that took the leaver's name a minute
            after everything that happened so far.
        """
        hub = self.httpd.hub
        later = self.session_proxy(LEAVER)
        hub.caller_desk.keys[later.public()]["since"] += 60
        states = json.loads(hub.agent_sessions.read_text(encoding="utf-8"))
        states["sessions"]["s-later"] = {"name": f"{LEAVER} session", "status": "idle", "statusUpdatedAt": 1, "running": True}
        hub.agent_sessions.write_text(json.dumps(states), encoding="utf-8")
        return later

    def test_an_agent_that_came_later_gets_no_card_for_the_one_that_signed_off(self):
        self.ordered()
        self.running({HEIR: "busy", CHAIR: "busy"})
        self.came_later()
        self.looked()
        self.assertIn("the session of Tools that signed off runs no more", self.refusal())

    def test_closed_ends_no_key_bound_after_the_order(self):
        self.ordered()
        later = self.came_later()
        self.looked()
        self.answered(self.card(), "Closed")
        self.assertEqual(self.bound().count(LEAVER), 1)
        self.assertEqual(self.httpd.hub.caller_desk.keys[later.public()]["agent"], LEAVER)

    def test_the_reminder_ends_only_what_the_first_card_meant(self):
        self.asked_and("Closed")
        later = self.came_later()
        with unittest.mock.patch.object(windows, "ALIVE_SECONDS", 0):
            (again,) = self.waiting()
            self.answered(again["id"], "Closed")
        self.assertEqual(self.httpd.hub.caller_desk.keys[later.public()]["agent"], LEAVER)

    def test_it_stays_open_ends_nothing_and_is_remembered_until_the_agent_finished_anew(self):
        self.asked_and("It stays open")
        self.assertIn(LEAVER, self.bound())
        self.assertIn('the operator answered "It stays open"', self.refusal())
        self.looked(finished=time.time() - 1)
        self.assertIn("only after Tools worked and finished anew", self.refusal())
        self.looked()
        self.card()

    def test_a_session_alive_ten_minutes_after_closed_is_named_once_and_not_ended(self):
        first = self.asked_and("Closed")
        self.assertEqual(self.waiting(), [])
        with unittest.mock.patch.object(windows, "ALIVE_SECONDS", 0):
            (again,) = self.waiting()
            self.assertNotEqual(again["id"], first)
            self.assertIn(f'The window "{LEAVER} session" still runs. Is it closed?', again["question"])
            self.assertEqual(len(self.waiting()), 1)
            self.answered(again["id"], "Closed")
            self.assertEqual(self.waiting(), [])
        self.assertEqual(self.signed_jobs(), [])

    def test_a_hub_that_started_anew_still_reminds(self):
        self.asked_and("Closed")
        vars(self.httpd.hub).pop("called_closed")
        with unittest.mock.patch.object(windows, "ALIVE_SECONDS", 0):
            (again,) = self.waiting()
        self.assertIn("still runs. Is it closed?", again["question"])

    def test_a_session_that_ended_within_ten_minutes_is_never_named(self):
        self.asked_and("Closed")
        self.running({HEIR: "busy"})
        with unittest.mock.patch.object(windows, "ALIVE_SECONDS", 0):
            self.assertEqual(self.waiting(), [])
            self.running({LEAVER: "idle"})
            self.assertEqual(self.waiting(), [])

    def test_a_proxy_of_the_closed_window_asks_for_no_name_again(self):
        self.ordered()
        proxy = self.session_proxy(LEAVER)
        self.looked()
        self.answered(self.card(), "Closed")
        self.assertIn(LEFT.format(LEAVER), proxy.relay(b'{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "review_list", "arguments": {}}}').decode())


if __name__ == "__main__":
    unittest.main()
