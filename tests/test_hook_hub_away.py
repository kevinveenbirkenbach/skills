from __future__ import annotations

import io
import json
import socket
import subprocess
import sys
import threading
import time
import urllib.error
from contextlib import redirect_stdout, suppress
from unittest import main, mock

import hub_api
import permission_hook
from hub_case import HubCase
from hub_support import HOOK_ONCE, server
from kvb_orchestrator import asking
from kvb_orchestrator.asking import TERMINAL
from test_hub_questions import ASKED, PICK, QUESTION, SECOND
from test_hub_questions import TestHubQuestions as Questions

SINGLE = {**ASKED, "tool_input": {"questions": [QUESTION]}}
HIDDEN = {**SECOND, "question": "Post\u202e the report?"}


class AwayCase(HubCase):
    waiting = Questions.waiting
    pick = Questions.pick
    counted = Questions.counted

    def setUp(self) -> None:
        super().setUp()
        self.taken: list[socket.socket] = []
        accept = self.httpd.get_request

        def kept() -> tuple:
            pair = accept()
            self.taken.append(pair[0])
            return pair

        self.httpd.get_request = kept

    def options(self, timeout: str) -> list[str]:
        return ["--port", str(self.port), "--timeout", timeout, "--approvers", str(self.approvers), "--replay", str(self.replay / "hook.json"), "--bound"]

    def hook(self, payload: dict, timeout: str) -> subprocess.Popen:
        process = subprocess.Popen([sys.executable, str(HOOK_ONCE), str(self.masking), *self.options(timeout)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write(json.dumps(payload))
        process.stdin.close()
        self.addCleanup(process.stderr.close)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait, 30)
        self.addCleanup(process.kill)
        return process

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        for connection in self.taken:
            with suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)

    def start(self) -> None:
        self.httpd = server.HubServer(("127.0.0.1", self.port), server.Handler)
        self.reopen()
        thread = threading.Thread(target=self.httpd.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(thread.join, 10)
        self.addCleanup(self.httpd.shutdown)

    def knocked(self) -> None:
        with socket.create_server(("127.0.0.1", self.port)) as port:
            port.settimeout(30)
            port.accept()[0].close()

    def answered(self, process: subprocess.Popen) -> dict:
        self.assertEqual(process.wait(30), 0)
        printed = process.stdout.read()
        self.assertTrue(printed, process.stderr.read())
        return json.loads(printed)["hookSpecificOutput"]["decision"]["updatedInput"]["answers"]


class TestHookWhileTheHubIsAway(AwayCase):
    def test_a_question_sent_while_the_hub_restarts_is_listed_and_answered_once_it_is_back(self):
        self.claim("s1", "Skills session")
        signer = self.pin()
        self.stop()
        process = self.hook(SINGLE, "60")
        self.knocked()
        self.start()
        card = self.waiting(1)[0]
        kept = self.httpd.hub.decisions.get(card["id"])
        self.assertLess(kept["expires"] - kept["created_ts"], 60)
        self.pick(card["id"], PICK, signer)
        self.assertEqual(self.answered(process), {QUESTION["question"]: PICK})

    def test_a_hook_that_waits_for_the_pick_outlives_a_restart_of_the_hub(self):
        self.claim("s1", "Skills session")
        signer = self.pin()
        process = self.hook(SINGLE, "60")
        card = self.waiting(1)[0]
        self.stop()
        self.start()
        self.pick(card["id"], "Keep", signer)
        self.assertEqual(self.answered(process), {QUESTION["question"]: "Keep"})

    def test_a_question_a_busy_hub_takes_late_is_answered(self):
        self.claim("s1", "Skills session")
        signer = self.pin()
        hub, printed, codes = type(self.httpd.hub), io.StringIO(), []
        taken = hub.question

        def late(self: object, body: bytes) -> dict:
            time.sleep(1.0)
            return taken(self, body)

        with mock.patch.object(hub_api, "SLACK", 0.2), mock.patch.object(hub, "question", late), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(SINGLE))), redirect_stdout(printed):
            waiting = threading.Thread(target=lambda: codes.append(permission_hook.serve(permission_hook.arguments(self.options("60")), lambda: self.masking)))
            waiting.start()
            self.pick(self.waiting(1)[0]["id"], PICK, signer)
            waiting.join(30)
        self.assertEqual(codes, [0])
        self.assertEqual(json.loads(printed.getvalue())["hookSpecificOutput"]["decision"]["updatedInput"]["answers"], {QUESTION["question"]: PICK})

    def breaking(self) -> object:
        """Returns:
            The patches under which the connection breaks once, right after
            the hub stored what the hook sent.
        """
        load, stored = hub_api.load, []

        def broken(request: object, timeout: float) -> object:
            said = load(request, timeout)
            if request.get_method() == "POST" and not stored:
                stored.append(said["id"])
                raise ConnectionResetError
            return said

        return mock.patch.multiple(hub_api, load=broken, KNOCK=0.05)

    def test_a_question_sent_again_after_a_break_is_one_card_whose_answer_arrives(self):
        self.claim("s1", "Skills session")
        signer, printed, codes = self.pin(), io.StringIO(), []
        with self.breaking(), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(SINGLE))), redirect_stdout(printed):
            waiting = threading.Thread(target=lambda: codes.append(permission_hook.serve(permission_hook.arguments(self.options("60")), lambda: self.masking)))
            waiting.start()
            self.pick(self.waiting(1)[0]["id"], PICK, signer)
            waiting.join(30)
        self.assertEqual((codes, len(self.httpd.hub.decisions.listed())), ([0], 1))
        self.assertEqual(json.loads(printed.getvalue())["hookSpecificOutput"]["decision"]["updatedInput"]["answers"], {QUESTION["question"]: PICK})

    def test_an_ask_sent_again_after_a_break_is_one_card_and_the_same_ask_later_is_another(self):
        ask = {"tool": "Bash", "command": "ls /elsewhere", "cwd": str(self.outside), "session": "s1", "agent": ""}
        base, ids = hub_api.base_url(self.port), []
        with self.breaking():
            ids += [permission_hook.create(base, ask, 60.0, {}, permission_hook.called_fields("", False, "", False))[0] for _ in range(2)]
        self.assertEqual(sorted(ids), sorted(kept["id"] for kept in self.httpd.hub.asks.listed()))
        self.assertEqual(len(set(ids)), 2)

    def test_other_words_under_a_known_id_are_a_card_of_their_own_and_the_same_words_are_none(self):
        self.claim("s1", "Skills session")
        asked = {"question": "Which way?", "options": [{"label": "Left", "description": ""}, {"label": "Right", "description": ""}], "session": "s1", "timeout": 60, "multi": False, "sent": "0" * 32}
        ask = {"tool": "Bash", "command": "ls /elsewhere", "cwd": str(self.outside), "session": "s1", "agent": "", "timeout": 60, "sent": "1" * 32}
        others = [{**asked, "question": "Which way now?"}, {**asked, "options": [{"label": "Left", "description": ""}, {"label": "Back", "description": ""}]}, {**asked, "multi": True}]
        for route, first, changed in (("/api/decisions", asked, others), ("/api/asks", ask, [{**ask, "command": "ls /srv"}, {**ask, "cwd": "/srv"}])):
            with self.subTest(route=route):
                ids = [json.loads(self.post_json(route, body, self.local())[2])["id"] for body in (first, *changed)]
                self.assertEqual(len(set(ids)), len(changed) + 1)
                self.reopen()
                again = [json.loads(self.post_json(route, body, self.local())[2])["id"] for body in (first, *changed)]
                self.assertEqual(again, ids)

    def test_a_card_asked_late_ends_with_the_hook_that_waits_for_it(self):
        given = []

        def late(_base: str, question: dict, _hook: dict, timeout: float, *_closing: object) -> str:
            given.append(timeout)
            time.sleep(0.5)
            return question["question"]

        call = {**ASKED, "tool_input": {"questions": [QUESTION, SECOND]}}
        with mock.patch.object(permission_hook, "ask_question", late), mock.patch.object(permission_hook, "picked", return_value=None), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(call))):
            self.assertEqual(permission_hook.serve(permission_hook.arguments(self.options("60")), lambda: self.masking), 0)
        self.assertLessEqual(given[1], given[0] - 0.5)

    def test_a_commit_whose_diff_takes_long_is_asked_for_the_time_the_hook_has_left_and_any_other_call_for_all_of_it(self):
        given = []

        def slow(_ask: dict, _rules: object) -> tuple:
            time.sleep(0.5)
            return None, {}, "the diff took long"

        def created(_base: str, _ask: dict, timeout: float, *_shown: object) -> tuple[str, str]:
            given.append(timeout)
            raise ValueError("enough seen")

        call = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "git commit -m x"}, "cwd": str(self.outside), "session_id": "s1"}
        with mock.patch.object(permission_hook, "commit_shown", slow), mock.patch.object(permission_hook, "create", created), mock.patch.object(sys, "stdin", io.StringIO(json.dumps(call))):
            self.assertEqual(permission_hook.serve(permission_hook.arguments(self.options("60")), lambda: self.masking), 0)
            call["tool_input"] = {"command": "ls /elsewhere"}
            with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(call))), mock.patch.object(permission_hook, "commit_shown", lambda *_: (None, {}, "")):
                self.assertEqual(permission_hook.serve(permission_hook.arguments(self.options("60")), lambda: self.masking), 0)
        self.assertLessEqual(given[0], 59.5)
        self.assertEqual(given[1:], [60.0])

    def test_a_hub_that_stays_away_is_given_up_after_a_while_and_a_refusal_at_once(self):
        gone, refused = urllib.error.URLError(ConnectionRefusedError()), urllib.error.HTTPError("", 400, "", {}, io.BytesIO())
        slow = urllib.error.URLError(TimeoutError())
        with mock.patch.object(hub_api, "AWAY", 0.3), mock.patch.object(hub_api, "KNOCK", 0.05):
            for error, once in ((gone, False), (ConnectionResetError(), False), (refused, True), (slow, True), (TimeoutError(), True)):
                with self.subTest(error=repr(error)):
                    send = mock.Mock(side_effect=error)
                    with self.assertRaises(type(error)):
                        hub_api.awaited(send, time.monotonic() + 3600)
                    self.assertEqual(send.call_count == 1, once)


class TestOneRefusedOfTwo(AwayCase):
    def cards(self) -> list[tuple[str, bool, bool, str]]:
        """Returns:
            Per card its kind, whether its title holds the question the hub
            takes, whether it holds the refused one, and its blocked_kind, "" for none.
        """
        listed = json.loads(self.get("/api/match")[2])["cards"]
        return sorted((card["kind"], QUESTION["question"] in card["title"], "Post? the report?" in card["title"], card.get("blocked_kind", "")) for card in listed)

    def test_each_question_keeps_a_card_open_in_claude_until_the_call_ran(self):
        self.claim("s1", "Skills session")
        self.pin()
        for order in ([QUESTION, HIDDEN], [HIDDEN, QUESTION]):
            with self.subTest(refused=order.index(HIDDEN)):
                call = {**ASKED, "tool_input": {"questions": order}}
                process = self.hook(call, "60")
                self.assertEqual((process.wait(30), process.stdout.read()), (0, ""))
                self.assertEqual(self.cards(), [("ask", False, True, "claude"), ("decision", True, False, "claude")])
                answers = {QUESTION["question"]: PICK, HIDDEN["question"]: "Post"}
                ran = self.hook({**call, "hook_event_name": "PostToolUse", "tool_response": {"answers": answers}}, "5")
                self.assertEqual((ran.wait(30), ran.stderr.read()), (0, ""))
                kept = [record["status"] for ledger in (self.httpd.hub.asks, self.httpd.hub.decisions) for record in ledger.listed()]
                self.assertEqual((kept, self.cards()), ([TERMINAL] * len(kept), []))


class TestAHubFromBeforeTheIdOfAQuestion(AwayCase):
    def setUp(self) -> None:
        super().setUp()
        self.enterContext(mock.patch.object(asking, "sent_of", lambda _payload: ""))
        self.claim("s1", "Skills session")
        self.signer = self.pin()

    def test_a_question_still_gets_its_one_card_and_the_answer_arrives(self):
        process = self.hook(SINGLE, "60")
        self.pick(self.waiting(1)[0]["id"], PICK, self.signer)
        self.assertEqual(self.answered(process), {QUESTION["question"]: PICK})
        self.assertEqual(len(self.httpd.hub.decisions.listed()), 1)

    def test_an_ask_and_a_call_only_its_dialog_answers_still_get_a_card(self):
        process = self.hook({**ASKED, "tool_input": {"questions": [HIDDEN]}}, "60")
        self.assertEqual((process.wait(30), process.stdout.read()), (0, ""))
        told = [record["id"] for record in self.httpd.hub.asks.listed()]
        self.assertEqual(len(told), 1)
        ask = {"tool": "Bash", "command": "ls /elsewhere", "cwd": str(self.outside), "session": "s1", "agent": ""}
        made = permission_hook.create(hub_api.base_url(self.port), ask, 60.0, {}, permission_hook.called_fields("", False, "", False))[0]
        self.assertEqual(sorted(record["id"] for record in self.httpd.hub.asks.listed()), sorted([*told, made]))

    def test_a_question_refused_for_another_reason_is_sent_once_and_the_reason_stays_readable(self):
        with mock.patch.object(hub_api, "load", side_effect=urllib.error.HTTPError("", 400, "Bad Request", {}, io.BytesIO(b"question must not be empty"))) as load, self.assertRaises(urllib.error.HTTPError) as raised:
            hub_api.posted(f"{hub_api.base_url(self.port)}/api/decisions", {"sent": "0" * 32}, 60.0)
        self.assertEqual((load.call_count, permission_hook.refusal(raised.exception)), (1, "question must not be empty"))


if __name__ == "__main__":
    main()
