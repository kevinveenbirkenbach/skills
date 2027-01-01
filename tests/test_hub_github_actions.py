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

from _relayed_actions_support import (
    BODY,
    BUS,
    COMMENTS,
    HEAD,
    MOVED,
    OWNERS,
    REPO,
    TITLE,
    Confirmer,
    Gh,
    answering,
    answers,
    github_actions,
    github_sources,
    item,
    sample,
)
from hub_case import HubCase
from hub_support import RUNNER_ONCE, runner, signing, verifier
from stubs import stub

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
        sources = "\n".join(path.read_text(encoding="utf-8") for path in (Path(github_actions.__file__).parents[1] / "kvb_orchestrator").rglob("*.py"))
        self.assertNotIn("GH_TOKEN", sources)
        self.assertNotIn("GITHUB_TOKEN", sources)
        self.assertNotIn('"gh"', sources)
        compose = (Path(github_actions.__file__).parents[1] / "compose.yml").read_text(encoding="utf-8")
        self.assertNotIn("GH_TOKEN", compose)
        self.assertNotIn("GITHUB_TOKEN", compose)


class TestRunnerGithubActions(GithubHub):
    def setUp(self):
        super().setUp()
        self.sample_file = self.write_sample(HEAD, "SUCCESS")
        self.stub = self.outside / "gh"
        self.stub.write_text(STUB, encoding="utf-8")
        self.stub.chmod(0o755)
        self.notify = stub("hub/github/notify-send.sh", self.outside / "notify-send")
        answering(self.notify, "allow")
        self.calls = self.outside / "calls.jsonl"
        (self.outside / "answers.json").write_text(json.dumps({key: list(value) for key, value in answers(HEAD, False).items()}), encoding="utf-8")
        self.audit = self.replay / runner.AUDIT
        self.sources = self.outside / "github-sources.json"
        self.sources.write_text(json.dumps({**github_sources.HOST_DEFAULTS, "owners": OWNERS}), encoding="utf-8")

    def run_github_runner(self, flags: list[str]) -> None:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state)]
        command = [sys.executable, str(RUNNER_ONCE), str(self.masking), "--port", str(self.port), "--interval", "0.1", *trust, *flags, "--once"]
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
        answering(self.notify, "deny")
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
        answering(self.notify, "deny")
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
        job = {"items": [signing.github_item(signing.GithubItem("comment", "evil/core", 400, "issue", "", "", "x", [], []))], "proof": None}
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
