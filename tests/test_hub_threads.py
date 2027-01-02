from __future__ import annotations

import base64
import contextlib
import email
import email.policy
import io
import json
import re
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import _mail_stub
from _channels_case import (
    ALICE,
    CAROL,
    ROOMS,
    WORDS,
    ThreadsCase,
    channelitems,
    mail,
    mailservers,
    told,
)
from kvb_orchestrator import receipts, threads
from test_hub_matrix import reply
from test_hub_receipts import receipt

ACCOUNT = mailservers.Account("hub@example.org", "ops", mailservers.Server("127.0.0.1", 1, False), mailservers.Server("127.0.0.1", 1, False), "secret")
NOW = 1798800000.0


def item_of(thread: str) -> dict:
    return channelitems.mail_item("0" * 16, "alice@example.org", "All", WORDS, (thread, 0))


def answer(ts: float) -> threads.Answer:
    return threads.Answer("a1", "mail", "p1", "Alice", "alice@example.org", "Yes", ts, False)


class TestBook(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.book = threads.ThreadBook(Path(tmp.name) / threads.THREADS_DB)
        self.thread = threads.fresh_id()
        self.book.open({"id": self.thread, "channel": "all", "title": "All", "text": WORDS, "ts": 1.0}, [threads.Recipient("p1", "mail", 0, "Alice", "alice@example.org", "m1", threads.fresh_reference(), "")])

    def marks(self) -> dict[str, float]:
        return self.book.page(self.thread)["recipients"][0]["marks"]

    def test_an_id_holds_128_random_bits_as_26_letters(self):
        found = {threads.fresh_id() for _ in range(200)}
        self.assertEqual(len(found), 200)
        for thread in found:
            self.assertRegex(thread, r"\Athr-[a-h][a-z2-7]{25}\Z")

    def test_the_first_time_of_a_mark_stays_whatever_comes_later(self):
        self.book.mark((self.thread, "p1", "mail"), "sent", 20.0)
        for ts in (10.0, 30.0):
            self.book.mark((self.thread, "p1", "mail"), "sent", ts)
            self.assertEqual(self.marks(), {"sent": 20.0})
        self.book.answered(answer(1.0), self.thread, 40.0)
        self.book.answered(answer(1.0)._replace(id="a2"), self.thread, 35.0)
        self.assertEqual(self.marks(), {"sent": 20.0, "replied": 40.0})

    def test_an_answer_read_twice_is_held_once(self):
        self.assertEqual([self.book.answered(answer(4.0), self.thread, 5.0), self.book.answered(answer(4.0), "", 6.0)], [self.thread, self.thread])
        self.assertEqual(len(self.book.page(self.thread)["replies"]), 1)
        self.assertEqual(len(self.book.newest()[0]), 1)

    def test_a_time_the_sender_wrote_moves_no_mark_and_no_thread(self):
        self.book.answered(answer(9e9), self.thread, 5.0)
        self.book.answered(answer(9e9)._replace(id="a2"), "", 6.0)
        self.assertEqual((self.marks(), self.book.newest()[0][0]["ts"]), ({"replied": 5.0}, 6.0))

    def test_an_answer_of_somebody_the_message_did_not_go_to_marks_nobody(self):
        self.book.answered(answer(4.0)._replace(recipient="p9"), self.thread, 5.0)
        self.assertEqual(self.marks(), {})

    def test_a_longer_answer_shows_that_it_goes_on_and_a_whole_one_does_not(self):
        for name, words in (("whole", "x" * threads.WORDS), ("long", "x" * threads.WORDS + "but only if")):
            self.book.answered(answer(4.0)._replace(id=name, words=words), self.thread, 5.0)
        whole, long = self.book.page(self.thread)["replies"]
        self.assertEqual([(row["words"], row["cut"]) for row in (whole, long)], [("x" * threads.WORDS, False), ("x" * threads.WORDS + threads.CUT, True)])

    def test_older_threads_are_told_once_there_are_more_than_the_list_holds(self):
        for number in range(threads.NEWEST):
            self.assertFalse(self.book.newest()[1])
            self.book.answered(answer(4.0)._replace(id=f"a{number}"), "", 5.0 + number)
        found, older = self.book.newest()
        self.assertEqual((len(found), older, self.thread in {row["id"] for row in found}), (threads.NEWEST, True, False))

    def test_a_person_who_is_forgotten_leaves_the_message_and_what_others_answered(self):
        self.book.mark((self.thread, "p1", "mail"), "sent", 20.0)
        self.book.answered(answer(4.0), self.thread, 5.0)
        self.book.answered(answer(4.0)._replace(id="a2", recipient="p2", words="Mine"), self.thread, 5.0)
        self.book.answered(answer(4.0)._replace(id="a3"), "", 5.0)
        self.book.forget("p1")
        page = self.book.page(self.thread)
        self.assertEqual((page["recipients"], [row["words"] for row in page["replies"]]), ([], ["Mine"]))
        self.assertEqual([row["id"] for row in self.book.newest()[0]], [self.thread])


class TestMail(unittest.TestCase):
    def parsed(self, item: dict, reference: str) -> email.message.EmailMessage:
        return email.message_from_bytes(mail.message_of(ACCOUNT, item, reference, NOW).as_bytes(), policy=email.policy.default)

    def test_each_mail_has_its_own_message_id_and_holds_the_signed_words_and_nothing_else(self):
        thread, references = threads.fresh_id(), [threads.fresh_reference() for _ in range(2)]
        found = [self.parsed(item_of(thread), reference) for reference in references]
        self.assertEqual([one["Message-ID"] for one in found], [f"<{thread}-{reference}@example.org>" for reference in references])
        for one in found:
            self.assertEqual((one.get_content_type(), one.is_multipart(), one.get_content().strip()), ("text/plain", False, WORDS))
            self.assertEqual(re.findall(r"https?://\S+", one.as_string()), ["https://example.org/plan"])
            self.assertEqual({name.lower() for name in one} - {"from", "to", "subject", "date", "message-id", "content-type", "content-transfer-encoding", "mime-version"}, set())

    def test_words_that_look_like_a_picture_stay_words(self):
        one = self.parsed({**item_of(threads.fresh_id()), "text": '<img src="https://example.org/p.gif">'}, threads.fresh_reference())
        self.assertEqual((one.get_content_type(), one.get_body(("html",))), ("text/plain", None))

    def test_a_server_is_used_over_tls_only_but_on_this_computer(self):
        for url, found in (("smtps://mail.example.org:465", True), ("smtp://mail.example.org:587", False), ("http://mail.example.org:25", None), ("smtp://u:p@mail.example.org:587", None), ("smtp://mail.example.org", None), (None, None)):
            with self.subTest(url=url):
                server = mailservers.server_of(url, mailservers.SMTP)
                self.assertEqual(server.sealed if server else None, found)

    def test_a_server_elsewhere_that_offers_no_tls_gets_no_password(self):
        box = _mail_stub.MailBox()
        self.addCleanup(box.close)
        port = box.servers[0].server_address[1]
        account = ACCOUNT._replace(smtp=mailservers.Server("localhost", port, False))
        with unittest.mock.patch.object(mailservers, "LOOPBACK", frozenset()):
            self.assertEqual(mail.sent(account, item_of(threads.fresh_id()), threads.fresh_reference()), ("failed", "SMTPNotSupportedError"))
        self.assertEqual((box.logins, box.sent), ([], []))

    def test_a_server_that_repeats_the_password_does_not_bring_it_to_the_hub(self):
        box = _mail_stub.MailBox()
        self.addCleanup(box.close)
        account, item = ACCOUNT._replace(smtp=mailservers.Server("localhost", box.servers[0].server_address[1], False)), item_of(threads.fresh_id())
        box.login = "535 cannot read {}"
        self.assertEqual(mail.sent(account, item, threads.fresh_reference()), ("failed", "535 the mail server refused the login"))
        coded = [base64.b64encode(word.encode()).decode() for word in (f"\0{ACCOUNT.user}\0{ACCOUNT.password}", ACCOUNT.password)]
        box.login, box.refused, box.unknown = "235 in", {item["address"]}, f"550 not with {' or '.join([*coded, ACCOUNT.password])}"
        self.assertEqual(mail.sent(account, item, threads.fresh_reference()), ("failed", "550 not with •••• or •••• or ••••"))


class TestThreads(ThreadsCase):
    def test_one_thread_id_goes_out_on_every_way_and_each_recipient_gets_sent_and_delivered(self):
        thread = self.sent()
        self.assertEqual(told(self.thread(thread))["Alice", "matrix"], [])
        self.both()
        page = self.thread(thread)
        self.assertEqual(told(page), {(name, way): ["delivered", "sent"] for name, way in (("Ada", "radio"), ("Bo", "radio"), ("Alice", "matrix"), ("Carol", "matrix"), ("Alice", "mail"), ("Carol", "mail"))})
        self.assertEqual({row["thread"] for row in self.news()}, {thread})
        self.assertEqual({content["world.veen.thread"] for _, content in self.homeserver.posted()}, {thread})
        self.assertEqual({email.message_from_bytes(raw, policy=email.policy.default)["Message-ID"] for _, raw in self.box.sent}, {self.mail_id(thread, name) for name in ("Alice", "Carol")})
        self.assertNotIn("reference", page["recipients"][0])
        self.assertEqual([row["id"] for row in self.view()["threads"]], [thread])

    def test_a_mailbox_the_server_refuses_shows_its_answer_and_is_not_delivered(self):
        self.box.refused = {"carol@example.org"}
        thread = self.sent()
        self.both()
        found = {(row["name"], row["transport"]): row for row in self.thread(thread)["recipients"]}
        self.assertEqual((sorted(found["Carol", "mail"]["marks"]), found["Carol", "mail"]["problem"]), ([], "550 5.1.1 <the recipient>: user unknown"))
        self.assertEqual((sorted(found["Alice", "mail"]["marks"]), found["Alice", "mail"]["problem"]), (["delivered", "sent"], ""))

    def test_a_read_receipt_marks_its_writer_at_or_after_the_message_and_nobody_else(self):
        first = self.sent()
        self.both()
        later = int(time.time() * 1000) + 5000
        self.homeserver.receipts = {ROOMS[ALICE]: [{"$unknown": {"m.read": {ALICE: {"ts": later}}}, self.event_to(ALICE): {"m.read": {"@mallory:hs.test": {"ts": later}, CAROL: {"ts": later}}, "m.read.private": {ALICE: {"ts": later}}}}]}
        self.matrix_runs()
        self.assertNotIn("read", told(self.thread(first))["Alice", "matrix"])
        second = self.sent()
        self.matrix_runs()
        self.homeserver.receipts = {ROOMS[ALICE]: [{self.event_to(ALICE): {"m.read": {ALICE: {"ts": later}}}}]}
        self.matrix_runs()
        for thread in (first, second):
            with self.subTest(thread=thread):
                self.assertEqual(told(self.thread(thread))["Alice", "matrix"], ["delivered", "read", "sent"])
                self.assertEqual(told(self.thread(thread))["Carol", "matrix"], ["delivered", "sent"])

    def test_a_receipt_of_an_older_message_leaves_the_newer_one_unread(self):
        first = self.sent()
        self.both()
        older = self.event_to(ALICE)
        second = self.sent()
        self.both()
        self.homeserver.receipts = {ROOMS[ALICE]: [{older: {"m.read": {ALICE: {"ts": int(time.time() * 1000)}}}}]}
        self.matrix_runs()
        self.assertEqual(["read" in told(self.thread(thread))["Alice", "matrix"] for thread in (first, second)], [True, False])

    def test_an_agent_that_read_its_radio_gets_read_and_one_that_acknowledged_gets_replied(self):
        thread = self.sent()
        row = next(row for row in self.news() if row["to"] == ["Ada"])
        sessions = {"written": time.time(), "sessions": {"s1": {"name": "Ada", "running": True}, "s2": {"name": "Bo", "running": True}}}
        (self.state / "agent-sessions.json").write_text(json.dumps(sessions), encoding="utf-8")
        self.write_council({f"{receipts.SEEN}/s1.json": {"radio": row["ts"], "mail": row["ts"]}})
        found = told(self.thread(thread))
        self.assertEqual((found["Ada", "radio"], found["Bo", "radio"]), (["delivered", "read", "sent"], ["delivered", "sent"]))
        to_bo = next(row for row in self.news() if row["to"] == ["Bo"])
        self.write_council({"news.jsonl": self.jsonl([*self.news(), receipt("Bo", time.time(), to_bo["ts"])]), f"{receipts.SEEN}/s2.json": {"radio": to_bo["ts"], "mail": to_bo["ts"]}})
        self.assertEqual(told(self.thread(thread))["Bo", "radio"], ["delivered", "read", "replied", "sent"])

    def test_an_answer_on_matrix_lands_in_the_thread_it_names_and_any_other_opens_its_own(self):
        thread = self.sent()
        self.both()
        now = int(time.time() * 1000) + 2000
        within = reply("$r1", ALICE, now, "I am in")
        within["content"]["m.relates_to"] = {"rel_type": "m.thread", "event_id": self.event_to(ALICE), "m.in_reply_to": {"event_id": "$other"}}
        quoted = reply("$r2", CAROL, now + 1000, "Me too")
        quoted["content"]["m.relates_to"] = {"m.in_reply_to": {"event_id": self.event_to(CAROL)}}
        foreign = reply("$r3", CAROL, now, WORDS)
        foreign["content"]["m.relates_to"] = {"m.in_reply_to": {"event_id": self.event_to(ALICE)}}
        self.homeserver.events = {ROOMS[ALICE]: [within], ROOMS[CAROL]: [quoted, foreign]}
        self.matrix_runs()
        page = self.thread(thread)
        self.assertEqual([(row["name"], row["words"]) for row in page["replies"]], [("Alice", "I am in"), ("Carol", "Me too")])
        self.assertIn("replied", told(page)["Alice", "matrix"])
        others = [row for row in self.view()["threads"] if row["id"] != thread]
        self.assertEqual([(row["title"], row["channel"], row["words"]) for row in others], [("Carol", "", WORDS)])

    def test_an_answer_by_mail_lands_in_its_thread_by_its_reference_and_never_by_its_subject(self):
        thread = self.sent()
        self.both()
        own = self.mail_id(thread, "Alice")
        self.box.arrive("Alice <alice@example.org>", "Re: All", "On it", {"In-Reply-To": own})
        self.box.arrive("alice@example.org", "Re: All", "More", {"References": f"<x@example.org> {own}", "In-Reply-To": "<y@example.org>"})
        self.box.arrive("alice@example.org", "Re: All", "A question", {})
        self.box.arrive("carol@example.org", "Re: All", "Stolen", {"In-Reply-To": own})
        self.box.arrive("mallory@example.org", "Re: All", "Hi", {"In-Reply-To": own})
        self.mail_runs()
        page = self.thread(thread)
        self.assertEqual([(row["name"], row["words"]) for row in page["replies"]], [("Alice", "On it"), ("Alice", "More")])
        self.assertEqual(told(page)["Alice", "mail"], ["delivered", "replied", "sent"])
        self.assertNotIn("replied", told(page)["Carol", "mail"])
        self.assertEqual(sorted(row["words"] for row in self.view()["threads"] if row["id"] != thread), ["A question", "Stolen"])
        self.assertEqual({uid for uid, _ in self.box.fetched}, {1, 2, 3, 4})
        self.assertEqual(set(self.box.opened), {"EXAMINE"})
        self.assertTrue(all("BODY.PEEK" in command for _, command in self.box.fetched))
        self.mail_runs()
        self.assertEqual(len(self.box.fetched), 4)

    def test_a_mail_of_somebody_this_computer_never_wrote_to_is_not_read_whatever_the_hub_lists(self):
        self.person("Dora", "@dora:hs.test", email="dora@example.org")
        self.sent()
        self.both()
        self.box.arrive("dora@example.org", "Private", "Not for the hub", {})
        self.box.arrive("alice@example.org", "Hi", "For the hub", {})
        self.mail_runs()
        self.assertEqual([uid for uid, _ in self.box.fetched], [2])

    def test_a_mail_nobody_can_read_holds_up_none_behind_it(self):
        thread = self.sent()
        self.both()
        own = {"In-Reply-To": self.mail_id(thread, "Alice")}
        self.box.arrive("alice@example.org", "Re: All", "lost", {**own, "Content-Type": "text/plain; charset=x-nothing"})
        self.box.arrive("alice@example.org", "Re: All", "On it", own)
        with contextlib.redirect_stderr(io.StringIO()) as log:
            self.mail_runs()
        self.assertEqual(self.words(thread), ["On it"])
        self.assertIn("one mail in the inbox cannot be read and is left out: LookupError", log.getvalue())
        self.assertNotIn("alice", log.getvalue())

    def test_answers_the_hub_did_not_take_come_again_and_none_twice(self):
        thread = self.sent()
        self.both()
        for number in range(5):
            self.box.arrive("alice@example.org", "Re: All", f"Answer {number}", {"In-Reply-To": self.mail_id(thread, "Alice")})
        taken, post = [], mail.Hub.post

        def breaks(hub: mail.Hub, path: str, payload: dict) -> dict:
            if path.endswith("/replies"):
                taken.append(len(payload["replies"]))
                if len(taken) == 2:
                    raise ConnectionResetError
            return post(hub, path, payload)

        with unittest.mock.patch.object(mail.Hub, "post", breaks), self.assertRaises(ConnectionResetError):
            self.mail_runs()
        self.assertEqual(self.words(thread), ["Answer 0", "Answer 1", "Answer 2"])
        self.mail_runs()
        self.assertEqual(self.words(thread), [f"Answer {number}" for number in range(5)])
        self.assertEqual([uid for uid, _ in self.box.fetched], [1, 2, 3, 4, 5, 4, 5])

    def test_a_mail_that_comes_while_the_inbox_is_read_is_read_the_next_time(self):
        thread = self.sent()
        self.both()
        own = {"In-Reply-To": self.mail_id(thread, "Alice")}
        self.box.arrive("alice@example.org", "Re: All", "First", own)
        post = mail.Hub.post

        def meanwhile(hub: mail.Hub, path: str, payload: dict) -> dict:
            if path.endswith("/replies") and len(self.box.inbox) == 1:
                self.box.arrive("alice@example.org", "Re: All", "Second", own)
            return post(hub, path, payload)

        with unittest.mock.patch.object(mail.Hub, "post", meanwhile):
            self.mail_runs()
        self.mail_runs()
        self.assertEqual(self.words(thread), ["First", "Second"])

    def test_a_signed_mail_waits_while_the_server_is_away_and_goes_out_later(self):
        thread = self.sent()
        self.box.down = {"smtp"}
        self.mail_runs()
        self.assertEqual({record["status"] for record in self.httpd.hub.mails.listed()}, {"queued"})
        self.assertIn("Mail waits: the SMTP server did not answer", self.view()["ready"]["mail"])
        self.box.down = {"imap"}
        self.mail_runs()
        self.assertEqual(told(self.thread(thread))["Alice", "mail"], ["delivered", "sent"])
        self.assertIn("Mail waits: the IMAP server did not answer", self.view()["ready"]["mail"])
        self.box.down = set()
        self.mail_runs()
        self.assertEqual((self.view()["ready"]["mail"], len(self.box.sent)), ("", 2))

    def test_a_forged_mail_job_goes_nowhere(self):
        item = item_of(threads.fresh_id())
        self.httpd.hub.mails.add({"person": item["person"], "item": item, "proof": self.forged(item), "reference": threads.fresh_reference(), "status": "queued", "output": "", "created_ts": time.time()})
        self.mail_runs()
        self.assertEqual(self.box.sent, [])
        self.assertEqual([record["status"] for record in self.httpd.hub.mails.listed()], ["refused"])

    def test_without_a_password_nothing_is_sent_and_the_channel_says_why(self):
        self.mail_run("")
        self.assertIn("no password in the keyring", self.view()["ready"]["mail"])
        self.assertEqual(self.said("all", threads.fresh_id())[0], 400)


if __name__ == "__main__":
    unittest.main()
