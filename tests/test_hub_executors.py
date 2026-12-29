from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import shlex
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

import hub_support
from hub_case import HubCase
from hub_support import (
    ASK,
    GIT_ENV,
    PAGE,
    PRESENT,
    TREE,
    runner,
    signing,
    verifier,
)
from kvb_orchestrator import batches, rules, skill_scripts
from stubs import STUBS, stub
from test_hub_operator_tasks import rules_dir

staged_diff = importlib.import_module("staged_diff")
approval = importlib.import_module("approval")

# An import named key trips F402: test_rules_are_signed_once_and_checked_by_the_executor rebinds it in a comprehension.
key = hub_support.key


def _greeting() -> str:
    """Returns:
        The command of a row that starts hello-world.sh only while it has the
        sha256 the command names.
    """
    script = STUBS / "hub/runner/hello-world.sh"
    line = shlex.quote(f"{hashlib.sha256(script.read_bytes()).hexdigest()}  {script}")
    return shlex.join(["bash", "-c", f"echo {line} | sha256sum --check --status && exec sh {shlex.quote(str(script))}"])


class TestHubExecutors(HubCase):
    def trust(self, name: str) -> verifier.Trust:
        return verifier.Trust(approvers=self.approvers, replay=self.replay / f"{name}.json", origin=self.origin)

    def test_an_operator_row_with_an_invisible_format_character_is_never_offered_for_a_signature(self):
        rows = {
            "operator/bidi": (f"echo safe{chr(0x202E)} && rm -rf ~", str(self.outside)),
            "operator/zero": (f"make{chr(0x200B)} test", str(self.outside)),
            "operator/dir": ("make test", f"{self.outside}{chr(0x2066)}"),
            "operator/plain": ("make test", str(self.outside)),
        }
        self.write_council({"rasci.json": {task: {"title": command, "workdir": workdir, "description": "run it", "check": "manual", "status": "queued", "roles": {}} for task, (command, workdir) in rows.items()}})
        self.pin()
        for task, code in (("operator/bidi", "U+202E"), ("operator/zero", "U+200B"), ("operator/dir", "U+2066")):
            with self.subTest(task=task):
                entry = self.entry("operator", task, "", hashlib.sha256(rows[task][0].encode()).hexdigest())
                status, _, body = self.post_json("/api/sign", {"items": [entry]}, self.guard(self.host))
                self.assertEqual(status, 400)
                self.assertIn(code, body.decode("utf-8"))
        plain = self.entry("operator", "operator/plain", "", hashlib.sha256(b"make test").hexdigest())
        self.assertEqual(len(self.prepare([plain])["payload"]["items"]), 2)

    def test_the_runner_runs_only_signed_commands_once(self):
        command = _greeting()
        register = {
            "operator/greet": {"title": command, "workdir": str(self.outside), "description": "say hi", "check": "manual", "status": "queued", "roles": {}},
            "operator/decide": {"title": "pick a name", "workdir": str(self.outside), "check": "decision", "status": "queued", "roles": {}},
        }
        self.write_council({"rasci.json": register})
        items = {item["id"]: item for item in self.snapshot()["inbox"]}
        greet = items["operator/greet"]
        digest = hashlib.sha256(command.encode()).hexdigest()
        self.assertEqual((greet["runnable"], greet["sha256"], items["operator/decide"]["runnable"]), (True, digest, False))
        self.assertEqual(self.approve([self.entry("operator", "operator/greet", "", "0" * 64)], None)[0], 409)
        self.assertEqual(self.approve([self.entry("operator", "operator/decide", "", "")], None)[0], 400)
        self.assertEqual(self.approve([self.entry("operator", "operator/greet", "", digest)], None)[0], 400)
        self.assertEqual(self.call("GET", "/api/runner/jobs", None, {"Host": self.host})[0], 403)
        self.assertEqual(self.call("GET", "/api/runner/jobs", None, self.guard(self.host))[0], 403)
        signer = self.pin()
        greeting = [self.entry("operator", "operator/greet", "", digest)]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(greeting, self.signed(greeting, signer))[0], 202)
            self.settle(lambda: self.runner_jobs() != [])
        queued = self.runner_jobs()
        self.assertEqual([(job["task"], job["command"], job["directory"], job["sha256"]) for job in queued], [("operator/greet", command, str(self.outside), digest)])
        proof = queued[0]["proof"]
        self.assertIn(signing.item_hash(signing.operator_item("operator/greet", command, str(self.outside))), proof["payload"]["items"])
        row = next(item for item in self.snapshot()["inbox"] if item["id"] == "operator/greet")
        self.assertEqual((row["runnable"], row["job"]["status"]), (False, "queued"))
        self.run_runner()
        job = self.snapshot()["jobs"][-1]
        self.assertEqual((job["status"], job["code"], job["output"]), ("done", 0, "hello\nworld\n"))
        self.assertNotIn("proof", job)
        self.assertEqual(self.scripts.calls[-1], (skill_scripts.OPERATOR_SCRIPT, ["ran", "greet", f"--command={command}", f"--dir={self.outside}"]))
        claim = {**self.client(), "Content-Type": "application/json"}
        self.assertEqual(self.call("POST", f"/api/runner/{job['id']}/claim", b"{}", claim)[0], 409)
        self.assertEqual(self.call("POST", f"/api/runner/{job['id']}/claim", b"{}", {**self.guard(self.host), "Content-Type": "application/json"})[0], 403)
        stranger = key(-8, "stranger").proof(proof["payload"], self.origin)
        forged = (
            ("echo evil", str(self.outside), proof, "does not list this item"),
            (command, "/", proof, "does not list this item"),
            (command, str(self.outside), proof, "already used"),
            (command, str(self.outside), None, "no signature"),
            (command, str(self.outside), stranger, "not pinned"),
        )
        for text, directory, relayed, reason in forged:
            with self.subTest(command=text, directory=directory, reason=reason):
                fields = {"task": "operator/greet", "command": text, "directory": directory, "sha256": digest, "status": "queued", "proof": relayed}
                tampered = self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})
                self.run_runner()
                record = self.httpd.hub.jobs.get(tampered["id"])
                self.assertEqual(record["status"], "refused")
                self.assertTrue(record["output"].startswith(runner.REFUSED), record["output"])
                self.assertIn(reason, record["output"])
        self.assertEqual([args[0] for script, args in self.scripts.calls if script == skill_scripts.OPERATOR_SCRIPT], ["ran", *["refused"] * len(forged)])
        self.approvers.unlink()
        job = {"task": "operator/greet", "command": command, "directory": str(self.outside), "proof": proof}
        self.assertIn("no key is pinned", runner.refusal(job, self.trust("other"), time.time()))
        reports, host = [], runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS)
        self.assertEqual(runner.execute({"command": "exit 3", "directory": str(self.outside)}, host, reports.append), 3)
        self.assertEqual(reports[-1], {"output": "", "code": 3, "refused": False})
        self.assertEqual(runner.execute({"command": "true", "directory": str(self.outside)}, host, reports.append), 0)
        self.assertEqual(reports[-1], {"output": "", "code": 0, "refused": False, "checked": None})
        self.assertEqual(runner.execute({"command": "true", "directory": str(self.outside)}, host._replace(shell=str(self.outside)), reports.append), 127)

    def test_the_runner_keeps_a_row_open_whose_check_fails_on_the_host_after_exit_0(self):
        command = "echo pushed"
        register = {"operator/push": {"title": command, "workdir": str(self.outside), "description": "push", "check": f"absent:{self.outside}", "status": "queued", "roles": {}}}
        self.write_council({"rasci.json": register})
        digest = hashlib.sha256(command.encode()).hexdigest()
        signer = self.pin()
        push = [self.entry("operator", "operator/push", "", digest)]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(push, self.signed(push, signer))[0], 202)
            self.settle(lambda: self.runner_jobs() != [])
        self.run_runner()
        job = self.snapshot()["jobs"][-1]
        self.assertEqual((job["status"], job["code"], job["output"]), ("done", 0, "pushed\n"))
        self.assertEqual(self.scripts.calls[-1], (skill_scripts.OPERATOR_SCRIPT, ["ran", "push", f"--command={command}", f"--dir={self.outside}", "--check-failed"]))
        host = runner.Host(shell=str(self.shell), operator=hub_support.OPERATOR, council=self.council, markers=self.state / runner.MARKERS)
        self.assertIs(runner.checked({"task": "operator/push"}, host), False)
        self.assertIsNone(runner.checked({"task": "operator/missing"}, host))
        self.assertIsNone(runner.checked({"task": "operator/push"}, host._replace(shell=str(self.outside / "no-shell"))))
        marking = stub("touch-ran.sh", self.outside / "marking-shell")
        for task in ("operator/x\\'\"; id #", "operator/Push", "review/push", "push", None):
            with self.subTest(task=task):
                self.assertIsNone(runner.checked({"task": task}, host._replace(shell=str(marking))))
        self.assertFalse(marking.with_name("marking-shell.ran").exists())
        self.write_council({"rasci.json": {"operator/push": {**register["operator/push"], "check": "manual"}}})
        self.assertIs(runner.checked({"task": "operator/push"}, host), True)

    def test_the_runner_closes_the_output_pipe_on_every_path(self):
        popen, spawned = subprocess.Popen, []
        job = {"command": shlex.join(["sh", str(STUBS / "hub/runner/echo-sleep.sh")]), "directory": str(self.outside)}
        host = runner.Host(shell=str(self.shell), operator=None, council=None, markers=self.state / runner.MARKERS)

        def spawn(*args: object, **kwargs: object) -> subprocess.Popen:
            spawned.append(popen(*args, **kwargs))
            return spawned[-1]

        with mock.patch.object(subprocess, "Popen", spawn), mock.patch.object(runner, "BEAT", 0.05):
            self.assertEqual(runner.execute(job, host, [].append), 0)
            self.assertTrue(spawned[0].stdout.closed)
            self.assertRaises(RuntimeError, runner.execute, job, host, mock.Mock(side_effect=RuntimeError("the hub is gone")))
        self.settle(lambda: spawned[1].stdout.closed)
        self.assertEqual(spawned[1].wait(10), 0)

    def test_rules_are_signed_once_and_checked_by_the_executor(self):
        now = time.time()
        rule = {"kind": "ask", "tool": "Bash", "pattern": "make *", "scope": "/repo*", "expires": now + 3600}
        for payload in (
            {**rule, "expires": now - 1},
            {**rule, "expires": now + 400 * 86400},
            {**rule, "tool": ""},
            {**rule, "kind": "review"},
            {**rule, "pattern": " "},
            {**rule, "scope": "two\nlines"},
            {key: value for key, value in rule.items() if key != "scope"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.post_json("/api/rules/sign", payload, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json("/api/rules/sign", rule, self.client())[0], 403)
        signer = self.pin()

        def prepared(fields: dict) -> dict:
            status, _, body = self.post_json("/api/rules/sign", fields, self.guard(self.host))
            self.assertEqual(status, 200, body)
            return json.loads(body)

        def created(payload: dict, assertion: dict | None) -> tuple[int, dict, bytes]:
            return self.post_json("/api/rules", {"rule": payload, "assertion": assertion, "enabled": True}, self.guard(self.host))

        ask_rule = prepared(rule)
        self.assertEqual((ask_rule["sign"], ask_rule["challenge"], ask_rule["credentials"]), (True, signing.challenge(ask_rule["payload"]), [signer.id]))
        signed = signer.assertion(ask_rule["payload"], self.origin, "localhost", PRESENT, 0)
        for payload, assertion in (
            (ask_rule["payload"], None),
            (ask_rule["payload"], {}),
            (ask_rule["payload"], key(-8, "stranger").assertion(ask_rule["payload"], self.origin, "localhost", PRESENT, 0)),
            ({**ask_rule["payload"], "kinds": ["ask", "review"]}, signed),
            ({**ask_rule["payload"], "expires": now + 400 * 86400}, signed),
            ({**ask_rule["payload"], "id": "x"}, signed),
        ):
            with self.subTest(payload=payload):
                self.assertEqual(created(payload, assertion)[0], 400)
        self.assertEqual(self.post_json("/api/rules", {"rule": ask_rule["payload"], "assertion": signed, "enabled": True}, self.client())[0], 403)
        asks = json.loads(created(ask_rule["payload"], signed)[2])
        self.assertEqual(created(ask_rule["payload"], signed)[0], 409)
        review_rule = prepared({"kind": "review", "tool": "", "pattern": "feature/*", "scope": "/repo/*", "expires": now + 3600})
        self.assertEqual(created(review_rule["payload"], signer.assertion(review_rule["payload"], self.origin, "localhost", PRESENT, 0))[0], 201)
        decision_rule = prepared({"kind": "decision", "tool": "", "pattern": "*", "scope": "*", "expires": now + 3600})
        self.assertTrue(decision_rule["sign"])
        self.assertEqual(created(decision_rule["payload"], signed)[0], 400)
        self.assertEqual(created(decision_rule["payload"], None)[0], 400)
        self.assertEqual(created(decision_rule["payload"], signer.assertion(decision_rule["payload"], self.origin, "localhost", PRESENT, 0))[0], 201)
        forged_rule = prepared({**rule, "pattern": "cargo *"})
        self.assertEqual(created(forged_rule["payload"], key(-8, "stranger").assertion(forged_rule["payload"], self.origin, "localhost", PRESENT, 0))[0], 400)
        self.assertEqual(sorted((entry["kind"], entry["signed"]) for entry in self.snapshot()["rules"]), [("ask", True), ("decision", True), ("review", True)])
        with mock.patch.object(batches, "UNDO", 0.05):
            matched = self.create_ask(ASK)
            risky = self.create_ask({**ASK, "command": "make deploy && git push"})
            other = self.create_ask({**ASK, "tool": "Edit"})
            outside = self.create_ask({**ASK, "cwd": "/elsewhere"})
            cargo = self.create_ask({**ASK, "command": "cargo build"})
            green = self.request("feat: auto", "")
            red = self.tool("review_request", {**self.arguments("feat: red", "", self.page("red.html", PAGE)), **self.branched("feature/red"), "gate": "fail"})["structuredContent"]["id"]
            chosen = self.decision("Wait")
            plain = self.decision("")
            self.settle(lambda: self.ask_status(matched, "0") == "allowed")
            self.settle(lambda: self.status(green) == "approved")
            self.settle(lambda: self.choice(chosen) == "Wait")
            self.drained()
        self.assertEqual([self.ask_status(ask, "0") for ask in (risky, other, outside, cargo)], ["pending", "pending", "pending", "pending"])
        self.assertEqual((self.status(red), self.choice(plain)), ("pending", None))
        self.assertEqual(len(self.events("kinds=rule")["events"]), 3)
        hook = self.trust("hook")
        verifier.check(json.loads(self.get(f"/api/asks/{matched}?wait=0")[2])["proof"], signing.ask_item(matched, "Bash", "make deploy", "/repo", "s1"), "", hook, time.time())
        relayed = json.loads(self.get(f"/api/reviews/{green}")[2])["proof"]
        commit = signing.review_item(green, "/repo/.git", "/repo/.worktrees/feature/x", "feature/x", TREE, "")
        verifier.check(relayed, commit, "pass", self.trust("commit"), time.time())
        with self.assertRaisesRegex(signing.Refused, "does not match"):
            verifier.check(relayed, commit, "fail", self.trust("commit"), time.time())
        self.assertEqual(self.call("POST", f"/api/rules/{asks['id']}/disable", b"", self.guard(self.host))[0], 200)
        with mock.patch.object(batches, "UNDO", 0.05):
            later = self.create_ask(ASK)
            self.drained()
        self.assertEqual(self.ask_status(later, "0"), "pending")
        self.assertEqual(self.call("POST", f"/api/rules/{asks['id']}/delete", b"", self.guard(self.host))[0], 200)
        self.assertEqual(self.call("POST", f"/api/rules/{asks['id']}/delete", b"", self.guard(self.host))[0], 404)
        stored = {**asks, "enabled": True}
        subject = {"item": signing.ask_item(later, "Bash", "make deploy", "/repo", "s1"), "gate": ""}
        self.assertTrue(rules.rule_matches(stored, "ask", subject, now))
        self.assertFalse(rules.rule_matches({**stored, "expires": now - 1}, "ask", subject, now))
        self.assertFalse(rules.rule_matches({**stored, "proof": None}, "ask", subject, now))
        self.assertFalse(rules.rule_matches(stored, "ask", subject, stored["proof"]["payload"]["expires"] + 1))

    def staged_review(self) -> tuple[Path, str, str]:
        repo = self.outside / "repo"
        repo.mkdir()
        self.git(repo, "init", "--quiet", "--initial-branch", "feature/x")
        (repo / "a.txt").write_text("one\n", encoding="utf-8")
        self.git(repo, "add", "a.txt")
        tree = self.git(repo, "write-tree").strip()
        common = self.git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        top = self.git(repo, "rev-parse", "--show-toplevel").strip()
        self.masking = rules_dir(self.outside)
        with mock.patch.object(staged_diff, "CACHE", self.outside / "rules-cache.json"):
            diff, sealed, files = staged_diff.tree_review(repo, tree, self.masking)
        arguments = {**self.arguments("feat: signed", "", self.page("signed.html", PAGE)), "repo": common, "worktree": top, "tree": tree, "diff": diff, "sealed": sealed, "files": files, "rules_sha256": staged_diff.rules_digest(self.masking)}
        return repo, self.tool("review_request", arguments)["structuredContent"]["id"], tree

    def approve_review(self, review_id: str) -> None:
        signer = self.pin()
        entries = [self.entry("review", review_id, "", "")]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(entries, self.signed(entries, signer))[0], 202)
            self.settle(lambda: self.status(review_id) == "approved")

    def verify(self, repo: Path, review_id: str, replay: Path, record: Path | None = None) -> subprocess.CompletedProcess:
        """Args:
            replay: the commit check's replay file.
            record: the review_wait answer to verify instead of the hub's.

        Returns:
            approval.verify_commit() under the fixture rules in repo as its
            exit code, stdout and stderr.
        """
        args = argparse.Namespace(port=self.port, approvers=self.approvers, replay=replay, review=review_id, gate="pass", record=record)
        here = os.getcwd()
        try:
            with mock.patch.dict(os.environ, GIT_ENV), mock.patch.object(staged_diff, "CACHE", self.outside / "rules-cache.json"):
                os.chdir(repo)
                return subprocess.CompletedProcess([], 0, approval.verify_commit(args, self.masking, self.outside / "commits.json"), "")
        except approval.Refused as error:
            return subprocess.CompletedProcess([], 1, "", f"refused: {error}")
        finally:
            os.chdir(here)

    def test_the_commit_check_verifies_the_staged_tree_before_a_commit(self):
        repo, review_id, tree = self.staged_review()
        replay = self.replay / "commit.json"
        done = self.verify(repo, review_id, replay)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("the review is pending", done.stderr)
        self.approve_review(review_id)
        (repo / "a.txt").write_text("two\n", encoding="utf-8")
        self.git(repo, "add", "a.txt")
        done = self.verify(repo, review_id, replay)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"is not the reviewed tree {tree}", done.stderr)
        (repo / "a.txt").write_text("one\n", encoding="utf-8")
        self.git(repo, "add", "a.txt")
        done = self.verify(repo, review_id, replay)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"tree {tree} on feature/x", done.stdout)
        done = self.verify(repo, review_id, replay)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("already used", done.stderr)

    def test_a_sandboxed_agent_verifies_the_record_the_mcp_tool_answered(self):
        repo, review_id, tree = self.staged_review()
        record = self.outside / "record.json"
        replay = (self.replay / "record.json", record)
        self.assertIsNone(self.tool("review_status", {"id": review_id})["structuredContent"]["proof"])
        self.approve_review(review_id)
        answered = self.tool("review_wait", {"id": review_id, "timeout_seconds": 1})["structuredContent"]
        self.assertEqual((answered["status"], answered["tree"]), ("approved", tree))
        for content, reason in (
            ("{not json", "cannot be read as JSON"),
            (json.dumps({**answered, "id": "0" * 16}), f"is not review {review_id}"),
            (json.dumps({**answered, "proof": None}), "no signature"),
        ):
            with self.subTest(reason=reason):
                record.write_text(content, encoding="utf-8")
                done = self.verify(repo, review_id, *replay)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn(reason, done.stderr)
        record.write_text(json.dumps(answered), encoding="utf-8")
        done = self.verify(repo, review_id, *replay)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"tree {tree} on feature/x", done.stdout)


if __name__ == "__main__":
    unittest.main()
