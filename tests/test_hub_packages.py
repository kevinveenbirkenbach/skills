"""Exercise the packages of the cloud agents in the hub (requirement 464)."""

from __future__ import annotations

import json
import time
import unittest

from _package_case import ORDER, TEXTS, PackageCase, mark_of
from cloud_order_case import SECRET
from kvb_orchestrator import linebook, operatorwords, packages
from kvb_orchestrator.errors import ToolError

HELD = "notes/run.md line 2: assigned-secret"
KEY = {"title": "Which key do I take for the store?", "text": "I need a token."}


class TestList(PackageCase):
    def test_the_page_gets_the_report_the_newest_first_and_what_counts_as_no_package(self):
        self.assertEqual(self.page()["packages"], [])
        self.lay("core-perf", {}, at=100.0)
        self.lay("walle-tv", {}, version=3, private=True)
        self.refused = [{"name": "gui-look-20261225-1200.zip", "topic": "gui-look", "at": 5.0, "reason": "it is of the shape before the norm: package.json is missing", "old": True}, {"name": "../x", "reason": "no"}]
        self.write_shelf()
        page = self.page()
        self.assertEqual([row["topic"] for row in page["packages"]], ["walle-tv", "core-perf"])
        first = page["packages"][0]
        self.assertEqual({name: first[name] for name in ("version", "tests", "checks", "e2e", "private", "stands", "answers")}, {"version": 3, "tests": {"passed": 9, "failed": 2, "failed_before": 1, "skipped": 0}, "checks": {"static": "passed", "quality": "not run"}, "e2e": "line", "private": True, "stands": "", "answers": []})
        self.assertEqual([(row["name"], row["old"]) for row in page["refused"]], [("gui-look-20261225-1200.zip", True)])

    def test_the_texts_come_one_package_at_a_time_and_every_sign_nobody_sees_stands_as_its_code(self):
        self.lay("walle-tv", {"handover": "<b>Done</b>\x1b[2J \u202eevil\u200b", "questions": [{"title": "A\u202eB?", "text": "x\0"}], "patch": "+\u2066new\n"})
        status, texts = self.post("/api/packages/text", {"topic": "walle-tv"})
        self.assertEqual(status, 200, texts)
        self.assertEqual(texts["handover"], "<b>Done</b>‹U+001B›[2J ‹U+202E›evil‹U+200B›")
        self.assertEqual((texts["questions"], texts["patch"], texts["files"]), ([{"title": "A‹U+202E›B?", "text": "x‹U+0000›"}], "+‹U+2066›new\n", TEXTS["files"]))
        self.assertEqual(self.post("/api/packages/text", {"topic": "../walle-tv"})[0], 409)

    def test_a_row_of_another_form_is_left_out_and_a_field_of_another_form_is_empty(self):
        good = self.lay("walle-tv", {}, tests={"passed": "9"}, checks={"static": 5, "lenses": "a\nb"}, branch="../x", owner="A\u202eB")
        for topic, changes in (("Bad Topic", {}), ("no-state", {"state": "gone"}), ("no-mark", {"fingerprint": "x"}), ("no-version", {"version": "1"})):
            self.shelf[topic] = {**good, **changes}
        self.write_shelf()
        (row,) = self.page()["packages"]
        self.assertEqual((row["tests"], row["checks"], row["branch"], row["owner"]), (None, {}, "", ""))

    def test_a_held_package_shows_its_places_and_none_of_its_texts(self):
        self.lay("walle-tv", {}, held=[HELD])
        self.assertEqual(self.row("walle-tv")["held"], [HELD])
        self.assertEqual(self.post("/api/packages/text", {"topic": "walle-tv"})[0], 409)
        self.assertIn("a package the hub shows", self.answer("Blue.")["error"])


class TestStanding(PackageCase):
    def stand(self, caller: str, **changes: str) -> dict:
        return self.called("cloud_package", {"topic": "walle-tv", "stands": "reviewing", "fingerprint": mark_of("walle-tv", 1), **changes}, caller)

    def test_only_the_line_that_owns_the_topic_says_how_the_package_it_read_stands(self):
        self.lay("walle-tv", {})
        self.assertIn("belongs to Skills", self.stand("Store 2.0")["error"])
        self.assertIn("another fingerprint", self.stand("Skills", fingerprint="0" * 64)["error"])
        self.assertIn("needs a reason", self.stand("Skills", stands="declined")["error"])
        self.assertIn("stands is one of", self.stand("Skills", stands="merged")["error"])
        self.assertEqual(self.stand("Skills"), {"topic": "walle-tv", "version": 1, "stands": "reviewing"})
        self.assertEqual(self.stand("Skills", stands="joined"), {"topic": "walle-tv", "version": 1, "stands": "joined", "trailer": f"Package: walle-tv {mark_of('walle-tv', 1)[:12]}"})
        self.assertEqual({name: self.row("walle-tv")[name] for name in ("stands", "by")}, {"stands": "joined", "by": "Skills"})

    def test_a_newer_version_stands_nowhere_yet_and_the_commit_of_a_merge_beats_the_word_of_the_line(self):
        self.lay("walle-tv", {})
        self.stand("Skills", stands="declined", reason="It   repeats 440.")
        self.assertEqual(self.row("walle-tv")["reason"], "It repeats 440.")
        self.host_says({}, {mark_of("walle-tv", 1): "1" * 40})
        self.assertEqual((self.row("walle-tv")["stands"], self.row("walle-tv")["commit"]), ("merged", "1" * 40))
        self.lay("walle-tv", {}, version=2)
        self.assertEqual((self.row("walle-tv")["stands"], self.row("walle-tv")["reason"]), ("", ""))

    def test_an_unbound_session_speaks_for_no_line(self):
        self.lay("walle-tv", {})
        hub, stand = self.httpd.hub, {"topic": "walle-tv", "stands": "reviewing", "fingerprint": mark_of("walle-tv", 1)}
        for caller in (None, {"state": "unsigned", "agent": "Skills"}, {"state": "signed", "agent": ""}):
            with self.subTest(caller=caller):
                with self.assertRaisesRegex(ToolError, "bound to an agent name"):
                    hub.stand_package(stand, caller)
                with self.assertRaisesRegex(ToolError, "bound to an agent name"):
                    hub.answer_agent({"topic": "walle-tv", "question": TEXTS["questions"][0]["title"], "text": "Blue."}, caller)
        self.assertEqual((self.row("walle-tv")["stands"], self.row("walle-tv")["answers"]), ("", []))


class TestAnswers(PackageCase):
    def setUp(self):
        super().setUp()
        self.lay("walle-tv", {})

    def test_three_answers_go_out_by_themselves_and_the_fourth_waits_for_a_click_also_after_a_restart(self):
        self.assertEqual([self.answer(f"Blue {number}.") for number in range(3)], [{"status": "queued", "left": left} for left in (2, 1, 0)])
        del self.httpd.hub.__dict__["lines"]
        self.assertEqual(self.answer("Red."), {"status": "card", "left": 0})
        self.assertEqual(len(self.row("walle-tv")["answers"]), 3)
        (card,) = self.cards()
        for part in ("Skills gave cloud agent walle-tv 3 answers", TEXTS["questions"][0]["title"], "Red."):
            self.assertIn(part, card["title"])
        self.click(card, "Send it")
        last = self.row("walle-tv")["answers"][-1]
        self.assertEqual((last["text"], last["by"], last["state"]), ("Red.", "Skills", "waits"))

    def test_a_card_shows_every_word_its_click_sends(self):
        self.sets(general={"answers": 0})
        text = "word " * 799 + "last"
        self.answer(text)
        (card,) = self.cards()
        self.assertTrue(card["title"].endswith(text), card["title"][-80:])

    def test_the_settings_say_how_many_answers_need_no_click_and_the_page_names_the_level(self):
        self.sets(general={"answers": 2, "keep_days": 9}, repositories={"o/r": {"answers": 1}}, orders={"walle-tv": {"answers": 3, "calls": ["red"]}})
        self.assertEqual([self.answer(text) for text in ("Blue.", "Red.")], [{"status": "queued", "left": 0}, {"status": "card", "left": 0}])
        self.assertIn("gave cloud agent walle-tv 1 answers", self.cards()[0]["title"])
        page = self.page()
        self.assertEqual(page["packages"][0]["settings"], {"answers": {"value": 1, "level": "o/r"}, "calls": {"value": ["red"], "level": "order walle-tv"}, "keep_days": {"value": 9, "level": "general"}})
        self.assertEqual(page["free"], 2)

    def test_settings_nobody_can_read_leave_no_answer_without_a_click(self):
        self.sets(general={"answers": 9})
        self.assertEqual((self.row("walle-tv")["settings"], self.answer("Blue.")), ({}, {"status": "card", "left": 0}))

    def test_a_fourth_answer_the_operator_does_not_want_goes_nowhere(self):
        for number in range(4):
            self.answer(f"Blue {number}.")
        self.click(self.cards()[0], "Do not send it")
        self.assertEqual(len(self.row("walle-tv")["answers"]), 3)

    def test_an_answer_from_another_line_to_no_question_or_with_a_secret_is_refused(self):
        for why, changes, text in (("belongs to Skills", {"caller": "Store 2.0"}, "Blue."), ("word by word", {"question": "Which?"}, "Blue."), ("holds a secret", {}, f"postgres://me:{SECRET}@db/x"), ("at most 4000", {}, "x" * 4001), ("at most 4000", {}, " "), ("a package the hub shows", {"topic": "gui-look"}, "Blue.")):
            with self.subTest(why):
                self.assertIn(why, self.answer(text, **changes)["error"])
        self.assertEqual(self.row("walle-tv")["answers"], [])

    def test_one_click_stops_every_answer_and_one_lets_them_go_on(self):
        self.answer("Blue.")
        self.assertEqual(self.post("/api/packages/answers", {"stopped": True}), (200, {"stopped": True}))
        self.assertIn("stopped the answers", self.answer("Red.")["error"])
        self.assertTrue(json.loads((self.httpd.hub.own_state / linebook.LINES_FILE).read_text(encoding="utf-8"))["stopped"])
        self.assertEqual(self.post("/api/packages/answers", {"stopped": "no"})[0], 400)
        self.assertEqual(self.post("/api/packages/answers", {"stopped": False})[0], 400)
        self.assertTrue(self.page()["stopped"])
        proof = self.signer.proof(self.post("/api/packages/answers/sign", {"stopped": False})[1]["payload"], self.origin)
        self.assertEqual(self.post("/api/packages/answers", {"stopped": False, "proof": proof}), (200, {"stopped": False}))
        self.assertEqual(self.answer("Red."), {"status": "queued", "left": 1})

    def test_a_book_that_does_not_read_sends_nothing_and_says_so(self):
        (self.httpd.hub.own_state / linebook.LINES_FILE).write_text("{", encoding="utf-8")
        self.assertIn("does not read", self.answer("Blue.")["error"])

    def test_the_page_says_what_became_of_each_answer(self):
        self.answer("Blue.")
        (kept,) = json.loads((self.httpd.hub.own_state / linebook.LINES_FILE).read_text(encoding="utf-8"))["answers"]
        self.host_says({kept["id"]: {"state": "sent", "reason": "", "at": 7.0}}, {})
        self.assertEqual({name: self.row("walle-tv")["answers"][0][name] for name in ("state", "by", "text", "at")}, {"state": "sent", "by": "Skills", "text": "Blue.", "at": 7.0})


class TestCards(PackageCase):
    def test_a_question_for_a_key_is_a_card_the_line_cannot_answer_and_the_operators_word_goes_to_the_agent(self):
        self.lay("walle-tv", {"questions": [KEY, *TEXTS["questions"]]})
        self.assertIn("asks for a key or an access", self.answer("Take mine.", question=KEY["title"])["error"])
        (card,) = self.cards()
        self.assertEqual((card["title"], card["agent"]), (f"{KEY['title']}\n\n{KEY['text']}", "cloud/walle-tv"))
        self.click(card, "No: use the stand-in")
        (answer,) = self.row("walle-tv")["answers"]
        self.assertEqual((answer["by"], answer["question"]), ("Operator", KEY["title"]))
        self.assertTrue(answer["text"].endswith(": No: use the stand-in"), answer["text"])
        self.lay("walle-tv", {"questions": [KEY]}, version=2)
        self.assertEqual(self.cards(), [])

    def test_a_card_for_the_operator_shows_the_whole_question_and_other_words_are_another_card(self):
        self.lay("walle-tv", {"questions": [{**KEY, "text": f"{KEY['text']} {'word ' * 900}last"}]})
        (card,) = self.cards()
        self.assertTrue(card["title"].endswith("last"), card["title"][-80:])
        self.click(card, "Yes")
        self.lay("walle-tv", {"questions": [{**KEY, "text": f"{KEY['text']} Quite another request."}]}, version=2)
        (other,) = self.cards()
        self.assertTrue(other["title"].endswith("Quite another request."))

    def test_a_request_at_the_end_of_a_long_heading_is_a_card_and_stands_on_it(self):
        self.lay("walle-tv", {"questions": [{"title": f"{'Blue or green, ' * 40}and may I have a token?", "text": ""}]})
        (card,) = self.cards()
        self.assertTrue(card["title"].endswith("may I have a token?"), card["title"][-80:])

    def test_a_card_whose_question_is_gone_from_the_newest_version_goes_too(self):
        self.lay("walle-tv", {"questions": [KEY]})
        self.assertEqual(len(self.cards()), 1)
        self.lay("walle-tv", {}, version=2)
        self.assertEqual(self.cards(), [])

    def test_a_held_package_asks_for_a_new_credential_and_the_answer_lifts_the_hold_of_that_package_alone(self):
        self.lay("walle-tv", {}, held=[HELD])
        self.lay("core-perf", {}, held=[HELD])
        cards = {card["agent"]: card for card in self.cards()}
        self.assertEqual(len(cards), 2)
        self.assertIn(HELD, cards["cloud/walle-tv"]["title"])
        self.click(cards["cloud/walle-tv"], "New credential made")
        self.click(cards["cloud/core-perf"], "No: wait for me")
        book = json.loads((self.httpd.hub.own_state / linebook.LINES_FILE).read_text(encoding="utf-8"))
        self.assertEqual(list(book["released"]), [mark_of("walle-tv", 1)])

    def test_what_a_question_asks_for_is_seen_by_its_words(self):
        for text, what in (
            ("Which port?", ""), ("Is the right side blue?", ""), ("May I use a tokenizer?", ""), ("Do I need write rights there?", "a right"), ("May I push to another repository?", "another repository"),
            ("The task says A; shall I change the goal?", "another goal"), ("Does the operator want it?", "the word of the operator"), ("I need an API key", "a key or an access"), ("May I delete the old page?", "the word of the operator"),
        ):
            with self.subTest(text):
                self.assertEqual(operatorwords.asks_for(text), what)

    def test_a_question_in_german_and_one_for_something_nobody_can_undo_ask_for_the_operator_too(self):
        for text, what in (
            ("Ich brauche ein Passwort f\u00fcr den Testserver", "a key or an access"), ("Welchen Schl\u00fcssel nehme ich?", "a key or an access"), ("Welchen Schluessel nehme ich?", "a key or an access"), ("Darf ich in ein anderes Repository pushen?", "another repository"),
            ("Bekomme ich Schreibrechte?", "a right"), ("Brauche ich Rechte im Server?", "a right"), ("Darf ich das Ziel des Auftrags \u00e4ndern?", "another goal"), ("Darf ich die Datenbank l\u00f6schen?", "the word of the operator"),
            ("Darf ich das Volume \u0065ntfernen?", "the word of the operator"), ("Darf ich es ver\u00f6ffentlichen?", "the word of the operator"), ("Steht die rechte Spalte richtig?", ""), ("Welche Farbe hat der Knopf?", ""),
            ("May I force-push to main?", "the word of the operator"), ("May I remove the production volume?", "the word of the operator"), ("Which PAT do I take?", "a key or an access"), ("May I use the certificate?", "a key or an access"),
            ("May I remove the unused helper?", ""), ("Shall I pat it dry?", ""), ("Shall I push the button to the left?", ""), ("Is the list \u006ceer?", ""),
            *((text, "the word of the operator") for text in (
                "May I push my commits to main?", "May I push straight to main?", "Darf ich a\u0075f main pushen?", "Darf ich direkt n\u0061ch main pushen?", "May I overwrite the database?", "May I truncate the users table?",
                "May I destroy the old volume?", "May I reset the branch hard?", "Darf ich die Datenbank leeren?", "Darf ich den Server abschalten?",
            )),
        ):
            with self.subTest(text):
                self.assertEqual(operatorwords.asks_for(text), what)

    def test_one_long_word_of_a_stranger_does_not_hold_up_the_hub(self):
        began = time.process_time()
        for word in ("daten", "passwort", "main", "push"):
            operatorwords.asks_for(word * 13000)
        self.assertLess(time.process_time() - began, 2)

    def test_the_order_of_a_package_names_its_answers(self):
        self.lay("walle-tv", {})
        self.answer("Blue.")
        self.lay("walle-tv", {}, version=1, order="b" * 16)
        self.assertEqual((self.row("walle-tv")["answers"], ORDER), ([], "a" * 16))
        self.assertEqual(packages.visible("a\r\nb\tc"), "a\nb\tc")


if __name__ == "__main__":
    unittest.main()
