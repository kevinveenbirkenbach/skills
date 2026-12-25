from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GATE = REPO_ROOT / "skills" / "kvb-git-pr-merge" / "scripts" / "merge_gate.py"
spec = importlib.util.spec_from_file_location("merge_gate", GATE)
merge_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(merge_gate)
COMMIT = "0123456789abcdef"
FAKE_GH = f"""#!{sys.executable}
import os, sys
quiet = '{{"total_count": 0, "workflow_runs": []}}'
sys.stdout.write(open(os.environ["FAKE_PULL"], encoding="utf-8").read() if sys.argv[2] == "graphql" else quiet)
"""


def run(name: str, state: str = "COMPLETED", conclusion: str | None = "SUCCESS", required: bool = True) -> dict:
    return {"__typename": "CheckRun", "name": name, "status": state, "conclusion": conclusion, "detailsUrl": f"https://ci/{name}", "isRequired": required}


def post(author: str, at: str, body: str = "please fix", url: str = "https://gh/c") -> dict:
    return {"author": {"login": author}, "url": url, "body": body, "createdAt": at, "submittedAt": at}


def pull(contexts=(), threads=(), comments=(), reviews=()) -> dict:
    return {
        "author": {"login": "kevin"},
        "mergeStateStatus": "CLEAN",
        "headRefOid": COMMIT,
        "baseRef": {"refUpdateRule": {"requiredStatusCheckContexts": []}},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"nodes": list(contexts)}}}}]},
        "reviewThreads": {"nodes": list(threads)},
        "comments": {"nodes": list(comments)},
        "reviews": {"nodes": list(reviews)},
        "threadTotal": {"totalCount": len(threads)}, "commentTotal": {"totalCount": len(comments)}, "reviewTotal": {"totalCount": len(reviews)},
    }


def answered(query: str, value: object) -> object:
    """Returns:
        value without the fields the query does not name, as GitHub answers.
    """
    if isinstance(value, list):
        return [answered(query, item) for item in value]
    if isinstance(value, dict):
        return {name: answered(query, item) for name, item in value.items() if re.search(rf"\b{name}\b", query)}
    return value


def protected(contexts: list[dict], needed: tuple[str, ...]) -> dict:
    return dict(pull(contexts), baseRef={"refUpdateRule": {"requiredStatusCheckContexts": list(needed)}})


def merging(state: str, contexts: list[dict]) -> dict:
    return dict(pull(contexts), mergeStateStatus=state)


def thread(resolved: bool) -> dict:
    return {"isResolved": resolved, "comments": {"nodes": [{"author": {"login": "coderabbitai"}, "url": "https://gh/t1", "body": "Nit: rename\nmore"}]}}


class TestOpenItems(unittest.TestCase):
    def test_all_green_and_answered_is_empty(self):
        green = pull([run("lint"), run("review", conclusion="SKIPPED", required=False)], [thread(True)],
                     [post("coderabbitai", "2026-12-04T10:00:00Z"), post("kevin", "2026-12-04T11:00:00Z", "https://gh/c fixed in abc")])
        self.assertEqual(merge_gate.open_items(green, []), [])

    def test_a_red_or_pending_check_outside_the_required_set_is_named(self):
        for check, word in ((run("e2e", conclusion="FAILURE", required=False), "failure"), (run("e2e", "QUEUED", None, required=False), "queued")):
            with self.subTest(word=word):
                self.assertEqual(merge_gate.open_items(pull([run("lint"), check]), []), [f"check e2e {word} https://ci/e2e"])

    def test_a_pending_failed_or_skipped_required_check_is_named(self):
        for check, word in ((run("lint", "IN_PROGRESS", None), "in_progress"), (run("lint", conclusion="FAILURE"), "failure"), (run("lint", conclusion="SKIPPED"), "skipped")):
            with self.subTest(word=word):
                self.assertEqual(merge_gate.open_items(pull([check]), []), [f"check lint {word} https://ci/lint"])
        status = {"__typename": "StatusContext", "context": "ci/legacy", "state": "PENDING", "targetUrl": None, "isRequired": True}
        self.assertEqual(merge_gate.open_items(pull([status]), []), ["check ci/legacy pending -"])

    def test_a_required_check_that_has_not_reported_on_the_head_is_missing(self):
        needed = ("test-unit", "test-integration", "quality/check")
        early = protected([run("label", "IN_PROGRESS", None, required=False)], needed)
        self.assertEqual(merge_gate.open_items(early, []), ["check label in_progress https://ci/label", "check test-unit missing -", "check test-integration missing -", "check quality/check missing -"])
        done = protected([run(name) for name in needed], needed)
        self.assertEqual(merge_gate.open_items(done, []), [])
        running = protected([run("test-unit", "IN_PROGRESS", None, required=False), run("test-integration"), run("quality/check")], needed)
        self.assertEqual(merge_gate.open_items(running, []), ["check test-unit in_progress https://ci/test-unit"])

    def test_only_a_clean_merge_state_passes_also_on_an_unprotected_branch(self):
        for state in ("BLOCKED", "UNKNOWN", "UNSTABLE", "DIRTY", "BEHIND"):
            with self.subTest(state=state):
                self.assertEqual(merge_gate.open_items(merging(state, [run("lint")]), []), [f"merge {state.lower()} -"])
        for state in ("CLEAN", "HAS_HOOKS"):
            with self.subTest(state=state):
                self.assertEqual(merge_gate.open_items(merging(state, [run("lint")]), []), [])
        unprotected = dict(merging("UNSTABLE", [run("e2e", conclusion="FAILURE", required=False)]), baseRef={"refUpdateRule": None})
        self.assertEqual(merge_gate.open_items(unprotected, []), ["check e2e failure https://ci/e2e", "merge unstable -"])

    def test_an_unresolved_thread_is_named_with_its_link_and_first_line(self):
        self.assertEqual(merge_gate.open_items(pull(threads=[thread(False)]), []), ["thread coderabbitai https://gh/t1 Nit: rename"])

    def test_a_comment_or_review_without_a_later_answer_from_the_side_is_open_for_bots_and_people(self):
        for author in ("coderabbitai", "github-code-quality", "alice"):
            with self.subTest(author=author):
                late = pull(comments=[post("kevin", "2026-12-04T09:00:00Z", "first"), post(author, "2026-12-04T10:00:00Z")])
                self.assertEqual(merge_gate.open_items(late, []), [f"comment {author} https://gh/c please fix"])
                review = pull(reviews=[post(author, "2026-12-04T10:00:00Z", "Changes requested", "https://gh/r")])
                self.assertEqual(merge_gate.open_items(review, []), [f"review {author} https://gh/r Changes requested"])

    def test_an_agent_at_work_note_from_the_side_answers_no_review_body(self):
        review = post("coderabbitai", "2026-12-04T10:00:00Z", "Actionable comments posted: 0\nNitpick in x.py", "https://gh/r")
        noted = pull(comments=[post("kevin", "2026-12-04T11:00:00Z", "🤖 Agent at work: PKGMGR, session 81e1831c")], reviews=[review])
        self.assertEqual(merge_gate.open_items(noted, []), ["review coderabbitai https://gh/r Actionable comments posted: 0"])
        replied = pull(comments=[post("kevin", "2026-12-04T11:00:00Z", "> Nitpick in x.py\nfixed in abc")], reviews=[review])
        self.assertEqual(merge_gate.open_items(replied, []), [])

    def test_only_a_later_side_post_that_links_or_quotes_the_item_answers_it(self):
        item = post("coderabbitai", "2026-12-04T10:00:00Z", "Rename x\nUse a constant", "https://gh/pull/5#issuecomment-7")
        open_line = ["comment coderabbitai https://gh/pull/5#issuecomment-7 Rename x"]
        for body, expected in (("done, thanks", open_line), ("> Use the helper", open_line), ("fixed in abc for issuecomment-7", []),
                               ("see https://gh/pull/5#issuecomment-7", []), ("> Use a constant\nfixed in abc", [])):
            with self.subTest(body=body):
                self.assertEqual(merge_gate.open_items(pull(comments=[item, post("kevin", "2026-12-04T11:00:00Z", body)]), []), expected)
        earlier = pull(comments=[post("kevin", "2026-12-04T09:00:00Z", "> Use a constant"), item])
        self.assertEqual(merge_gate.open_items(earlier, []), open_line)

    def test_a_side_login_answers_and_an_empty_review_body_needs_no_answer(self):
        asked = pull(comments=[post("alice", "2026-12-04T10:00:00Z"), post("helper-bot", "2026-12-04T11:00:00Z", "https://gh/c done")], reviews=[post("bob", "2026-12-04T12:00:00Z", "")])
        self.assertEqual(len(merge_gate.open_items(asked, [])), 2)
        self.assertEqual(merge_gate.open_items(asked, ["helper-bot"]), [])


class TestScanDuty(unittest.TestCase):
    def owed(self, entry: object, repo: str, author: str, commit: dict) -> list[str]:
        held = {**pull(), "author": {"login": author}, "commits": {"nodes": [{"commit": {"tree": {"oid": "t1"}, **commit}}]}}
        with unittest.mock.patch.object(merge_gate.scan_duty, "stamp", side_effect={"t1": entry}.__getitem__):
            return [item.split(" ")[1] for item in merge_gate.scan_duty.owed(repo, held)]

    def test_a_scan_nobody_judged_and_a_confirmed_finding_hold_the_merge(self):
        ran = {"lenses": {"security": "v1"}}
        for entry, items in (
            ({**ran, "verdict": "clean", "scan": True}, ["open"]), ({**ran, "verdict": "blocked", "scan": False}, ["blocked"]),
            ({**ran, "verdict": "clean", "scan": False}, []), ({**ran, "verdict": "clean"}, []),
            ({"verdict": "clean", "lenses": {"security": None}}, ["open"]), ({"verdict": "clean"}, ["open"]),
            ({"verdict": "waived"}, []), ({"verdict": "waived", "scan": True}, ["open"]), (["no stamp"], ["unread"]), (None, ["open"]),
        ):
            with self.subTest(entry=entry):
                self.assertEqual(self.owed(entry, "KevinVeenBirkenbach/skills", "kevin", {}), items)
        self.assertEqual(self.owed({"verdict": "clean", "scan": True}, "o/r", "kevin", {}), [])

    def test_only_a_commit_github_signed_for_the_bot_needs_no_review_here(self):
        mail, signed = {"email": merge_gate.scan_duty.BOT_MAIL}, {"isValid": True, "wasSignedByGitHub": True}
        for author, commit, items in (
            ("dependabot", {"author": mail, "signature": signed}, []), ("kevin", {"author": mail, "signature": signed}, ["open"]),
            ("dependabot", {"author": mail, "signature": None}, ["open"]), ("dependabot", {"author": mail, "signature": {**signed, "wasSignedByGitHub": False}}, ["open"]),
            ("dependabot", {"author": mail, "signature": {**signed, "isValid": False}}, ["open"]), ("dependabot", {"author": {"email": "agent@example.org"}, "signature": signed}, ["open"]),
        ):
            with self.subTest(author=author, commit=commit):
                self.assertEqual(self.owed(None, "KevinVeenBirkenbach/skills", author, commit), items)

    def test_a_store_nobody_can_read_holds_the_merge(self):
        with unittest.mock.patch.object(merge_gate.scan_duty, "store", side_effect=OSError("gone")):
            self.assertEqual(len(merge_gate.scan_duty.owed(merge_gate.scan_duty.HOME, {**pull(), "commits": {"nodes": [{"commit": {"tree": {"oid": "t1"}}}]}})), 1)

    def test_the_stamp_is_looked_up_by_the_tree_github_names(self):
        with tempfile.TemporaryDirectory() as root, unittest.mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": root}):
            held = merge_gate.scan_duty.store()
            with held.opened() as connection:
                held.written(connection, "stamps", [("t1", {"verdict": "clean", "scan": True}, None)])
            self.assertEqual(merge_gate.scan_duty.stamp("t1"), {"verdict": "clean", "scan": True})
            self.assertIsNone(merge_gate.scan_duty.stamp("t2"))

    def test_the_gate_asks_github_for_all_that_tells_a_commit_of_the_bot(self):
        commit = {"tree": {"oid": "t1"}, "author": {"email": merge_gate.scan_duty.BOT_MAIL}, "signature": {"isValid": True, "wasSignedByGitHub": True}}
        told = answered(merge_gate.QUERY, {**pull(), "author": {"login": "dependabot"}, "commits": {"nodes": [{"commit": commit}]}})
        with unittest.mock.patch.object(merge_gate.scan_duty, "stamp", return_value=None):
            self.assertEqual(merge_gate.scan_duty.owed(merge_gate.scan_duty.HOME, told), [])

    def test_the_item_reaches_the_gate(self):
        with unittest.mock.patch.object(merge_gate.scan_duty, "owed", return_value=["scan open x -"]), unittest.mock.patch.object(merge_gate, "unended", return_value=[]):
            self.assertEqual(merge_gate.every_item("o/r", pull([run("lint")]), []), ["scan open x -"])


class TestCli(unittest.TestCase):
    def test_gate_exits_one_with_the_items_and_zero_when_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            gh = base / "gh"
            gh.write_text(FAKE_GH, encoding="utf-8")
            gh.chmod(0o755)
            answer = base / "pull.json"
            env = {"PATH": f"{base}:/usr/bin:/bin", "FAKE_PULL": str(answer)}
            answer.write_text(json.dumps({"data": {"repository": {"pullRequest": pull(threads=[thread(False)])}}}), encoding="utf-8")
            done = subprocess.run([sys.executable, str(GATE), "gate", "o/r", "5"], capture_output=True, text=True, env=env, check=False)
            self.assertEqual((done.returncode, done.stdout), (1, "thread coderabbitai https://gh/t1 Nit: rename\n"))
            answer.write_text(json.dumps({"data": {"repository": {"pullRequest": pull()}}}), encoding="utf-8")
            done = subprocess.run([sys.executable, str(GATE), "gate", "o/r", "5"], capture_output=True, text=True, env=env, check=False)
            self.assertEqual((done.returncode, done.stdout), (0, "green: o/r#5\n"))
            answer.write_text(json.dumps({"data": {"repository": {"pullRequest": None}}}), encoding="utf-8")
            done = subprocess.run([sys.executable, str(GATE), "gate", "o/r", "5"], capture_output=True, text=True, env=env, check=False)
            self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
