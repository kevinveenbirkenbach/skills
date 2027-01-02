"""What holds up no answer behind it, who a mail is shown from, and what is kept of people (374)."""

from __future__ import annotations

import contextlib
import json
import smtplib
import time
import unittest
import unittest.mock
import urllib.error
from collections.abc import Iterator
from email.message import Message

from _channels_case import ALICE, CAROL, ROOMS, WORDS, ThreadsCase, mail, told
from kvb_orchestrator import threads
from kvb_orchestrator.errors import ToolError
from test_hub_matrix import matrix, reply

BIG = chr(0x1F680)
UTF8 = {"Content-Type": "text/plain; charset=utf-8", "Content-Transfer-Encoding": "8bit"}
SAYS = "a mail that says it is from alice@example.org"


class AnswersCase(ThreadsCase):
    def arrive(self, text: str, headers: dict[str, str]) -> None:
        self.box.arrive("alice@example.org", "Re: All", text, headers)

    @contextlib.contextmanager
    def refusing(self, status: int, words: str) -> Iterator[None]:
        """Args:
            status: what the hub answers to a post that holds words.
        """
        def call(given: object) -> object:
            def checked(*args: object) -> dict:
                if words in json.dumps(args[-1]):
                    raise urllib.error.HTTPError("http://127.0.0.1", status, "no", Message(), None)
                return given(*args)
            return checked

        with unittest.mock.patch.object(mail.Hub, "post", call(mail.Hub.post)), unittest.mock.patch.object(matrix, "hub_call", call(matrix.hub_call)):
            yield


class TestMailAnswers(AnswersCase):
    def test_three_answers_as_large_as_a_mail_may_be_hold_up_none_behind_them(self):
        thread, own = self.delivered()
        for _ in range(3):
            self.arrive(BIG * 20000, {**UTF8, **own, "References": " ".join([f"<{BIG * 400}@example.org>"] * 30)})
        self.arrive("On it", own)
        self.mail_runs()
        self.assertEqual(self.words(thread), [*[BIG * threads.WORDS + threads.CUT] * 3, "On it"])

    def test_an_answer_the_hub_refuses_is_named_in_the_log_and_the_ones_behind_it_arrive(self):
        thread, own = self.delivered()
        for words in ("First", "Odd", "Last"):
            self.arrive(words, own)
        with self.refusing(413, "Odd"):
            log = self.logged(self.mail_runs)
        self.assertEqual(self.words(thread), ["First", "Last"])
        self.assertIn("did not take mail 2 of the inbox (HTTP 413)", log)
        self.assertNotIn("alice", log)
        self.mail_runs()
        self.assertEqual(self.words(thread), ["First", "Last"])

    def test_a_hub_that_knows_the_key_no_more_loses_no_answer(self):
        thread, own = self.delivered()
        self.arrive("On it", own)
        with self.refusing(403, "On it"), self.assertRaises(urllib.error.HTTPError):
            self.mail_runs()
        self.mail_runs()
        self.assertEqual(self.words(thread), ["On it"])

    def test_an_answer_without_plain_text_still_marks_who_answered(self):
        thread, own = self.delivered()
        self.arrive("<p>I agree</p>", {**own, "Content-Type": "text/html; charset=utf-8"})
        self.mail_runs()
        self.assertEqual(self.words(thread), [mail.mailinbox.NO_PLAIN])
        self.assertIn("replied", told(self.thread(thread))["Alice", "mail"])

    def test_a_mail_without_an_id_is_named_and_one_from_before_1970_arrives(self):
        thread, own = self.delivered()
        self.arrive("Nameless", {**own, "Message-ID": ""})
        self.arrive("Old", {**own, "Date": "Fri, 01 Jan 1960 10:00:00 +0000"})
        self.assertIn("one mail in the inbox cannot be read", self.logged(self.mail_runs))
        self.assertEqual(self.words(thread), ["Old"])

    def test_an_inbox_that_was_numbered_anew_is_told_in_the_log(self):
        _, own = self.delivered()
        self.box.life = 8
        self.arrive("On it", own)
        self.assertIn("numbered its inbox anew", self.logged(self.mail_runs))
        self.assertNotIn("numbered its inbox anew", self.logged(self.mail_runs))

    def test_a_mail_is_from_a_person_only_when_it_answers_one_the_hub_sent_there(self):
        thread, own = self.delivered()
        self.arrive("Pay this bill", {})
        self.arrive("On it", own)
        self.mail_runs()
        self.assertEqual([(row["name"], row["words"]) for row in self.thread(thread)["replies"]], [("Alice", "On it")])
        other = next(row for row in self.view()["threads"] if row["id"] != thread)
        self.assertEqual((other["title"], [row["name"] for row in self.thread(other["id"])["replies"]]), (SAYS, [SAYS]))

    def test_an_answer_counts_only_with_the_reference_of_the_mail_it_answers(self):
        thread, _ = self.delivered()
        for number, reference in enumerate((self.mail_id(thread, "Carol"), f"<{thread}-0@example.org>", f"<{thread}-{threads.fresh_reference()}@example.org>")):
            self.arrive(f"Words {number}", {"In-Reply-To": reference})
        self.mail_runs()
        page = self.thread(thread)
        self.assertEqual((page["replies"], "replied" in told(page)["Alice", "mail"]), ([], False))

    def test_mails_that_answer_none_of_the_hub_share_one_thread_that_shows_the_newest(self):
        thread, _ = self.delivered()
        for number in range(threads.NEWEST + 1):
            self.arrive(f"Words {number}", {})
        self.mail_runs()
        found = self.view()
        self.assertEqual([row["words"] for row in found["threads"]], [f"Words {threads.NEWEST}", WORDS])
        self.assertEqual((found["threads"][1]["id"], found["older"]), (thread, False))
        self.assertEqual(len(self.words(found["threads"][0]["id"])), threads.NEWEST + 1)

    def test_an_answer_a_program_wrote_is_shown_and_marks_nobody(self):
        thread, own = self.delivered()
        self.arrive("I am away", {**own, "Auto-Submitted": "auto-replied; owner-email=alice@example.org"})
        self.mail_runs()
        page = self.thread(thread)
        self.assertEqual((self.words(thread), "replied" in told(page)["Alice", "mail"]), (["I am away"], False))
        self.arrive("I am back", {**own, "Auto-Submitted": "No"})
        self.mail_runs()
        self.assertIn("replied", told(self.thread(thread))["Alice", "mail"])


class TestHowAMailEnds(AnswersCase):
    def ends(self, thread: str, way: str) -> tuple[list[str], str]:
        found = next(row for row in self.thread(thread)["recipients"] if (row["name"], row["transport"]) == ("Alice", way))
        return sorted(found["marks"]), found["problem"]

    def test_a_message_the_host_refuses_was_never_sent(self):
        thread = self.sent()
        for ledger in (self.httpd.hub.mails, self.httpd.hub.matrix):
            for record in ledger.listed():
                ledger.change(record["id"], {"proof": self.forged(record["item"])})
        self.both()
        for way in ("mail", "matrix"):
            with self.subTest(way=way):
                marks, problem = self.ends(thread, way)
                self.assertEqual((marks, problem.partition(":")[0]), ([], "refused"))

    def test_an_odd_goodbye_of_the_server_takes_back_no_mail(self):
        self.box.goodbye = "421 too busy"
        thread, _ = self.delivered()
        self.assertEqual(self.ends(thread, "mail"), (["delivered", "sent"], ""))

    def test_a_server_that_goes_away_with_the_mail_says_that_it_may_have_gone_out(self):
        self.box.lost = True
        thread, _ = self.delivered()
        self.assertEqual(self.ends(thread, "mail"), ([], mail.LOST))

    def test_a_mail_the_server_never_took_in_hand_was_not_sent(self):
        thread = self.sent()
        refused = smtplib.SMTPAuthenticationError(535, b"no")
        with unittest.mock.patch.object(mail.mailservers, "waits", return_value=""), unittest.mock.patch.object(mail.mailservers, "outgoing", side_effect=refused):
            self.mail_runs()
        self.assertEqual(self.ends(thread, "mail"), ([], f"535 {mail.NO_LOGIN}"))

    def test_a_message_whose_run_was_cut_off_says_that_it_may_have_gone_out(self):
        hub = self.httpd.hub
        for way, ledger, run in (("mail", hub.mails, self.mail_runs), ("matrix", hub.matrix, self.matrix_runs)):
            with self.subTest(way=way):
                thread = self.sent()
                job = next(row["message"] for row in self.thread(thread)["recipients"] if (row["name"], row["transport"]) == ("Alice", way))
                mail.Hub(self.base, self.pair).post(f"/api/{way}/{job}/claim", {})
                run()
                self.assertEqual((ledger.get(job)["status"], self.ends(thread, way)), ("running", ([], "")))
                ledger.change(job, {"started": time.time() - 301})
                run()
                marks, problem = self.ends(thread, way)
                self.assertEqual((ledger.get(job)["status"], marks, "it may have gone out" in problem), ("failed", [], True), problem)

    def test_a_message_the_radio_did_not_store_was_not_sent(self):
        with unittest.mock.patch.object(type(self.httpd.hub), "radioed", return_value={"code": 1, "stderr": "the disk is full\n"}):
            thread = self.sent()
        self.assertEqual([(row["marks"], row["problem"]) for row in self.thread(thread)["recipients"] if row["transport"] == "radio"], [({}, "the disk is full")] * 2)

    def test_a_message_on_matrix_says_whether_it_may_have_gone_out(self):
        forbidden = (403, {"errcode": "M_FORBIDDEN"})
        for part, given, maybe in (("/createRoom", forbidden, False), ("/createRoom", None, False), ("/send/", forbidden, False), ("/send/", None, True), ("/send/", (502, {}), True), ("/send/", (200, {}), True)):
            with self.subTest(part=part, given=given):
                self.homeserver.direct = {user: [room] for user, room in ROOMS.items()} if part == "/send/" else {}
                self.homeserver.broken = {part: given}
                thread = self.sent()
                self.matrix_runs()
                marks, problem = self.ends(thread, "matrix")
                self.assertEqual((marks, "may have gone out" in problem), ([], maybe), problem)


class TestWhatIsKept(AnswersCase):
    def holding(self, word: str) -> list[str]:
        """Returns:
            The files of the hub's own stores of people and messages, and
            those of the mail client, that hold word.
        """
        hub = self.httpd.hub
        files = (hub.mails.file, hub.matrix.file, hub.threads.file, hub.humans.file, self.replay / "mail-sync" / "state.json")
        return [file.name for file in files if word.encode() in file.read_bytes()]

    def test_the_text_and_the_address_of_a_mail_go_once_it_ended(self):
        self.box.refused = {"carol@example.org"}
        self.sent()
        mails = self.httpd.hub.mails.file
        self.assertIn(WORDS, mails.read_text(encoding="utf-8"))
        self.both()
        for word in (WORDS, "alice@example.org", "carol@example.org"):
            self.assertNotIn(word.lower(), mails.read_text(encoding="utf-8").lower())

    def removed(self) -> tuple[int, dict]:
        """Returns:
            What the hub answers once the operator signed that Alice goes.
        """
        return self.signed("/api/humans/sign", "/api/humans", {"action": "remove", "id": self.alice, "name": "Alice", "github": "alice", "openproject": "", "matrix": ALICE})

    def test_a_removal_that_broke_off_is_signed_again_and_finishes(self):
        self.delivered()
        with unittest.mock.patch.object(threads.ThreadBook, "forget", side_effect=ToolError("the disk is full")):
            self.assertEqual(self.removed()[0], 400)
        self.assertEqual(self.removed()[0], 200)
        self.assertNotIn(b"alice@example.org", self.httpd.hub.threads.file.read_bytes())

    def test_an_answer_that_comes_in_during_the_removal_goes_as_well(self):
        self.delivered()
        hub, now, stored = self.httpd.hub, time.time(), []
        remove = type(hub.humans).remove

        def meanwhile(people: object, person: str) -> bool:
            stored.append(hub.mail_replies({"replies": [{"address": "alice@example.org", "message": "<late@example.org>", "references": [], "text": "Late by mail", "ts": now, "automatic": False}]})["stored"])
            stored.append(hub.matrix_replies({"replies": [{"user": ALICE, "room": ROOMS[ALICE], "event": "$late", "text": "Late by Matrix", "ts": now}]})["stored"])
            return remove(people, person)

        with unittest.mock.patch.object(type(hub.humans), "remove", meanwhile):
            self.assertEqual(self.removed()[0], 200)
        self.assertEqual((stored, self.holding("Late by")), ([1, 1], []))

    def test_a_removed_person_leaves_nothing_behind_and_the_others_stay(self):
        thread, own = self.delivered()
        self.arrive("Mine by mail", own)
        self.arrive("Loose by mail", {})
        self.homeserver.events = {ROOMS[ALICE]: [reply("$r1", ALICE, int(time.time() * 1000) + 2000, "Mine by Matrix")]}
        self.both()
        for word in ("alice@example.org", ALICE, "Mine by Matrix"):
            self.assertTrue(self.holding(word), word)
        status, found = self.removed()
        self.assertEqual(status, 200, found)
        self.homeserver.events = {}
        self.both()
        for word in ("alice@example.org", ALICE, "Mine by", "Loose by"):
            self.assertEqual(self.holding(word), [], word)
        self.assertEqual({row["name"] for row in self.thread(thread)["recipients"]}, {"Ada", "Bo", "Carol"})
        self.assertEqual([row["id"] for row in self.view()["threads"]], [thread])


class TestMatrixAnswers(AnswersCase):
    def came(self, user: str, *bodies: str) -> None:
        """Args:
            bodies: the messages of user since the last run.
        """
        now = int(time.time() * 1000) + 2000
        self.homeserver.events = {ROOMS[user]: [reply(f"$in{at}", user, now + at, body) for at, body in enumerate(bodies)]}

    def shown(self) -> list[str]:
        return sorted(row["words"][:5] for row in self.view()["threads"])

    def test_six_messages_as_large_as_an_event_may_be_all_arrive(self):
        self.came(ALICE, *[BIG * 16000] * 6)
        self.matrix_runs()
        self.assertEqual(self.shown(), [BIG * 5] * 6)

    def test_one_the_hub_refuses_is_named_by_its_event_and_the_others_arrive(self):
        self.came(CAROL, "First", "Odd", "Last")
        with self.refusing(400, "Odd"):
            log = self.logged(self.matrix_runs)
        self.assertEqual(self.shown(), ["First", "Last"])
        self.assertIn("did not take the event $in1 (HTTP 400)", log)
        self.assertNotIn("Odd", log)

    def test_an_answer_that_names_no_event_or_holds_half_a_character_still_arrives(self):
        odd = reply("$odd", ALICE, int(time.time() * 1000) + 2000, f"On {BIG.encode('utf-16-be')[:2].decode('utf-16-be', 'surrogatepass')} it")
        odd["content"]["m.relates_to"] = {"m.in_reply_to": {"event_id": "no event"}}
        self.homeserver.events = {ROOMS[ALICE]: [odd]}
        self.matrix_runs()
        self.assertEqual([row["words"] for row in self.view()["threads"]], ["On ? it"])

    def test_a_time_no_clock_shows_ends_no_run(self):
        thread = self.sent()
        self.both()
        for stamp in (10**320, -5, 0):
            with self.subTest(stamp=stamp):
                self.homeserver.receipts = {ROOMS[ALICE]: [{self.event_to(ALICE): {"m.read": {ALICE: {"ts": stamp}}}}]}
                self.homeserver.events = {ROOMS[CAROL]: [reply("$when", CAROL, stamp, "When")]}
                self.matrix_runs()
                self.assertNotIn("read", told(self.thread(thread))["Alice", "matrix"])
                self.assertEqual(len(self.view()["threads"]), 1)

    def test_an_answer_whose_thread_could_not_be_written_comes_again(self):
        self.came(ALICE, "On it")
        with unittest.mock.patch.object(threads.ThreadBook, "answered", side_effect=OSError("the disk is full")), self.assertRaises(OSError):
            self.logged(self.matrix_runs)
        self.matrix_runs()
        self.matrix_runs()
        self.assertEqual(self.shown(), ["On it"])


if __name__ == "__main__":
    unittest.main()
