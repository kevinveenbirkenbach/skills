from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from review_support import (
    change,
    fixture,
    git,
    install,
    review,
    session,
    session_home,
    stored_stamp,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DISPATCHER = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "hooks.py"
MERGE_GATE = REPO_ROOT / "skills" / "kvb-git-pr-merge" / "scripts" / "merge_gate.py"
SCRIPTS = {
    "radio": "kvb-org-radio/scripts/radio.py",
    "watch": "kvb-org-organize/scripts/watch.py",
    "queue": "kvb-org-queue/scripts/queue.py",
    "graph": "kvb-agent-optimize/scripts/graph.py",
    "review": "kvb-code-review/scripts/review_hook.py",
    "body": "kvb-git-pr-create/scripts/body.py",
    "merge": "kvb-git-pr-merge/scripts/merge_gate.py",
    "log": "kvb-org-perform/scripts/log.py",
}
PRE_BASH = ["radio", "watch", "queue", "queue", "graph", "review", "body", "merge"]
FAKE = """import json, os, sys
NAME = {name!r}


def main():
    event = json.load(sys.stdin)
    with open(os.environ["HOOK_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps([NAME, sys.argv[1:], event["tool_input"]["command"]]) + "\\n")
    plans = json.loads(os.environ.get("HOOK_PLAN", "{{}}"))
    plan = plans.get(NAME + " " + sys.argv[1], plans.get(NAME, {{}}))
    if plan.get("crash"):
        raise RuntimeError(NAME + " broke")
    if plan.get("out"):
        print(plan["out"])
    if plan.get("err"):
        print(plan["err"], file=sys.stderr)
    if "exit" in plan:
        sys.exit(plan["exit"])
    return plan.get("code", 0)
"""
ASK = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "held command meets an ask rule"}}


class TestHooks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        target = self.root / "kvb-org-organize" / "scripts" / "hooks.py"
        target.parent.mkdir(parents=True)
        shutil.copy(DISPATCHER, target)
        for name, script in SCRIPTS.items():
            path = self.root / script
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(FAKE.format(name=name), encoding="utf-8")
        self.log = self.root / "log.jsonl"

    def dispatch(self, sub: str, plan: dict) -> subprocess.CompletedProcess:
        self.log.unlink(missing_ok=True)
        event = json.dumps({"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "make test"}})
        env = {**os.environ, "HOOK_LOG": str(self.log), "HOOK_PLAN": json.dumps(plan)}
        return subprocess.run(["/usr/bin/python3", "-I", str(self.root / "kvb-org-organize" / "scripts" / "hooks.py"), sub], input=event, env=env, capture_output=True, text=True, timeout=60, check=False)

    def ran(self) -> list[list]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_each_event_runs_its_handlers_in_order_with_the_same_event_and_their_own_subcommand(self):
        self.assertEqual(self.dispatch("pre-bash", {}).returncode, 0)
        self.assertEqual(self.ran(), [
            ["radio", ["block"], "make test"], ["watch", ["block"], "make test"], ["queue", ["block"], "make test"], ["queue", ["gate"], "make test"],
            ["graph", ["hook"], "make test"], ["review", ["hook"], "make test"], ["body", ["hook"], "make test"], ["merge", ["hook"], "make test"],
        ])
        self.assertEqual(self.dispatch("post-bash", {}).returncode, 0)
        self.assertEqual(self.ran(), [["watch", ["watch"], "make test"], ["log", ["persist"], "make test"]])
        self.assertEqual(self.dispatch("pre-agent", {}).returncode, 0)
        self.assertEqual(self.ran(), [["queue", ["gate"], "make test"]])

    def test_a_script_serving_two_handlers_runs_its_module_code_once(self):
        queue = self.root / SCRIPTS["queue"]
        queue.write_text(f"with open({str(self.log)!r} + '.imports', 'a') as seen:\n    seen.write('x')\n{queue.read_text(encoding='utf-8')}", encoding="utf-8")
        self.assertEqual(self.dispatch("pre-bash", {}).returncode, 0)
        self.assertEqual(Path(f"{self.log}.imports").read_text(encoding="utf-8"), "x")
        self.assertEqual([argv for name, argv, _ in self.ran() if name == "queue"], [["block"], ["gate"]])

    def test_exit_two_blocks_with_the_text_of_every_blocking_handler_after_all_ran(self):
        done = self.dispatch("pre-bash", {"watch": {"code": 2, "err": "watch: disk full"}, "queue block": {"exit": 2, "err": "queue: through the queue"}, "graph": {"out": json.dumps({"systemMessage": "graph"})}})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "watch: disk full\nqueue: through the queue\n"))
        self.assertEqual([name for name, _, _ in self.ran()], PRE_BASH)

    def test_a_crash_leaves_the_other_handlers_running_and_their_answers_merged(self):
        context = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "watch: alert"}}
        done = self.dispatch("pre-bash", {"radio": {"crash": True}, "watch": {"out": json.dumps(context)}, "queue block": {"out": json.dumps(ASK)}, "graph": {"out": json.dumps({"systemMessage": "graph: notice"})}})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("RuntimeError: radio broke", done.stderr)
        self.assertEqual([name for name, _, _ in self.ran()], PRE_BASH)
        self.assertEqual(json.loads(done.stdout), {
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "watch: alert", "permissionDecision": "ask", "permissionDecisionReason": "held command meets an ask rule"},
            "systemMessage": "graph: notice",
        })

    def test_a_single_answer_passes_through_unchanged_and_plain_text_goes_to_stderr(self):
        done = self.dispatch("pre-bash", {"queue block": {"out": json.dumps(ASK)}, "graph": {"out": "plain words"}})
        self.assertEqual((done.returncode, json.loads(done.stdout)), (0, ASK))
        self.assertEqual(done.stderr, "plain words\n")

    def test_a_missing_handler_is_skipped_and_an_unknown_event_is_refused(self):
        (self.root / SCRIPTS["queue"]).unlink()
        self.assertEqual(self.dispatch("pre-bash", {}).returncode, 0)
        self.assertEqual([name for name, _, _ in self.ran()], [name for name in PRE_BASH if name != "queue"])
        refused = self.dispatch("stop", {})
        self.assertEqual(refused.returncode, 1)
        self.assertIn("usage: hooks.py pre-bash|post-bash", refused.stderr)


class TestReviewHook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = install(self.root, with_quality=True)
        shutil.rmtree(self.root / "skills" / "kvb-org-queue")
        target = self.root / "skills" / "kvb-org-organize" / "scripts" / "hooks.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(DISPATCHER, target)
        self.repo = fixture(self.root)
        self.target = f"range {git(self.repo, 'rev-parse', '@{u}').strip()}..HEAD"

    def dispatch(self, command: str) -> subprocess.CompletedProcess:
        event = json.dumps({"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}})
        hooks = self.root / "skills" / "kvb-org-organize" / "scripts" / "hooks.py"
        return subprocess.run(["/usr/bin/python3", "-I", str(hooks), "pre-bash"], input=event, env=self.env, capture_output=True, text=True, timeout=60, check=False)

    def push_row(self, check: str, command: str = "gipsn") -> str:
        return f"/x/kvb-org-operator/scripts/operator.py add skills-push --dir {self.repo} --command {shlex.quote(command)} --reason 'push it' --check {check}"

    def ok(self, *args: str) -> str:
        done = review(self.root, self.env, *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def stamp_clean(self) -> None:
        self.ok("run", "--repo", str(self.repo), "--target", self.target, "--occasion", "merge", "--task", "work/review")
        empty = self.root / "empty.json"
        empty.write_text("[]", encoding="utf-8")
        for lens in ("standards", "legal", "autonomy"):
            self.ok("record", "--repo", str(self.repo), "--target", self.target, "--lens", lens, "--findings", str(empty), "--occasion", "merge")
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target, "--occasion", "merge")

    def test_a_push_row_without_a_clean_stamp_is_refused(self):
        done = self.dispatch(self.push_row(f"pushed:{self.repo}"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("kvb-code-review: no clean review for tree", done.stderr)

    def test_a_clean_stamp_lets_the_push_row_through_until_the_tree_changes(self):
        self.stamp_clean()
        self.assertEqual(self.dispatch(self.push_row(f"pushed:{self.repo}")).returncode, 0)
        change(self.repo, {"src/app.py": "VALUE = 8\n"}, "later")
        self.assertEqual(self.dispatch(self.push_row(f"pushed:{self.repo}")).returncode, 2)

    def test_a_stamp_that_holds_no_object_refuses_instead_of_crashing_open(self):
        self.stamp_clean()
        stored_stamp(self.root, git(self.repo, "rev-parse", "HEAD^{tree}").strip(), [])
        done = self.dispatch(self.push_row(f"pushed:{self.repo}"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("holds no JSON object", done.stderr)

    def test_other_commands_and_other_rows_pass_untouched(self):
        for command in ("git status", self.push_row("manual", "make install"), f"echo pushed:{self.repo}", "git push origin master"):
            self.assertEqual(self.dispatch(command).returncode, 0, command)

    def test_a_row_whose_command_pushes_needs_the_stamp_whatever_its_check(self):
        commands = ("gipsn", "git push --no-verify origin HEAD:refs/heads/x", "git -c x=y push", "/usr/bin/git-sign-push", 'sh -c "git push"', "bash -c 'cd x && sh -c \"git push\"'")
        rows = [self.push_row("manual", command) for command in commands]
        for row in rows:
            done = self.dispatch(row)
            self.assertEqual(done.returncode, 2, row)
            self.assertIn("no clean review for tree", done.stderr)
        self.stamp_clean()
        for row in rows:
            self.assertEqual(self.dispatch(row).returncode, 0, row)

    def waiver(self) -> str:
        question = json.loads(self.ok("question", "--repo", str(self.repo)))["question"]
        return f"Choice for decision d1 ({question}): Waive"

    def waived(self, answer: str, signed: dict) -> None:
        path = self.root / "hub-answer.json"
        path.write_text(json.dumps(signed), encoding="utf-8")
        self.ok("waive", "--repo", str(self.repo), "--message", "m1", "--answer", answer, "--agent", "Skills", "--hub", str(path))

    def test_a_waiver_passes_only_while_the_sessions_door_reaches_a_hub_that_verifies_it(self):
        answer = self.waiver()
        self.env = session_home(self.root, self.env)
        with session(self.root, {"m1": (answer, "Skills")}) as spend:
            self.waived(answer, spend("m1", answer))
            self.assertEqual(self.dispatch(self.push_row(f"pushed:{self.repo}")).returncode, 0)
        gone = self.dispatch(self.push_row(f"pushed:{self.repo}"))
        self.assertEqual(gone.returncode, 2)
        self.assertIn("no agent session's MCP proxy", gone.stderr)

    def test_a_waiver_the_hub_never_spent_or_spent_for_another_session_never_verifies(self):
        answer = self.waiver()
        self.env = session_home(self.root, self.env)
        forged = {"match": True, "id": "m1", "to": "Skills", "text": answer, "confirmed": "2026-12-09T00:00:00+00:00"}
        self.waived(answer, forged)
        for signed, bound, reason in (({}, "Skills", "no match"), ({"m1": (answer, "Skills")}, "Stage", "bound to 'Stage'")):
            with self.subTest(bound=bound), session(self.root, signed, bound):
                done = self.dispatch(self.push_row(f"pushed:{self.repo}"))
                self.assertEqual(done.returncode, 2)
                self.assertIn("the waiver did not verify", done.stderr)
                self.assertIn(reason, done.stderr)

    def test_a_waiver_outside_every_agent_session_is_refused(self):
        answer = self.waiver()
        self.waived(answer, {"match": True, "id": "m1", "to": "Skills", "text": answer, "confirmed": "2026-12-09T00:00:00+00:00"})
        self.env = {**self.env, "XDG_RUNTIME_DIR": str(self.root / "terminal-run")}
        with session(self.root, {"m1": (answer, "Skills")}):
            done = self.dispatch(self.push_row(f"pushed:{self.repo}"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("no agent session's MCP proxy", done.stderr)


class TestMergeGateHook(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        gh = self.base / "gh"
        gh.write_text("#!/usr/bin/python3\nimport os, sys\nsys.stdout.write(open(os.environ['FAKE_PULL'], encoding='utf-8').read() if sys.argv[2] == 'graphql' else '{\"total_count\": 0, \"workflow_runs\": []}')\n", encoding="utf-8")
        gh.chmod(0o755)
        self.answer = self.base / "pull.json"

    def answering(self, resolved: bool) -> None:
        thread = {"isResolved": resolved, "comments": {"nodes": [{"author": {"login": "coderabbitai"}, "url": "https://gh/t1", "body": "rename it"}]}}
        pull = {"author": {"login": "kevin"}, "mergeStateStatus": "CLEAN", "headRefOid": "0123abc", "baseRef": None, "commits": {"nodes": []}, "reviewThreads": {"nodes": [thread]}, "comments": {"nodes": []}, "reviews": {"nodes": []}, "threadTotal": {"totalCount": 1}, "commentTotal": {"totalCount": 0}, "reviewTotal": {"totalCount": 0}}
        self.answer.write_text(json.dumps({"data": {"repository": {"pullRequest": pull}}}), encoding="utf-8")

    def dispatch(self, command: str) -> subprocess.CompletedProcess:
        event = json.dumps({"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}})
        env = {"PATH": f"{self.base}:/usr/bin:/bin", "HOME": str(self.base), "FAKE_PULL": str(self.answer)}
        return subprocess.run(["/usr/bin/python3", "-I", str(MERGE_GATE), "hook"], input=event, env=env, capture_output=True, text=True, timeout=60, check=False)

    def test_a_merge_row_is_refused_while_a_thread_is_open_and_accepted_once_it_is_resolved(self):
        row = "operator.py add --command " + shlex.quote("gh pr merge 5 --repo o/r --merge --match-head-commit 0123abc") + " --dir /x --check manual"
        self.answering(False)
        done = self.dispatch(row)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("o/r#5 is not ready: thread coderabbitai https://gh/t1 rename it", done.stderr)
        self.answering(True)
        self.assertEqual(self.dispatch(row).returncode, 0)
        self.answering(False)
        self.assertEqual(self.dispatch("operator.py add --command 'make test' --dir /x").returncode, 0)


if __name__ == "__main__":
    unittest.main()
