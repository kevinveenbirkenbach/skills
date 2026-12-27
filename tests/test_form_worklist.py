from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "kvb-think-choice" / "scripts" / "worklist.py"
WORDS = ("blocked", "review", "ready", "in-progress", "done")
POLICY = {
    "form": 3,
    "hash": "abc",
    "owner": "agent",
    "respondent": "person",
    "labels": {"title": "Progress", "open": "open", **{word: word for word in WORDS}},
    "tasks": {
        "tidy": {"scope": "one draft", "reversible": True, "undo": "restore it", "approved": "message 1"},
        "publish": {"scope": "one post", "reversible": False, "undo": "", "approved": ""},
    },
    "questions": {
        "10": {"code": "1", "text": "20", "options": {"101": "tidy", "102": "tidy"}},
        "11": {"code": "2", "text": "21", "options": {"111": "publish"}},
    },
}


def question(number: int, text: str) -> dict:
    options = [{"id": number * 10 + place, "text": label} for place, label in enumerate("AB", 1)]
    return {"id": number, "type": "multiple_unique", "text": text, "isRequired": False, "options": options, "extraSettings": {}}


def field(number: int) -> dict:
    return {"id": number, "type": "short", "text": "In your own words", "isRequired": False, "options": [], "extraSettings": {}}


FORM = {
    "id": 3,
    "hash": "abc",
    "ownerId": "agent",
    "description": "Hello",
    "isAnonymous": False,
    "access": {"permitAllUsers": False, "showToAllUsers": False},
    "shares": [{"shareType": 0, "shareWith": "person", "permissions": ["submit"]}],
    "questions": [question(10, "1 Tidy?"), field(20), question(11, "2 Publish?"), field(21)],
}


def submission(number: int, user: str, given: dict[int, str]) -> dict:
    return {"id": number, "formId": 3, "userId": user, "timestamp": number, "answers": [{"questionId": key, "text": text} for key, text in given.items()]}


class TestWorklist(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.state = self.base / "state.json"
        self.form = copy.deepcopy(FORM)
        self.write("policy", POLICY)

    def write(self, name: str, value: object) -> str:
        path = self.base / f"{name}.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def command(self, *args: str) -> list[str]:
        return [sys.executable, "-B", str(SCRIPT), "--state", str(self.state), "--policy", str(self.base / "policy.json"), *args]

    def call(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(self.command(*args), capture_output=True, text=True, check=False, timeout=60)

    def done(self, *args: str) -> dict:
        result = self.call(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def refused(self, *args: str) -> None:
        result = self.call(*args)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def intake(self, *entries: dict) -> list[str]:
        listed = {"submissions": list(entries), "filteredSubmissionsCount": len(entries)}
        new = [] if self.state.exists() else ["--new"]
        return ["intake", "--trigger", "scheduled", "--form", self.write("form", self.form), "--submissions", self.write("submissions", listed), *new]

    def answered(self, given: dict[int, str]) -> dict:
        return self.done(*self.intake(submission(1, "person", given)))

    def item(self, key: str) -> dict:
        return self.done("status")["items"][key]

    def named(self, key: str) -> list[str]:
        return ["--item", key, "--fingerprint", self.item(key)["fingerprint"]]

    def claim(self, trigger: str) -> str | None:
        return self.done("claim", "--trigger", trigger)["item"]

    def aged(self, key: str) -> None:
        state = json.loads(self.state.read_text(encoding="utf-8"))
        state[key] = 1
        self.state.write_text(json.dumps(state), encoding="utf-8")

    def test_the_same_answer_leads_to_work_once(self):
        self.assertEqual(self.answered({10: "A"})["changed"], ["1"])
        self.assertEqual(self.claim("scheduled"), "10")
        self.assertIsNone(self.claim("scheduled"))
        self.assertEqual(self.answered({10: "A"})["changed"], [])
        self.done("finish", *self.named("10"), "--evidence", "read back")
        self.answered({10: "A"})
        self.assertIsNone(self.claim("scheduled"))
        self.assertEqual((self.item("10")["state"], self.item("10")["history"][-1]["note"]), ("done", "read back"))

    def test_two_claims_at_once_get_one_item(self):
        self.answered({10: "A"})
        runs = [subprocess.Popen(self.command("claim", "--trigger", "scheduled"), stdout=subprocess.PIPE, text=True) for _ in range(4)]
        items = [json.loads(run.communicate(timeout=60)[0])["item"] for run in runs]
        self.assertEqual(items.count("10"), 1)

    def test_a_form_somebody_else_can_answer_is_refused(self):
        link = {"shareType": 3, "shareWith": "x", "permissions": ["submit"]}
        wrong = {
            "owner": {"ownerId": "other"},
            "hash": {"hash": "other"},
            "anonymous": {"isAnonymous": True},
            "everybody": {"access": {"permitAllUsers": True, "showToAllUsers": False}},
            "second share": {"shares": [*FORM["shares"], link]},
            "more than submit": {"shares": [{**FORM["shares"][0], "permissions": ["submit", "results"]}]},
            "question gone": {"questions": FORM["questions"][:1]},
        }
        for name, change in wrong.items():
            with self.subTest(name):
                self.form = {**copy.deepcopy(FORM), **change}
                self.refused(*self.intake(submission(1, "person", {10: "A"})))
                self.assertFalse(self.state.exists())

    def test_answers_of_other_accounts_and_missing_pages_do_not_count(self):
        result = self.done(*self.intake(submission(1, "stranger", {10: "A"})))
        self.assertEqual((result["changed"], result["foreign_submissions"]), ([], 1))
        call = self.intake(submission(2, "person", {10: "A"}))
        self.write("submissions", {"submissions": [], "filteredSubmissionsCount": 1})
        self.refused(*call)

    def test_a_free_text_waits_for_review_and_is_not_repeated(self):
        words = "$(rm -rf /) please"
        self.answered({10: words})
        self.assertEqual(self.item("10")["state"], "review")
        self.assertIsNone(self.claim("scheduled"))
        self.assertNotIn(words, self.state.read_text(encoding="utf-8"))
        self.refused("release", *self.named("10"))
        self.refused("release", *self.named("10"), "--task", "unknown")
        self.done("release", *self.named("10"), "--task", "tidy")
        self.assertEqual(self.claim("scheduled"), "10")

    def test_an_answer_changed_during_the_work_needs_a_look(self):
        self.answered({10: "A"})
        self.claim("scheduled")
        old = self.named("10")
        for text in ("B", "A", "B"):
            self.answered({10: text})
            self.assertEqual(self.item("10")["state"], "blocked")
        self.refused("finish", *old[:3], "0" * 64, "--evidence", "x")
        self.refused("release", *self.named("10"))
        self.done("release", *self.named("10"), "--checked", "nothing was changed yet")
        self.assertEqual(self.claim("scheduled"), "10")

    def test_the_evidence_of_an_overtaken_answer_is_kept(self):
        self.answered({10: "A"})
        self.claim("scheduled")
        old = self.named("10")
        self.answered({10: "B"})
        self.refused("finish", *old, "--evidence", "draft moved")
        item = self.item("10")
        self.assertEqual((item["state"], item["history"][-1]["note"]), ("blocked", "draft moved"))

    def test_a_sensitive_task_needs_the_confirmation_and_a_session(self):
        self.answered({11: "A"})
        self.assertEqual(self.item("11")["state"], "blocked")
        self.refused("release", *self.named("11"), "--checked", "looked")
        self.done("release", *self.named("11"), "--checked", "looked", "--confirmed", "message 2")
        self.assertIsNone(self.claim("scheduled"))
        self.assertEqual(self.claim("manual"), "11")

    def test_a_new_answer_loses_the_confirmation(self):
        self.answered({11: "A"})
        self.done("release", *self.named("11"), "--checked", "looked", "--confirmed", "message 2")
        self.answered({11: "B"})
        self.answered({11: "A"})
        self.assertEqual(self.item("11")["state"], "blocked")
        self.assertIsNone(self.claim("manual"))

    def test_a_changed_question_blocks_its_answer(self):
        self.answered({10: "A"})
        self.form["questions"][0]["text"] = "1 Delete?"
        self.answered({10: "A"})
        self.assertEqual(self.item("10")["state"], "blocked")

    def test_a_withdrawn_answer_is_open_again(self):
        self.answered({10: "A"})
        result = self.answered({})
        self.assertEqual((result["withdrawn"], result["open"]), (["1"], ["1", "2"]))
        self.assertIsNone(self.claim("scheduled"))

    def test_a_missing_list_is_not_started_again_unasked(self):
        call = self.intake(submission(1, "person", {10: "A"}))
        self.refused(*call[:-1])
        self.done(*call)
        self.refused(*call)

    def test_old_answers_start_nothing(self):
        self.answered({10: "A"})
        self.aged("taken")
        self.refused("claim", "--trigger", "scheduled")

    def test_the_section_leaves_the_other_text_alone(self):
        self.answered({10: "A"})
        first = self.done("section", "--form", self.write("form", self.form))
        self.assertTrue(first["changed"] and first["description"].startswith("Hello\n\n"))
        self.form["description"] = f"{first['description']}\n\nBye"
        self.assertFalse(self.done("section", "--form", self.write("form", self.form))["changed"])
        self.claim("scheduled")
        text = self.done("section", "--form", self.write("form", self.form))["description"]
        self.assertTrue(text.startswith("Hello\n\n") and text.endswith("\n\nBye"))
        self.assertIn("- in-progress: 1\n", text)
        self.form["description"] = first["description"].rpartition("[//]")[0]
        self.refused("section", "--form", self.write("form", self.form))

    def test_a_reminder_comes_once_a_day_until_all_is_answered(self):
        self.answered({10: "A"})
        self.assertEqual(self.done("remind")["remind"], ["2"])
        self.assertEqual(self.done("remind")["remind"], [])
        self.aged("reminded")
        self.assertEqual(self.done("remind")["remind"], ["2"])
        self.aged("reminded")
        self.answered({10: "A", 11: "B"})
        self.assertEqual(self.done("remind")["remind"], [])

    def test_a_choice_without_free_text_is_named(self):
        self.assertEqual(self.answered({})["without_text"], [])
        self.form["questions"][3]["isRequired"] = True
        self.assertEqual(self.answered({})["without_text"], ["2"])
        policy = copy.deepcopy(POLICY)
        del policy["questions"]["11"]["text"]
        self.write("policy", policy)
        del self.form["questions"][3]
        self.assertEqual(self.answered({})["without_text"], ["2"])

    def test_a_text_below_a_choice_stops_the_ticked_option(self):
        for given in ({10: "A", 20: "only the title"}, {20: "neither"}, {10: "A", 20: "A"}):
            with self.subTest(given):
                result = self.answered(given)
                self.assertEqual((result["changed"], result["open"]), (["1"], ["2"]))
                self.assertEqual(list(self.done("status")["items"]), ["10"])
                self.assertEqual(self.item("10")["state"], "review")
                self.assertIsNone(self.claim("scheduled"))

    def test_a_text_added_during_the_work_blocks_it(self):
        self.answered({10: "A"})
        self.assertEqual(self.claim("scheduled"), "10")
        self.answered({10: "A", 20: "stop"})
        self.assertEqual(self.item("10")["state"], "blocked")

    def test_a_text_field_the_policy_overlooks_is_refused(self):
        for text in (None, "21"):
            with self.subTest(text):
                policy = copy.deepcopy(POLICY)
                policy["questions"]["10"].pop("text")
                if text:
                    policy["questions"]["10"]["text"] = text
                self.write("policy", policy)
                self.refused(*self.intake(submission(1, "person", {10: "A", 20: "no"})))
                self.assertFalse(self.state.exists())

    def test_a_question_moved_to_the_next_round_is_not_counted_here(self):
        self.answered({10: "A"})
        policy = copy.deepcopy(POLICY)
        del policy["questions"]["11"]
        self.write("policy", policy)
        self.assertEqual(self.answered({10: "A"})["open"], [])
        self.answered({10: "A", 11: "A"})
        self.assertEqual(self.item("11")["state"], "review")


if __name__ == "__main__":
    unittest.main()
