"""Exercise requirement 126: passkey-signed GitHub actions relayed by the hub and run by the host runner against a stub gh."""

from __future__ import annotations

import copy
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import RUNNER, runner, signing, verifier

github_actions = runner.github_actions
github_sources = runner.github_owners.github_sources
REPO = "infinito-nexus/core"
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
MOVED = "f" * 40
BODY = 'Looks good; $(rm -rf ~) `id` && echo "pwned"\nsecond line'
COMMENTS = [{"path": "roles/web-app-nextcloud/vars/main.yml", "line": 0, "body": "pin the digest"}, {"path": "roles/web-app-nextcloud/README.md", "line": 4, "body": "typo"}]
OWNERS = ["infinito-nexus", "kevinveenbirkenbach"]
TITLE = "Pin the Nextcloud image"
BUS = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent/bus"}
STUB = r"""#!/usr/bin/env python3
import json
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
argv = sys.argv[1:]
stdin = sys.stdin.read() if "--input" in argv else ""
with (here / "calls.jsonl").open("a", encoding="utf-8") as handle:
    handle.write(json.dumps({"argv": argv, "stdin": stdin}) + "\n")
method, endpoint = (argv[2], argv[3]) if len(argv) > 3 and argv[1] == "--method" else ("GET", argv[2] if argv[1] == "--paginate" else argv[1])
answers = json.loads((here / "answers.json").read_text(encoding="utf-8"))
found = answers.get(f"{method} {endpoint}")
if found is None:
    print("gh: Not Found (HTTP 404)", file=sys.stderr)
    sys.exit(1)
code, body = found
if code:
    print(body, file=sys.stderr)
else:
    print("".join(json.dumps(page) for page in body) if isinstance(body, list) and argv[1] == "--paginate" else json.dumps(body))
sys.exit(code)
"""
NOTIFY = """#!/bin/sh
printf '%s\\n' "$@" >> "$(dirname "$0")/notified.txt"
printf '%s\\n' "{answer}"
"""


def item(action: str, target: str = "pr", number: int = 301, body: str = "", comments: list | None = None, labels: list | None = None, head: str | None = None) -> dict:
    headed = action in signing.GITHUB_HEADED
    return signing.github_item(action, REPO, number, target, HEAD if head is None and headed else head or "", body, comments or [], labels or [])


def sample(head: str, checks: str) -> dict:
    return {
        "version": 1, "t": 1, "checked": 1, "viewer": "kevinveenbirkenbach", "owners": OWNERS, "error": "", "skipped": "", "rate": {},
        "prs": [{"kind": "pr", "repo": REPO, "number": 301, "url": f"https://github.com/{REPO}/pull/301", "title": TITLE, "author": "alice", "labels": ["dependencies"],
                 "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "pushed": "2026-11-28T10:00:00Z", "draft": False, "review_decision": "REVIEW_REQUIRED", "checks": checks,
                 "base": "main", "head": "update/nextcloud-pin", "sha": head, "files": 2, "infinito": True, "sources": ["waits"], "waits": ["review_requested"], "paths": []}],
        "issues": [{"kind": "issue", "repo": REPO, "number": 400, "url": f"https://github.com/{REPO}/issues/400", "title": "Nextcloud drifts", "author": "alice", "labels": ["bug"],
                    "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "infinito": True, "sources": ["waits"], "waits": ["assigned"], "assignees": [], "prs": []}],
    }


class Gh:
    """Args:
        answers: "METHOD endpoint" -> (code, parsed body or error line); a
            --paginate read whose body is a list prints each page.
    """

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[tuple[list[str], object]] = []

    def __call__(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        self.calls.append((argv, None if stdin is None else json.loads(stdin)))
        method, endpoint = (argv[2], argv[3]) if argv[1] == "--method" else ("GET", argv[2] if argv[1] == "--paginate" else argv[1])
        code, body = self.answers.get(f"{method} {endpoint}", (1, "gh: Not Found (HTTP 404)"))
        if code:
            return code, "", body
        return 0, "".join(json.dumps(page) for page in body) if isinstance(body, list) and argv[1] == "--paginate" else json.dumps(body), ""

    def writes(self) -> list[tuple[list[str], object]]:
        return [call for call in self.calls if call[0][1] == "--method"]


class Moving(Gh):
    def __init__(self, answers: dict) -> None:
        super().__init__(answers)
        self.reads = 0

    def __call__(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        if argv == ["api", f"repos/{REPO}/pulls/301"]:
            self.reads += 1
            self.answers[f"GET repos/{REPO}/pulls/301"] = (0, {"state": "open", "head": {"sha": HEAD if self.reads == 1 else MOVED}})
        return super().__call__(argv, stdin)


class Confirmer:
    def __init__(self, given: bool) -> None:
        self.given = given
        self.texts: list[str] = []

    def __call__(self, text: str) -> tuple[bool, str]:
        self.texts.append(text)
        return (True, "") if self.given else (False, f"{github_actions.ON_HOST}: denied; nothing was sent")


def runs(names: list[str], conclusion: str, status: str) -> list[dict]:
    return [{"name": name, "status": status, "conclusion": conclusion} for name in names]


def answers(head: str, red: bool) -> dict:
    return {
        f"GET repos/{REPO}/pulls/301": (0, {"state": "open", "head": {"sha": head}}),
        f"GET repos/{REPO}/commits/{HEAD}/check-runs?per_page=100": (0, {"total_count": 2, "check_runs": [{"name": "lint", "status": "completed", "conclusion": "failure" if red else "success"}, {"name": "unit", "status": "completed", "conclusion": "skipped"}]}),
        f"GET repos/{REPO}/commits/{HEAD}/status": (0, {"state": "success", "total_count": 1}),
        f"GET repos/{REPO}": (0, {"allow_merge_commit": False, "allow_squash_merge": True, "allow_rebase_merge": True}),
        f"POST repos/{REPO}/pulls/301/reviews": (0, {"id": 1}),
        f"POST repos/{REPO}/issues/400/comments": (0, {"id": 2}),
        f"PATCH repos/{REPO}/issues/400": (0, {"state": "closed"}),
        f"PUT repos/{REPO}/pulls/301/merge": (0, {"merged": True}),
        f"POST repos/{REPO}/issues/301/labels": (0, []),
        f"DELETE repos/{REPO}/issues/301/labels/needs%20review": (0, []),
    }


def act(gh: Gh, items: list[dict], confirm: Confirmer) -> dict:
    return github_actions.act(items, gh, confirm, TITLE)


class TestGithubItem(unittest.TestCase):
    def test_every_action_of_the_requirement_has_a_valid_item(self):
        cases = [item("approve", comments=COMMENTS), item("approve", body=BODY), item("request_changes", body=BODY, comments=COMMENTS), item("merge"), item("comment", "issue", 400, BODY),
                 item("comment", body="reply @alice"), item("close", "issue", 400), item("reopen", "issue", 400), item("close"), item("label_add", labels=["needs review", "bug", "..."]), item("label_remove", "issue", 400, labels=["bug"])]
        for case in cases:
            with self.subTest(action=case["action"]):
                self.assertIsNone(signing.github_problem(case))
                self.assertEqual(signing.github_checked(case), case)

    def test_every_malformed_item_is_refused(self):
        good = item("approve", comments=COMMENTS)
        lone = chr(0xD800)
        cases = {
            "no object": "approve", "extra key": {**good, "token": "x"}, "missing key": {key: value for key, value in good.items() if key != "labels"}, "wrong kind": {**good, "kind": "gate"},
            "unknown action": {**good, "action": "delete_repo"}, "list action": {**good, "action": ["approve"]}, "approve an issue": {**good, "target": "issue"}, "merge an issue": item("merge") | {"target": "issue"},
            "repo without owner": {**good, "repo": "core"}, "repo with path": {**good, "repo": "a/b/c"}, "dotdot repo": {**good, "repo": "a/.."}, "shell repo": {**good, "repo": "a/b;rm"},
            "bool number": {**good, "number": True}, "zero number": {**good, "number": 0}, "text number": {**good, "number": "301"},
            "approve without head": {**good, "head": ""}, "short head": {**good, "head": HEAD[:12]}, "comment with head": item("comment", body="x") | {"head": HEAD},
            "request changes without body": item("request_changes", body="  "), "comment without body": item("comment", "issue", 400, ""), "close with body": item("close") | {"body": "x"},
            "huge body": item("comment", body="x" * (signing.GITHUB_BODY_LIMIT + 1)), "comments on a comment": item("comment", body="x") | {"comments": COMMENTS},
            "absolute path": item("approve", comments=[{"path": "/etc/passwd", "line": 1, "body": "x"}]), "dotdot path": item("approve", comments=[{"path": "a/../../x", "line": 1, "body": "x"}]),
            "negative line": item("approve", comments=[{"path": "a", "line": -1, "body": "x"}]), "empty comment": item("approve", comments=[{"path": "a", "line": 1, "body": " "}]),
            "comment extra key": item("approve", comments=[{"path": "a", "line": 1, "body": "x", "side": "LEFT"}]), "label on approve": item("approve") | {"labels": ["bug"]},
            "no labels to add": item("label_add", labels=[]), "comma label": item("label_add", labels=["a,b"]), "twice label": item("label_add", labels=["bug", "bug"]),
            "dot label": item("label_add", labels=["."]), "dotdot label": item("label_remove", labels=[".."]), "slash label": item("label_add", labels=["needs review/ux"]), "path label": item("label_remove", labels=["../../collaborators"]),
            "bidi body": item("comment", body=f"ok{chr(0x202E)}"), "zero width label": item("label_add", labels=[f"bug{chr(0x200B)}"]), "carriage return body": item("comment", body="a\rb"),
            "lone surrogate body": item("comment", body=f"ok{lone}"), "lone surrogate review comment": item("approve", comments=[{"path": "a", "line": 1, "body": f"x{lone}"}]),
            "lone surrogate path": item("approve", comments=[{"path": f"a{lone}", "line": 1, "body": "x"}]), "lone surrogate label": item("label_add", labels=[f"bug{lone}"]),
        }
        for name, case in cases.items():
            with self.subTest(name=name):
                self.assertIsNotNone(signing.github_problem(case))
                self.assertRaises(signing.Refused, signing.github_checked, case)

    def test_negative_control_without_the_shape_check_a_malformed_item_passes(self):
        with mock.patch.object(signing, "github_shape_problem", return_value=None):
            self.assertIsNone(signing.github_problem({**item("approve"), "repo": "a/b;rm"}))

    def test_negative_control_without_the_encoding_check_a_lone_surrogate_is_signable(self):
        with mock.patch.object(signing, "encoding_problem", return_value=None):
            self.assertIsNone(signing.github_problem(item("comment", body=f"ok{chr(0xDC00)}")))


class TestPlan(unittest.TestCase):
    def test_the_gh_argument_lists_per_action(self):
        self.assertEqual(github_actions.plan(item("approve", body=BODY, comments=COMMENTS), ""), [(["api", "--method", "POST", f"repos/{REPO}/pulls/301/reviews", "--input", "-"], {
            "commit_id": HEAD, "event": "APPROVE", "body": BODY,
            "comments": [{"path": COMMENTS[0]["path"], "body": "pin the digest", "subject_type": "file"}, {"path": COMMENTS[1]["path"], "body": "typo", "line": 4, "side": "RIGHT"}],
        })])
        self.assertEqual(github_actions.plan(item("approve"), "")[0][1], {"commit_id": HEAD, "event": "APPROVE", "comments": []})
        self.assertEqual(github_actions.plan(item("request_changes", body="fix"), "")[0][1]["event"], "REQUEST_CHANGES")
        self.assertEqual(github_actions.plan(item("comment", "issue", 400, BODY), ""), [(["api", "--method", "POST", f"repos/{REPO}/issues/400/comments", "--input", "-"], {"body": BODY})])
        self.assertEqual(github_actions.plan(item("close", "issue", 400), ""), [(["api", "--method", "PATCH", f"repos/{REPO}/issues/400", "--input", "-"], {"state": "closed"})])
        self.assertEqual(github_actions.plan(item("reopen"), ""), [(["api", "--method", "PATCH", f"repos/{REPO}/pulls/301", "--input", "-"], {"state": "open"})])
        self.assertEqual(github_actions.plan(item("merge"), "squash"), [(["api", "--method", "PUT", f"repos/{REPO}/pulls/301/merge", "--input", "-"], {"sha": HEAD, "merge_method": "squash"})])
        self.assertEqual(github_actions.plan(item("label_add", labels=["bug"]), ""), [(["api", "--method", "POST", f"repos/{REPO}/issues/301/labels", "--input", "-"], {"labels": ["bug"]})])
        self.assertEqual(github_actions.plan(item("label_remove", labels=["needs review", "bug", "..."]), ""), [
            (["api", "--method", "DELETE", f"repos/{REPO}/issues/301/labels/needs%20review"], None), (["api", "--method", "DELETE", f"repos/{REPO}/issues/301/labels/bug"], None),
            (["api", "--method", "DELETE", f"repos/{REPO}/issues/301/labels/%2E%2E%2E"], None)])

    def test_every_planned_argv_is_allowed_and_holds_no_body_text(self):
        for action, target in (("approve", "pr"), ("request_changes", "pr"), ("comment", "issue"), ("close", "issue"), ("reopen", "pr"), ("merge", "pr"), ("label_add", "pr"), ("label_remove", "pr")):
            body = BODY if action in (*signing.GITHUB_REVIEWS, "comment") else ""
            labels = ["bug"] if action in signing.GITHUB_LABELLING else []
            with self.subTest(action=action):
                for argv, _ in github_actions.plan(item(action, target, 301 if target == "pr" else 400, body, labels=labels), "merge"):
                    self.assertTrue(github_actions.allowed(argv), argv)
                    self.assertFalse(any("rm -rf" in part or "pwned" in part for part in argv), argv)

    def test_the_allow_list_refuses_every_other_gh_call(self):
        refused = [
            "api repos/a/b/pulls/1", ["api", f"repos/{REPO}/collaborators"], ["api", "graphql", "-f", "query=x"], ["pr", "merge", "1"], ["api", "--method", "POST", f"repos/{REPO}/issues/1/comments"],
            ["api", "--method", "POST", f"repos/{REPO}/issues/1/comments", "-f", "body=x"], ["api", "--method", "DELETE", f"repos/{REPO}"], ["api", "--method", "POST", f"repos/{REPO}/issues/1/comments", "--input", "/etc/passwd"],
            ["api", f"repos/{REPO}/pulls/1", "--jq", ".x"], ["api", "--method", "PUT", f"repos/{REPO}/pulls/1/merge", "--input", "-", "--hostname", "evil"], ["api", "--method", "DELETE", f"repos/{REPO}/issues/1/labels/a b"],
            ["api", "--paginate", f"repos/{REPO}/collaborators"], ["api", "--paginate", f"repos/{REPO}/commits/{HEAD}/status"], ["api", f"repos/{REPO}/commits/{HEAD}/check-runs?per_page=100", "--paginate"],
            ["api", "--method", "DELETE", f"repos/{REPO}/issues/1/labels/.."],
        ]
        for argv in refused:
            with self.subTest(argv=argv):
                self.assertFalse(github_actions.allowed(argv))
        self.assertTrue(github_actions.allowed(["api", "--paginate", f"repos/{REPO}/commits/{HEAD}/check-runs?per_page=100"]))
        gh = Gh({})
        self.assertEqual(github_actions.call(gh, ["api", f"repos/{REPO}/collaborators"], None)[0], 126)
        self.assertEqual(gh.calls, [])

    def test_negative_control_without_the_allow_list_a_foreign_call_reaches_gh(self):
        gh = Gh({})
        with mock.patch.object(github_actions, "allowed", return_value=True):
            github_actions.call(gh, ["api", f"repos/{REPO}/collaborators"], None)
        self.assertEqual(len(gh.calls), 1)

    def test_negative_control_without_the_dot_encoding_a_dots_label_names_another_endpoint(self):
        with mock.patch.object(github_actions, "label_segment", lambda label: label):
            argv = github_actions.plan(item("label_remove", labels=["..."]), "")[0][0]
        self.assertEqual(argv[3], f"repos/{REPO}/issues/301/labels/...")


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

    def script(self, text: str) -> tuple[Path, Path]:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        stub = Path(holder.name) / "notify-send"
        stub.write_text(text, encoding="utf-8")
        stub.chmod(0o755)
        return stub, Path(holder.name) / "notified.txt"

    def notify(self, answer: str) -> tuple[Path, Path]:
        return self.script(NOTIFY.replace("{answer}", answer))

    def test_notify_send_allow_deny_and_silence(self):
        with mock.patch.dict(os.environ, BUS):
            stub, notified = self.notify("allow")
            self.assertEqual(github_actions.notifier(stub, 5)("Close o/r#1"), (True, ""))
            shown = notified.read_text(encoding="utf-8").splitlines()
            self.assertIn("--wait", shown)
            self.assertIn("--action=allow=Allow", shown)
            self.assertIn("--expire-time=5000", shown)
            self.assertIn("Close o/r#1", shown)
            stub, _ = self.notify("deny")
            self.assertEqual(github_actions.notifier(stub, 5)("x"), (False, "refused on host: denied; nothing was sent"))
            stub, _ = self.notify("")
            self.assertIn("no click within 5 s", github_actions.notifier(stub, 5)("x")[1])
            slow, _ = self.script("#!/bin/sh\nexec sleep 5\n")
            self.assertIn("no click within 1 s", github_actions.notifier(slow, 1)("x")[1])

    def test_a_host_without_notifier_or_session_bus_fails_closed(self):
        with mock.patch.dict(os.environ, BUS):
            self.assertEqual(github_actions.notifier(None, 5)("x"), (False, github_actions.NO_NOTIFIER))
            self.assertEqual(github_actions.notifier(Path("/nonexistent/notify-send"), 5)("x"), (False, github_actions.NO_NOTIFIER))
        stub, notified = self.notify("allow")
        with mock.patch.object(github_actions, "session_bus", return_value={}):
            self.assertEqual(github_actions.notifier(stub, 5)("x"), (False, github_actions.NO_NOTIFIER))
        self.assertFalse(notified.exists())
        gh = Gh(answers(HEAD, False))
        result = github_actions.act([item("merge")], gh, github_actions.notifier(None, 5), TITLE)
        self.assertEqual((result["refused"], gh.calls), (True, []))


class TestSourcesAndAudit(unittest.TestCase):
    def test_only_a_sampled_repository_passes_and_scope_owners_keeps_the_host_owners(self):
        found = sample(HEAD, "SUCCESS")
        third = {**found, "issues": [*found["issues"], {"repo": "third/tool", "number": 1}]}
        foreign = signing.github_item("comment", "third/tool", 1, "issue", "", "x", [], [])
        for scope in github_sources.SCOPES:
            with self.subTest(scope=scope):
                config = {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": scope}
                self.assertIsNone(github_actions.source_problem(item("approve"), config, found))
                unsampled = signing.github_item("comment", "kevinveenbirkenbach/secret", 1, "issue", "", "x", [], [])
                self.assertIn("holds no item", github_actions.source_problem(unsampled, config, third))
        self.assertIsNone(github_actions.source_problem(foreign, {**github_sources.HOST_DEFAULTS, "owners": OWNERS}, third))
        self.assertIn("none of the configured owners", github_actions.source_problem(foreign, {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": "owners"}, third))

    def test_scope_owned_acts_on_administered_repositories_beyond_the_owners_only(self):
        owned = {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": "owned"}
        foreign = signing.github_item("comment", "third/tool", 1, "issue", "", "x", [], [])
        member = {**sample(HEAD, "SUCCESS"), "issues": [{"repo": "third/tool", "number": 1, "permission": "WRITE"}]}
        self.assertIn("neither owned", github_actions.source_problem(foreign, owned, member))
        admin = {**member, "issues": [{"repo": "third/tool", "number": 1, "permission": "ADMIN"}]}
        self.assertIsNone(github_actions.source_problem(foreign, owned, admin))

    def test_the_samples_own_owners_list_never_widens_the_host_owners(self):
        found = {**sample(HEAD, "SUCCESS"), "owners": ["evil"], "scope": "all", "issues": [{"repo": "evil/core", "number": 1}]}
        foreign = signing.github_item("comment", "evil/core", 1, "issue", "", "x", [], [])
        config = {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": "owners"}
        self.assertIn("none of the configured owners", github_actions.source_problem(foreign, config, found))
        self.assertIsNone(github_actions.source_problem(foreign, {**config, "owners": found["owners"]}, found))

    def test_a_refusal_of_github_on_a_third_party_repository_reaches_the_card(self):
        third = signing.github_item("comment", "third/tool", 7, "issue", "", "looks good", [], [])
        for answer in ("gh: Must have admin rights to Repository. (HTTP 403)", "gh: Validation Failed (HTTP 422)"):
            with self.subTest(answer=answer):
                gh = Gh({"POST repos/third/tool/issues/7/comments": (1, answer)})
                result = github_actions.act([third], gh, Confirmer(True), "Tool issue")
                self.assertEqual([call[0][3] for call in gh.writes()], ["repos/third/tool/issues/7/comments"])
                self.assertEqual((result["code"], result["refused"], result["done"], result["output"]), (1, False, 0, f"failed: {answer}"))

    def test_a_batch_holds_the_items_of_one_card(self):
        self.assertEqual(len(github_actions.batch([item("comment", "issue", 400, "x"), item("close", "issue", 400)])), 2)
        for raw in ([], "x", [item("approve"), item("close", "issue", 400)], [item("approve"), signing.github_item("approve", "infinito-nexus/gui", 301, "pr", HEAD, "", [], [])], [item("approve"), item("approve")], [item("approve")] * 21, [{**item("approve"), "repo": "a/b;rm"}]):
            with self.subTest(raw=str(raw)[:80]):
                self.assertRaises(signing.Refused, github_actions.batch, raw)

    def log(self) -> Path:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        return Path(holder.name) / "approvals" / runner.AUDIT

    def test_one_append_only_audit_line_per_item_without_the_body(self):
        log = self.log()
        github_actions.audit(log, "a" * 16, [item("approve", body=BODY)], {"output": "approved", "code": 0, "refused": False, "done": 1})
        github_actions.audit(log, "b" * 16, [item("merge")], {"output": "refused: merge waits until every check is green: lint failure", "code": None, "refused": True, "done": 0})
        github_actions.audit(log, "c" * 16, [item("comment", "issue", 400, "x"), item("close", "issue", 400), item("label_add", "issue", 400, labels=["bug"])], {"output": "failed", "code": 1, "refused": False, "done": 1})
        lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(line["job"][:1], line["action"], line["outcome"]) for line in lines], [("a", "approve", "done"), ("b", "merge", "refused"), ("c", "comment", "done"), ("c", "close", "failed"), ("c", "label_add", "skipped")])
        self.assertNotIn("pwned", log.read_text(encoding="utf-8"))
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)

    def test_a_text_no_encoder_takes_is_logged_escaped_and_never_raises(self):
        log = self.log()
        lone = chr(0xD800)
        github_actions.audit(log, "a" * 16, [{**item("comment", "issue", 400, f"x{lone}"), "labels": [f"b{lone}"]}], {"output": f"failed {lone}", "code": 1, "refused": False, "done": 0})
        self.assertIn("\\ud800", log.read_text(encoding="utf-8"))

    def test_the_audit_log_rotates_once_at_its_limit(self):
        log = self.log()
        with mock.patch.object(github_actions, "AUDIT_LIMIT", 600):
            for index in range(6):
                github_actions.audit(log, f"{index:016d}", [item("comment", "issue", 400, "x")], {"output": "commented", "code": 0, "refused": False, "done": 1})
        rotated = log.with_name(f"{log.name}.1")
        self.assertTrue(rotated.exists())
        self.assertEqual(sorted(path.name for path in log.parent.iterdir()), [log.name, rotated.name])
        self.assertLessEqual(log.stat().st_size + rotated.stat().st_size, 2 * 600 + 2 * 400)


class TestForge(unittest.TestCase):
    def forged(self, folder: Path) -> runner.Forge:
        found = folder / "github.json"
        found.write_text(json.dumps(sample(HEAD, "SUCCESS")), encoding="utf-8")
        return runner.Forge(sample=found, gh=Path("/usr/bin/gh"), audit=folder / "approvals" / runner.AUDIT, sources=folder / "sources.json", confirm=Confirmer(True))

    def test_a_failed_audit_after_the_write_reports_done_with_a_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            forged, reports, gh = self.forged(Path(tmp)), [], Gh(answers(HEAD, False))
            with mock.patch.object(github_actions, "audit", side_effect=UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed")):
                code = runner.forge({"id": "a" * 16, "items": [item("comment", "issue", 400, "x")]}, gh, forged, reports.append)
        self.assertEqual(code, 0)
        self.assertEqual(len(reports), 1)
        self.assertEqual((reports[0]["code"], reports[0]["refused"]), (0, False))
        self.assertIn(f"commented on {REPO}#400; warning: no audit line", reports[0]["output"])
        self.assertEqual(len(gh.writes()), 1)

    def test_an_exception_inside_act_is_reported_never_swallowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            forged, reports = self.forged(Path(tmp)), []
            with mock.patch.object(github_actions, "act", side_effect=RuntimeError("boom")):
                code = runner.forge({"id": "a" * 16, "items": [item("comment", "issue", 400, "x")]}, Gh({}), forged, reports.append)
        self.assertEqual((code, len(reports)), (1, 1))
        self.assertIn("failed on host: RuntimeError: boom", reports[0]["output"])

    def test_negative_control_an_unguarded_audit_loses_the_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            forged, reports = self.forged(Path(tmp)), []
            items = [item("comment", "issue", 400, "x")]
            result = github_actions.act(items, Gh(answers(HEAD, False)), forged.confirm, TITLE)
            with mock.patch.object(github_actions, "audit", side_effect=UnicodeEncodeError("utf-8", "x", 0, 1, "surrogates not allowed")), self.assertRaises(UnicodeEncodeError):
                github_actions.audit(forged.audit, "a" * 16, items, result)
                reports.append(result)
        self.assertEqual(reports, [])


class TestReplayStore(unittest.TestCase):
    def store(self) -> Path:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        return Path(holder.name) / "replay.json"

    def test_a_used_id_outlives_its_expiry_by_the_margin_and_a_clock_set_back_is_refused(self):
        store, now = self.store(), 2_000_000_000.0
        verifier.consume(store, "n:a", int(now) + 900, "cred", 0, "n", now)
        verifier.consume(store, "n:b", int(now) + 5000, "cred", 0, "n", now + 2000)
        self.assertIn("n:a", json.loads(store.read_text(encoding="utf-8"))["used"])
        with self.assertRaisesRegex(signing.Refused, "clock"):
            verifier.consume(store, "n:a", int(now) + 900, "cred", 0, "n", now + 100)
        verifier.consume(store, "m:c", int(now) + 2000 + 900, "cred", 0, "m", now + 2000 - 60)
        with self.assertRaisesRegex(signing.Refused, "already used"):
            verifier.consume(store, "n:a", int(now) + 900, "cred", 0, "n", now + 2000)
        later = now + 900 + verifier.REPLAY_MARGIN + 1
        verifier.consume(store, "z:z", int(later) + 900, "cred", 0, "z", later)
        self.assertNotIn("n:a", json.loads(store.read_text(encoding="utf-8"))["used"])

    def test_an_expiry_beyond_the_longest_lifetime_is_refused(self):
        store, now = self.store(), 2_000_000_000.0
        with self.assertRaisesRegex(signing.Refused, "further ahead"):
            verifier.consume(store, "n:a", int(now) + verifier.MAX_LIFETIME + 1, "cred", 0, "n", now)
        verifier.consume(store, "n:a", int(now) + verifier.MAX_LIFETIME, "cred", 0, "n", now)

    def test_negative_control_without_the_margin_and_the_clock_check_a_replay_passes_after_a_clock_reset(self):
        store, now = self.store(), 2_000_000_000.0
        with mock.patch.object(verifier, "REPLAY_MARGIN", 0), mock.patch.object(verifier, "CLOCK_SLACK", 10**9):
            verifier.consume(store, "n:a", int(now) + 900, "cred", 0, "n", now)
            verifier.consume(store, "z:z", int(now) + 2000, "cred", 0, "z", now + 1000)
            verifier.consume(store, "n:a", int(now) + 900, "cred", 0, "n", now + 100)


class GithubHub(HubCase):
    def write_sample(self, head: str, checks: str) -> Path:
        folder = self.kept / "github"
        folder.mkdir(exist_ok=True)
        path = folder / "github.json"
        path.write_text(json.dumps(sample(head, checks)), encoding="utf-8")
        return path

    def queue(self, items: list[dict], signer) -> tuple[int, dict]:
        proof = self.signed(items, signer)
        status, _, body = self.post_json("/api/github/actions", {"items": items, "proof": proof}, self.guard(self.host))
        return status, json.loads(body) if status == 202 else {"error": body.decode("utf-8")}


class TestHubGithubActions(GithubHub):
    def setUp(self):
        super().setUp()
        self.write_sample(HEAD, "SUCCESS")

    def test_a_signed_batch_becomes_one_runner_job_with_its_items_and_one_log_line(self):
        approve = item("approve", comments=COMMENTS)
        payload = self.prepare([approve])["payload"]
        self.assertEqual(payload["items"], [signing.item_hash(approve)])
        status, answer = self.queue([approve], self.pin())
        self.assertEqual(status, 202, answer)
        jobs = self.runner_jobs()
        self.assertEqual([(job["kind"], job["items"], job["command"]) for job in jobs], [("github", [approve], f"gh approve {REPO}#301 @{HEAD[:12]}")])
        self.assertEqual([row["title"] for row in self.httpd.hub.log.listed() if row["title"].startswith("GitHub ")], [f"GitHub approve signed: {REPO}#301"])
        actions = json.loads(self.get("/api/github")[2])["actions"]
        self.assertEqual([(row["action"], row["status"]) for row in actions[f"{REPO}#301"]], [("approve", "queued")])
        signer = self.pin()
        self.httpd.hub.jobs.keep(lambda job: False)
        status, answer = self.queue([item("comment", "issue", 400, "dup"), item("close", "issue", 400)], signer)
        self.assertEqual((status, len(answer["jobs"])), (202, 1), answer)
        self.assertEqual([[one["action"] for one in job["items"]] for job in self.runner_jobs()], [["comment", "close"]])

    def test_the_hub_takes_an_approve_merge_batch_under_one_signature_and_refuses_a_merge_of_another_head(self):
        batch = [item("approve", comments=COMMENTS), item("merge")]
        status, answer = self.queue(batch, self.pin())
        self.assertEqual((status, len(answer["jobs"])), (202, 1), answer)
        self.assertEqual([(job["items"], job["command"]) for job in self.runner_jobs()], [(batch, f"gh approve {REPO}#301 @{HEAD[:12]} + gh merge {REPO}#301 @{HEAD[:12]}")])
        self.assertEqual([(row["action"], row["actions"]) for row in json.loads(self.get("/api/github")[2])["actions"][f"{REPO}#301"]], [("merge", ["approve", "merge"])])
        status, _, body = self.post_json("/api/sign", {"items": [batch[0], item("merge", head=MOVED)]}, self.guard(self.host))
        self.assertEqual(status, 400)
        self.assertIn("moved", body.decode("utf-8"))
        self.assertEqual(len(self.runner_jobs()), 1)

    def test_the_hub_refuses_a_batch_of_two_cards(self):
        status, _, body = self.post_json("/api/sign", {"items": [item("comment", "issue", 400, "x"), item("approve")]}, self.guard(self.host))
        self.assertEqual(status, 400)
        self.assertIn("one card", body.decode("utf-8"))

    def test_the_hub_refuses_unsigned_forged_replayed_and_stale_actions_before_any_job(self):
        approve = item("approve")
        self.assertEqual(self.post_json("/api/github/actions", {"items": [approve], "proof": None}, self.guard(self.host))[0], 400)
        signer = self.pin()
        proof = self.signed([approve], signer)
        self.assertEqual(self.post_json("/api/github/actions", {"items": [approve], "proof": proof}, {"Host": self.host})[0], 403)
        forged = item("approve", body="ship it")
        self.assertEqual(self.post_json("/api/github/actions", {"items": [forged], "proof": proof}, self.guard(self.host))[0], 400)
        self.assertEqual(self.runner_jobs(), [])
        self.assertEqual(self.post_json("/api/github/actions", {"items": [approve], "proof": proof}, self.guard(self.host))[0], 202)
        self.httpd.hub.jobs.keep(lambda job: False)
        self.assertEqual(self.post_json("/api/github/actions", {"items": [approve], "proof": proof}, self.guard(self.host))[0], 400)
        self.write_sample(MOVED, "SUCCESS")
        status, _, body = self.post_json("/api/sign", {"items": [approve]}, self.guard(self.host))
        self.assertEqual(status, 400)
        self.assertIn("moved", body.decode("utf-8"))

    def test_merge_is_refused_with_a_reason_while_the_sampled_checks_are_red(self):
        self.write_sample(HEAD, "FAILURE")
        status, _, body = self.post_json("/api/sign", {"items": [item("merge")]}, self.guard(self.host))
        self.assertEqual(status, 400)
        self.assertIn("checks are red", body.decode("utf-8"))

    def test_a_second_action_waits_while_the_first_of_the_same_card_still_runs(self):
        signer = self.pin()
        self.assertEqual(self.queue([item("approve")], signer)[0], 202)
        status, answer = self.queue([item("label_add", labels=["bug"])], signer)
        self.assertEqual(status, 409, answer)
        self.assertEqual(len(self.runner_jobs()), 1)

    def test_the_hub_serves_the_host_sources_read_only_with_the_operator_row(self):
        host = json.loads(self.get("/api/github")[2])["host"]
        self.assertEqual((host["owners"], host["sources"]), (OWNERS, []))
        self.assertIn(f"--file {github_sources.HOST_PATH} --owners infinito-nexus kevinveenbirkenbach", host["command"])

    def test_the_hub_holds_no_github_token_and_never_runs_gh(self):
        sources = "\n".join(path.read_text(encoding="utf-8") for path in (Path(github_actions.__file__).parents[1] / "kvb_orchestrator").glob("*.py"))
        self.assertNotIn("GH_TOKEN", sources)
        self.assertNotIn("GITHUB_TOKEN", sources)
        self.assertNotIn('"gh"', sources)
        compose = (Path(github_actions.__file__).parents[1] / "compose.yml").read_text(encoding="utf-8")
        self.assertNotIn("GH_TOKEN", compose)
        self.assertNotIn("GITHUB_TOKEN", compose)

    def test_the_host_sources_file_lies_in_the_read_only_approvers_mount(self):
        compose = (Path(github_actions.__file__).parents[1] / "compose.yml").read_text(encoding="utf-8")
        mount = compose.split("source: \"${KVB_ORCHESTRATOR_APPROVERS", 1)[1].split("bind:", 1)[0]
        self.assertIn("read_only: true", mount)
        unit = (Path(github_actions.__file__).parents[1] / "systemd" / "kvb-orchestrator-runner.service").read_text(encoding="utf-8")
        self.assertIn("--sources %h/.config/kvb-orchestrator/github-sources.json", unit)
        self.assertIn("--notify /usr/bin/notify-send", unit)
        sampler_unit = (Path(github_actions.__file__).parents[1] / "systemd" / "kvb-orchestrator-github.service").read_text(encoding="utf-8")
        self.assertIn("--sources %h/.config/kvb-orchestrator/github-sources.json", sampler_unit)
        self.assertNotIn("settings.json", sampler_unit)


class TestRunnerGithubActions(GithubHub):
    def setUp(self):
        super().setUp()
        self.sample_file = self.write_sample(HEAD, "SUCCESS")
        self.stub = self.outside / "gh"
        self.stub.write_text(STUB, encoding="utf-8")
        self.stub.chmod(0o755)
        self.notify = self.outside / "notify-send"
        self.notify.write_text(NOTIFY.replace("{answer}", "allow"), encoding="utf-8")
        self.notify.chmod(0o755)
        self.calls = self.outside / "calls.jsonl"
        (self.outside / "answers.json").write_text(json.dumps({key: list(value) for key, value in answers(HEAD, False).items()}), encoding="utf-8")
        self.audit = self.replay / runner.AUDIT
        self.sources = self.outside / "github-sources.json"
        self.sources.write_text(json.dumps({**github_sources.HOST_DEFAULTS, "owners": OWNERS}), encoding="utf-8")

    def run_github_runner(self, flags: list[str]) -> None:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state)]
        command = [sys.executable, str(RUNNER), "--port", str(self.port), "--interval", "0.1", *trust, *flags, "--once"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "HOME": str(self.outside), **BUS})
        self.assertEqual(done.returncode, 0, done.stderr)

    def forge_flags(self) -> list[str]:
        return ["--github", str(self.sample_file), "--gh", str(self.stub), "--sources", str(self.sources), "--notify", str(self.notify)]

    def trust(self) -> verifier.Trust:
        return verifier.Trust(approvers=self.approvers, replay=self.replay / "unit.json", origin=self.origin)

    def forged(self) -> runner.Forge:
        return runner.Forge(sample=self.sample_file, gh=self.stub, audit=self.audit, sources=self.sources, confirm=Confirmer(True))

    def gh_calls(self) -> list[dict]:
        return [json.loads(line) for line in self.calls.read_text(encoding="utf-8").splitlines()] if self.calls.exists() else []

    def finished(self) -> list[tuple[str, str]]:
        return [(job["status"], job["output"]) for job in sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])]

    def test_accept_hands_the_stub_gh_exactly_one_review_approve_with_the_cards_comments(self):
        self.assertEqual(self.queue([item("approve", body=BODY, comments=COMMENTS)], self.pin())[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual(self.finished(), [("done", f"approved {REPO}#301")])
        calls = self.gh_calls()
        writes = [call for call in calls if call["argv"][1] == "--method"]
        self.assertEqual([call["argv"] for call in writes], [["api", "--method", "POST", f"repos/{REPO}/pulls/301/reviews", "--input", "-"]])
        document = json.loads(writes[0]["stdin"])
        self.assertEqual((document["event"], document["commit_id"], document["body"], len(document["comments"])), ("APPROVE", HEAD, BODY, 2))
        self.assertFalse(any(BODY in part for call in calls for part in call["argv"]))
        self.assertEqual([json.loads(line)["outcome"] for line in self.audit.read_text(encoding="utf-8").splitlines()], ["done"])
        self.assertFalse((self.outside / "notified.txt").exists())

    def test_the_runner_executes_comment_close_labels_and_merge(self):
        signer = self.pin()
        self.assertEqual(self.queue([item("comment", "issue", 400, "reply @alice"), item("close", "issue", 400)], signer)[0], 202)
        self.assertEqual(self.queue([item("label_add", labels=["bug"]), item("label_remove", labels=["needs review"])], signer)[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual(self.queue([item("merge")], signer)[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual(self.queue([item("request_changes", body="split this")], signer)[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual(self.queue([item("reopen", "issue", 400)], signer)[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual([status for status, _ in self.finished()], ["done"] * 5, self.finished())
        calls = [call for call in self.gh_calls() if call["argv"][1] == "--method"]
        writes = [(call["argv"][2], call["argv"][3]) for call in calls]
        self.assertEqual(writes, [("POST", f"repos/{REPO}/issues/400/comments"), ("PATCH", f"repos/{REPO}/issues/400"), ("POST", f"repos/{REPO}/issues/301/labels"),
                                  ("DELETE", f"repos/{REPO}/issues/301/labels/needs%20review"), ("PUT", f"repos/{REPO}/pulls/301/merge"), ("POST", f"repos/{REPO}/pulls/301/reviews"), ("PATCH", f"repos/{REPO}/issues/400")])
        self.assertEqual([json.loads(call["stdin"]) for call in calls if call["argv"][2] == "PATCH"], [{"state": "closed"}, {"state": "open"}])
        self.assertEqual(json.loads(calls[5]["stdin"])["event"], "REQUEST_CHANGES")
        self.assertEqual(len(self.audit.read_text(encoding="utf-8").splitlines()), 7)
        self.assertEqual((self.outside / "notified.txt").read_text(encoding="utf-8").count("--wait"), 3)

    def test_a_denied_or_unconfirmable_close_is_refused_on_host_and_sends_nothing(self):
        self.notify.write_text(NOTIFY.replace("{answer}", "deny"), encoding="utf-8")
        signer = self.pin()
        self.assertEqual(self.queue([item("comment", "issue", 400, "dup"), item("close", "issue", 400)], signer)[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual(self.finished(), [("refused", "refused on host: denied; nothing was sent")])
        self.assertEqual([call for call in self.gh_calls() if call["argv"][1] == "--method"], [])
        self.httpd.hub.jobs.keep(lambda job: False)
        self.assertEqual(self.queue([item("close", "issue", 400)], signer)[0], 202)
        self.run_github_runner(["--github", str(self.sample_file), "--gh", str(self.stub), "--sources", str(self.sources)])
        self.assertEqual(self.finished(), [("refused", github_actions.NO_NOTIFIER)])
        self.assertEqual([call for call in self.gh_calls() if call["argv"][1] == "--method"], [])

    def test_the_runner_approves_then_merges_and_a_denied_merge_leaves_the_approve_done(self):
        signer = self.pin()
        batch = [item("approve", comments=COMMENTS), item("merge")]
        self.assertEqual(self.queue(batch, signer)[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual(self.finished(), [("done", f"approved {REPO}#301; merged {REPO}#301")])
        self.httpd.hub.jobs.keep(lambda job: False)
        self.notify.write_text(NOTIFY.replace("{answer}", "deny"), encoding="utf-8")
        self.assertEqual(self.queue(batch, signer)[0], 202)
        self.run_github_runner(self.forge_flags())
        self.assertEqual(self.finished(), [("refused", f"approved {REPO}#301; merge refused on host: denied; nothing was sent")])
        writes = [(call["argv"][2], call["argv"][3]) for call in self.gh_calls() if call["argv"][1] == "--method"]
        self.assertEqual(writes, [("POST", f"repos/{REPO}/pulls/301/reviews"), ("PUT", f"repos/{REPO}/pulls/301/merge"), ("POST", f"repos/{REPO}/pulls/301/reviews")])
        self.assertEqual([json.loads(line)["outcome"] for line in self.audit.read_text(encoding="utf-8").splitlines()], ["done", "done", "done", "refused"])
        self.assertEqual((self.outside / "notified.txt").read_text(encoding="utf-8").count("--wait"), 2)

    def test_an_altered_or_unsigned_record_is_refused_and_nothing_reaches_github(self):
        signer = self.pin()
        self.assertEqual(self.queue([item("comment", "issue", 400, "fine")], signer)[0], 202)
        self.assertEqual(self.queue([item("approve")], signer)[0], 202)
        altered, unsigned = sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])
        self.httpd.hub.jobs.change(altered["id"], {"items": [item("comment", "issue", 400, "merge it now")]})
        self.httpd.hub.jobs.change(unsigned["id"], {"proof": None})
        self.run_github_runner(self.forge_flags())
        finished = self.finished()
        self.assertEqual([status for status, _ in finished], ["refused", "refused"])
        self.assertIn("covers other items", finished[0][1])
        self.assertIn("no signature", finished[1][1])
        self.assertEqual(self.gh_calls(), [])

    def test_every_swap_of_action_repo_number_or_text_is_refused(self):
        signer = self.pin()
        self.assertEqual(self.queue([item("comment", "issue", 400, "fine")], signer)[0], 202)
        job = self.httpd.hub.jobs.listed()[0]
        signed = job["items"][0]
        gui = {**sample(HEAD, "SUCCESS"), "issues": [*sample(HEAD, "SUCCESS")["issues"], {"repo": "infinito-nexus/gui", "number": 400, "title": "x"}]}
        self.sample_file.write_text(json.dumps(gui), encoding="utf-8")
        swaps = {"action": {**signed, "action": "close", "body": ""}, "repo": {**signed, "repo": "infinito-nexus/gui"}, "number": {**signed, "number": 401}, "body": {**signed, "body": "other"}, "target": {**signed, "target": "pr"}}
        for name, swapped in swaps.items():
            with self.subTest(swap=name):
                self.assertIsNone(signing.github_problem(swapped))
                reason = runner.github_refusal({**job, "items": [swapped]}, self.trust(), time.time(), self.forged())
                self.assertIn("covers other items", reason)
        self.assertEqual(self.gh_calls(), [])

    def test_an_extra_or_foreign_hash_in_the_payload_refuses_the_job(self):
        signer = self.pin()
        comment, close = item("comment", "issue", 400, "fine"), item("close", "issue", 400)
        self.assertEqual(self.queue([comment], signer)[0], 202)
        job = self.httpd.hub.jobs.listed()[0]
        extra = self.signed([comment, close], signer)
        self.assertIn("covers other items", runner.github_refusal({**job, "proof": extra}, self.trust(), time.time(), self.forged()))
        foreign = signer.proof(signing.approval_payload([signing.item_hash(comment), "e" * 64], secrets.token_hex(16), int(time.time()) + 600), self.origin)
        self.assertIn("covers other items", runner.github_refusal({**job, "proof": foreign}, self.trust(), time.time(), self.forged()))
        other_kind = signer.proof(signing.approval_payload([signing.item_hash(comment), signing.item_hash(signing.operator_item("operator/x", "rm -rf ~", "/"))], secrets.token_hex(16), int(time.time()) + 600), self.origin)
        self.assertIn("covers other items", runner.github_refusal({**job, "proof": other_kind}, self.trust(), time.time(), self.forged()))
        with mock.patch.object(runner, "covered", return_value=None):
            self.assertIsNone(runner.github_refusal({**job, "proof": foreign}, self.trust(), time.time(), self.forged()))

    def test_an_expired_proof_or_a_clock_ahead_is_refused(self):
        self.assertEqual(self.queue([item("comment", "issue", 400, "fine")], self.pin())[0], 202)
        job = self.httpd.hub.jobs.listed()[0]
        self.assertIn("expired", runner.github_refusal(job, self.trust(), time.time() + signing.LIFETIME + 1, self.forged()))
        self.assertIn("too far ahead", runner.github_refusal(job, self.trust(), time.time() - signing.LIFETIME - 60, self.forged()))
        self.assertIsNone(runner.github_refusal(job, self.trust(), time.time(), self.forged()))

    def test_a_replayed_record_is_refused_by_the_runner(self):
        self.assertEqual(self.queue([item("comment", "issue", 400, "once")], self.pin())[0], 202)
        job = copy.deepcopy(self.httpd.hub.jobs.listed()[0])
        self.run_github_runner(self.forge_flags())
        self.httpd.hub.jobs.add({**{key: value for key, value in job.items() if key != "id"}, "created_ts": time.time()})
        self.run_github_runner(self.forge_flags())
        finished = self.finished()
        self.assertEqual([status for status, _ in finished], ["done", "refused"], finished)
        self.assertIn("already used", finished[1][1])
        self.assertEqual(len([call for call in self.gh_calls() if call["argv"][1] == "--method"]), 1)

    def test_a_head_that_moved_on_github_is_refused_on_the_host(self):
        (self.outside / "answers.json").write_text(json.dumps({key: list(value) for key, value in answers(MOVED, False).items()}), encoding="utf-8")
        self.assertEqual(self.queue([item("approve")], self.pin())[0], 202)
        self.run_github_runner(self.forge_flags())
        status, output = self.finished()[0]
        self.assertEqual(status, "refused")
        self.assertIn("head moved", output)
        self.assertEqual([call for call in self.gh_calls() if call["argv"][1] == "--method"], [])

    def test_a_repository_outside_the_host_owners_and_a_runner_without_gh_refuse(self):
        self.assertEqual(self.queue([item("comment", "issue", 400, "x")], self.pin())[0], 202)
        self.run_github_runner([])
        self.assertEqual(self.finished(), [("refused", runner.UNFORGED)])
        job = {"items": [signing.github_item("comment", "evil/core", 400, "issue", "", "x", [], [])], "proof": None}
        self.sample_file.write_text(json.dumps({**sample(HEAD, "SUCCESS"), "owners": ["evil"], "issues": [{"repo": "evil/core", "number": 400}]}), encoding="utf-8")
        self.assertIn("no valid operator signature", runner.github_refusal(job, self.trust(), time.time(), self.forged()))
        self.sources.write_text(json.dumps({**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": "owners"}), encoding="utf-8")
        self.assertIn("none of the configured owners", runner.github_refusal(job, self.trust(), time.time(), self.forged()))
        self.sources.write_text(json.dumps({**github_sources.HOST_DEFAULTS, "owners": ["user:evil"]}), encoding="utf-8")
        self.assertIn("owners must list", runner.github_refusal(job, self.trust(), time.time(), self.forged()))
        self.assertEqual(self.gh_calls(), [])

    def test_negative_control_without_the_signature_check_an_altered_record_would_run(self):
        self.assertEqual(self.queue([item("comment", "issue", 400, "fine")], self.pin())[0], 202)
        job = self.httpd.hub.jobs.listed()[0]
        altered = {**job, "items": [item("comment", "issue", 400, "merge it now")]}
        self.assertIn("covers other items", runner.github_refusal(altered, self.trust(), time.time(), self.forged()))
        with mock.patch.object(runner, "covered", return_value=None):
            self.assertIn("does not list this item", runner.github_refusal(altered, self.trust(), time.time(), self.forged()))
        with mock.patch.object(runner, "covered", return_value=None), mock.patch.object(verifier, "check", return_value=None):
            self.assertIsNone(runner.github_refusal(altered, self.trust(), time.time(), self.forged()))


if __name__ == "__main__":
    unittest.main()
