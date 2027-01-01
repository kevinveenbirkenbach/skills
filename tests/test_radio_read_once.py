from __future__ import annotations

import contextlib
import json
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

import review_support
from radio_support import UNTRUSTED, RadioCase, load, unframed

LONG = load(UNTRUSTED).LIMIT + 50
NOFOLLOW = UNTRUSTED.parents[2] / "kvb-org-organize" / "scripts" / "nofollow.py"
READER = "/usr/bin/python3 " + str(UNTRUSTED.with_name("radio.py"))
RELAY = "wake: SendMessage to Two"
PROGRAM = """#!{python}
import pathlib
import sys
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(repr([*sys.argv[1:], str(pathlib.Path.cwd())]) + "\\n")
sys.exit({code})
"""


class MailCase(RadioCase):
    def post(self, sender: str, text: str, *more: str) -> None:
        self.send(sender, "post", text, "--to", "Two", *more)

    def shown(self, sid: str, *more: str) -> str:
        found = self.radio(self.home, sid, "", "show", *more)
        self.assertEqual(found.returncode, 0, found.stderr)
        return found.stdout

    def hook(self, command: str, sid: str, **payload: object) -> str:
        found = self.radio(self.home, None, json.dumps({"session_id": sid, **payload}), command)
        self.assertIn(found.returncode, (0, 2), found.stderr)
        return found.stdout + found.stderr


class TestReadOnce(MailCase):
    def test_a_mail_show_printed_whole_does_not_come_back_and_a_cut_one_does(self):
        self.post("s1", "short news")
        self.plant({"ts": time.time(), "from": "One", "to": ["Two"], "text": "x" * LONG, "class": "post", "v": 2})
        self.assertIn("short news", self.shown("s2", "--full"))
        back = self.delivered("mailbox", "s2")
        self.assertNotIn("short news", back)
        self.assertIn("x" * 100, back)

    def test_a_look_at_a_part_ends_no_wait_for_a_call_a_hook_took(self):
        self.send("s1", "send", "call", "look here", "--to", "Two")
        self.delivered("hook", "s2")
        for more, told in ((("--since", "1h"), True), ((), True), ((), False)):
            with self.subTest(more=more, told=told):
                self.assertEqual("look here" in self.shown("s2", *more), told)

    def test_what_a_pipe_may_cut_counts_as_read_by_nobody(self):
        self.post("s1", "for two")
        for more in ((), ("--since", "1h"), ("--all",), ("--all", "--full")):
            self.shown("s2", *more)
        self.assertIn("for two", self.delivered("mailbox", "s2"))

    def test_the_read_mark_of_one_session_hides_nothing_from_another(self):
        self.send("s1", "post", "news for all")
        self.shown("s2", "--full")
        self.assertEqual(self.delivered("mailbox", "s2"), "")
        self.assertIn("news for all", self.delivered("mailbox", "s3"))

    def test_a_row_far_down_a_long_print_stays_unread(self):
        for number in range(8):
            self.post("s1", f"part {number} " + "y" * 3500)
        self.assertIn("part 7", self.shown("s2", "--full"))
        back = self.delivered("mailbox", "s2")
        self.assertEqual([f"part {number} " in back for number in range(8)], [False] * 5 + [True] * 3)

    def test_a_call_that_show_printed_leaves_its_receipt_and_wakes_nobody(self):
        self.radio(self.hub, None, "", "send", "call", "--to=Two", "--sid=s2", "--session=Operator", "look here")
        self.assertIn("look here", self.shown("s2", "--full"))
        self.assertEqual([row["from"] for row in self.rows() if row["class"] == "receipt"], ["Two"])
        self.assertEqual((self.delivered("tool", "s3"), self.delivered("hook", "s2")), ("", ""))

    def test_a_part_of_the_mail_shown_marks_that_part_alone(self):
        self.plant({"ts": time.time() - 7200, "from": "One", "to": ["Two"], "text": "older", "class": "post", "v": 2})
        self.post("s1", "newer")
        self.assertNotIn("older", self.shown("s2", "--since", "1h", "--full"))
        back = self.delivered("mailbox", "s2")
        self.assertEqual(("older" in back, "newer" in back), (True, False))


class TestSignedOrder(MailCase):
    def setUp(self):
        super().setUp()
        self.asked: list[dict] = []
        self.signed = {"m1": "One", "m2": "Two", "m3": "*", "m4": "Three"}

    def env(self, home: Path, sid: str | None) -> dict[str, str]:
        return {**super().env(home, sid), "XDG_RUNTIME_DIR": str(self.base / "run")}

    def answer(self, url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
        request = json.loads(body)
        arguments = request["params"]["arguments"]
        self.asked.append(arguments)
        to = self.signed.get(arguments["id"])
        result = {"isError": True, "content": []} if to is None else {"isError": False, "content": [], "structuredContent": {"match": True, "id": arguments["id"], "to": to}}
        return 200, {}, json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode()

    def during(self, *orders: str) -> str:
        return "".join(self.each_time(*orders))

    def each_time(self, *orders: str) -> list[str]:
        """Returns:
            What each of two tool calls hands over.
        """
        for order in orders:
            self.post("s1", f"mail of {order}", "--order", order)
        with review_support.door_of(self.base, review_support.proxy_module().Proxy("http://127.0.0.1:1/mcp", send=self.answer)):
            return [self.delivered("tool", "s2") for _ in range(2)]

    def test_the_mail_of_an_order_signed_for_its_sender_its_addressee_or_all_arrives_during_the_turn_once(self):
        during = self.during("m1", "m2", "m3")
        self.assertEqual([during.count(f"mail of {order}") for order in ("m1", "m2", "m3")], [1, 1, 1])
        self.assertEqual(self.delivered("mailbox", "s2"), "")
        self.assertEqual({(asked["purpose"], asked["to"], asked["text"]) for asked in self.asked}, {("order", "Two", "")})

    def test_the_mail_of_an_order_that_finds_no_room_comes_with_the_next_tool_call(self):
        for number in range(load(UNTRUSTED).ROWS):
            self.plant({"ts": time.time() - 60 + number, "from": f"Agent {number}", "text": f"row {number}", "class": "security", "v": 2})
        first, second = self.each_time("m1")
        self.assertEqual((first.count(" row "), first.count("mail of m1"), second.count("mail of m1")), (load(UNTRUSTED).ROWS, 0, 1))

    def test_negative_control_an_invented_id_and_an_order_of_a_third_agent_wait_for_the_end_of_the_turn(self):
        self.assertEqual(self.during("invented", "m4"), "")
        self.assertEqual(self.during("another"), "")
        self.assertEqual([asked["id"] for asked in self.asked], ["invented", "m4", "another"])
        back = self.delivered("mailbox", "s2")
        self.assertEqual(("mail of invented" in back, "mail of m4" in back), (True, True))

    def test_without_the_hub_a_mail_with_an_order_waits_like_any_other(self):
        self.post("s1", "alone", "--order", "m1")
        self.assertEqual(self.delivered("tool", "s2"), "")
        self.assertIn("alone", self.delivered("mailbox", "s2"))

    def test_an_order_takes_an_id_and_named_agents(self):
        for more in (("--to", "Two", "--order", "urgent!!"), ("--order", "m1")):
            with self.subTest(more=more):
                self.assertEqual(self.radio(self.home, "s1", "", "post", "x", *more).returncode, 2)
        self.assertEqual(self.rows(), [])


class TestWaker(MailCase):
    def ready(self, code: int) -> None:
        program = self.base / "waker"
        program.write_text(PROGRAM.format(python=sys.executable, log=str(self.base / "woken.log"), code=code), encoding="utf-8")
        program.chmod(0o755)
        (self.base / "config.json").write_text(json.dumps({"wake": {"claude-code": [str(program), "--resume", "{session}", "{text}"]}}), encoding="utf-8")
        (self.sessions / "s2.json").write_text(json.dumps({"sessionId": "s2", "name": "Two", "cwd": str(self.home)}), encoding="utf-8")

    def runs(self) -> list[str]:
        log = self.base / "woken.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def entries(self) -> list[dict]:
        return json.loads((self.root / "radio-wake.json").read_text(encoding="utf-8"))["entries"]

    def aged(self, seconds: float) -> None:
        entries = [{key: value - seconds if key in ("since", "program") and isinstance(value, float) else value for key, value in entry.items()} for entry in self.entries()]
        (self.root / "radio-wake.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")

    def test_a_call_wakes_a_sleeping_session_and_no_other_agent_gets_a_turn(self):
        self.ready(0)
        said = unframed(self.radio(self.home, "s1", "", "send", "call", "look here", "--to", "Two").stdout)
        self.assertEqual(said[1:], ["sent call to Two"])
        self.assertEqual((self.delivered("tool", "s3"), self.delivered("mailbox", "s3")), ("", ""))
        self.assertEqual(self.radio(self.home, None, "", "wake").returncode, 0)
        self.assertEqual(self.runs(), [repr(["--resume", "s2", load(UNTRUSTED).WOKEN, str(self.home)])])
        self.assertEqual((self.delivered("tool", "s3"), self.delivered("mailbox", "s1")), ("", ""))
        self.assertIn("look here", self.delivered("hook", "s2"))
        self.assertEqual(self.entries(), [])

    def test_several_calls_wake_their_session_once(self):
        self.ready(0)
        for text in ("first", "second"):
            self.send("s1", "send", "call", text, "--to", "Two")
        self.radio(self.home, None, "", "wake")
        self.send("s1", "send", "call", "third", "--to", "Two")
        self.radio(self.home, None, "", "wake")
        self.assertEqual(len(self.runs()), 1)

    def test_while_the_turn_it_started_still_runs_a_call_starts_no_second_one(self):
        waking, wakelist, nofollow = (load(path) for path in (UNTRUSTED.with_name("waking.py"), UNTRUSTED.with_name("wakelist.py"), NOFOLLOW))
        log, end, entries = self.base / "log", self.base / "end", []
        self.addCleanup(end.touch)

        def turn(sid: str) -> contextlib.AbstractContextManager:
            return nofollow.locked(self.base, self.base / waking.TURNS / f"{sid}.lock", 0o600, 0)

        def command(_sid: str) -> list[str]:
            return ["/bin/sh", "-c", f"echo run >>'{log}'; while [ ! -e '{end}' ]; do sleep 0.05; done"]

        with unittest.mock.patch.object(waking, "SECONDS", 0.5):
            for calls, runs in ((1, 1), (2, 1), (3, 2)):
                entries[:] = [{"session": "s2", "since": time.time(), wakelist.KEY: wakelist.WAITS}]
                waking.run(lambda: contextlib.nullcontext(entries), wakelist, command, lambda _sid: self.base, turn)
                with self.subTest(calls=calls):
                    self.assertEqual(log.read_text(encoding="utf-8").count("run"), runs)
                    self.assertIsInstance(entries[0][wakelist.KEY], float)
                if calls == 2:
                    end.touch()
                    self.assertTrue(any(not waking.still(turn("s2")) or time.sleep(0.05) for _ in range(100)))

    def test_an_entry_an_agent_took_starts_no_program(self):
        self.ready(0)
        self.send("s1", "send", "call", "look here", "--to", "Two")
        self.aged(100)
        self.assertIn(RELAY, self.delivered("tool", "s3"))
        self.radio(self.home, None, "", "wake")
        self.assertEqual(self.runs(), [])

    def test_only_after_the_program_failed_never_came_or_brought_no_receipt_one_agent_is_asked_once(self):
        for name, code, waits in (("failed", 3, 0), ("never came", 0, 100), ("no receipt", 0, 200)):
            with self.subTest(name=name):
                self.ready(code)
                self.send("s1", "send", "call", name, "--to", "Two")
                if name != "never came":
                    self.radio(self.home, None, "", "wake")
                self.aged(waits)
                self.assertEqual([self.delivered("tool", sid).count(RELAY) for sid in ("s3", "s1", "s3")], [1, 0, 0])
                self.shown("s2", "--full")

    def test_no_program_starts_for_a_session_nobody_holds_or_a_word_that_is_no_id(self):
        self.ready(0)
        office = self.root / "work" / "evil"
        office.mkdir(parents=True)
        (office / "claim.json").write_text(json.dumps({"session": "--help", "runtime": "claude-code", "name": "Evil", "beat": time.time()}), encoding="utf-8")
        self.send("s1", "send", "call", "x", "--to", "Two")
        entry = self.entries()[0]
        (self.root / "radio-wake.json").write_text(json.dumps({"entries": [{**entry, "session": session} for session in ("gone-1", "--help", 7)]}), encoding="utf-8")
        self.assertEqual(self.radio(self.home, None, "", "wake").returncode, 0)
        self.assertEqual((self.runs(), {entry["program"] for entry in self.entries()}), ([], {"failed"}))

    def test_a_way_without_an_absolute_program_or_a_place_for_the_session_is_none(self):
        self.ready(0)
        for words in (["waker", "{session}"], ["/bin/true"], [], "x", ["/bin/true", 7]):
            (self.base / "config.json").write_text(json.dumps({"wake": {"claude-code": words}}), encoding="utf-8")
            with self.subTest(words=words):
                said = self.radio(self.home, "s1", "", "send", "call", "x", "--to", "Two").stdout
                self.assertIn(RELAY, said)


class TestMailTurns(MailCase):
    def count(self) -> int:
        path = self.root / "radio-turns.json"
        return sum(json.loads(path.read_text(encoding="utf-8")).values()) if path.exists() else 0

    def used(self, *calls: tuple[str, dict]) -> None:
        self.hook("tool", "s2", tool_calls=[{"tool_name": name, "tool_input": given} for name, given in calls])

    def test_a_turn_that_only_read_or_passed_mail_counts_and_one_that_worked_does_not(self):
        cases = (
            ("no tool", (), 1),
            ("read and answered", (("Bash", {"command": f"{READER} show"}), ("SendMessage", {"to": "One"}), ("mcp__kvb-orchestrator__operator_message", {})), 1),
            ("worked", (("Bash", {"command": f"{READER} show"}), ("Bash", {"command": "make unit"})), 0),
            ("worked behind the mail", (("Bash", {"command": f"{READER} show; make unit"}),), 0),
        )
        for name, calls, expected in cases:
            with self.subTest(name=name):
                before = self.count()
                self.post("s1", name)
                self.assertIn(name, self.hook("mailbox", "s2"))
                if calls:
                    self.used(*calls)
                self.hook("mailbox", "s2")
                self.assertEqual(self.count() - before, expected)

    def test_a_prompt_of_the_operator_starts_no_turn_of_mail_and_the_line_of_an_agent_does(self):
        for prompt, expected in (("build the page", 0), (f"Two: {load(UNTRUSTED).WOKEN}", 1)):
            with self.subTest(prompt=prompt):
                before = self.count()
                self.hook("hook", "s2", prompt=prompt)
                self.hook("mailbox", "s2")
                self.assertEqual(self.count() - before, expected)


if __name__ == "__main__":
    unittest.main()
