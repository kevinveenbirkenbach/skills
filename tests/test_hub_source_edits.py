"""Exercise requirements 151 to 153 end to end below the page: the hub queues one passkey-signed source write, the host runner verifies it and writes through stubbed gh and OpenProject APIs; conflicts, the undo window of a drop, links and the popup's details."""

from __future__ import annotations

import json
import time
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import runner, signing, verifier
from test_hub_github_actions import OWNERS, Confirmer, sample
from test_source_edits import (
    BASE,
    ISSUE,
    PR,
    PR_BODY,
    REPO,
    UPDATED,
    WP,
    WP_TEXT,
    Gh,
    Op,
    github_issues,
    item,
    raw_wp,
)

github_actions = runner.github_actions
github_sources = runner.github_owners.github_sources
hub_api = runner.hub_api


def op_sample() -> dict:
    wp = {"id": 123, "subject": "Hub login loop", "lock_version": 3, "url": f"{BASE}/work_packages/123", "project": {"id": 1, "name": "Hub"}, "status": {"id": 7, "name": "In progress"},
          "type": None, "assignee": None, "priority": None, "version": None, "start": "2026-11-20", "due": "", "created": "", "updated": "", "description": WP_TEXT, "fields": {}, "github": [], "sources": ["project:1"], "boards": []}
    return {
        "version": 1, "t": 1, "checked": 1, "url": BASE, "config": {"projects": [1], "boards": []}, "error": "", "store": "", "sources": [{"id": "project:1", "kind": "project", "name": "Hub", "error": "", "t": 1, "count": 1}],
        "discovered": {"projects": [{"id": 1, "identifier": "hub", "name": "Hub"}], "boards": []}, "statuses": [{"id": 7, "name": "In progress"}, {"id": 11, "name": "In review"}, {"id": 12, "name": "Closed", "isClosed": True}],
        "schema": {"customField3": {"name": "Risk", "type": "CustomOption", "custom": True, "values": ["High"]}}, "users": [], "work_packages": [wp], "versions": [],
    }


class SourceHub(HubCase):
    def setUp(self):
        super().setUp()
        for name, data in (("github", sample("1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d", "SUCCESS")), ("openproject", op_sample())):
            folder = self.kept / name
            folder.mkdir(exist_ok=True)
            (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
        self.sources = self.outside / "github-sources.json"
        self.sources.write_text(json.dumps({**github_sources.HOST_DEFAULTS, "owners": OWNERS}), encoding="utf-8")
        self.op_config = self.outside / "openproject.json"
        self.op_config.write_text(json.dumps({"url": BASE, "projects": [1], "boards": []}), encoding="utf-8")
        self.gh = Gh(github_issues(), {f"{REPO}#301": {"state": "open", "draft": True}})
        self.op = Op({123: raw_wp()})
        self.confirm = Confirmer(True)

    def forged(self, **changes) -> runner.Forge:
        fields = {"sample": self.kept / "github" / "github.json", "gh": Path("/usr/bin/gh"), "audit": self.replay / runner.AUDIT, "sources": self.sources, "confirm": self.confirm,
                  "op_sample": self.kept / "openproject" / "openproject.json", "op_config": self.op_config, "op_token": lambda url: ("op-token", ""), "op_send": self.op}
        return runner.Forge(**{**fields, **changes})

    def trust(self) -> verifier.Trust:
        return verifier.Trust(approvers=self.approvers, replay=self.replay / "runner.json", origin=self.origin)

    def cycle(self, forged: runner.Forge | None = None, at: float | None = None) -> None:
        scripts = runner.Scripts(register=None, gates=None, queue=None, schedules=None, radio=None, notes=None)
        host = runner.Host("/bin/sh", operator=None, council=None, markers=self.state / runner.MARKERS)
        with mock.patch.object(github_actions, "gh_runner", lambda _binary: self.gh), mock.patch.object(runner.time, "time", return_value=at or time.time()):
            runner.cycle(hub_api.base_url(self.port), self.trust(), scripts, host, forged or self.forged())

    def queue(self, one: dict, signer) -> tuple[int, dict]:
        proof = self.signed([one], signer)
        status, _, body = self.post_json("/api/sources/actions", {"items": [one], "proof": proof}, self.guard(self.host))
        return status, json.loads(body) if status == 202 else {"error": body.decode("utf-8")}

    def jobs(self) -> list[tuple[str, str]]:
        return [(job["status"], job["output"]) for job in sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])]

    def view(self) -> dict:
        return json.loads(self.get("/api/sources")[2])


class TestEdit(SourceHub):
    def test_a_save_of_title_and_label_is_one_signed_job_the_host_writes_in_one_patch(self):
        save = item("edit", "github", PR, {"title": "Pin it", "labels": ["dependencies", "ux"]}, UPDATED)
        status, answer = self.queue(save, self.pin())
        self.assertEqual(status, 202, answer)
        self.assertEqual([(job["kind"], job["items"]) for job in self.runner_jobs()], [("source", [save])])
        self.cycle()
        self.assertEqual(self.jobs(), [("done", f"saved {REPO}#301: title, labels")])
        self.assertEqual(self.gh.writes(), [(["api", "--method", "PATCH", f"repos/{REPO}/issues/301", "--input", "-"], {"title": "Pin it", "labels": ["dependencies", "ux"]})])
        self.assertEqual(self.view()["jobs"][f"github:{REPO}#301"][-1]["status"], "done")

    def test_a_custom_field_of_a_work_package_is_written_back_through_the_host_client(self):
        self.assertEqual(self.queue(item("edit", "openproject", WP, {"customField3": "High"}, "3"), self.pin())[0], 202)
        self.cycle()
        self.assertEqual(self.jobs(), [("done", "saved OP#123: customField3")])
        self.assertEqual(self.op.writes(), [("PATCH", "/work_packages/123", {"lockVersion": 3, "_links": {"customField3": {"href": "/api/v3/custom_options/5"}}})])

    def test_a_label_with_a_comma_or_a_slash_reaches_github_as_typed(self):
        labels = {"labels": ["good, first", "area/ui"]}
        status, answer = self.queue(item("edit", "github", PR, labels, UPDATED), self.pin())
        self.assertEqual(status, 202, answer)
        self.cycle()
        self.assertEqual(self.gh.writes()[0][1], labels)

    def test_a_long_text_of_two_lines_reaches_the_work_package_and_a_character_nobody_sees_is_refused(self):
        signer = self.pin()
        status, answer = self.queue(item("edit", "openproject", WP, {"customField7": "One\nTwo"}, "3"), signer)
        self.assertEqual(status, 202, answer)
        self.cycle()
        self.assertEqual(self.op.writes()[0][2], {"lockVersion": 3, "customField7": {"raw": "One\nTwo"}})
        self.assertIn("U+202E", runner.source_items.problem(item("edit", "openproject", WP, {"customField7": f"One{chr(0x202E)}"}, "3")))

    def test_a_source_changed_since_the_popup_opened_shows_both_versions_and_keeps_theirs(self):
        self.gh.issues[f"{REPO}#301"].update({"title": "Their title", "updated_at": "2026-11-30T10:00:00Z"})
        self.assertEqual(self.queue(item("edit", "github", PR, {"title": "Mine"}, UPDATED), self.pin())[0], 202)
        self.cycle()
        last = self.view()["jobs"][f"github:{REPO}#301"][-1]
        self.assertEqual(last["status"], "refused")
        self.assertEqual(json.loads(last["output"].removeprefix("conflict: "))["fields"], [{"field": "title", "yours": "Mine", "theirs": "Their title"}])
        self.assertEqual((self.gh.writes(), self.gh.issues[f"{REPO}#301"]["title"]), ([], "Their title"))

    def test_a_job_without_a_valid_signature_is_refused_by_the_host_client(self):
        signer = self.pin()
        self.assertEqual(self.queue(item("comment", "github", PR, {"body": "fine"}), signer)[0], 202)
        self.assertEqual(self.queue(item("comment", "openproject", WP, {"body": "fine"}), signer)[0], 202)
        altered, unsigned = sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])
        self.httpd.hub.jobs.change(altered["id"], {"items": [item("comment", "github", PR, {"body": "merge it now"})]})
        self.httpd.hub.jobs.change(unsigned["id"], {"proof": None})
        self.cycle()
        outputs = [output for _, output in self.jobs()]
        self.assertEqual([status for status, _ in self.jobs()], ["refused", "refused"])
        self.assertIn("covers other items", outputs[0])
        self.assertIn("no signature", outputs[1])
        self.assertEqual((self.gh.writes(), self.op.writes()), ([], []))

    def test_negative_control_with_the_signature_check_off_an_altered_job_would_run(self):
        self.assertEqual(self.queue(item("comment", "github", PR, {"body": "fine"}), self.pin())[0], 202)
        job = self.httpd.hub.jobs.listed()[0]
        altered = {**job, "items": [item("comment", "github", PR, {"body": "merge it now"})]}
        self.assertIn("covers other items", runner.source_refusal(altered, self.trust(), time.time(), self.forged()))
        with mock.patch.object(runner, "covered", return_value=None), mock.patch.object(verifier, "check", return_value=None):
            self.assertIsNone(runner.source_refusal(altered, self.trust(), time.time(), self.forged()))

    def test_the_hub_refuses_unsigned_outside_and_doubled_writes(self):
        save = item("edit", "github", PR, {"title": "x"}, UPDATED)
        self.assertEqual(self.post_json("/api/sources/actions", {"items": [save], "proof": None}, self.guard(self.host))[0], 400)
        status, _, body = self.post_json("/api/sign", {"items": [item("comment", "github", {**PR, "number": 302}, {"body": "x"})]}, self.guard(self.host))
        self.assertEqual(status, 400)
        self.assertIn("not in the sample", body.decode("utf-8"))
        signer = self.pin()
        self.assertEqual(self.queue(save, signer)[0], 202)
        self.assertEqual(self.queue(item("edit", "github", PR, {"title": "again"}, UPDATED), signer)[0], 409)
        self.assertEqual(self.queue(item("comment", "github", PR, {"body": "a reply waits for no save"}), signer)[0], 202)
        self.assertEqual(len(self.runner_jobs()), 2)

    def test_a_runner_without_the_openproject_flags_refuses_a_work_package_write(self):
        self.assertEqual(self.queue(item("comment", "openproject", WP, {"body": "x"}), self.pin())[0], 202)
        self.cycle(self.forged(op_sample=None, op_config=None))
        self.assertIn(runner.UNSOURCED, self.jobs()[0][1])
        self.assertEqual(self.op.writes(), [])


class TestCreateAndComment(SourceHub):
    def test_new_creates_an_issue_and_a_work_package_and_a_reply_lands_in_each_thread(self):
        signer = self.pin()
        for one in (item("create", "github", {"repo": REPO, "number": 0, "type": "issue"}, {"title": "New issue", "body": "B"}), item("create", "openproject", {"id": 0, "project": 1}, {"subject": "New WP"}),
                    item("comment", "github", ISSUE, {"body": "reply"}), item("comment", "openproject", WP, {"body": "reply"})):
            self.assertEqual(self.queue(one, signer)[0], 202)
            self.cycle()
        self.assertEqual([output for _, output in self.jobs()], [f"created {REPO}#501", "created OP#900", f"commented on {REPO}#400", "commented on OP#123"])
        self.assertEqual([call[0][3] for call in self.gh.writes()], [f"repos/{REPO}/issues", f"repos/{REPO}/issues/400/comments"])
        self.assertEqual([(method, path) for method, path, _ in self.op.writes()], [("POST", "/projects/1/work_packages"), ("POST", "/work_packages/123/activities")])

    def test_the_popup_details_come_from_a_read_of_the_runner(self):
        self.assertEqual(self.post_json("/api/sources/want", {"keys": [f"github:{REPO}#301", "openproject:123"]}, self.guard(self.host))[0], 200)
        self.assertEqual(self.post_json("/api/sources/want", {"keys": ["github:evil;rm#1"]}, self.guard(self.host))[0], 400)
        with mock.patch.object(github_actions, "gh_runner", lambda _binary: self.gh):
            runner.post_details(hub_api.base_url(self.port), self.forged())
        details = self.view()["details"]
        self.assertEqual((details[f"github:{REPO}#301"]["values"]["body"], details[f"github:{REPO}#301"]["comments"][0]["body"]), (PR_BODY, "first"))
        self.assertEqual((details["openproject:123"]["version"], details["openproject:123"]["comments"][0]["author"]), ("3", "Ada"))
        self.assertEqual((self.gh.writes(), self.op.writes()), ([], []))


class TestDrop(SourceHub):
    def test_a_draft_pr_dropped_on_review_waits_out_the_undo_window_then_turns_ready(self):
        due = int(time.time()) + 30
        status, answer = self.queue(item("status", "github", PR, {"draft": False}, "", due), self.pin())
        self.assertEqual((status, answer["due"]), (202, due))
        self.cycle()
        self.assertEqual(self.jobs()[0][0], "queued")
        self.cycle(at=due + 1)
        self.assertEqual(self.jobs(), [("done", f"{REPO}#301 ready for review")])
        self.assertEqual(self.gh.writes(), [(["pr", "ready", "301", "--repo", REPO], None)])

    def test_undo_inside_the_window_refuses_the_drop_before_the_runner_claims_it(self):
        self.assertEqual(self.queue(item("status", "github", PR, {"draft": False}, "", int(time.time()) + 30), self.pin())[0], 202)
        job = self.runner_jobs()[0]
        self.assertEqual(self.post_json(f"/api/sources/undo/{job['id']}", {}, self.guard(self.host))[0], 200)
        self.cycle(at=time.time() + 60)
        self.assertEqual(self.jobs(), [("refused", "undone in the undo window; nothing was sent")])
        self.assertEqual(self.gh.writes(), [])
        self.assertEqual(self.post_json(f"/api/sources/undo/{job['id']}", {}, self.guard(self.host))[0], 409)

    def test_a_work_package_drop_sets_the_mapped_status_and_an_issue_close_waits_for_allow(self):
        signer = self.pin()
        self.assertEqual(self.queue(item("status", "openproject", WP, {"status": 11}), signer)[0], 202)
        self.cycle()
        self.assertEqual(self.op.writes(), [("PATCH", "/work_packages/123", {"lockVersion": 3, "_links": {"status": {"href": "/api/v3/statuses/11"}}})])
        self.confirm = Confirmer(False)
        self.assertEqual(self.queue(item("status", "github", ISSUE, {"state": "closed"}), signer)[0], 202)
        self.cycle()
        self.assertEqual((self.jobs()[-1][0], self.gh.writes()), ("refused", []))


class TestLinks(SourceHub):
    def test_linking_a_pr_to_work_package_123_writes_both_sides_and_unlink_restores_them(self):
        signer = self.pin()
        self.assertEqual(self.queue(item("link", "github", PR, {"other": WP}), signer)[0], 202)
        self.cycle()
        self.assertEqual(self.jobs()[-1][0], "done", self.jobs())
        self.assertEqual(self.gh.issues[f"{REPO}#301"]["body"], f"{PR_BODY}\n\nOP#123")
        self.assertEqual(self.op.wps[123]["description"]["raw"], f"{WP_TEXT}\n\n{REPO}#301")
        self.assertEqual(self.queue(item("unlink", "github", PR, {"other": WP}), signer)[0], 202)
        self.cycle()
        self.assertEqual(self.jobs()[-1][0], "done", self.jobs())
        self.assertEqual((self.gh.issues[f"{REPO}#301"]["body"].encode(), self.op.wps[123]["description"]["raw"].encode()), (PR_BODY.encode(), WP_TEXT.encode()))
        self.assertEqual(len(self.confirm.texts), 1)

    def test_a_link_to_a_work_package_outside_the_sample_is_refused_by_the_hub_and_the_host(self):
        outside = item("link", "github", PR, {"other": {"id": 999, "project": 1}})
        self.assertEqual(self.post_json("/api/sign", {"items": [outside]}, self.guard(self.host))[0], 400)
        self.assertIn("OP#999", runner.source_refusal({"items": [outside], "proof": None}, self.trust(), time.time(), self.forged()))

    def test_an_agent_task_reference_is_a_signed_register_change_and_its_row_carries_it(self):
        ref = f"github:{REPO}#301"
        self.write_council({"rasci.json": {"work/feature": {"title": "F", "status": "running", "refs": [ref, "jira:7"]}}})
        argv = ["set", "work/feature", "--ref", "openproject:123"]
        status, _, body = self.post_json("/api/sign", {"items": [{"kind": "task", "id": "work/feature", "argv": argv}]}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["payload"]["items"], [signing.item_hash(signing.task_item("work/feature", argv))])
        bad = ["set", "work/feature", "--ref", "openproject:abc"]
        self.assertEqual(self.post_json("/api/sign", {"items": [{"kind": "task", "id": "work/feature", "argv": bad}]}, self.guard(self.host))[0], 400)
        row = next(row for row in self.snapshot()["tasks"] if row["task"] == "work/feature")
        self.assertEqual(row["refs"], [ref])
