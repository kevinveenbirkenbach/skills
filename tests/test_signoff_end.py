from __future__ import annotations

import json
import shlex
import time
import unittest.mock

from _signoff_case import (
    CONFIRMED,
    HEIR,
    LEAVER,
    NEWS,
    OTHER,
    SESSIONS,
    UNCONFIRMED,
    SignOffCase,
    write_json,
)


class TestEnd(SignOffCase):
    def page(self) -> str:
        return (self.council / "signoff" / "tools.md").read_text(encoding="utf-8")

    def full(self) -> dict:
        """Returns:
            The two clones of a leaver that also holds a card, a row, a queue
            job and an office.
        """
        places = {name: self.clone(name) for name in ("one", "two")}
        self.asked(json.dumps({"tool": "decision_request", "arguments": {"question": "Which colour?", "options": [{"label": "Red", "description": "red"}, {"label": "Blue", "description": "blue"}], "recommended": ""}}))
        self.register({"operator/ship": self.task(LEAVER, title="make ship", status="queued"), **{f"work/{name}": self.task(LEAVER, workdir=str(place)) for name, place in places.items()}})
        write_json(self.council / "queue.json", {"entries": [self.job(LEAVER)]})
        self.claim("security", LEAVER)
        return places

    def left_behind(self) -> None:
        self.done("finish")
        with self.subTest("the name"):
            self.assertEqual(self.tool("caller_leave", {}, LEAVER)["structuredContent"], {"left": LEAVER})
            self.assertEqual([row["agent"] for row in self.httpd.hub.caller_desk.listed(time.time(), True) if row["agent"] == LEAVER], [])
        self.assertIn("This window can be closed. Only the operator closes it", self.done("farewell"))
        self.assertEqual(self.lines(), {})

    def test_an_agent_with_one_of_each_signs_off_and_the_successor_holds_every_line(self):
        places = self.full()
        before = self.lines()
        self.assertEqual({key.split(":")[0] for key in before}, {"card", "row", "job", "clone", "office", "task"})
        self.ready()
        self.left_behind()
        self.assertEqual([place.is_dir() for place in places.values()], [True, True])
        for key in before:
            self.assertIn(f"- {HEIR}: `{key}`", self.page())

    def test_a_clone_that_changed_after_it_was_confirmed_is_confirmed_anew(self):
        place = self.full()["one"]
        self.ready()
        (place / "new.txt").write_text("x\n", encoding="utf-8")
        self.assertIn(f"{HEIR} has not confirmed: clone:{place}", self.refused("finish"))
        self.confirmed()
        self.left_behind()

    def test_the_page_holds_every_standing_order_with_its_message_id(self):
        new = self.signed_order(NEWS, "Sign every commit")
        old = self.signed_order("archive/news-2026-12-30.jsonl", "Never publish on a Friday")
        self.httpd.hub.messages.change(old, {"relay_ts": None, "created_ts": time.time() - 30 * 86400})
        self.radio_row(NEWS, f"[kvb-orchestrator msg {'f' * 16}] An order for somebody else", to=[OTHER])
        self.radio_row(NEWS, f"[kvb-orchestrator msg {'e' * 16}] Another agent said this", **{"from": OTHER})
        self.ready()
        last = self.signed_order(NEWS, "Signed while it was leaving")
        with self.door():
            self.done("finish")
        self.assertEqual(self.page_rows(CONFIRMED), [f"- `{old}` Never publish on a Friday", f"- `{new}` Sign every commit", f"- `{last}` Signed while it was leaving"])
        self.assertEqual(self.page_rows(UNCONFIRMED), ["- none"])
        for stranger in ("somebody else", "Another agent"):
            self.assertNotIn(stranger, self.page())

    def test_a_row_the_hub_does_not_confirm_is_no_order(self):
        known = self.signed_order(NEWS, "Sign every commit")
        self.radio_row(NEWS, f"[kvb-orchestrator msg {known}] Another text")
        self.radio_row(NEWS, f"[kvb-orchestrator msg {'d' * 16}] An unknown id")
        self.ready()
        self.assertIn("run signoff.py finish once more, from a shell of this session outside the sandbox", self.refused("finish"))
        for name_is_bound in (True, False):
            with self.subTest(name_is_bound=name_is_bound), self.door():
                if not name_is_bound:
                    self.assertEqual(self.tool("caller_leave", {}, LEAVER)["structuredContent"], {"left": LEAVER})
                self.done("finish")
                self.assertEqual(self.page_rows(CONFIRMED), [f"- `{known}` Sign every commit"])
                self.assertEqual(self.page_rows(UNCONFIRMED), [f"- `{known}` Another text", f"- `{'d' * 16}` An unknown id"])

    def test_an_order_nobody_can_check_now_stops_the_finish_and_is_written_nowhere(self):
        order = self.signed_order(NEWS, "Sign every commit")
        self.ready()
        before = self.written()
        troubles = {
            "the hub is not reachable: gone": unittest.mock.patch.object(self.own_proxy, "send", side_effect=OSError("gone")),
            "[Errno 5] unread": unittest.mock.patch.object(type(self.httpd.hub), "radio_untrusted", side_effect=OSError(5, "unread")),
        }
        with self.door():
            for words, trouble in troubles.items():
                with self.subTest(words=words), trouble:
                    said = self.refused("finish")
                    self.assertIn(f"nobody can say now whether the operator signed message {order}, so no page is written; the hub says: {words}; run signoff.py finish once more", said)
            self.assertEqual(self.written(), before)
            self.assertFalse((self.council / "signoff" / "tools.md").exists())
            self.done("finish", "--agent", LEAVER.lower())
        self.assertEqual(self.page_rows(CONFIRMED), [f"- `{order}` Sign every commit"])

    def test_the_page_does_not_say_where_a_private_place_lies(self):
        self.ready()
        self.done("finish")
        self.assertIn("- private: none\n", self.page())
        self.done("answer", "private", "/srv/repro-77 (the proof)")
        self.done("finish")
        self.assertIn("- private: there are some", self.page())
        self.assertNotIn("repro-77", self.page())

    def test_the_record_forgets_where_a_private_place_lies_with_the_newsletter(self):
        self.ready()
        self.done("answer", "private", "/srv/repro-77")
        self.done("finish")
        self.assertEqual(self.written()["answers"]["private"], "/srv/repro-77")
        self.done("farewell")
        self.assertNotIn("repro-77", json.dumps(self.written()))
        self.done("finish")
        self.assertIn("- private: there are some", self.page())

    def test_the_last_message_is_one_newsletter_that_wakes_no_session(self):
        self.ready()
        self.assertIn("is not finished: run signoff.py finish", self.refused("farewell"))
        self.done("finish")
        self.done("farewell")
        self.assertIn("went out already", self.refused("farewell"))
        sent = self.radio()
        self.assertEqual([row["class"] for row in sent], ["security", "newsletter"])
        self.assertEqual((sent[-1]["to"], sent[-1].get("interrupt")), ([], None))
        self.assertTrue(sent[-1]["text"].startswith(f"{LEAVER} signed off. {HEIR} took over"), sent[-1])

    def test_a_name_in_a_command_for_another_agent_is_one_word_of_its_shell(self):
        name = "X$(touch /tmp/p) 'y\""
        write_json(self.home / ".claude" / "sessions" / f"{SESSIONS[LEAVER]}.json", {"sessionId": SESSIONS[LEAVER], "name": name})
        write_json(self.council / "signoff" / "x-touch-tmp-p-y.json", {"agent": name, "successor": HEIR, "finished": 1.0, "session": SESSIONS[LEAVER], "answers": {"private": "none"}})
        self.done("farewell", "--agent", name)
        command = self.radio()[-1]["text"].partition("signoff.py window ")[2]
        self.assertEqual(shlex.split(command), ["--agent", name])

    def test_an_open_point_stops_the_finish_and_the_newsletter(self):
        self.ready()
        self.register({"work/late": self.task(LEAVER)})
        self.assertIn("no new owner and not closed: task:work/late", self.refused("finish"))
        self.assertIn("is not finished", self.refused("farewell"))
        self.assertFalse((self.council / "signoff" / "tools.md").exists())


if __name__ == "__main__":
    unittest.main()
