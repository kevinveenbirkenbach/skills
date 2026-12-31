"""Exercise requirements 151 to 153 on the host: the signed source item, its GitHub and OpenProject writes through stubbed gh and OpenProject APIs, conflicts, the host Allow, link texts and task references."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_support import HUB, runner, signing

items = runner.source_items
edits = runner.source_edits
openproject = runner.openproject
RASCI = HUB.parent / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"
REPO = "infinito-nexus/core"
BASE = "https://op.example.org"
UPDATED = "2026-11-29T09:00:00Z"
MOVED = "2026-11-30T10:00:00Z"
PR = {"repo": REPO, "number": 301, "type": "pr"}
ISSUE = {"repo": REPO, "number": 400, "type": "issue"}
WP = {"id": 123, "project": 1}
PR_BODY = "Pins the image.\r\n\r\nSee the notes:\n- one\n- two\n"
WP_TEXT = "Login loops after the update.\n"


def item(action: str, source: str, target: dict, changes: dict, base: str = "", not_before: int | None = None) -> dict:
    return items.source_item(items.SourceWrite(action, source, target, base, changes, not_before))


class Gh:
    """Args:
        issues: repo#number -> the issue or PR object a read answers and a
            PATCH changes in place.
    """

    def __init__(self, issues: dict, pulls: dict | None = None) -> None:
        self.issues = issues
        self.pulls = pulls or {}
        self.calls: list[tuple[list[str], object]] = []
        self.created = 500

    def __call__(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        document = None if stdin is None else json.loads(stdin)
        self.calls.append((argv, document))
        if argv[:2] == ["pr", "ready"]:
            key = f"{argv[4]}#{argv[2]}"
            self.pulls[key]["draft"] = argv[5:] == ["--undo"]
            return 0, "", ""
        method, endpoint = (argv[2], argv[3]) if argv[1] == "--method" else ("GET", argv[1])
        parts = endpoint.split("/")
        key = f"{parts[1]}/{parts[2]}#{parts[4]}" if len(parts) > 4 else ""
        if method == "GET" and endpoint.endswith("/comments?per_page=100"):
            return 0, json.dumps([{"user": {"login": "alice"}, "body": "first", "created_at": "2026-11-29T08:00:00Z"}]), ""
        if method == "GET" and "/milestones" in endpoint:
            return 0, json.dumps([{"number": 3, "title": "v2"}]), ""
        if method == "GET" and parts[3] == "pulls":
            return 0, json.dumps(self.pulls[key]), ""
        if method == "GET":
            return (0, json.dumps(self.issues[key]), "") if key in self.issues else (1, "", "gh: Not Found (HTTP 404)")
        if method == "PATCH":
            self.issues[key].update(document)
            self.issues[key]["updated_at"] = MOVED
            return 0, json.dumps(self.issues[key]), ""
        if method == "POST" and endpoint.endswith("/issues"):
            self.created += 1
            return 0, json.dumps({"number": self.created}), ""
        return 0, json.dumps({"id": 1}), ""

    def writes(self) -> list[tuple[list[str], object]]:
        return [call for call in self.calls if call[0][1] == "--method" or call[0][0] == "pr"]


PLAIN_SCHEMA = {
    "customField6": {"type": "User", "name": "Owner", "_links": {"allowedValues": {"href": "/api/v3/projects/1/available_assignees"}}}, "customField7": {"type": "Formattable", "name": "Notes"},
    "customField8": {"type": "Version", "name": "Shipped in", "_links": {"allowedValues": [{"href": "/api/v3/versions/5", "title": "Sprint 48"}]}}, "customField9": {"type": "Boolean", "name": "Ready"},
}


class Op:
    """Args:
        wps: id -> the raw work package a GET answers; a PATCH whose
            lockVersion matches changes it and counts lockVersion up, else
            answers 409 like OpenProject.
    """

    def __init__(self, wps: dict) -> None:
        self.wps = wps
        self.calls: list[tuple[str, str, object]] = []

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        path = url.removeprefix(f"{BASE}{openproject.API}").split("?")[0]
        document = json.loads(body) if body else None
        self.calls.append((method, path, document))
        parts = path.strip("/").split("/")
        if path.startswith("/work_packages/schemas/"):
            return 200, json.dumps({"customField3": {"type": "CustomOption", "name": "Risk", "_embedded": {"allowedValues": [{"value": "High", "_links": {"self": {"href": "/api/v3/custom_options/5", "title": "High"}}}]}, "_links": {}}, **PLAIN_SCHEMA}).encode()
        if parts[0] == "projects":
            return 201, json.dumps({"id": 900, "subject": document["subject"]}).encode()
        wp = self.wps.get(int(parts[1]))
        if wp is None:
            return 404, b'{"message": "not found"}'
        if len(parts) == 3:
            return (200, json.dumps({"_embedded": {"elements": [{"comment": {"raw": "on it"}, "createdAt": "2026-11-29T07:00:00Z", "_links": {"user": {"title": "Ada"}}}]}}).encode()) if method == "GET" else (201, b'{"id": 2}')
        if method == "GET":
            return 200, json.dumps(wp).encode()
        if method == "DELETE":
            del self.wps[wp["id"]]
            return 204, b""
        if document.get("lockVersion") != wp["lockVersion"]:
            return 409, b'{"message": "conflict"}'
        for key, value in document.items():
            if key == "_links":
                wp["_links"].update(value)
            elif key != "lockVersion":
                wp[key] = value
        wp["lockVersion"] += 1
        return 200, json.dumps(wp).encode()

    def writes(self) -> list[tuple[str, str, object]]:
        return [call for call in self.calls if call[0] != "GET"]


def raw_wp(ident: int = 123, lock: int = 3, text: str = WP_TEXT) -> dict:
    return {
        "id": ident, "subject": "Hub login loop", "lockVersion": lock, "description": {"raw": text}, "startDate": "2026-11-20", "dueDate": None, "customField3": None,
        "_links": {"status": {"href": "/api/v3/statuses/7", "title": "In progress"}, "schema": {"href": "/api/v3/work_packages/schemas/1-2"}, "project": {"href": "/api/v3/projects/1"},
                   "version": {"href": None}, "assignee": {"href": None}, "customField3": {"href": None}},
    }


def github_issues() -> dict:
    return {
        f"{REPO}#301": {"number": 301, "title": "Pin the Nextcloud image", "body": PR_BODY, "state": "open", "updated_at": UPDATED, "labels": [{"name": "dependencies"}], "assignees": [], "milestone": None},
        f"{REPO}#400": {"number": 400, "title": "Nextcloud drifts", "body": None, "state": "open", "updated_at": UPDATED, "labels": [], "assignees": [], "milestone": None},
    }


class Confirm:
    def __init__(self, given: bool) -> None:
        self.given = given
        self.texts: list[str] = []

    def __call__(self, text: str) -> tuple[bool, str]:
        self.texts.append(text)
        return (True, "") if self.given else (False, "refused on host: denied; nothing was sent")


def acting(gh: Gh, op: Op, one: dict, given: bool = True) -> tuple[dict, Confirm]:
    confirm = Confirm(given)
    return edits.act(items.checked(one), gh, lambda: openproject.Client(BASE, "op-token", op), confirm, "Title"), confirm


class TestItem(unittest.TestCase):
    def test_every_action_of_the_three_requirements_has_a_valid_item(self):
        cases = [
            item("edit", "github", PR, {"title": "New", "labels": ["bug", "ux"]}, UPDATED), item("edit", "github", ISSUE, {"state": "closed", "milestone": None, "assignees": ["alice"]}, UPDATED),
            item("edit", "openproject", WP, {"subject": "S", "start": "2026-12-01", "due": "", "version": 5, "status": 7, "customField3": "High"}, "3"),
            item("create", "github", {"repo": REPO, "number": 0, "type": "issue"}, {"title": "T", "body": "B"}), item("create", "openproject", {"id": 0, "project": 1}, {"subject": "S"}),
            item("comment", "github", PR, {"body": "reply\nwith lines"}), item("comment", "openproject", WP, {"body": "x"}),
            item("status", "github", PR, {"draft": False}, "", 1_900_000_000), item("status", "github", ISSUE, {"state": "closed"}), item("status", "openproject", WP, {"status": 12}),
            item("link", "github", PR, {"other": WP}), item("unlink", "github", PR, {"other": ISSUE}), item("delete", "openproject", WP, {}),
        ]
        for case in cases:
            with self.subTest(action=case["action"], source=case["source"]):
                self.assertIsNone(items.problem(case))

    def test_only_a_numbered_custom_field_holds_a_line_break(self):
        for name, allowed in (("customField7", True), ("customFieldX", False), ("customField7x", False), ("subject", False)):
            with self.subTest(name=name):
                self.assertEqual(signing.hidden_problem({name: "a\nb"}, "changes") is None, allowed)

    def test_the_field_set_follows_the_source(self):
        self.assertIsNone(items.problem(item("edit", "openproject", WP, {"customField12": True}, "3")))
        self.assertIn("custom fields", items.problem(item("edit", "openproject", WP, {"customFieldX": 1}, "3")))
        self.assertIsNotNone(items.problem(item("edit", "github", PR, {"customField3": "High"}, UPDATED)))
        self.assertIsNotNone(items.problem(item("edit", "github", PR, {"subject": "S"}, UPDATED)))
        self.assertIsNotNone(items.problem(item("edit", "openproject", WP, {"title": "T"}, "3")))
        self.assertIsNotNone(items.problem(item("delete", "github", PR, {})))
        self.assertIsNotNone(items.problem(item("link", "openproject", WP, {"other": PR})))

    def test_every_malformed_item_is_refused(self):
        good = item("edit", "github", PR, {"title": "New"}, UPDATED)
        cases = {
            "extra key": {**good, "token": "x"}, "wrong kind": {**good, "kind": "github"}, "no base on an edit": {**good, "base": ""}, "empty edit": {**good, "changes": {}},
            "shell repo": {**good, "target": {**PR, "repo": "a/b;rm"}}, "zero number": {**good, "target": {**PR, "number": 0}}, "create a pr": item("create", "github", {"repo": REPO, "number": 0, "type": "pr"}, {"title": "T"}),
            "create without title": item("create", "github", {"repo": REPO, "number": 0, "type": "issue"}, {"body": "B"}), "bad state": item("edit", "github", PR, {"state": "merged"}, UPDATED),
            "bidi title": item("edit", "github", PR, {"title": f"ok{chr(0x202E)}"}, UPDATED), "lone surrogate": item("comment", "github", PR, {"body": f"x{chr(0xD800)}"}),
            "draft on an issue": item("status", "github", ISSUE, {"draft": True}), "bad day": item("edit", "openproject", WP, {"start": "1.12.2026"}, "3"),
            "pr with pr": item("link", "github", PR, {"other": PR}), "float nan": item("edit", "openproject", WP, {"customField3": float("nan")}, "3"), "bool not_before": {**good, "not_before": True},
            "bidi long text": item("edit", "openproject", WP, {"customField7": f"ok{chr(0x202E)}"}, "3"), "label of two lines": item("edit", "github", PR, {"labels": ["a\nb"]}, UPDATED), "blank label": item("edit", "github", PR, {"labels": [" "]}, UPDATED),
        }
        for name, case in cases.items():
            with self.subTest(name=name):
                self.assertIsNotNone(items.problem(case))
                self.assertRaises(signing.Refused, items.checked, case)

    def test_negative_control_without_the_changes_check_a_malformed_edit_passes(self):
        with mock.patch.object(items, "changes_problem", return_value=None):
            self.assertIsNone(items.problem(item("edit", "github", PR, {"subject": "wrong field"}, UPDATED)))

    def test_only_close_delete_and_unlink_need_the_host_allow(self):
        self.assertTrue(items.needs_allow(item("edit", "github", ISSUE, {"state": "closed"}, UPDATED)))
        self.assertTrue(items.needs_allow(item("status", "github", ISSUE, {"state": "closed"})))
        self.assertTrue(items.needs_allow(item("delete", "openproject", WP, {})))
        self.assertTrue(items.needs_allow(item("unlink", "github", PR, {"other": WP})))
        for one in (item("edit", "github", PR, {"title": "x"}, UPDATED), item("status", "github", PR, {"draft": False}), item("link", "github", PR, {"other": WP}), item("status", "github", ISSUE, {"state": "open"})):
            self.assertFalse(items.needs_allow(one))


class TestTexts(unittest.TestCase):
    TEXTS = ("", "one line", "trailing newline\n", "crlf\r\n\r\nbody\r\n", PR_BODY, "  spaced  ", "ends\n\n\n", "unicode: café ✓")

    def test_insertion_and_removal_leave_every_other_byte_as_it_was(self):
        for token in ("OP#123", "infinito-nexus/core#301", "Closes #400", "Closes other/repo#7"):
            for text in self.TEXTS:
                with self.subTest(token=token, text=text):
                    added = items.insert_ref(text, token)
                    self.assertTrue(added.startswith(text))
                    self.assertTrue(items.holds(added, token))
                    self.assertEqual(items.insert_ref(added, token), added)
                    self.assertEqual(items.remove_ref(added, token).encode(), text.encode())

    def test_a_reference_the_author_wrote_inside_a_sentence_stays(self):
        text = "Fixes the loop of OP#123 for good.\nOP#123\nmore"
        self.assertEqual(items.remove_ref(text, "OP#123"), "Fixes the loop of OP#123 for good.\nmore")
        self.assertEqual(items.remove_ref("Mentions OP#123 only", "OP#123"), "Mentions OP#123 only")
        self.assertFalse(items.holds("OP#1234", "OP#123"))
        self.assertFalse(items.holds("o/infinito-nexus/core#301", "infinito-nexus/core#301"))

    def test_negative_control_a_plain_replace_leaves_the_text_changed(self):
        added = items.insert_ref(PR_BODY, "OP#123")
        self.assertNotEqual(added.replace("OP#123", ""), PR_BODY)
        self.assertEqual(items.remove_ref(PR_BODY, "OP#999"), PR_BODY)

    def test_the_relation_job_names_both_sides(self):
        self.assertEqual(items.reference(item("link", "github", PR, {"other": WP})), [("github", PR, "OP#123"), ("openproject", WP, f"{REPO}#301")])
        self.assertEqual(items.reference(item("link", "github", PR, {"other": ISSUE})), [("github", PR, "Closes #400")])
        other = {"repo": "infinito-nexus/gui", "number": 7, "type": "issue"}
        self.assertEqual(items.reference(item("link", "github", PR, {"other": other})), [("github", PR, "Closes infinito-nexus/gui#7")])


class TestAllowList(unittest.TestCase):
    def test_only_the_planned_gh_calls_pass(self):
        allowed = [["api", f"repos/{REPO}/issues/1"], ["api", "--method", "PATCH", f"repos/{REPO}/issues/1", "--input", "-"], ["api", "--method", "POST", f"repos/{REPO}/issues", "--input", "-"],
                   ["pr", "ready", "301", "--repo", REPO], ["pr", "ready", "301", "--repo", REPO, "--undo"], ["api", f"repos/{REPO}/issues/1/comments?per_page=100"]]
        refused = [["api", "--method", "DELETE", f"repos/{REPO}/issues/1"], ["pr", "merge", "301", "--repo", REPO], ["pr", "ready", "301", "--repo", REPO, "--admin"], ["api", "graphql", "-f", "query=x"],
                   ["api", "--method", "PATCH", f"repos/{REPO}/issues/1", "-f", "body=x"], ["api", f"repos/{REPO}/collaborators"], ["pr", "ready", "1;rm", "--repo", REPO]]
        for argv in allowed:
            self.assertTrue(edits.allowed(argv), argv)
        for argv in refused:
            self.assertFalse(edits.allowed(argv), argv)
        gh = Gh({})
        self.assertRaises(signing.Refused, edits.gh_call, gh, ["api", f"repos/{REPO}/collaborators"], None)
        self.assertEqual(gh.calls, [])

    def test_negative_control_without_the_allow_list_a_foreign_call_reaches_gh(self):
        gh = Gh({})
        with mock.patch.object(edits, "allowed", return_value=True), self.assertRaises(openproject.ApiError):
            edits.gh_call(gh, ["api", f"repos/{REPO}/collaborators"], None)
        self.assertEqual(len(gh.calls), 1)


class TestGithubWrites(unittest.TestCase):
    def test_one_save_writes_title_and_label_in_one_patch_without_a_shell(self):
        gh = Gh(github_issues())
        result, confirm = acting(gh, Op({}), item("edit", "github", PR, {"title": "Pin it", "labels": ["dependencies", "ux"], "milestone": "v2"}, UPDATED))
        self.assertEqual(result, {"output": f"saved {REPO}#301: title, labels, milestone", "code": 0, "refused": False})
        self.assertEqual(gh.writes(), [(["api", "--method", "PATCH", f"repos/{REPO}/issues/301", "--input", "-"], {"title": "Pin it", "labels": ["dependencies", "ux"], "milestone": 3})])
        self.assertEqual(confirm.texts, [])

    def test_a_source_that_moved_shows_both_versions_and_writes_nothing(self):
        issues = github_issues()
        issues[f"{REPO}#301"].update({"title": "Someone else's title", "updated_at": MOVED})
        gh = Gh(issues)
        result, _ = acting(gh, Op({}), item("edit", "github", PR, {"title": "Mine"}, UPDATED))
        self.assertTrue(result["refused"])
        found = json.loads(result["output"].removeprefix(edits.CONFLICT))
        self.assertEqual((found["base"], found["now"], found["fields"]), (UPDATED, MOVED, [{"field": "title", "yours": "Mine", "theirs": "Someone else's title"}]))
        self.assertEqual(gh.writes(), [])

    def test_negative_control_without_the_version_check_the_other_title_is_overwritten(self):
        issues = github_issues()
        issues[f"{REPO}#301"]["updated_at"] = MOVED
        gh = Gh(issues)
        with mock.patch.object(edits, "conflict", side_effect=AssertionError("unused")), mock.patch.object(edits, "issue_of", return_value={"updated_at": UPDATED}):
            result, _ = acting(gh, Op({}), item("edit", "github", PR, {"title": "Mine"}, UPDATED))
        self.assertEqual(result["code"], 0)
        self.assertEqual(issues[f"{REPO}#301"]["title"], "Mine")

    def test_a_close_waits_for_allow_and_a_denied_one_sends_nothing(self):
        gh = Gh(github_issues())
        result, confirm = acting(gh, Op({}), item("edit", "github", ISSUE, {"state": "closed"}, UPDATED), given=False)
        self.assertEqual((result["refused"], gh.writes()), (True, []))
        self.assertIn(f"Close {REPO}#400", confirm.texts[0])
        result, _ = acting(gh, Op({}), item("edit", "github", ISSUE, {"state": "closed"}, UPDATED))
        self.assertEqual((result["code"], gh.issues[f"{REPO}#400"]["state"]), (0, "closed"))

    def test_negative_control_without_the_allow_a_denied_close_would_be_sent(self):
        gh = Gh(github_issues())
        with mock.patch.object(items, "needs_allow", return_value=False):
            result, _ = acting(gh, Op({}), item("status", "github", ISSUE, {"state": "closed"}), given=False)
        self.assertEqual((result["code"], gh.issues[f"{REPO}#400"]["state"]), (0, "closed"))

    def test_create_comment_and_a_drop_on_review(self):
        gh = Gh(github_issues(), {f"{REPO}#301": {"state": "open", "draft": True}})
        self.assertEqual(acting(gh, Op({}), item("create", "github", {"repo": REPO, "number": 0, "type": "issue"}, {"title": "New", "body": "B"}))[0]["output"], f"created {REPO}#501")
        self.assertEqual(acting(gh, Op({}), item("comment", "github", PR, {"body": "reply"}))[0]["output"], f"commented on {REPO}#301")
        self.assertEqual(acting(gh, Op({}), item("status", "github", PR, {"draft": False}))[0]["output"], f"{REPO}#301 ready for review")
        self.assertEqual(acting(gh, Op({}), item("status", "github", PR, {"draft": False}))[0]["output"], f"{REPO}#301 is ready for review already")
        self.assertEqual([call[0][:4] for call in gh.writes()], [["api", "--method", "POST", f"repos/{REPO}/issues"], ["api", "--method", "POST", f"repos/{REPO}/issues/301/comments"], ["pr", "ready", "301", "--repo"]])
        self.assertEqual(gh.writes()[0][1], {"title": "New", "body": "B"})


class TestOpenProjectWrites(unittest.TestCase):
    def test_a_custom_field_and_the_dates_are_written_with_the_lock_version(self):
        op = Op({123: raw_wp()})
        result, _ = acting(Gh({}), op, item("edit", "openproject", WP, {"customField3": "High", "due": "2026-12-05", "status": 9, "description": "New text"}, "3"))
        self.assertEqual(result["code"], 0, result)
        patch = next(call for call in op.writes() if call[0] == "PATCH")
        self.assertEqual(patch[2], {"lockVersion": 3, "dueDate": "2026-12-05", "description": {"raw": "New text"},
                                    "_links": {"customField3": {"href": "/api/v3/custom_options/5"}, "status": {"href": "/api/v3/statuses/9"}}})
        self.assertEqual(op.wps[123]["lockVersion"], 4)

    def test_a_long_text_is_read_as_its_text_and_written_as_raw_text(self):
        long = "Line " * 400
        op = Op({123: {**raw_wp(), "customField7": {"format": "markdown", "raw": "Old", "html": "<p>Old</p>"}}})
        self.assertEqual(edits.op_values(op.wps[123])["customField7"], "Old")
        result, _ = acting(Gh({}), op, item("edit", "openproject", WP, {"customField7": long, "customField9": False}, "3"))
        self.assertEqual((result["code"], op.writes()[0][2]), (0, {"lockVersion": 3, "customField7": {"raw": long}, "customField9": False}))

    def test_a_user_and_a_version_field_can_be_emptied(self):
        op = Op({123: raw_wp()})
        result, _ = acting(Gh({}), op, item("edit", "openproject", WP, {"customField6": "", "customField8": None}, "3"))
        self.assertEqual((result["code"], op.writes()[0][2]), (0, {"lockVersion": 3, "_links": {"customField6": {"href": None}, "customField8": {"href": None}}}))

    def test_a_moved_lock_version_shows_both_versions_and_writes_nothing(self):
        op = Op({123: raw_wp(lock=4)})
        result, _ = acting(Gh({}), op, item("edit", "openproject", WP, {"subject": "Mine"}, "3"))
        found = json.loads(result["output"].removeprefix(edits.CONFLICT))
        self.assertEqual((result["refused"], found["now"], found["fields"]), (True, "4", [{"field": "subject", "yours": "Mine", "theirs": "Hub login loop"}]))
        self.assertEqual(op.writes(), [])

    def test_an_unknown_option_title_is_refused_before_any_write(self):
        op = Op({123: raw_wp()})
        result, _ = acting(Gh({}), op, item("edit", "openproject", WP, {"customField3": "Galactic"}, "3"))
        self.assertTrue(result["refused"])
        self.assertEqual(op.writes(), [])

    def test_create_comment_drop_and_a_delete_behind_allow(self):
        op = Op({123: raw_wp()})
        self.assertEqual(acting(Gh({}), op, item("create", "openproject", {"id": 0, "project": 1}, {"subject": "New"}))[0]["output"], "created OP#900")
        self.assertEqual(acting(Gh({}), op, item("comment", "openproject", WP, {"body": "reply"}))[0]["output"], "commented on OP#123")
        self.assertEqual(acting(Gh({}), op, item("status", "openproject", WP, {"status": 12}))[0]["output"], "OP#123 set to status 12")
        self.assertEqual(op.wps[123]["_links"]["status"], {"href": "/api/v3/statuses/12"})
        denied, confirm = acting(Gh({}), op, item("delete", "openproject", WP, {}), given=False)
        self.assertEqual((denied["refused"], 123 in op.wps, confirm.texts[0].splitlines()[0]), (True, True, "Delete OP#123"))
        self.assertEqual(acting(Gh({}), op, item("delete", "openproject", WP, {}))[0]["output"], "deleted OP#123")
        self.assertNotIn(123, op.wps)


class TestLinks(unittest.TestCase):
    def test_link_and_unlink_round_trip_byte_for_byte_on_both_sides(self):
        gh, op = Gh(github_issues()), Op({123: raw_wp()})
        result, confirm = acting(gh, op, item("link", "github", PR, {"other": WP}))
        self.assertEqual(result["output"], f"{REPO}#301: OP#123 added; OP#123: {REPO}#301 added")
        self.assertEqual(gh.issues[f"{REPO}#301"]["body"], f"{PR_BODY}\n\nOP#123")
        self.assertEqual(op.wps[123]["description"]["raw"], f"{WP_TEXT}\n\n{REPO}#301")
        self.assertEqual(confirm.texts, [])
        again, _ = acting(gh, op, item("link", "github", PR, {"other": WP}))
        self.assertIn("unchanged", again["output"])
        denied, _ = acting(gh, op, item("unlink", "github", PR, {"other": WP}), given=False)
        self.assertTrue(denied["refused"])
        result, confirm = acting(gh, op, item("unlink", "github", PR, {"other": WP}))
        self.assertEqual(result["code"], 0)
        self.assertEqual(gh.issues[f"{REPO}#301"]["body"].encode(), PR_BODY.encode())
        self.assertEqual(op.wps[123]["description"]["raw"].encode(), WP_TEXT.encode())
        self.assertIn("Unlink infinito-nexus/core#301 from OP#123", confirm.texts[0])

    def test_an_issue_link_writes_closes_into_the_pr_body(self):
        gh = Gh(github_issues())
        acting(gh, Op({}), item("link", "github", PR, {"other": ISSUE}))
        self.assertEqual(gh.issues[f"{REPO}#301"]["body"], f"{PR_BODY}\n\nCloses #400")
        acting(gh, Op({}), item("unlink", "github", PR, {"other": ISSUE}))
        self.assertEqual(gh.issues[f"{REPO}#301"]["body"], PR_BODY)


class TestScopeAndDetails(unittest.TestCase):
    def sample(self) -> tuple[tuple[dict, dict], dict]:
        github = ({"owners": ["infinito-nexus"], "sources": [], "scope": "all"}, {"prs": [{"repo": REPO, "number": 301}], "issues": [{"repo": REPO, "number": 400}]})
        return github, {"work_packages": [{"id": 123, "project": {"id": 1, "name": "Hub"}}], "config": {"projects": [1], "boards": []}}

    def test_both_sides_of_a_link_must_lie_in_the_samples(self):
        github, op = self.sample()
        self.assertIsNone(edits.scope_problem(item("link", "github", PR, {"other": WP}), github, op))
        self.assertIn("OP#124", edits.scope_problem(item("link", "github", PR, {"other": {"id": 124, "project": 1}}), github, op))
        self.assertIn("not in the GitHub sample", edits.scope_problem(item("comment", "github", {**PR, "number": 302}, {"body": "x"}), github, op))
        self.assertIsNone(edits.scope_problem(item("create", "openproject", {"id": 0, "project": 1}, {"subject": "S"}), github, op))
        self.assertIn("project 2", edits.scope_problem(item("create", "openproject", {"id": 0, "project": 2}, {"subject": "S"}), github, op))
        self.assertIn("holds no item", edits.scope_problem(item("create", "github", {"repo": "evil/core", "number": 0, "type": "issue"}, {"title": "T"}), github, op))

    def test_details_bring_body_version_and_thread_of_both_sources(self):
        found = edits.details(f"github:{REPO}#301", Gh(github_issues()), lambda: openproject.Client(BASE, "t", Op({})))
        self.assertEqual((found["version"], found["values"]["body"], found["values"]["labels"], found["comments"][0]["author"]), (UPDATED, PR_BODY, ["dependencies"], "alice"))
        found = edits.details("openproject:123", Gh({}), lambda: openproject.Client(BASE, "t", Op({123: raw_wp()})))
        self.assertEqual((found["version"], found["values"]["description"], found["values"]["status"], found["comments"]), ("3", WP_TEXT, 7, [{"author": "Ada", "body": "on it", "created": "2026-11-29T07:00:00Z"}]))
        self.assertIn("error", edits.details("openproject:999", Gh({}), lambda: openproject.Client(BASE, "t", Op({}))))


class TestTaskReference(unittest.TestCase):
    def test_the_register_argv_takes_a_reference_and_its_removal(self):
        for ref in (f"github:{REPO}#301", "openproject:123"):
            for flag in ("--ref", "--drop-ref"):
                self.assertEqual(signing.task_argv("work/feature", ["set", "work/feature", flag, ref]), ["set", "work/feature", flag, ref])
        for bad in ("github:evil", "openproject:0", "jira:1", f"github:{REPO}#301;rm", "github:a/..#1"):
            self.assertRaises(signing.Refused, signing.task_argv, "work/feature", ["set", "work/feature", "--ref", bad])

    def test_rasci_keeps_and_drops_the_reference_in_the_register(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "AGENTS_COUNCIL_ROOT": tmp, "HOME": tmp}

            def run(*argv: str) -> subprocess.CompletedProcess:
                return subprocess.run([sys.executable, str(RASCI), *argv], capture_output=True, text=True, env=env, timeout=60, check=False)

            self.assertEqual(run("set", "work/feature", "--title", "Feature").returncode, 0)
            self.assertEqual(run("set", "work/feature", "--ref", f"github:{REPO}#301").returncode, 0)
            register = json.loads((Path(tmp) / "rasci.json").read_text(encoding="utf-8"))
            self.assertEqual(register["tasks"]["work/feature"]["refs"] if "tasks" in register else register["work/feature"]["refs"], [f"github:{REPO}#301"])
            self.assertEqual(run("set", "work/feature", "--drop-ref", f"github:{REPO}#301").returncode, 0)
            register = json.loads((Path(tmp) / "rasci.json").read_text(encoding="utf-8"))
            row = register["tasks"]["work/feature"] if "tasks" in register else register["work/feature"]
            self.assertNotIn("refs", row)

    def test_an_unlink_in_the_register_waits_for_the_host_allow(self):
        register = runner.Register(rasci=Path("/x/rasci.py"), council=Path("/c"))
        reports: list[dict] = []
        drop = {"task": "work/feature", "argv": ["set", "work/feature", "--drop-ref", "openproject:123"]}
        with mock.patch.object(runner, "spawn", return_value=0) as spawn:
            self.assertIsNone(runner.change(drop, register, reports.append, Confirm(False)))
            self.assertIsNone(runner.change(drop, register, reports.append, None))
            self.assertEqual((spawn.call_count, reports[0]["refused"]), (0, True))
            self.assertEqual(runner.change(drop, register, reports.append, Confirm(True)), 0)
            self.assertEqual(runner.change({"task": "work/feature", "argv": ["set", "work/feature", "--ref", "openproject:123"]}, register, reports.append, None), 0)
        self.assertEqual(spawn.call_count, 2)

    def test_negative_control_without_the_allow_check_an_unlink_runs_unasked(self):
        register = runner.Register(rasci=Path("/x/rasci.py"), council=Path("/c"))
        drop = {"task": "work/feature", "argv": ["set", "work/feature", "--drop-ref", "openproject:123"]}
        with mock.patch.object(runner, "spawn", return_value=0) as spawn, mock.patch.object(runner, "unlink_refusal", return_value=None):
            runner.change(copy.deepcopy(drop), register, print, Confirm(False))
        self.assertEqual(spawn.call_count, 1)


if __name__ == "__main__":
    unittest.main()
