from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
import unittest.mock
from pathlib import Path

from test_merge_round import RoundCase, opened
from test_merge_routine import HEAD, NEXT, UNIT, RoutineCase, check

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-git-pr-merge" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import cloud_duty
import merge_gate
import routine_verdict

CLOUD, OPERATOR = "cloud-user", "kim"
TALK = '''
import json
MARK = "<!-- cloud-agent:status"
def status_of(comments, author):
    found = [node["body"] for node in comments if node["author"]["login"] == author and node["body"].startswith(MARK)]
    return json.loads(found[-1].splitlines()[1]) if found else None
'''


def named(name: str, result: str, note: str) -> dict:
    return {"name": name, "commit": HEAD, "result": result, "note": note}


def skill(name: str) -> dict:
    return named(name, "clean", "")


def comment(author: str, kind: str, data: dict) -> dict:
    return {"author": {"login": author}, "url": "https://gh/c", "body": f"<!-- cloud-agent:{kind}\n{json.dumps(data)}\n-->\nText for people", "createdAt": "2026-12-23T01:00:00Z"}


def status_by(author: str, *changed: dict) -> dict:
    """Args:
        author: who wrote it.
        changed: rows that take the place of a clean one.

    Returns:
        The status comment of an agent whose five skills ran clean else.
    """
    rows = {name: skill(name) for name in cloud_duty.SKILLS} | {row["name"]: row for row in changed}
    return comment(author, "status", {"skills": list(rows.values())})


def status(*changed: dict) -> dict:
    return status_by(CLOUD, *changed)


def without(name: str) -> dict:
    return comment(CLOUD, "status", {"skills": [skill(each) for each in cloud_duty.SKILLS if each != name]})


def pull_by(author: str, branch: str, *comments: dict) -> dict:
    return opened(author={"login": author}, headRefName=branch, comments={"nodes": list(comments)})


def pull(*comments: dict) -> dict:
    return pull_by(CLOUD, "cloud/fix-a", *comments)


class DutyCase(unittest.TestCase):
    base: Path

    def stand_ins(self, listed: str) -> None:
        """Puts the stand-ins of the two files other lanes write in place."""
        (self.base / "cloudtalk.py").write_text(TALK, encoding="utf-8")
        (self.base / "list.json").write_text(listed, encoding="utf-8")
        for name, file in (("TALK", "cloudtalk.py"), ("LISTED", "list.json")):
            patched = unittest.mock.patch.object(cloud_duty, name, self.base / file)
            patched.start()
            self.addCleanup(patched.stop)


GOOD_LIST = json.dumps({"v": 1, "operator": {"login": OPERATOR, "id": 1}, "cloud_login": CLOUD, "repositories": []})


class TestGate(RoundCase, DutyCase):
    def setUp(self):
        super().setUp()
        self.stand_ins(GOOD_LIST)

    def gate(self, held: dict, *extra: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = ["merge_gate.py", "gate", "o/r", "7", *extra]
        with unittest.mock.patch.multiple(merge_gate, fetch=lambda *_: held, every_item=lambda _repo, asked, sides: merge_gate.open_items(asked, sides)), unittest.mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = merge_gate.main()
        return code, out.getvalue(), err.getvalue()

    def test_five_clean_skills_for_the_last_commit_pass(self):
        self.assertEqual(self.gate(pull(status())), (0, "green: o/r#7\n", ""))

    def test_each_missing_or_empty_result_holds_the_merge_and_is_named(self):
        review = "kvb-code-review"
        cases = {
            "no status comment names the five skills": pull(),
            f"{review} not named for the last commit {HEAD[:12]}": pull(status({**skill(review), "commit": NEXT})),
            "kvb-check-legal not named for the last commit": pull(without("kvb-check-legal")),
            f"{review} is open without a note": pull(status(named(review, "open", " \u200b\n"))),
            f"{review} is not-needed without a note": pull(status(named(review, "not-needed", ""))),
            f"{review} has no known result": pull(status(named(review, "fine", "x"))),
            "the status comment is broken": pull(comment(CLOUD, "status", {"skills": "all"})),
        }
        for words, held in cases.items():
            with self.subTest(words=words):
                code, out, _ = self.gate(held)
                self.assertEqual((code, len(out.splitlines())), (1, 1))
                self.assertIn(f"duty {words}", out)

    def test_the_status_of_somebody_else_does_not_count(self):
        self.assertEqual(self.gate(pull(status_by("mallory")))[0], 1)

    def test_what_a_skill_left_open_is_shown_to_whoever_merges_on_one_line(self):
        held = pull(status(named("kvb-check-security", "open", "one old\nfinding\u202e stays"), named("kvb-check-legal", "not-needed", "text only")))
        notes = "duty kvb-check-security open: one old finding stays\nduty kvb-check-legal not-needed: text only\n"
        self.assertEqual(self.gate(held), (0, f"green: o/r#7\n{notes}", ""))
        self.assertEqual(self.gate(held, "--json"), (0, "[]\n", notes))

    def test_a_pull_request_from_before_the_duty_is_named_and_not_refused(self):
        for branch in ("cloud/fix-a", "claude/fix-a"):
            with self.subTest(branch=branch):
                self.assertEqual(self.gate(pull_by(OPERATOR, branch)), (0, f"green: o/r#7\n{cloud_duty.EARLIER}\n", ""))
        self.assertEqual(self.gate(pull_by(OPERATOR, "cloud/fix-a", comment(OPERATOR, "status", {"skills": []})))[0], 1)

    def test_a_pull_request_no_cloud_agent_wrote_owes_nothing(self):
        for held in (pull_by(OPERATOR, "feature/x"), pull_by("alice", "cloud/x")):
            with self.subTest(held=held["headRefName"]):
                self.assertEqual(self.gate(held), (0, "green: o/r#7\n", ""))

    def test_an_order_of_the_operator_is_no_open_comment_and_the_same_text_of_another_one_is(self):
        order = {"id": "m-1", "kind": "say"}
        self.assertEqual(self.gate(pull(status(), comment(OPERATOR, "message", order)))[0], 0)
        self.assertIn("comment mallory", self.gate(pull(status(), comment("mallory", "message", order)))[1])

    def test_without_a_readable_list_every_pull_request_is_held(self):
        for text in ("", "[]", '{"cloud_login": "x"}'):
            with self.subTest(text=text):
                cloud_duty.LISTED.write_text(text, encoding="utf-8")
                self.assertIn("does not name the cloud user", self.gate(pull(status()))[1])
                self.assertIn("does not name the cloud user", self.gate(pull_by(OPERATOR, "feature/x"))[1])

    def test_the_card_of_a_round_shows_the_note_and_names_the_missing_skills(self):
        entries = self.base / "entries.json"
        entries.write_text(json.dumps([{"pull": f"kvb/skills#{number}", "brings": "B", "audit": "A", "risk": "low"} for number in (7, 8)]), encoding="utf-8")
        code, out, _ = self.run_round(["card", str(entries)], {"7": [pull(status(named("kvb-check-security", "open", "one old finding")))], "8": [pull()]})
        said = json.loads(out)
        self.assertEqual((code, len(said["options"])), (0, 1))
        self.assertIn("one old finding", said["options"][0]["description"])
        self.assertIn("skills #8: Pflicht-Skills fehlen", said["question"])


class TestRoutine(RoutineCase, DutyCase):
    def setUp(self):
        super().setUp()
        self.stand_ins(GOOD_LIST)

    def cloud(self, *comments: dict) -> dict:
        return {"author": {"__typename": "User", "login": CLOUD}, "headRefName": "cloud/fix-a", "comments": {"nodes": list(comments)}}

    def test_a_proven_change_still_owes_the_five_skills(self):
        self.proven(**self.cloud())
        self.assertEqual(self.kind(), ("fix", "duty"))
        self.proven(**self.cloud(status()))
        self.assertEqual(self.kind(), ("proven", ""))

    def test_a_scan_nobody_judged_holds_a_green_pull_request(self):
        self.put(7, [check(12, UNIT)], **self.cloud(status()))
        with unittest.mock.patch.object(routine_verdict.scan_duty, "owed", return_value=["scan open x -"]):
            self.assertEqual(self.kind(), ("fix", "scan"))
        self.assertEqual(self.kind(), ("ready", ""))

    def test_the_tick_shows_what_a_skill_left_open(self):
        self.put(7, [check(12, UNIT)], **self.cloud(status(named("kvb-check-security", "open", "one old finding"))))
        facts = self.verdict()
        self.assertEqual((facts["kind"], facts["duty"]), ("ready", ["duty kvb-check-security open: one old finding"]))


if __name__ == "__main__":
    unittest.main()
