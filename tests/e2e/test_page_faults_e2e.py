from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from unittest import main, mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_caller_bindings_e2e as binding
import test_steady_marks_e2e as marks
from hub_case import mcp_proxy
from hub_e2e_browser import needs_chromium
from hub_support import ASK, iso
from kvb_orchestrator.errors import ToolError

HELD = (marks.PROBES / "held_answers.js").read_text(encoding="utf-8")
CLOSER = "a" * 43
SLOWEST = 60
MINUTE_MS = 61_000
PLACE = 200
LOW = 380
WORDS = "Please look at the build"
MORE = " and at the log of the deploy"
MATRIX = "@alice:hs.test"
REFUSALS = 1
PINS = [{"kind": "panel", "id": name, "w": 4, "h": 3} for name in ("tasks/list", "stream/feed", "tasks/board")]


@needs_chromium
class TestPageFaults(base.OrchestratorE2ECase):
    asked = binding.TestCallerBindings.asked

    def slow_deck(self) -> None:
        """Sets the longest interval of the Match, so a card that leaves sooner left by another read."""
        saved = self.httpd.hub.settings.get()
        self.httpd.hub.settings.put({**saved, "match": {"refresh": SLOWEST}}, saved)

    def step(self, name: str, view: str, given: dict) -> dict:
        """Args:
            name: a script of tests/e2e/probes.
            view: the page it runs on.
            given: what it takes.
        """
        return {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}#{view}", "probe": marks.flow(name, given), "shot": self.shot(name)}

    def found(self, step: dict, authenticator: dict | None) -> dict:
        """Args:
            step: step(), its `gesture` true for a script that runs as a click of the operator.
            authenticator: the operator's passkey, None when none answers.
        """
        data = self.drive([step], authenticator, init=HELD)
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        return found

    def test_a_card_closed_while_the_deck_is_read_leaves_with_a_second_read(self):
        self.slow_deck()
        ask = self.create_ask({**ASK, "command": "make lint", "session": "s2", "bound": True, "closer": CLOSER, "timeout": 600})
        step = self.step("closed_during_read", "tasks/match", {"card": f"ask:{ask}", "stop": {"event": "Stop", "session": "s2", "closer": CLOSER}})
        found = self.found({**step, "url": step["url"].replace("#", "&hold=/api/match#")}, None)
        self.assertEqual({"status": 200, "gone": True}, found)

    def test_the_first_accept_after_a_rejected_bind_card_signs_what_still_waits(self):
        self.slow_deck()
        for name in ("Main 2.0", "Stage 2.0", "Docs 2.0"):
            self.asked(name)
        found = self.found(self.step("first_accept", "tasks/match", {}), self.authenticator())
        self.assertEqual(("2", True), (found["waiting"], found["signed"]), found)
        self.assertEqual(2, len([row for row in self.httpd.hub.callers_view()["bound"] if row["agent"].endswith("2.0")]))

    def test_a_diff_that_failed_to_load_is_asked_for_again_by_its_own_card(self):
        read = type(self.httpd.hub).match_diff
        asked: list[str] = []

        def flaky(hub: object, card: str) -> dict:
            if card.startswith("review:"):
                asked.append(card)
                if len(asked) <= REFUSALS:
                    raise ToolError("the diff is not at hand")
            return read(hub, card)

        with mock.patch.object(type(self.httpd.hub), "match_diff", flaky):
            found = self.found(self.step("diff_again", "tasks/match", {}), None)
        self.assertIn("did not load", found["words"])
        self.assertEqual((True, False), (found["loaded"], found["told"]), found)

    def test_an_older_list_of_the_bound_sessions_never_covers_a_newer_one(self):
        for name in ("Main 2.0", "Stage 2.0"):
            self.assertEqual("", self.httpd.hub.caller_desk.bind([(mcp_proxy.public_text(self.asked(name)), name, "")], time.time()))
        found = self.found(self.step("late_grants", "home", {}), None)
        self.assertEqual(found["others"], found["bound"], found)
        self.assertEqual(found["bound"], [row["fingerprint"] for row in self.httpd.hub.callers_view()["bound"]])

    def test_a_tile_moved_just_before_the_page_loads_again_stands_where_it_was_put(self):
        self.httpd.hub.view_store.patch(json.dumps({"set": {"home.pins": PINS}, "expect": {"home.pins": []}}).encode())
        found = self.found({**self.step("moved_tile", "stream", {}), "gesture": True}, None)
        self.assertNotEqual(found["before"], found["moved"], found)
        self.assertEqual(found["moved"], found["after"], found)

    def test_the_board_keeps_the_keyboard_on_its_card_when_a_minute_passes(self):
        found = self.found(self.step("board_focus", "tasks/board", {"task": "work/docs", "minute": MINUTE_MS}), None)
        self.assertEqual((True, True), (found["before"], found["after"]), found)

    def test_the_marker_at_the_edge_of_the_board_leads_the_keyboard_to_its_card(self):
        fresh = {"updated": iso(time.time() - 3600), "status": "queued", "worker": "Stage"}
        rows = {"work/near": {**fresh, "title": "Near", "prio": 1}, "work/far": {**fresh, "title": "Far", "prio": 5, "after": ["work/near"]}}
        self.write_council({"rasci.json": {**rows, **{f"work/more-{at}": {**fresh, "title": f"More {at}", "prio": 5} for at in range(4)}}})
        found = self.found({**self.step("edge_jump", "tasks/board", {"from": "work/near", "to": "work/far"}), "height": LOW}, None)
        self.assertEqual({"hidden": True, "at": "work/far"}, found)

    def test_words_typed_while_a_message_to_an_agent_goes_out_stay(self):
        found = self.found(self.step("typed_meanwhile", "stream", {"open": {"kind": "agent"}, "field": "#popup form.popup-form textarea", "send": "#popup .agent-send", "path": "/api/messages", "words": WORDS, "more": MORE}), self.authenticator())
        self.assertEqual(MORE, found["left"], found)

    def test_words_typed_while_a_message_to_a_person_goes_out_stay(self):
        hub = self.httpd.hub
        person = hub.humans.add({"name": "Alice", "github": "alice", "openproject": "", "matrix": MATRIX, "proof": None, "created_ts": time.time()})["id"]
        status, _, body = self.host_call(self.pair_host(self.pin()), "POST", "/api/matrix/status", {"ready": True, "reason": ""})
        self.assertEqual(200, status, body)
        found = self.found(self.step("typed_meanwhile", "agents/orbit", {"open": {"kind": "person", "id": f"person:{person}"}, "field": "#popup form.person-send textarea", "send": "#popup form.person-send button[type=submit]", "path": "/api/matrix", "words": WORDS, "more": MORE}), self.authenticator())
        self.assertEqual(MORE, found["left"], found)

    def test_a_console_stays_where_somebody_reads_when_the_next_state_arrives(self):
        now = time.time()
        output = "".join(f"Row {number}\n" for number in range(1, 200))
        self.write_council({"rasci.json": {"operator/greet": {"title": "make greet", "workdir": str(self.outside), "description": "counts", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills session": "A"}}}})
        self.httpd.hub.jobs.add({"task": "operator/greet", "command": "make greet", "directory": str(self.outside), "sha256": "", "status": "running", "proof": None, "code": None, "output": output, "created_ts": now - 20, "started": now - 19, "finished": None, "dismissed": False})
        found = self.found(self.step("console_place", "stream/inbox", {"place": PLACE}), None)
        self.assertEqual({"atEnd": True, "place": PLACE, "consoles": 1}, found)


if __name__ == "__main__":
    main()
