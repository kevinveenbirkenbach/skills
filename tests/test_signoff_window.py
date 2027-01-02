from __future__ import annotations

import hashlib
import json
import unittest

from _signoff_case import (
    CONFIRMED,
    HEIR,
    LEAVER,
    NEWS,
    OTHER,
    SESSIONS,
    UNCONFIRMED,
    write_json,
)
from _window_case import CALL, CHAIR, WindowCase

LOOK = "signoff/tools.look.json"


class LookCase(WindowCase):
    def signed_off(self, loops: str) -> None:
        """Args:
            loops: the answer to the question for loops.
        """
        self.register({"work/a": self.task(LEAVER)})
        self.begun()
        self.questions()
        self.done("answer", "loops", loops)
        self.done("hand", *self.lines(), "--to", HEIR)
        self.confirmed()
        self.done("finish")

    def by_chair(self) -> object:
        with self.session(CHAIR):
            return self.step("window")

    def look(self) -> dict:
        return json.loads((self.council / LOOK).read_text(encoding="utf-8"))


class TestLook(LookCase):
    def test_with_nothing_open_the_call_of_the_card_is_printed_and_what_was_read_is_written_down(self):
        self.signed_off("none")
        found = self.by_chair()
        self.assertEqual(json.loads(found.stdout), {"tool": CALL, "arguments": {"agent": LEAVER, "look": hashlib.sha256((self.council / LOOK).read_bytes()).hexdigest()}}, found.stderr)
        look = self.look()
        self.assertEqual((look["agent"], look["went"], look["open"]), (LEAVER, {HEIR: 1}, []))
        self.assertEqual(look["read"], {"card": 0, "row": 0, "job": 0, "helper": 0, "office": 0, "task": 1, "package": 0, "pull": 0, "watch": 0, "clone": 0})
        self.assertEqual([row["class"] for row in self.radio()], ["security"])

    def test_each_kind_of_open_work_gives_no_card_and_is_named(self):
        self.signed_off("none")
        ahead, changed, clean = self.clone("ahead"), self.clone("changed"), self.clone("clean")
        self.git(ahead, "commit", "-q", "--allow-empty", "-m", "two")
        (changed / "a.txt").write_text("b\n", encoding="utf-8")
        row = {"operator/push": self.task(LEAVER, title="git push", status="queued")}
        places = {f"work/{place.name}": self.task(HEIR, workdir=str(place)) for place in (ahead, changed, clean)}
        helper = self.council / "subagents" / f"{SESSIONS[LEAVER]}.json"
        kinds = {
            "row:operator/push": lambda: self.register(row),
            "job:test-1": lambda: write_json(self.council / "queue.json", {"entries": [self.job(LEAVER)]}),
            "helper:h1": lambda: write_json(helper, {"live": [{"key": "h1", "name": "reader", "type": "x"}]}),
            "office:line/tools": lambda: self.claim("line/tools", LEAVER),
            f"clone:{ahead}": lambda: self.register({"work/ahead": {**places["work/ahead"], "roles": {LEAVER: "A"}}}),
            f"clone:{changed}": lambda: self.register({"work/changed": {**places["work/changed"], "roles": {LEAVER: "A"}}}),
            "card:": lambda: self.asked(json.dumps({"tool": "decision_request", "arguments": {"question": "Which?", "options": [{"label": "This", "description": "x"}], "recommended": ""}})),
        }
        for name, make in kinds.items():
            with self.subTest(name=name):
                make()
                found = self.by_chair()
                self.assertEqual((found.returncode, found.stdout), (1, ""))
                self.assertIn(f"no card, {LEAVER} still holds", found.stderr)
                self.assertIn(name, found.stderr)
                self.assertIn(f"wake: SendMessage to {LEAVER}: Your window stays open, you still hold: ", found.stderr)
                self.assertTrue([line for line in self.look()["open"] if line.startswith(name)])
        last = self.radio()[-1]
        self.assertEqual((last["to"], last["class"]), ([LEAVER], "call"))
        self.assertIn("Your window stays open, you still hold: ", last["text"])

    def test_a_clean_clone_is_no_open_work_and_a_loop_is(self):
        clean = self.clone("clean")
        self.signed_off("every hour: look at the mail")
        self.step("list", "--folder", str(clean))
        found = self.by_chair()
        self.assertIn("loop:answer every hour: look at the mail", found.stderr)
        self.assertEqual(self.look()["open"], ["loop:answer"])
        self.assertIn("tools.md the loops. Hand each over", self.radio()[-1]["text"])
        self.done("answer", "loops", "none")
        self.assertEqual(self.by_chair().returncode, 0)

    def test_an_agent_that_did_not_finish_gets_no_card(self):
        self.assertIn("no sign-off of Tools has begun", self.by_chair().stderr)
        self.begun()
        self.assertIn("is not finished", self.by_chair().stderr)
        self.assertFalse((self.council / LOOK).exists())

    def test_a_clone_that_got_new_work_after_its_owner_confirmed_is_open_again(self):
        clean = self.clone("clean")
        self.register({"work/clean": self.task(LEAVER, workdir=str(clean))})
        self.signed_off("none")
        self.assertEqual(self.by_chair().returncode, 0)
        (clean / "new.txt").write_text("x\n", encoding="utf-8")
        found = self.by_chair()
        self.assertEqual(found.returncode, 1)
        self.assertIn("changed after its new owner confirmed", found.stderr)
        last = self.radio()[-1]
        self.assertEqual(last["to"], [HEIR])
        self.assertIn(f"clone:{clean}", found.stderr)
        self.assertIn(f"changed after you confirmed it: clone (1); signoff.py list --agent {LEAVER} names them. Look at it", last["text"])

    def test_the_new_owner_of_open_work_goes_on_and_the_card_still_comes(self):
        place = self.clone("open")
        (place / "a.txt").write_text("b\n", encoding="utf-8")
        self.register({"work/open": self.task(LEAVER, workdir=str(place))})
        self.signed_off("none")
        (place / "more.txt").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.by_chair().returncode, 0)

    def test_the_session_that_finishes_is_the_one_the_look_names(self):
        self.signed_off("none")
        self.by_chair()
        first = self.look()
        self.assertEqual((first["session"], first["order"]), (SESSIONS[LEAVER], self.written()["order"]))
        self.dies()
        self.runs("s-tools-two")
        self.assertIn("only it goes on", self.refused("finish"))
        self.signed_off("none")
        self.by_chair()
        second = self.look()
        self.assertEqual((second["session"], second["order"]), ("s-tools-two", self.written()["order"]))
        self.assertNotEqual(second["order"], first["order"])

    def test_of_many_open_points_the_first_are_named_and_the_rest_counted(self):
        self.signed_off("none")
        self.register({f"work/many-{number:02}": self.task(LEAVER, title="a long title " * 12) for number in range(40)})
        self.assertIn("and 30 more", self.by_chair().stderr)
        self.assertIn("you still hold: task (40); signoff.py list", self.radio()[-1]["text"])

    def test_a_session_of_a_runtime_nobody_can_look_into_gives_no_card(self):
        self.signed_off("none")
        place = self.council / "signoff" / "tools.json"
        write_json(place, {**json.loads(place.read_text(encoding="utf-8")), "session": "s-codex", "runtime": "other"})
        found = self.by_chair()
        self.assertEqual((found.returncode, "window_request" in found.stdout), (0, False), found.stderr)
        self.assertIn("no program sees whether a window of Tools still runs", found.stdout)
        self.register({"work/late": self.task(LEAVER)})
        self.assertIn("nobody can see whether Tools still runs; it was told", self.by_chair().stdout)
        self.assertEqual(self.radio()[-1]["to"], [LEAVER])

    def test_a_later_session_of_the_name_is_not_the_one_that_signed_off(self):
        self.signed_off("none")
        sessions = self.home / ".claude" / "sessions"
        (sessions / f"{SESSIONS[LEAVER]}.json").unlink()
        write_json(sessions / "s-later.json", {"sessionId": "s-later", "name": f"{LEAVER} session"})
        self.assertIn("there is nothing to do", self.by_chair().stdout)

    def test_a_session_that_is_gone_needs_no_card_and_leaves_its_points_to_the_chair_as_a_task(self):
        self.signed_off("none")
        (self.home / ".claude" / "sessions" / f"{SESSIONS[LEAVER]}.json").unlink()
        self.assertIn("there is nothing to do", self.by_chair().stdout)
        self.register({"work/late": self.task(LEAVER)})
        found = self.by_chair()
        self.assertEqual((found.returncode, "window_request" in found.stdout), (0, False), found.stderr)
        task = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))["work/signoff-tools"]
        self.assertEqual((task["status"], task["worker"]), ("queued", OTHER))
        self.assertIn("task:work/late", found.stdout)
        self.assertEqual(task["title"], f"What {LEAVER} left open: task (1); signoff.py list --agent {LEAVER} names them")


class TestWhole(LookCase):
    def chair_looks(self) -> None:
        self.look_sha256 = json.loads(self.by_chair().stdout)["arguments"]["look"]

    def test_from_the_sign_off_to_both_answers_of_the_operator(self):
        self.signed_off("none")
        call = json.loads(self.by_chair().stdout)
        self.assertTrue(self.tool(call["tool"], call["arguments"], HEIR)["isError"])
        card = self.tool(call["tool"], call["arguments"], CHAIR)["structuredContent"]["id"]
        self.assertIn(f"- {LEAVER} signed off: 1 to {HEIR}.", self.httpd.hub.decisions.get(card)["question"])
        self.answered(card, "It stays open")
        self.assertIn(LEAVER, self.bound())
        self.chair_looks()
        self.assertIn("only after Tools worked and finished anew", self.refusal())
        self.register({"work/new": self.task(LEAVER)})
        self.assertIn("task:work/new", self.by_chair().stderr)
        self.done("hand", "task:work/new", "--to", HEIR)
        self.confirmed()
        self.done("finish")
        self.by_chair()
        self.chair_looks()
        again = self.card()
        self.assertNotEqual(again, card)
        self.answered(again, "Closed")
        self.assertNotIn(LEAVER, self.bound())

    def offered(self, card: str) -> dict[str, str]:
        """Returns:
            Per answer of the card what it says of itself.
        """
        return {option["label"]: option["description"] for option in self.httpd.hub.decisions.get(card)["options"]}

    def leaves(self) -> None:
        self.assertEqual(self.tool("caller_leave", {}, LEAVER)["structuredContent"], {"left": LEAVER})
        self.done("farewell")

    def test_in_the_order_of_the_skill_the_card_says_that_the_name_is_gone_already(self):
        self.signed_off("none")
        self.leaves()
        self.assertNotIn(LEAVER, self.bound())
        self.chair_looks()
        card = self.card()
        said = self.offered(card)
        self.assertIn("nothing is left to end", said["Closed"])
        self.assertIn(f"{LEAVER} holds no name in the hub: it can send you no card until it asks for its name anew and you sign that.", said["It stays open"])
        self.answered(card, "It stays open")
        self.register({"work/new": self.task(LEAVER)})
        self.assertIn("task:work/new", self.by_chair().stderr)
        self.done("hand", "task:work/new", "--to", HEIR)
        self.confirmed()
        self.done("finish")
        self.done("farewell")
        self.chair_looks()
        again = self.card()
        self.assertNotEqual(again, card)
        self.answered(again, "Closed")
        self.assertIn("no order of the operator", self.refusal())

    def test_an_order_that_came_after_it_left_is_checked_once_it_has_its_name_again(self):
        self.signed_off("none")
        self.leaves()
        self.chair_looks()
        card = self.answered(self.card(), "It stays open")
        order = self.signed_order(NEWS, "One more thing")
        with self.door():
            self.assertIn(f"take the name {LEAVER} again with the hub tool caller_bind and wait until the operator signed it, then run signoff.py finish once more", self.refused("finish"))
            self.assertEqual((self.page_rows(CONFIRMED), self.page_rows(UNCONFIRMED)), (["- none"], ["- none"]))
            self.takes_its_name_again()
            self.done("finish")
        self.assertEqual((self.page_rows(CONFIRMED), self.page_rows(UNCONFIRMED)), ([f"- `{order}` One more thing"], ["- none"]))
        self.assertEqual(self.own_proxy.tool_call("caller_leave", {})["result"]["structuredContent"], {"left": LEAVER})
        self.done("farewell")
        self.chair_looks()
        again = self.card()
        self.assertNotEqual(again, card)
        self.answered(again, "Closed")
        self.assertIn("no order of the operator", self.refusal())

    def test_open_work_takes_a_waiting_card_back(self):
        self.signed_off("none")
        self.chair_looks()
        card = self.card()
        self.register({"work/new": self.task(LEAVER)})
        found = self.by_chair()
        self.assertIn(f"card {card} still asks the operator to close this window: make the printed call now", found.stderr)
        call = json.loads(found.stdout)
        self.assertFalse(self.tool(call["tool"], call["arguments"], CHAIR)["isError"])
        self.assertEqual(self.waiting(), [])
        self.assertEqual(self.by_chair().stdout, "")
        self.done("hand", "task:work/new", "--to", HEIR)
        self.confirmed()
        self.done("finish")
        self.chair_looks()
        self.assertNotEqual(self.card(), card)

    def test_while_the_name_is_bound_the_card_says_that_closed_ends_it(self):
        self.signed_off("none")
        self.chair_looks()
        said = self.offered(self.card())
        self.assertIn(f"The name {LEAVER} ends in the hub", said["Closed"])
        self.assertNotIn("no name", said["It stays open"])


if __name__ == "__main__":
    unittest.main()
