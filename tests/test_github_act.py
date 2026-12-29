from __future__ import annotations

import json
import os
import tempfile
import unittest.mock
from pathlib import Path

from _relayed_actions_support import (
    BUS,
    COMMENTS,
    HEAD,
    MOVED,
    REPO,
    TITLE,
    Confirmer,
    Gh,
    answering,
    answers,
    github_actions,
    item,
)
from hub_support import runner
from stubs import stub

mock = unittest.mock


class Moving(Gh):
    def __init__(self, answers: dict) -> None:
        super().__init__(answers)
        self.reads = 0

    def __call__(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        if argv == ["api", f"repos/{REPO}/pulls/301"]:
            self.reads += 1
            self.answers[f"GET repos/{REPO}/pulls/301"] = (0, {"state": "open", "head": {"sha": HEAD if self.reads == 1 else MOVED}, "base": {"ref": "main"}})
        return super().__call__(argv, stdin)


def runs(names: list[str], conclusion: str, status: str) -> list[dict]:
    return [{"name": name, "status": status, "conclusion": conclusion} for name in names]


def act(gh: Gh, items: list[dict], confirm: Confirmer) -> dict:
    return github_actions.act(items, gh, confirm, TITLE)


class TestAct(unittest.TestCase):
    def test_approve_hands_gh_exactly_one_review_with_the_cards_comments(self):
        gh, confirm = Gh(answers(HEAD, False)), Confirmer(False)
        result = act(gh, [item("approve", comments=COMMENTS)], confirm)
        self.assertEqual(result, {"output": f"approved {REPO}#301", "code": 0, "refused": False, "done": 1})
        self.assertEqual([call[0] for call in gh.writes()], [["api", "--method", "POST", f"repos/{REPO}/pulls/301/reviews", "--input", "-"]])
        self.assertEqual((len(gh.writes()[0][1]["comments"]), gh.writes()[0][1]["commit_id"]), (2, HEAD))
        self.assertEqual(confirm.texts, [])

    def test_a_head_that_moves_while_the_review_posts_is_reported_on_the_card(self):
        gh = Moving(answers(HEAD, False))
        result = act(gh, [item("approve")], Confirmer(True))
        self.assertEqual(result["code"], 0)
        self.assertIn(f"moved to {MOVED[:12]} while the review was posted: GitHub keeps the review on {HEAD[:12]}", result["output"])
        self.assertEqual(gh.writes()[0][1]["commit_id"], HEAD)

    def test_negative_control_without_the_re_read_a_moved_head_goes_unreported(self):
        with mock.patch.object(github_actions, "reviewed_note", return_value=""):
            self.assertEqual(act(Moving(answers(HEAD, False)), [item("approve")], Confirmer(True))["output"], f"approved {REPO}#301")

    def test_a_moved_head_refuses_approve_and_merge_and_sends_nothing(self):
        for action in ("approve", "request_changes", "merge"):
            with self.subTest(action=action):
                gh = Gh(answers(MOVED, False))
                result = act(gh, [item(action, body="x" if action == "request_changes" else "")], Confirmer(True))
                self.assertTrue(result["refused"], result)
                self.assertIn("head moved", result["output"])
                self.assertEqual(gh.writes(), [])

    def test_a_pr_that_goes_into_another_branch_now_is_neither_approved_nor_merged(self):
        for name in ("approve", "merge"):
            with self.subTest(action=name):
                gh = Gh(answers(HEAD, True))
                result = act(gh, [item(name, base="release/v1")], Confirmer(True))
                self.assertEqual((result["refused"], gh.writes()), (True, []))
                self.assertIn("goes into main now, the card showed release/v1", result["output"])

    def test_negative_control_without_the_head_check_a_moved_head_is_approved(self):
        gh = Gh(answers(MOVED, False))
        with mock.patch.object(github_actions, "head_problem", return_value=""):
            self.assertEqual(act(gh, [item("approve")], Confirmer(True))["code"], 0)
        self.assertEqual(len(gh.writes()), 1)

    def test_merge_is_refused_with_a_reason_while_a_check_is_red(self):
        gh = Gh(answers(HEAD, True))
        result = act(gh, [item("merge")], Confirmer(True))
        self.assertEqual((result["refused"], result["code"]), (True, None))
        self.assertIn("every check is green: lint failure", result["output"])
        self.assertEqual(gh.writes(), [])
        status = Gh({**answers(HEAD, False), f"GET repos/{REPO}/commits/{HEAD}/status": (0, {"state": "failure", "total_count": 1})})
        self.assertIn("status failure", act(status, [item("merge")], Confirmer(True))["output"])
        self.assertEqual(status.writes(), [])

    def test_pending_queued_and_conclusionless_checks_and_a_pending_status_refuse_a_merge(self):
        cases = {
            "in progress": [{"name": "e2e", "status": "in_progress", "conclusion": None}], "queued": [{"name": "e2e", "status": "queued", "conclusion": None}],
            "no conclusion": [{"name": "e2e", "status": "completed", "conclusion": None}], "stale": [{"name": "e2e", "status": "completed", "conclusion": "stale"}],
            "no object": ["e2e"],
        }
        for name, checks in cases.items():
            with self.subTest(name=name):
                gh = Gh({**answers(HEAD, False), f"GET repos/{REPO}/commits/{HEAD}/check-runs?per_page=100": (0, {"total_count": len(checks), "check_runs": checks})})
                result = act(gh, [item("merge")], Confirmer(True))
                self.assertTrue(result["refused"], result)
                self.assertEqual(gh.writes(), [])
        pending = Gh({**answers(HEAD, False), f"GET repos/{REPO}/commits/{HEAD}/status": (0, {"state": "pending", "total_count": 2})})
        self.assertIn("status pending", act(pending, [item("merge")], Confirmer(True))["output"])
        self.assertEqual(pending.writes(), [])
        quiet = Gh({**answers(HEAD, False), f"GET repos/{REPO}/commits/{HEAD}/status": (0, {"state": "pending", "total_count": 0})})
        self.assertEqual(act(quiet, [item("merge")], Confirmer(True))["code"], 0)

    def test_more_than_100_check_runs_are_read_page_by_page_and_a_red_one_on_page_two_refuses(self):
        endpoint = f"GET repos/{REPO}/commits/{HEAD}/check-runs?per_page=100"
        first = {"total_count": 150, "check_runs": runs([f"job-{n}" for n in range(100)], "success", "completed")}
        red = {"total_count": 150, "check_runs": [*runs([f"job-{n}" for n in range(100, 149)], "success", "completed"), *runs(["job-149"], "failure", "completed")]}
        gh = Gh({**answers(HEAD, False), endpoint: (0, [first, red])})
        result = act(gh, [item("merge")], Confirmer(True))
        self.assertIn("job-149 failure", result["output"])
        self.assertEqual(gh.writes(), [])
        self.assertIn(["api", "--paginate", endpoint.split(" ", 1)[1]], [call[0] for call in gh.calls])
        green = Gh({**answers(HEAD, False), endpoint: (0, [first, {**red, "check_runs": runs([f"job-{n}" for n in range(100, 150)], "neutral", "completed")}])})
        self.assertEqual(act(green, [item("merge")], Confirmer(True))["code"], 0)
        short = Gh({**answers(HEAD, False), endpoint: (0, [first])})
        self.assertIn("read 100 check runs", act(short, [item("merge")], Confirmer(True))["output"])
        self.assertEqual(short.writes(), [])
        broken = Gh({**answers(HEAD, False), endpoint: (0, {"total_count": 1, "check_runs": {"name": "lint"}})})
        self.assertTrue(act(broken, [item("merge")], Confirmer(True))["refused"])
        self.assertEqual(broken.writes(), [])

    def test_negative_control_reading_only_the_first_page_misses_the_red_run(self):
        endpoint = f"GET repos/{REPO}/commits/{HEAD}/check-runs?per_page=100"
        first = {"total_count": 150, "check_runs": runs([f"job-{n}" for n in range(100)], "success", "completed")}
        red = {"total_count": 150, "check_runs": [*runs([f"job-{n}" for n in range(100, 149)], "success", "completed"), *runs(["job-149"], "failure", "completed")]}
        gh = Gh({**answers(HEAD, False), endpoint: (0, [first, red])})
        with mock.patch.object(github_actions, "check_runs", lambda _gh, _repo, _sha: first["check_runs"]):
            self.assertEqual(act(gh, [item("merge")], Confirmer(True))["code"], 0)

    def test_negative_control_without_the_check_gate_a_red_pr_merges(self):
        gh = Gh(answers(HEAD, True))
        with mock.patch.object(github_actions, "red_checks", return_value=[]):
            self.assertEqual(act(gh, [item("merge")], Confirmer(True))["code"], 0)
        self.assertEqual(gh.writes()[0][1], {"sha": HEAD, "merge_method": "squash"})

    def test_a_green_merge_uses_the_repository_method_and_binds_the_head(self):
        gh = Gh(answers(HEAD, False))
        self.assertEqual(act(gh, [item("merge")], Confirmer(True)), {"output": f"merged {REPO}#301", "code": 0, "refused": False, "done": 1})
        self.assertEqual(gh.writes(), [(["api", "--method", "PUT", f"repos/{REPO}/pulls/301/merge", "--input", "-"], {"sha": HEAD, "merge_method": "squash"})])

    def test_a_failed_write_surfaces_its_error_once_and_is_never_retried(self):
        gh = Gh({**answers(HEAD, False), f"POST repos/{REPO}/issues/400/comments": (1, "gh: Resource not accessible by integration (HTTP 403)")})
        result = act(gh, [item("comment", "issue", 400, "x")], Confirmer(True))
        self.assertEqual(result, {"output": "failed: gh: Resource not accessible by integration (HTTP 403)", "code": 1, "refused": False, "done": 0})
        self.assertEqual(len(gh.calls), 1)
        labels = Gh({f"DELETE repos/{REPO}/issues/301/labels/a": (1, "gh: HTTP 502")})
        self.assertEqual(act(labels, [item("label_remove", labels=["a", "b"])], Confirmer(True))["code"], 1)
        self.assertEqual([call[0][3] for call in labels.calls], [f"repos/{REPO}/issues/301/labels/a"])

    def test_a_close_never_follows_a_failed_comment_of_the_same_batch(self):
        gh = Gh({**answers(HEAD, False), f"POST repos/{REPO}/issues/400/comments": (1, "gh: HTTP 502")})
        result = act(gh, [item("comment", "issue", 400, "closing: duplicate"), item("close", "issue", 400)], Confirmer(True))
        self.assertEqual((result["code"], result["done"]), (1, 0))
        self.assertEqual([call[0][2] for call in gh.writes()], ["POST"])
        ok = Gh(answers(HEAD, False))
        self.assertEqual(act(ok, [item("comment", "issue", 400, "closing"), item("close", "issue", 400)], Confirmer(True))["output"], f"commented on {REPO}#400; closed {REPO}#400")
        self.assertEqual([call[0][2] for call in ok.writes()], ["POST", "PATCH"])

    def test_a_closed_pr_or_an_unreadable_head_refuses(self):
        closed = Gh({**answers(HEAD, False), f"GET repos/{REPO}/pulls/301": (0, {"state": "closed", "head": {"sha": HEAD}})})
        self.assertIn("is closed", act(closed, [item("approve")], Confirmer(True))["output"])
        broken = Gh({f"GET repos/{REPO}/pulls/301": (1, "gh: HTTP 401")})
        result = act(broken, [item("approve")], Confirmer(True))
        self.assertTrue(result["refused"])
        self.assertIn("HTTP 401", result["output"])
        self.assertEqual(broken.writes(), [])

    def test_an_error_after_a_write_still_reports_the_write(self):
        gh = Gh(answers(HEAD, False))
        with mock.patch.object(github_actions, "plan", side_effect=[[(["api", "--method", "POST", f"repos/{REPO}/issues/400/comments", "--input", "-"], {"body": "x"})], TypeError("boom")]):
            broken = act(gh, [item("comment", "issue", 400, "x"), item("close", "issue", 400)], Confirmer(True))
        self.assertEqual((broken["code"], broken["done"]), (1, 1))
        self.assertIn(f"commented on {REPO}#400; failed on host", broken["output"])


class TestApproveMerge(unittest.TestCase):
    def batch(self) -> list[dict]:
        return [item("approve", comments=COMMENTS), item("merge")]

    def test_an_allowed_merge_follows_the_approve_in_order_with_one_confirmation(self):
        gh, confirm = Gh(answers(HEAD, False)), Confirmer(True)
        self.assertEqual(act(gh, self.batch(), confirm), {"output": f"approved {REPO}#301; merged {REPO}#301", "code": 0, "refused": False, "done": 2})
        self.assertEqual([(call[0][2], call[0][3]) for call in gh.writes()], [("POST", f"repos/{REPO}/pulls/301/reviews"), ("PUT", f"repos/{REPO}/pulls/301/merge")])
        self.assertEqual(len(gh.writes()[0][1]["comments"]), 2)
        self.assertEqual(len(confirm.texts), 1)
        self.assertIn(f"Merge {REPO}#301 at {HEAD[:12]}", confirm.texts[0])
        self.assertNotIn("Approve", confirm.texts[0])

    def test_a_denied_or_red_merge_leaves_the_approve_done(self):
        for name, gh, confirm, why in (("denied", Gh(answers(HEAD, False)), Confirmer(False), "refused on host: denied"), ("red", Gh(answers(HEAD, True)), Confirmer(True), "every check is green: lint failure")):
            with self.subTest(case=name):
                result = act(gh, self.batch(), confirm)
                self.assertEqual((result["refused"], result["code"], result["done"]), (True, None, 1), result)
                self.assertTrue(result["output"].startswith(f"approved {REPO}#301; "), result)
                self.assertIn(why, result["output"])
                self.assertEqual([call[0][3] for call in gh.writes()], [f"repos/{REPO}/pulls/301/reviews"])
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        log = Path(holder.name) / runner.AUDIT
        github_actions.audit(log, "a" * 16, self.batch(), act(Gh(answers(HEAD, False)), self.batch(), Confirmer(False)))
        self.assertEqual([json.loads(line)["outcome"] for line in log.read_text(encoding="utf-8").splitlines()], ["done", "refused"])

    def test_a_moved_head_or_a_failed_approve_sends_no_merge_and_asks_no_confirmation(self):
        moved, confirm = Gh(answers(MOVED, False)), Confirmer(True)
        result = act(moved, self.batch(), confirm)
        self.assertEqual((result["refused"], result["done"], moved.writes(), confirm.texts), (True, 0, [], []))
        self.assertIn("head moved", result["output"])
        failed, confirm = Gh({**answers(HEAD, False), f"POST repos/{REPO}/pulls/301/reviews": (1, "gh: HTTP 502")}), Confirmer(True)
        result = act(failed, self.batch(), confirm)
        self.assertEqual((result["code"], result["done"], confirm.texts), (1, 0, []))
        self.assertEqual([call[0][2] for call in failed.writes()], ["POST"])

    def test_negative_control_without_the_split_a_denied_merge_drops_the_approve(self):
        gh = Gh(answers(HEAD, False))
        with mock.patch.object(github_actions, "APPROVE_MERGE", []):
            result = act(gh, self.batch(), Confirmer(False))
        self.assertEqual((result["done"], gh.writes()), (0, []))


class TestHostConfirmation(unittest.TestCase):
    def test_merge_close_and_request_changes_wait_for_allow_on_the_host(self):
        for batch in ([item("merge")], [item("close", "issue", 400)], [item("request_changes", body="split")], [item("comment", "issue", 400, "dup"), item("close", "issue", 400)]):
            with self.subTest(actions=[one["action"] for one in batch]):
                denied, gh = Confirmer(False), Gh(answers(HEAD, False))
                result = act(gh, batch, denied)
                self.assertEqual((result["refused"], result["code"]), (True, None))
                self.assertIn("refused on host", result["output"])
                self.assertEqual(gh.calls, [])
                destructive = next(one for one in batch if one["action"] in github_actions.DESTRUCTIVE)
                self.assertIn(f"{github_actions.WORDS[destructive['action']]} {REPO}#{destructive['number']}", denied.texts[0])
                self.assertIn(TITLE, denied.texts[0])
                allowed, gh = Confirmer(True), Gh(answers(HEAD, False))
                self.assertEqual(act(gh, batch, allowed)["code"], 0)
                self.assertEqual(len(allowed.texts), 1)
        self.assertIn(f"at {HEAD[:12]}", github_actions.confirm_text([item("merge")], TITLE))

    def test_comment_label_and_approve_run_on_the_signature_alone(self):
        for batch in ([item("comment", "issue", 400, "x")], [item("label_add", labels=["bug"])], [item("approve")], [item("reopen", "issue", 400)]):
            with self.subTest(action=batch[0]["action"]):
                denied = Confirmer(False)
                self.assertEqual(act(Gh(answers(HEAD, False)), batch, denied)["code"], 0)
                self.assertEqual(denied.texts, [])

    def test_negative_control_without_the_host_confirmation_a_denied_close_is_sent(self):
        gh = Gh(answers(HEAD, False))
        with mock.patch.object(github_actions, "DESTRUCTIVE", ()):
            self.assertEqual(act(gh, [item("close", "issue", 400)], Confirmer(False))["code"], 0)
        self.assertEqual(len(gh.writes()), 1)

    def test_the_notification_escapes_markup_and_hidden_characters_of_the_title(self):
        text = github_actions.confirm_text([item("close", "issue", 400)], f"<b>evil</b>{chr(0x202E)} & co")
        self.assertIn("&lt;b&gt;evil&lt;/b&gt;? &amp; co", text)

    def script(self, name: str) -> tuple[Path, Path]:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        installed = stub(name, Path(holder.name) / "notify-send")
        return installed, Path(holder.name) / "notified.txt"

    def notify(self, answer: str) -> tuple[Path, Path]:
        installed, notified = self.script("hub/github/notify-send.sh")
        answering(installed, answer)
        return installed, notified

    def test_notify_send_allow_deny_and_silence(self):
        with mock.patch.dict(os.environ, BUS):
            sender, notified = self.notify("allow")
            self.assertEqual(github_actions.notifier(sender, 5)("Close o/r#1"), (True, ""))
            shown = notified.read_text(encoding="utf-8").splitlines()
            self.assertIn("--wait", shown)
            self.assertIn("--action=allow=Allow", shown)
            self.assertIn("--expire-time=5000", shown)
            self.assertIn("Close o/r#1", shown)
            sender, _ = self.notify("deny")
            self.assertEqual(github_actions.notifier(sender, 5)("x"), (False, "refused on host: denied; nothing was sent"))
            sender, _ = self.notify("")
            self.assertIn("no click within 5 s", github_actions.notifier(sender, 5)("x")[1])
            slow, _ = self.script("hub/github/slow.sh")
            self.assertIn("no click within 1 s", github_actions.notifier(slow, 1)("x")[1])

    def test_a_host_without_notifier_or_session_bus_fails_closed(self):
        with mock.patch.dict(os.environ, BUS):
            self.assertEqual(github_actions.notifier(None, 5)("x"), (False, github_actions.NO_NOTIFIER))
            self.assertEqual(github_actions.notifier(Path("/nonexistent/notify-send"), 5)("x"), (False, github_actions.NO_NOTIFIER))
        sender, notified = self.notify("allow")
        with mock.patch.object(github_actions, "session_bus", return_value={}):
            self.assertEqual(github_actions.notifier(sender, 5)("x"), (False, github_actions.NO_NOTIFIER))
        self.assertFalse(notified.exists())
        gh = Gh(answers(HEAD, False))
        result = github_actions.act([item("merge")], gh, github_actions.notifier(None, 5), TITLE)
        self.assertEqual((result["refused"], gh.calls), (True, []))


if __name__ == "__main__":
    unittest.main()
