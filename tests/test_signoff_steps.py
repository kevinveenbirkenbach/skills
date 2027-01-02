from __future__ import annotations

import time
import unittest

from _signoff_case import HEIR, LEAVER, OTHER, SignOffCase, write_json


class TestStart(SignOffCase):
    def proposed(self, successor: str) -> str:
        return self.asked(self.done("propose", "--successor", successor))

    def stays(self, found: object, why: str) -> None:
        self.assertEqual(found.returncode, 1, found.stdout)
        self.assertIn(why, found.stderr)
        self.assertEqual(self.radio(), [])

    def missing(self, found: object) -> None:
        self.stays(found, f"missing: the operator's signed answer \"Sign off\" to \"Sign {LEAVER} off for good, with {HEIR} as successor?\"; run signoff.py propose")

    def unconfirmed(self, found: object, why: str) -> None:
        self.stays(found, f"the hub does not confirm the signed answer \"Sign off\": {why}")

    def test_without_the_operators_answer_nothing_starts_and_the_order_is_named(self):
        self.unconfirmed(self.started(self.proposed(HEIR)), "no operator message")
        self.missing(self.step("start", "--successor", HEIR, "--message", "0" * 16, "--answer", "Sign off"))

    def test_an_answer_for_another_successor_or_the_other_option_starts_nothing(self):
        self.missing(self.started(self.answered(self.proposed(OTHER), "Sign off")))
        self.missing(self.started(self.answered(self.proposed(HEIR), "Not now")))

    def test_an_answer_nobody_spent_or_a_rule_gave_is_no_order(self):
        card = self.answered(self.proposed(HEIR), "Sign off")
        message, _ = self.answer_of(card)
        self.unconfirmed(self.unspent(card), f"message {message} holds no waiver spent for {LEAVER}")
        ruled = self.proposed(HEIR)
        self.httpd.hub.decisions.decide(ruled, {"status": "decided", "choice": "Sign off"})
        self.unconfirmed(self.started(ruled), "no operator message")
        self.assertEqual(self.started(card).returncode, 0)

    def test_without_the_door_of_the_session_the_order_stands_and_no_second_card_is_asked_for(self):
        card = self.answered(self.proposed(HEIR), "Sign off")
        self.assertIsNotNone(self.own_proxy)
        message, answer = self.answer_of(card)
        found = self.step("start", "--successor", HEIR, "--message", message, "--answer", answer)
        self.stays(found, "the door of this session to the hub is out of reach: this shell runs in a sandbox or outside its session")
        self.assertIn("ask for no second card: run the same signoff.py start once more, from a shell of this session outside the sandbox", found.stderr)
        self.assertNotIn("propose", found.stderr)
        self.assertEqual(self.started(card).returncode, 0)

    def test_without_proc_the_refusal_says_linux_only_and_what_to_do_instead(self):
        message, answer = self.answer_of(self.answered(self.proposed(HEIR), "Sign off"))
        self.altered("no-proc")
        for step, more in (("propose", ()), ("start", ("--message", message, "--answer", answer))):
            with self.subTest(step=step):
                found = self.step(step, "--successor", HEIR, *more)
                self.stays(found, "a sign-off works on Linux only. Ask for no card: tell the operator that Tools cannot sign off on this machine")
                self.assertEqual((found.stdout, "once more" in found.stderr), ("", False))

    def test_the_first_message_is_one_security_call_with_both_names(self):
        self.begun()
        sent = self.radio()
        self.assertEqual([(row["class"], row["to"]) for row in sent], [("security", [])])
        self.assertEqual(sent[0]["text"], f"{LEAVER} signs off for good. {HEIR} takes over. Send nothing new to {LEAVER}.")

    def test_propose_asks_for_no_order_that_start_would_refuse(self):
        answer = ("--message", "0" * 16, "--answer", "x")
        for step, more in (("propose", ()), ("start", answer)):
            with self.subTest(step=step):
                self.assertIn("is not its own successor: name another one", self.refused(step, "--successor", f"{LEAVER} session", *more))
        self.begun()
        for step, more in (("propose", ()), ("start", answer)):
            with self.subTest(step=step, begun=True):
                self.assertIn("has begun already: run signoff.py check", self.refused(step, "--successor", HEIR, *more))


class TestStops(SignOffCase):
    def test_a_clicked_row_that_runs_stops_it_until_its_outcome(self):
        row = self.task(LEAVER, title="make deploy", status="queued")
        self.register({"operator/deploy": {**row, "cli": {"state": "running", "source": "hub"}}})
        self.begun()
        self.questions()
        self.done("hand", "row:operator/deploy", "--to", HEIR)
        self.confirmed()
        self.assertIn("a clicked row still runs: row:operator/deploy; wait for its outcome", self.refused("check"))
        self.register({"operator/deploy": row})
        self.done("check")

    def test_a_line_without_an_owner_stops_it_and_so_does_a_closed_one_that_is_still_there(self):
        self.register({"work/a": self.task(LEAVER)})
        self.begun()
        self.questions()
        self.assertIn("no new owner and not closed: task:work/a; run signoff.py hand", self.refused("check"))
        self.done("hand", "task:work/a", "--closed", "the work is done")
        self.assertIn("called closed, yet still there: task:work/a; end it at its source", self.refused("check"))
        self.register({"work/a": self.task(LEAVER, status="done")})
        self.done("check")

    def test_a_successor_who_has_not_confirmed_stops_it_and_nobody_confirms_for_another(self):
        self.register({"work/a": self.task(LEAVER)})
        self.begun()
        self.questions()
        self.done("hand", "task:work/a", "--to", f"{HEIR} session")
        self.assertIn(f"{HEIR} has not confirmed: task:work/a; {HEIR} runs signoff.py confirm --agent {LEAVER} in its own session", self.refused("check"))
        for stranger in (LEAVER, OTHER):
            with self.session(stranger):
                self.assertIn(f"nothing is handed to {stranger}", self.refused("confirm"))
        self.confirmed()
        self.done("check")
        self.done("hand", "task:work/a", "--to", OTHER)
        self.assertIn(f"{OTHER} has not confirmed", self.refused("check"))

    def test_a_question_without_a_written_answer_stops_it(self):
        self.begun()
        self.assertIn("not answered: loops, promises, orders, private; run signoff.py answer <question>", self.refused("check"))
        self.assertIn("is written out", self.refused("answer", "loops", "  "))
        self.questions()
        self.done("check")

    def test_a_source_nobody_can_read_stops_it(self):
        self.begun()
        self.questions()
        (self.council / "queue.json").write_text("{", encoding="utf-8")
        self.assertIn("nobody can say what is there: job:unknown; make it readable, or look by hand", self.refused("check"))
        self.done("hand", "job:unknown", "--to", HEIR)
        self.assertIn(f"{HEIR} has not confirmed: job:unknown", self.refused("check"))
        self.confirmed()
        self.done("check")

    def test_a_clone_git_cannot_read_goes_to_a_successor_like_any_other(self):
        place = self.clone("own")
        (place / ".git" / "lfs").mkdir()
        self.begun()
        self.questions()
        self.done("list", "--folder", str(place))
        self.assertIn(f"nobody can say what is there: clone:{place}", self.refused("check"))
        self.done("hand", f"clone:{place}", "--to", HEIR)
        self.confirmed()
        self.done("check")

    def test_what_a_successor_took_with_open_work_is_its_own_and_a_clean_clone_is_asked_about_again(self):
        open_work, clean = self.clone("open"), self.clone("clean")
        (open_work / "a.txt").write_text("b\n", encoding="utf-8")
        self.begun()
        self.questions()
        self.done("hand", f"clone:{open_work}", f"clone:{clean}", "--to", HEIR, "--folder", str(open_work), "--folder", str(clean))
        self.confirmed()
        (open_work / "more.txt").write_text("x\n", encoding="utf-8")
        self.done("check")
        (clean / "more.txt").write_text("x\n", encoding="utf-8")
        self.assertIn(f"{HEIR} has not confirmed: clone:{clean}", self.refused("check"))
        (clean / "more.txt").unlink()
        self.done("check")
        (clean / ".git" / "lfs").mkdir()
        self.assertIn(f"{HEIR} has not confirmed: clone:{clean}", self.refused("check"))

    def test_a_folder_named_while_it_is_handed_over_stays_on_the_list(self):
        place = self.clone("named")
        (place / "a.txt").write_text("b\n", encoding="utf-8")
        self.begun()
        self.questions()
        self.done("hand", f"clone:{place}", "--to", HEIR, "--folder", str(place))
        self.assertIn(f"{HEIR} has not confirmed: clone:{place}", self.refused("check"))

    def test_the_leaver_takes_nothing_and_only_lines_that_exist_are_handed(self):
        self.register({"work/a": self.task(LEAVER)})
        self.begun()
        self.assertIn("leaves and takes nothing", self.refused("hand", "task:work/a", "--to", LEAVER))
        self.assertIn("no such line now: task:work/x", self.refused("hand", "task:work/x", "--to", HEIR))

    def test_a_private_place_is_named_by_its_whole_path(self):
        self.begun()
        for answer in ("notes/repro", "the notes of ~200 files", "a / b", "~"):
            with self.subTest(answer=answer):
                self.assertIn("by its whole path", self.refused("answer", "private", answer))
        for answer in ("none", "/srv/x", "~/notes (the proof)", "the proof lies in `/srv/x`", "~someone/notes"):
            with self.subTest(answer=answer):
                self.done("answer", "private", answer)

    def other(self, name: str) -> object:
        """Returns:
            What confirm gives a successor whose runtime sets no variable and
            gives its session no name; it calls itself name.
        """
        with self.session(""):
            return self.step("confirm", "--session", "s-codex", "--as", name)

    def test_a_successor_of_another_runtime_confirms_under_the_name_of_its_office(self):
        self.register({"work/a": self.task(LEAVER)})
        self.begun()
        self.done("hand", "task:work/a", "--to", HEIR)
        self.assertIn("gives it no name: claim an office", self.other(HEIR).stderr)
        office = {"office": "line/codex", "session": "s-codex", "runtime": "other", "name": OTHER, "since": "2026-12-31T00:00:00+00:00", "work": "x"}
        for changes in ({"beat": time.time()}, {"beat": 0.0, "name": None}):
            write_json(self.council / "line" / "codex" / "claim.json", {**office, **changes})
            self.assertIn("gives it no name", self.other(HEIR).stderr)
        write_json(self.council / "line" / "codex" / "claim.json", {**office, "beat": time.time(), "name": None})
        self.assertEqual(self.other(HEIR).stdout, f"{HEIR} has 1 lines of {LEAVER}\n")


if __name__ == "__main__":
    unittest.main()
