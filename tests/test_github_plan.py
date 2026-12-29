from __future__ import annotations

import json
import tempfile
import unittest.mock
from pathlib import Path

from _relayed_actions_support import (
    BODY,
    COMMENTS,
    HEAD,
    OWNERS,
    REPO,
    Confirmer,
    Gh,
    github_actions,
    github_sources,
    item,
    sample,
)
from hub_support import runner, signing

mock = unittest.mock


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
            "approve without base": {**good, "base": ""}, "base with a line": {**good, "base": "main\n"}, "comment with base": item("comment", body="x") | {"base": "main"},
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
        with mock.patch("ghcalls.label_segment", lambda label: label):
            argv = github_actions.plan(item("label_remove", labels=["..."]), "")[0][0]
        self.assertEqual(argv[3], f"repos/{REPO}/issues/301/labels/...")


class TestSourcesAndAudit(unittest.TestCase):
    def test_only_a_sampled_repository_passes_and_scope_owners_keeps_the_host_owners(self):
        found = sample(HEAD, "SUCCESS")
        third = {**found, "issues": [*found["issues"], {"repo": "third/tool", "number": 1}]}
        foreign = signing.github_item(signing.GithubItem("comment", "third/tool", 1, "issue", "", "", "x", [], []))
        for scope in github_sources.SCOPES:
            with self.subTest(scope=scope):
                config = {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": scope}
                self.assertIsNone(github_actions.source_problem(item("approve"), config, found))
                unsampled = signing.github_item(signing.GithubItem("comment", "kevinveenbirkenbach/secret", 1, "issue", "", "", "x", [], []))
                self.assertIn("holds no item", github_actions.source_problem(unsampled, config, third))
        self.assertIsNone(github_actions.source_problem(foreign, {**github_sources.HOST_DEFAULTS, "owners": OWNERS}, third))
        self.assertIn("none of the configured owners", github_actions.source_problem(foreign, {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": "owners"}, third))

    def test_scope_owned_acts_on_administered_repositories_beyond_the_owners_only(self):
        owned = {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": "owned"}
        foreign = signing.github_item(signing.GithubItem("comment", "third/tool", 1, "issue", "", "", "x", [], []))
        member = {**sample(HEAD, "SUCCESS"), "issues": [{"repo": "third/tool", "number": 1, "permission": "WRITE"}]}
        self.assertIn("neither owned", github_actions.source_problem(foreign, owned, member))
        admin = {**member, "issues": [{"repo": "third/tool", "number": 1, "permission": "ADMIN"}]}
        self.assertIsNone(github_actions.source_problem(foreign, owned, admin))

    def test_the_samples_own_owners_list_never_widens_the_host_owners(self):
        found = {**sample(HEAD, "SUCCESS"), "owners": ["evil"], "scope": "all", "issues": [{"repo": "evil/core", "number": 1}]}
        foreign = signing.github_item(signing.GithubItem("comment", "evil/core", 1, "issue", "", "", "x", [], []))
        config = {**github_sources.HOST_DEFAULTS, "owners": OWNERS, "scope": "owners"}
        self.assertIn("none of the configured owners", github_actions.source_problem(foreign, config, found))
        self.assertIsNone(github_actions.source_problem(foreign, {**config, "owners": found["owners"]}, found))

    def test_a_refusal_of_github_on_a_third_party_repository_reaches_the_card(self):
        third = signing.github_item(signing.GithubItem("comment", "third/tool", 7, "issue", "", "", "looks good", [], []))
        for answer in ("gh: Must have admin rights to Repository. (HTTP 403)", "gh: Validation Failed (HTTP 422)"):
            with self.subTest(answer=answer):
                gh = Gh({"POST repos/third/tool/issues/7/comments": (1, answer)})
                result = github_actions.act([third], gh, Confirmer(True), "Tool issue")
                self.assertEqual([call[0][3] for call in gh.writes()], ["repos/third/tool/issues/7/comments"])
                self.assertEqual((result["code"], result["refused"], result["done"], result["output"]), (1, False, 0, f"failed: {answer}"))

    def test_a_batch_holds_the_items_of_one_card(self):
        self.assertEqual(len(github_actions.batch([item("comment", "issue", 400, "x"), item("close", "issue", 400)])), 2)
        for raw in ([], "x", [item("approve"), item("close", "issue", 400)], [item("approve"), signing.github_item(signing.GithubItem("approve", "infinito-nexus/gui", 301, "pr", HEAD, "main", "", [], []))], [item("approve"), item("approve")], [item("approve")] * 21, [{**item("approve"), "repo": "a/b;rm"}]):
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


if __name__ == "__main__":
    unittest.main()
