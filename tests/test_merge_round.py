from __future__ import annotations

import contextlib
import io
import json
import os
import shlex
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from hub_support import REPO_ROOT
from kvb_orchestrator import asking, cardrules, multichoice
from stubs import stub

SCRIPTS = REPO_ROOT / "skills" / "kvb-git-pr-merge" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import merge_round

HEAD = "a" * 40
REPO = "kvb/skills"
WORDS = merge_round.WORDS["de"]


def ended(name: str, conclusion: str | None) -> dict:
    return {"__typename": "CheckRun", "name": name, "status": "COMPLETED" if conclusion else "IN_PROGRESS", "conclusion": conclusion, "detailsUrl": f"https://ci/{name}", "isRequired": True}


def check(name: str) -> dict:
    return ended(name, "SUCCESS")


def commits_of(rollup: str, *checks: dict) -> dict:
    """Args:
        rollup: GitHub's sum over every check, also those the gate does not read.
        checks: the checks on the head commit; none means no check ran.
    """
    return {"nodes": [{"commit": {"statusCheckRollup": {"state": rollup, "contexts": {"nodes": list(checks)}} if checks else None}}]}


def pull(**changed: object) -> dict:
    """Args:
        changed: fields that differ from a green draft at HEAD; every draft on
            a protected branch reads BLOCKED.
    """
    return {"author": {"login": "kevin"}, "state": "OPEN", "isDraft": True, "headRefOid": HEAD, "additions": 40, "deletions": 3, "changedFiles": 2, "mergeStateStatus": "BLOCKED",
            "baseRef": {"refUpdateRule": None}, "baseRefName": "main", "baseRepository": {"defaultBranchRef": {"name": "main"}}, "threadTotal": {"totalCount": 0},
            "commentTotal": {"totalCount": 0}, "reviewTotal": {"totalCount": 0}, "commits": commits_of("SUCCESS", check("lint"), check("unit")), "reviewThreads": {"nodes": []}, "comments": {"nodes": []}, "reviews": {"nodes": []}, **changed}


def opened(**changed: object) -> dict:
    return pull(**{"isDraft": False, "mergeStateStatus": "CLEAN", **changed})


def comment(author: str) -> dict:
    return {"nodes": [{"author": {"login": author}, "url": "https://gh/c", "body": "please fix", "createdAt": "2026-12-22T10:00:00Z"}]}


class RoundCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.calls = self.base / "calls.jsonl"
        self.installed = self.base / "installed" / "merge_round.py"
        self.installed.parent.mkdir()
        self.installed.touch()
        stub("cloud/pulls.py", self.base / "bin" / "gh")
        for name, value in (("STEP", 0), ("SETTLE", 0), ("INSTALLED", self.installed)):
            patched = unittest.mock.patch.object(merge_round, name, value)
            patched.start()
            self.addCleanup(patched.stop)

    def run_round(self, argv: list[str], pulls: dict, refuses: dict | None = None) -> tuple[int, str, str]:
        file = self.base / "pulls.json"
        file.write_text(json.dumps(pulls), encoding="utf-8")
        env = {"PATH": f"{self.base / 'bin'}:{os.environ['PATH']}", "FAKE_GH_PULLS": str(file), "FAKE_GH_CALLS": str(self.calls), "FAKE_GH_REFUSES": json.dumps(refuses or {})}
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = merge_round.main(argv)
        return code, out.getvalue(), err.getvalue()

    def did(self) -> list[list[str]]:
        calls = [json.loads(line) for line in self.calls.read_text(encoding="utf-8").splitlines()] if self.calls.exists() else []
        return [call for call in calls if call[0] != "read"]


class TestCard(RoundCase):
    def card(self, pulls: dict, entries: list[dict] | None = None, *extra: str) -> tuple[int, str, str]:
        file = self.base / "entries.json"
        file.write_text(json.dumps(entries if entries is not None else [self.entry(int(number)) for number in pulls]), encoding="utf-8")
        return self.run_round(["card", str(file), *extra], pulls)

    def entry(self, number: int, **changed: object) -> dict:
        return {"pull": f"{REPO}#{number}", "brings": f"Benefit {number}", "audit": "Two readers, nothing open", "risk": "low", **changed}

    def test_a_green_draft_is_a_tick_the_hub_takes_and_its_row_merges_the_head_the_gate_saw(self):
        code, out, err = self.card({"7": [pull()]}, None, "--side", "robot")
        self.assertEqual((code, err), (0, ""))
        said = json.loads(out)
        question, options = asking.choice_of(said, True)
        multichoice.distinct_rows(options, multichoice.multi_of(said))
        self.assertEqual(multichoice.recommended_of(said["recommended"], options, True), "skills #7: Benefit 7")
        self.assertEqual(question, WORDS["question"])
        self.assertEqual(cardrules.faults(question, options), [])
        self.assertEqual(options[0]["description"], f"Two readers, nothing open · 2 {WORDS['passed']} · 2 {WORDS['files']}, +40 −3 · {WORDS['risk']} {WORDS['low']}")
        argv = ["python3", str(self.installed), "merge", f"https://github.com/{REPO}/pull/7", "--head", HEAD, "--base", "main", "--side", "robot"]
        self.assertEqual(shlex.split(options[0]["row"]["command"]), argv)

    def test_a_pull_request_that_may_not_merge_stands_in_the_question_with_its_reason_and_is_no_tick(self):
        cases = {
            "red": pull(commits=commits_of("FAILURE", ended("lint", "FAILURE"))),
            "running": pull(commits=commits_of("PENDING", ended("lint", None))),
            "conflict": pull(mergeStateStatus="DIRTY"),
            "talk": pull(comments=comment("alice")),
            "gone": pull(mergeStateStatus="UNKNOWN") | {"state": "CLOSED"},
            "blocked": opened(mergeStateStatus="BLOCKED"),
            "full": pull(threadTotal={"totalCount": 101}),
        }
        for reason, red in cases.items():
            with self.subTest(reason=reason):
                self.calls.unlink(missing_ok=True)
                code, out, _ = self.card({"7": [pull()], "8": [red]})
                self.assertEqual(code, 0)
                said = json.loads(out)
                self.assertEqual([option["label"] for option in said["options"]], ["skills #7: Benefit 7"])
                self.assertEqual(said["question"].splitlines(), [*WORDS["question"].splitlines(), f"{WORDS['open']} skills #8: {WORDS[reason]}"])

    def test_talk_the_gate_could_not_read_holds_the_pull_request_and_a_hundred_does_not(self):
        for name in ("threadTotal", "commentTotal", "reviewTotal"):
            with self.subTest(name=name):
                self.assertEqual(self.card({"7": [pull(**{name: {"totalCount": 101}})]})[:2], (1, ""))
                self.assertEqual(self.card({"7": [pull(**{name: {"totalCount": 100}})]})[0], 0)

    def test_a_base_that_is_not_the_default_stands_first_on_the_tick_and_in_its_row(self):
        code, out, _ = self.card({"7": [pull(baseRefName="attic/old")]})
        self.assertEqual(code, 0)
        option = json.loads(out)["options"][0]
        self.assertTrue(option["description"].startswith(f"{WORDS['into']} attic/old · Two readers"))
        self.assertEqual(shlex.split(option["row"]["command"])[-2:], ["--base", "attic/old"])

    def test_a_red_check_past_the_first_hundred_is_seen_through_the_sum_of_github(self):
        code, out, err = self.card({"7": [pull(commits=commits_of("FAILURE", check("lint"), check("unit")))]})
        self.assertEqual((code, out), (1, ""))
        self.assertIn("check rollup failure", err)

    def test_a_high_risk_or_unchecked_pull_request_can_be_ticked_but_is_not_recommended(self):
        code, out, _ = self.card({"7": [pull()], "8": [pull()], "9": [pull(mergeStateStatus="CLEAN", commits=commits_of("SUCCESS"))]}, [self.entry(7), self.entry(8, risk="high"), self.entry(9)])
        self.assertEqual(code, 0)
        said = json.loads(out)
        self.assertEqual(len(said["options"]), 3)
        self.assertEqual(said["recommended"], "skills #7: Benefit 7")
        self.assertIn(WORDS["none"], said["options"][2]["description"])

    def test_a_state_github_is_still_working_out_is_asked_again(self):
        code, out, _ = self.card({"7": [pull(mergeStateStatus="UNKNOWN"), pull(mergeStateStatus="UNKNOWN"), pull()]})
        self.assertEqual((code, len(json.loads(out)["options"])), (0, 1))

    def test_a_round_without_a_ready_pull_request_prints_no_card(self):
        code, out, err = self.card({"7": [pull(mergeStateStatus="DIRTY")]})
        self.assertEqual((code, out), (1, ""))
        self.assertIn(f"{REPO}#7: merge dirty -", err)

    def test_a_round_the_card_cannot_hold_or_the_operator_could_not_judge_is_refused(self):
        many = {str(number): [pull()] for number in range(1, 14)}
        cases = {
            "split": (many, None),
            "names a pull request twice": ({"7": [pull()]}, [self.entry(7), self.entry(7)]),
            "audit is one line": ({"7": [pull()]}, [self.entry(7, audit=" ")]),
            "brings is one line": ({"7": [pull()]}, [self.entry(7, brings="one\ntwo")]),
            "risk is one of": ({"7": [pull()]}, [self.entry(7, risk="none")]),
            "names no pull request": ({"7": [pull()]}, [self.entry(7, pull="skills 7")]),
            "Could not resolve": ({"7": [pull()]}, [self.entry(8)]),
            "holds no list": ({"7": [pull()]}, []),
        }
        for message, (pulls, entries) in cases.items():
            with self.subTest(message=message):
                code, out, err = self.card(pulls, entries)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(message, err)

    def test_no_card_names_a_script_that_is_not_installed(self):
        self.installed.unlink()
        code, out, err = self.card({"7": [pull()]})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("is not installed", err)


READY = ["ready", "7", "--repo", REPO]
MERGE = ["merge", "7", "--repo", REPO, "--merge", "--match-head-commit", HEAD]
UNDO = [*READY, "--undo"]


class TestMerge(RoundCase):
    def merge(self, turns: list[dict], refuses: dict | None = None) -> tuple[int, str]:
        return self.merge_within("60", turns, refuses)

    def merge_within(self, wait: str, turns: list[dict], refuses: dict | None) -> tuple[int, str]:
        code, _, err = self.run_round(["merge", f"https://github.com/{REPO}/pull/7", "--head", HEAD, "--base", "main", "--wait", wait], {"7": turns}, refuses)
        return code, err

    def test_a_green_draft_is_marked_ready_and_merged_at_the_signed_head(self):
        self.assertEqual(self.merge([pull(), opened()]), (0, ""))
        self.assertEqual(self.did(), [READY, MERGE])

    def test_a_draft_github_still_shows_after_ready_is_asked_again_and_never_merged_past_the_lock(self):
        with unittest.mock.patch.object(merge_round, "SETTLE", 60):
            self.assertEqual(self.merge([pull(), pull(), opened()]), (0, ""))
        self.assertEqual(self.did(), [READY, MERGE])

    def test_an_open_pull_request_merges_without_a_ready_call(self):
        self.assertEqual(self.merge([opened()]), (0, ""))
        self.assertEqual(self.did(), [MERGE])

    def test_a_head_that_moved_after_the_signature_changes_nothing(self):
        for turn in (pull(headRefOid="b" * 40), opened(headRefOid="b" * 40)):
            with self.subTest(draft=turn["isDraft"]):
                code, err = self.merge([turn])
                self.assertEqual((code, self.did()), (1, []))
                self.assertIn("the head is bbbbbbbbbbbb", err)

    def test_a_base_that_changed_after_the_signature_changes_nothing(self):
        for turns in ([pull(baseRefName="attic")], [opened(baseRefName="attic")]):
            with self.subTest(draft=turns[0]["isDraft"]):
                code, err = self.merge(turns)
                self.assertEqual((code, self.did()), (1, []))
                self.assertIn("it goes into attic, the card named main", err)
        self.calls.unlink()
        self.assertEqual(self.merge([pull(), opened(baseRefName="attic")])[0], 1)
        self.assertEqual(self.did(), [READY, UNDO])

    def test_a_check_github_registers_a_moment_after_ready_is_waited_for(self):
        running = opened(mergeStateStatus="BLOCKED", commits=commits_of("PENDING", ended("lint", None)))
        file, turns = self.base / "pulls.json", [pull(), running, opened(mergeStateStatus="UNSTABLE", commits=commits_of("FAILURE", ended("lint", "FAILURE")))]
        with unittest.mock.patch.object(merge_round.time, "sleep", lambda _: file.write_text(json.dumps({"7": turns}), encoding="utf-8")):
            self.assertEqual(self.merge([pull(), opened()])[0], 1)
        self.assertEqual(self.did(), [READY, UNDO])

    def test_a_merge_by_someone_else_at_another_commit_or_into_another_branch_is_said(self):
        for changed, words in (({"headRefOid": "b" * 40}, "the head is bbbbbbbbbbbb, the card named aaaaaaaaaaaa"), ({"baseRefName": "attic"}, "it goes into attic, the card named main")):
            for first in ([], [pull()]):
                with self.subTest(changed=changed, draft=bool(first)):
                    self.calls.unlink(missing_ok=True)
                    code, err = self.merge([*first, opened(**changed) | {"state": "MERGED"}])
                    self.assertEqual((code, self.did()), (1, [READY] if first else []))
                    self.assertIn(f"someone else merged it, {words}", err)

    def test_a_draft_the_gate_holds_stays_a_draft(self):
        code, err = self.merge([pull(commits=commits_of("FAILURE", ended("lint", "FAILURE")))])
        self.assertEqual((code, self.did()), (1, []))
        self.assertIn("check lint failure", err)

    def test_runs_that_start_with_ready_hold_no_draft_and_are_waited_for_afterwards(self):
        missing = merge_round.gate.NONE_RAN.format(HEAD[:12])
        for draft, read, wanted in ((True, ["merge blocked: it is a draft -", missing], []), (False, [missing], [missing])):
            with self.subTest(draft=draft):
                self.assertEqual(merge_round.blockers(pull(isDraft=draft), unittest.mock.Mock(return_value=read)), wanted)
        self.assertEqual(merge_round.kinds([missing]), ["running"])
        self.assertEqual(merge_round.kinds(["run 🧪 Test startup_failure https://ci/1"]), ["red"])

    def test_a_scan_nobody_judged_is_named_and_never_waited_for(self):
        item = "scan open nobody judged it -"
        self.assertEqual(merge_round.kinds([item]), ["scan"])
        tried = unittest.mock.Mock(return_value=[item])
        with unittest.mock.patch.object(merge_round, "attempt", tried), unittest.mock.patch.object(merge_round, "SETTLE", 5):
            self.assertEqual(merge_round.settled(REPO, 7, merge_round.argparse.Namespace(wait=5)), [item])
        self.assertEqual(tried.call_count, 1)

    def test_what_only_the_lock_blocks_is_merged_past_it_at_the_signed_head(self):
        with unittest.mock.patch.object(merge_round.gate, "every_item", return_value=[]):
            code, err = self.merge([opened(mergeStateStatus="BLOCKED")])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.did(), [["merge", "7", "--repo", REPO, "--merge", "--admin", "--match-head-commit", HEAD]])

    def test_checks_that_start_with_ready_are_waited_for(self):
        running = opened(mergeStateStatus="BLOCKED", commits=commits_of("PENDING", ended("lint", None)))
        self.assertEqual(self.merge([pull(), running, running, opened()]), (0, ""))
        self.assertEqual(self.did(), [READY, MERGE])

    def test_it_goes_back_to_a_draft_when_a_check_turns_red_or_runs_too_long(self):
        running = opened(mergeStateStatus="BLOCKED", commits=commits_of("PENDING", ended("lint", None)))
        red = opened(mergeStateStatus="UNSTABLE", commits=commits_of("FAILURE", ended("lint", "FAILURE")))
        for name, turns, wait in (("red", [pull(), running, red], "60"), ("slow", [pull(), running], "0")):
            with self.subTest(name=name):
                self.calls.unlink(missing_ok=True)
                self.assertEqual(self.merge_within(wait, turns, None)[0], 1)
                self.assertEqual(self.did(), [READY, UNDO])

    def test_it_goes_back_to_a_draft_when_github_does_not_answer_while_it_waits(self):
        lost = merge_round.gate.Unanswered("HTTP 502")
        with unittest.mock.patch.object(merge_round.gate, "every_item", side_effect=[[], lost]):
            code, err = self.merge([pull(), opened()])
        self.assertEqual((code, self.did()), (1, [READY, UNDO]))
        self.assertIn("HTTP 502", err)

    def test_one_question_without_an_answer_ends_no_wait_for_running_checks(self):
        lost, running = merge_round.gate.Unanswered("HTTP 502"), opened(mergeStateStatus="BLOCKED", commits=commits_of("PENDING", ended("lint", None)))
        answers = iter([running, lost, opened()])

        def fetch(*_: object) -> dict:
            found = next(answers)
            if found is lost:
                raise lost
            return found

        args = merge_round.argparse.Namespace(head=HEAD, base="main", wait=1200)
        with unittest.mock.patch.object(merge_round.gate, "fetch", fetch), unittest.mock.patch.object(merge_round, "held", lambda _repo, pull, _args: ["check lint pending -"] if pull is running else []), unittest.mock.patch.object(merge_round, "gh", lambda *_: []):
            self.assertEqual(merge_round.settled(REPO, 7, args), [])

    def test_a_merge_github_did_itself_after_ready_counts_as_merged(self):
        self.assertEqual(self.merge([pull(), opened(mergeStateStatus="CLEAN") | {"state": "MERGED"}]), (0, ""))
        self.assertEqual(self.did(), [READY])

    def test_a_base_that_moved_during_the_merge_is_tried_again(self):
        with unittest.mock.patch.object(merge_round, "SETTLE", 60):
            self.assertEqual(self.merge([opened()], {"merge": ["Base branch was modified"]}), (0, ""))
        self.assertEqual(self.did(), [MERGE, MERGE])

    def test_a_refusal_of_github_is_named_and_the_draft_restored(self):
        code, err = self.merge([pull(), opened()], {"merge": ["Merge commits are not allowed"]})
        self.assertEqual(code, 1)
        self.assertIn("Merge commits are not allowed", err)
        self.assertEqual(self.did(), [READY, MERGE, UNDO])

    def test_an_address_or_a_head_that_names_no_commit_is_refused(self):
        for url, head in ((f"https://github.com/{REPO}/issues/7", HEAD), (f"https://github.com/{REPO}/pull/7", "abc1234")):
            with self.subTest(url=url, head=head):
                code, _, err = self.run_round(["merge", url, "--head", head, "--base", "main"], {"7": [opened()]})
                self.assertEqual((code, self.did()), (2, []))
                self.assertIn("full commit", err)


if __name__ == "__main__":
    unittest.main()
