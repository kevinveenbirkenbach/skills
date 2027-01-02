from __future__ import annotations

import argparse
import importlib
import json
import os
import shlex
import socket
import subprocess
import sys
import threading
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import ASK, HOOK, HOOK_ONCE, OPTIONS, Key, key, signing
from kvb_orchestrator import batches
from stubs import stub
from test_hub_operator_tasks import git, scratch_repo

approval = importlib.import_module("approval")
hub_limits = importlib.import_module("hub_limits")
permission_hook = importlib.import_module("permission_hook")
staged_diff = importlib.import_module("staged_diff")
GH_LINE = "env GH_CONFIG_DIR=/tmp/gh gh api graphql -f query='query { viewer { login } }' --jq '.data.viewer.login'"
UNSET_LINE = "env -u GH_TOKEN gh api graphql -f query='query { viewer { login } }' --jq '.data.viewer.login'"
DIALOG_LINES = (
    'git commit -m "$(git add -A)"', "git commit -m `id`", "git commit -m x; true", "git commit -F msg.txt", "git commit -a", "bash -c 'git commit -am x'", "git com''mit -a",
    "git ship", "git cherry-pick main", "git stash pop", "git stash", "git pull", "git merge --no-ff -m x main", "git rebase main", "git revert --no-edit HEAD", "git am x.patch",
    "git update-ref refs/heads/main HEAD", "git commit-tree HEAD^{tree} -p HEAD -m probe", "/usr/lib/git-core/git-commit -am x", "git ci -am x",
    "git -c include.path=/tmp/claude-1000/x.cfg ci -am x", "GIT_CONFIG_GLOBAL=/tmp/claude-1000/x.cfg git ci -am x", "git -c alias.c=commit c -am x", "git co$(echo)mmit -am x",
    "git co${X}mmit -am x", "git $'\\x63ommit' -am x", "$'\\x67it' commit -am x", "x=gi; ${x}t commit -am x", "git comm?t -am x", "git c[o]mmit -am x", "eval 'git com''mit -am x'",
    "sh -c 'git commit -am x'", "git\tcommit -am x", "git \\\ncommit -am x", "nice gi? commit -am x", "sh -c 'g$(echo)it commit -am x'", "git push '--receive-pack=git co$(echo)mmit -am x' .",
    "git grep '--open-files-in-pager=git-commit -qam x #' -e a", "git push '--receive-pack=git-commit -qam x #' .", "git fetch '--upload-pack=git merge --no-edit side #' .",
    "git ls-remote '--upload-pack=git merge --no-edit side #' .", "git archive --remote=. '--exec=git merge --no-edit side #' HEAD", "git clone -c core.hooksPath=/tmp/claude-1000/h . /tmp/claude-1000/y",
    "git log '--output=.git/hooks/pre-push' --format=%x23", "git branch -f main HEAD~1", "git reset --soft HEAD~1", "git checkout -B main HEAD~1", "git switch -C main HEAD~1",
    "git fetch . HEAD:refs/heads/main", "git push . HEAD:refs/heads/main", "git fetch origin main:main", "git push origin +main", "git tag -a v1 -m x", "git -C /tmp/claude-1000/evil status",
    "git --git-dir=/tmp/claude-1000/evil/.git log", "git --work-tree=/tmp/claude-1000/evil status", "env -C /tmp/claude-1000/evil git log", "git push", "git push -u origin main",
    "git fetch --prune origin", "git add -A", "git restore --staged x", "git rm --cached x", "git mv a b",
)
HIDDEN_INPUTS = ({"command": "git\tcommit -am x", "run_in_background": True}, {"command": "git \\\ncommit -am x", "dangerouslyDisableSandbox": True})


class TestHubAsks(HubCase):
    def first_ask(self) -> dict:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            asks = self.snapshot()["asks"]
            if asks:
                return asks[0]
            time.sleep(0.05)
        self.fail("no ask arrived")

    def hook(self, port: int, timeout: str, payload: dict) -> subprocess.Popen:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "hook.json")]
        command = [sys.executable, str(HOOK_ONCE), str(self.masking), "--port", str(port), "--timeout", timeout, *trust]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write(json.dumps(payload))
        process.stdin.close()
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stderr.close)
        return process

    def finish(self, process: subprocess.Popen) -> tuple[int, str]:
        process.wait(30)
        return process.returncode, process.stdout.read()

    def test_asks_are_created_waited_on_and_decided(self):
        self.claim("s1", "Skills session")
        bad_headers = (
            {"Host": self.host},
            {**self.local(), "X-Kvb-Orchestrator": "0"},
            {**self.local(), "Origin": "http://evil.example"},
            {**self.local(), "Origin": "null"},
            {"Host": "evil.example", "X-Kvb-Orchestrator": "1"},
        )
        for headers in bad_headers:
            with self.subTest(headers=headers):
                self.assertEqual(self.post_json("/api/asks", ASK, headers)[0], 403)
        for payload in ({**ASK, "extra": 1}, {k: v for k, v in ASK.items() if k != "cwd"}, {**ASK, "tool": "two\nlines"}, {**ASK, "timeout": -1}, [1]):
            with self.subTest(payload=payload):
                self.assertEqual(self.post_json("/api/asks", payload, self.local())[0], 400)
        self.assertEqual(self.post_json("/api/asks", ASK, {**self.local(), "Origin": f"http://{self.host}"})[0], 201)
        ask_id = self.create_ask(ASK)
        asks = [row for row in self.snapshot()["asks"] if row["id"] == ask_id]
        self.assertEqual([(row["tool"], row["command"], row["cwd"], row["agent"], row["session"]) for row in asks], [("Bash", "make deploy", "/repo", "Skills", "s1")])
        self.assertEqual(self.ask_status(ask_id, "0.1"), "pending")
        results = []
        waiter = threading.Thread(target=lambda: results.append(self.ask_status(ask_id, "20")))
        waiter.start()
        time.sleep(0.3)
        for headers in ({"Host": self.host, "X-Kvb-Orchestrator": "1"}, {"Host": self.host, "Origin": f"http://{self.host}"}, {**self.guard(self.host), "Origin": "http://evil.example"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/allow", b"", headers)[0], 403)
        signer = key(-7, "main")
        stranger = self.create_ask({**ASK, "command": "make other"})
        for body in (b"", b'{"proof": null}', self.proven([self.entry("ask", stranger, "", "")], signer), b'{"proof": {"payload": {}, "assertion": {}}}'):
            with self.subTest(body=body[:60]):
                self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/allow", body, self.guard(self.host))[0], 400)
        self.assertEqual(self.ask_status(ask_id, "0"), "pending")
        self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/allow", self.proven([self.entry("ask", ask_id, "", "")], signer), self.guard(self.host))[0], 200)
        waiter.join(10)
        self.assertEqual(results, ["allowed"])
        self.assertEqual(self.get(f"/api/asks/{ask_id}?wait=0")[2].count(b'"assertion"'), 1)
        self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/deny", b"", self.guard(self.host))[0], 409)
        other = self.create_ask(ASK)
        self.assertEqual(self.call("POST", f"/api/asks/{other}/deny", b"", self.guard(f"localhost:{self.port}"))[0], 200)
        self.assertEqual(self.ask_status(other, "0"), "denied")
        expired = self.create_ask({**ASK, "timeout": 0})
        self.assertEqual(self.ask_status(expired, "5"), "expired")
        self.assertEqual(self.call("POST", f"/api/asks/{expired}/allow", b"", self.guard(self.host))[0], 409)
        self.assertNotIn(expired, [row["id"] for row in self.snapshot()["asks"]])
        self.assertEqual(self.call("POST", "/api/asks/0123456789abcdef/allow", b"", self.guard(self.host))[0], 404)
        self.assertEqual(self.get("/api/asks/0123456789abcdef?wait=0")[0], 404)
        self.assertEqual(self.get(f"/api/asks/{ask_id}/allow")[0], 405)
        self.assertEqual(self.get(f"/api/asks/{ask_id}?wait=soon")[0], 400)

    def test_the_hook_allows_only_a_valid_signature_and_denies_unsigned(self):
        relayed = []

        def asked(decide: Callable[[str], None]) -> tuple[int, str]:
            process = self.hook(self.port, "20", HOOK)
            ask = self.first_ask()
            self.assertEqual((ask["tool"], ask["command"], ask["cwd"], ask["session"]), ("Bash", "rm -rf node_modules", "/repo", "s1"))
            decide(ask["id"])
            return self.finish(process)

        def deny(ask_id: str) -> None:
            self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/deny", b"", self.guard(self.host))[0], 200)

        def allow_by(signer: Key) -> Callable[[str], None]:
            def allow(ask_id: str) -> None:
                body = self.proven([self.entry("ask", ask_id, "", "")], signer)
                relayed.append(json.loads(body)["proof"])
                self.assertEqual(self.call("POST", f"/api/asks/{ask_id}/allow", body, self.guard(self.host))[0], 200)

            return allow

        def relay(proof: dict | None) -> Callable[[str], None]:
            def compromised(ask_id: str) -> None:
                self.httpd.hub.asks.decide(ask_id, {"status": "allowed", "proof": proof})

            return compromised

        code, out = asked(deny)
        self.assertEqual((code, json.loads(out)), (0, {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "deny", "message": "The operator denied this in the Orchestrator."}}}))
        self.assertEqual(asked(allow_by(key(-7, "main"))), (0, ""))
        self.pin()
        self.assertEqual(asked(allow_by(key(-8, "stranger"))), (0, ""))
        self.assertEqual(asked(relay(None)), (0, ""))
        code, out = asked(allow_by(key(-7, "main")))
        self.assertEqual((code, json.loads(out)), (0, {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}))
        self.assertEqual(asked(relay(relayed[-1])), (0, ""))
        self.assertEqual(self.finish(self.hook(self.port, "0.3", HOOK)), (0, ""))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            closed = probe.getsockname()[1]
        self.assertEqual(self.finish(self.hook(closed, "5", HOOK)), (0, ""))

    def test_the_hook_allows_a_commit_only_under_a_signature_over_the_diff_digest_it_built(self):
        self.claim("s1", "Skills session")
        self.pin()
        repo = scratch_repo(self.outside)
        commit = {**HOOK, "cwd": str(repo), "tool_input": {"command": "git commit -m x"}}

        def granted(swap: dict) -> tuple[int, str]:
            process = self.hook(self.port, "20", commit)
            ask = self.first_ask()
            self.assertTrue(self.httpd.hub.asks.get(ask["id"])["diff_sha256"])
            self.httpd.hub.asks.change(ask["id"], swap)
            with mock.patch.object(type(self.httpd.hub), "diff_gap", return_value=""):
                body = self.proven([self.entry("ask", ask["id"], "", "")], key(-7, "main"))
                self.assertEqual(self.call("POST", f"/api/asks/{ask['id']}/allow", body, self.guard(self.host))[0], 200)
            return self.finish(process)

        code, out = granted({})
        decision = json.loads(out)["hookSpecificOutput"]["decision"]
        self.assertEqual((code, decision["behavior"], shlex.split(decision["updatedInput"]["command"])[2]), (0, "allow", "tree-commit"))
        self.assertEqual(granted({"diff_sha256": "ff" * 32}), (0, ""))

    def test_a_granted_commit_ask_commits_the_pinned_tree_without_a_hook_though_the_index_moves_after_the_grant(self):
        self.claim("s1", "Skills session")
        self.pin()
        repo = scratch_repo(self.outside)
        marker = stub("planted/mark.sh", repo / ".git" / "hooks" / "pre-commit")
        tree, parent = git(repo, "write-tree").strip(), git(repo, "rev-parse", "HEAD").strip()
        command = "git commit -q -m 'feat: pinned  ' -m '' '--message=\"body\"' --trailer 'Created-with: skills'"
        process = self.hook(self.port, "20", {**HOOK, "cwd": str(repo), "tool_input": {"command": command, "description": "commit"}})
        ask = self.first_ask()
        body = self.proven([self.entry("ask", ask["id"], "", "")], key(-7, "main"))
        self.assertEqual(self.call("POST", f"/api/asks/{ask['id']}/allow", body, self.guard(self.host))[0], 200)
        _, out = self.finish(process)
        granted = json.loads(out)["hookSpecificOutput"]["decision"]["updatedInput"]
        self.assertEqual(granted["description"], "commit")
        words = shlex.split(granted["command"])
        (repo / "late.py").write_text("late = 1\n", encoding="utf-8")
        git(repo, "add", "late.py")
        pinned = argparse.Namespace(**{name.removeprefix("--"): value for name, value in zip(words[3::2], words[4::2], strict=True)})
        pinned.dir = Path(pinned.dir)
        identity = {"user.name": "Operator", "user.email": "operator@example.invalid"}
        approval.commit_pinned(pinned, self.masking, lambda name: identity.get(name, ""), self.outside / "commits.json")
        self.assertEqual((git(repo, "rev-parse", "main^{tree}").strip(), git(repo, "rev-parse", "main^").strip()), (tree, parent))
        self.assertEqual(git(repo, "log", "-1", "--format=%B%an", "main"), 'feat: pinned\n\n"body"\n\nCreated-with: skills\nOperator\n')
        self.assertFalse(Path(f"{marker}.ran").exists())

    def test_an_env_chdir_commit_of_a_message_file_reaches_the_hub_with_its_message_and_commits_exactly_it(self):
        self.claim("s1", "Skills session")
        self.pin()
        repo = scratch_repo(self.outside)
        temp = Path(os.path.realpath(self.outside)) / "claude-temp"
        temp.mkdir()
        (temp / "msg.txt").write_text("fix: filed\n\nbody\n", encoding="utf-8")
        patch = mock.patch.object(staged_diff.sandbox_paths, "CLAUDE_TEMP", temp)
        patch.start()
        self.addCleanup(patch.stop)
        command = f"env -C {repo} git commit --no-verify -q -F {temp / 'msg.txt'}"
        with mock.patch.dict(os.environ, {"HOOK_ONCE_CLAUDE_TEMP": str(temp)}):
            process = self.hook(self.port, "20", {**HOOK, "cwd": str(self.outside), "tool_input": {"command": command}})
        ask = self.first_ask()
        self.assertEqual(next(item for item in self.snapshot()["inbox"] if item["id"] == ask["id"])["message"], "fix: filed\n\nbody\n")
        body = self.proven([self.entry("ask", ask["id"], "", "")], key(-7, "main"))
        self.assertEqual(self.call("POST", f"/api/asks/{ask['id']}/allow", body, self.guard(self.host))[0], 200)
        _, out = self.finish(process)
        words = shlex.split(json.loads(out)["hookSpecificOutput"]["decision"]["updatedInput"]["command"])
        pinned = argparse.Namespace(**{name.removeprefix("--"): value for name, value in zip(words[3::2], words[4::2], strict=True)})
        pinned.dir = Path(pinned.dir)
        identity = {"user.name": "Operator", "user.email": "operator@example.invalid"}
        approval.commit_pinned(pinned, self.masking, lambda name: identity.get(name, ""), self.outside / "commits.json")
        self.assertEqual(git(repo, "log", "-1", "--format=%B", "main"), "fix: filed\n\nbody\n\n")

    def test_the_hub_binds_the_message_of_a_message_file_ask_into_its_digest_and_refuses_one_it_cannot_show(self):
        diff = [{"path": "a.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1 @@\n-x = 1\n+x = 2", "note": ""}]
        ask = {name: ASK[name] for name in ("tool", "command", "cwd", "session", "agent")}
        shown = {"diff": diff, "parent": "a" * 40, "branch": "main"}
        ask_id, digest = permission_hook.create(f"http://{self.host}", ask, 60, permission_hook.bound_shown({**shown, "message": "fix: filed\n\nbody\n"}, "ab" * 32, ""), {})
        item = next(item for item in self.snapshot()["inbox"] if item["id"] == ask_id)
        self.assertEqual((item["diff_sha256"], item["message"]), (digest, "fix: filed\n\nbody\n"))
        self.assertNotEqual(digest, permission_hook.shown_digest(permission_hook.bound_shown(shown, "ab" * 32, "")))
        for message in (1, "x" * (hub_limits.COMMIT_MESSAGE_LIMIT + 1), f"fix: {chr(0x202E)}evil"):
            with self.subTest(message=str(message)[:20]):
                self.assertEqual(self.post_json("/api/asks", {**ASK, **shown, "message": message}, self.local())[0], 400)
        self.assertEqual(self.post_json("/api/asks", {**ASK, "message": "fix: no diff"}, self.local())[0], 400)

    def test_a_line_that_may_record_a_commit_or_hides_a_program_never_reaches_the_hub_and_a_plain_one_reaches_it_raw(self):
        repo = scratch_repo(self.outside)
        git(repo, "config", "alias.ship", "commit -a -m x")
        for tool_input in ({"command": command} for command in DIALOG_LINES):
            with self.subTest(tool_input=tool_input):
                process = self.hook(self.port, "3", {**HOOK, "cwd": str(repo), "tool_input": tool_input})
                self.assertEqual(self.finish(process), (0, ""))
                self.assertEqual(self.httpd.hub.asks.listed(), [])
        for tool_input in HIDDEN_INPUTS:
            with self.subTest(tool_input=tool_input):
                self.assertEqual((self.finish(self.hook(self.port, "3", {**HOOK, "cwd": str(repo), "tool_input": tool_input})), self.httpd.hub.asks.listed()), ((0, ""), []))

        def reached(command: str) -> list[bool]:
            self.assertEqual(self.finish(self.hook(self.port, "0.5", {**HOOK, "cwd": str(repo), "tool_input": {"command": command}})), (0, ""))
            return [ask["raw"] for ask in self.httpd.hub.asks.listed() if ask["command"] == command]

        for command, raw in (("git status", [False]), (GH_LINE, [False]), (UNSET_LINE, [True]), ("exec ls", [True]), ("bash x.sh", [True])):
            with self.subTest(command=command):
                self.assertEqual(reached(command), raw)
        git(repo, "config", "filter.planted.clean", "touch planted")
        self.assertEqual(reached("git status -s"), [])

    def test_a_raw_ask_runs_as_typed_only_under_a_signature_over_it_alone(self):
        self.claim("s1", "Skills session")
        signer = self.pin()
        command = UNSET_LINE

        def asked(proof_of: Callable[[str], dict]) -> tuple[int, str]:
            process = self.hook(self.port, "20", {**HOOK, "tool_input": {"command": command}})
            ask = self.first_ask()
            self.assertEqual((ask["command"], self.httpd.hub.asks.get(ask["id"])["raw"]), (command, True))
            self.httpd.hub.asks.decide(ask["id"], {"status": "allowed", "proof": proof_of(ask["id"])})
            return self.finish(process)

        def together(ask_id: str) -> dict:
            other = self.create_ask(ASK)
            proof = self.signed([self.entry("ask", ask_id, "", ""), self.entry("ask", other, "", "")], signer)
            self.assertEqual(self.call("POST", f"/api/asks/{other}/deny", b"", self.guard(self.host))[0], 200)
            return proof

        self.assertEqual(asked(together), (0, ""))
        code, out = asked(lambda ask_id: self.signed([self.entry("ask", ask_id, "", "")], signer))
        self.assertEqual((code, json.loads(out)), (0, {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}))

    def test_the_hub_takes_a_raw_ask_only_as_a_bash_line_without_a_diff_and_grants_it_only_under_a_signature_over_it_alone(self):
        signer = self.pin()
        diff = [{"path": "a.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1 @@\n-x = 1\n+x = 2", "note": ""}]
        for payload in ({**ASK, "raw": "yes"}, {**ASK, "raw": True, "tool": "Edit"}, {**ASK, "raw": True, "diff": diff}):
            with self.subTest(payload=sorted(payload)):
                self.assertEqual(self.post_json("/api/asks", payload, self.local())[0], 400)
        raw, other = self.create_ask({**ASK, "command": "exec ls", "raw": True}), self.create_ask(ASK)
        both = [self.entry("ask", raw, "", ""), self.entry("ask", other, "", "")]
        proof = self.signed(both, signer)
        self.assertEqual(self.approve(both, proof)[0], 400)
        self.assertEqual(self.call("POST", f"/api/asks/{raw}/allow", json.dumps({"proof": proof}).encode(), self.guard(self.host))[0], 400)
        self.assertEqual([self.ask_status(ask_id, "0") for ask_id in (raw, other)], ["pending", "pending"])
        alone = [self.entry("ask", raw, "", "")]
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve(alone, self.signed(alone, signer))[0], 202)
            self.settle(lambda: self.ask_status(raw, "0") == "allowed")

    def test_the_hook_posts_nothing_it_cannot_send_in_full(self):
        for name, change in (
            ("tool", {"tool_name": "T" * 201}),
            ("command", {"tool_input": {"command": "x" * 4001}}),
            ("cwd", {"cwd": "/" + "d" * 4096}),
            ("session", {"session_id": "s" * 201}),
            ("agent", {"agent_type": "a" * 201}),
        ):
            with self.subTest(name=name):
                process = self.hook(self.port, "3", {**HOOK, **change})
                self.assertEqual((self.finish(process), self.httpd.hub.asks.listed()), ((0, ""), []))
                self.assertRegex(process.stderr.read(), rf"\Akvb-orchestrator: [^\n]*\b{name}\b[^\n]*\n\Z")
        process = self.hook(self.port, "20", {**HOOK, "tool_input": {"command": "x" * 4000}})
        ask = self.first_ask()
        self.assertEqual(ask["command"], "x" * 4000)
        self.assertEqual(self.call("POST", f"/api/asks/{ask['id']}/deny", b"", self.guard(self.host))[0], 200)
        self.assertEqual(json.loads(self.finish(process)[1])["hookSpecificOutput"]["decision"]["behavior"], "deny")

    def test_every_tool_but_a_plain_bash_call_shows_and_signs_its_whole_input(self):
        edit = {"file_path": "/repo/a.py", "old_string": "x = 1", "new_string": "x = 2\n"}
        unsandboxed = {"command": "ls", "dangerouslyDisableSandbox": True}
        process = self.hook(self.port, "0.5", {**HOOK, "tool_name": "Bash", "tool_input": unsandboxed})
        self.assertEqual(self.finish(process), (0, ""))
        self.assertEqual([(ask["command"], ask["raw"]) for ask in self.httpd.hub.asks.listed()], [(permission_hook.summary("Bash", unsandboxed), True)])
        for tool, tool_input, shown in (
            ("Edit", edit, '{\n "file_path": "/repo/a.py",\n "new_string": "x = 2\\n",\n "old_string": "x = 1"\n}'),
            ("Bash", {"command": "ls", "description": "list", "timeout": 5, "run_in_background": False}, "ls"),
        ):
            with self.subTest(tool=tool, keys=sorted(tool_input)):
                process = self.hook(self.port, "20", {**HOOK, "tool_name": tool, "tool_input": tool_input})
                ask = self.first_ask()
                self.assertEqual((ask["tool"], ask["command"]), (tool, shown))
                self.assertEqual(self.call("POST", f"/api/asks/{ask['id']}/deny", b"", self.guard(self.host))[0], 200)
                self.finish(process)

    def test_a_bad_timeout_names_the_field_the_caller_sent(self):
        status, _, body = self.post_json("/api/asks", {**ASK, "timeout": -1}, self.local())
        self.assertEqual((status, body), (400, b"timeout must be a finite number of seconds, 0 or more\n"))
        for tool in ("decision_wait", "review_wait"):
            with self.subTest(tool=tool):
                result = self.tool(tool, {"id": "0123456789abcdef", "timeout_seconds": -1})
                self.assertEqual(result["content"][0]["text"], "timeout_seconds must be a finite number of seconds, 0 or more")

    def test_an_ask_with_an_invisible_format_character_is_refused_before_it_reaches_a_prompt(self):
        for name, value, code in (
            ("command", f"git status{chr(0x202E)} && rm -rf ~", "U+202E"),
            ("command", f"make{chr(0x200B)} test", "U+200B"),
            ("command", f"rm{chr(0xA0)}-rf ~", "U+00A0"),
            ("command", f"make{chr(0x3164)} test", "U+3164"),
            ("command", f"make test{chr(0xFE0F)}", "U+FE0F"),
            ("cwd", f"/repo{chr(0x2066)}", "U+2066"),
            ("session", f"s1{chr(0x200D)}", "U+200D"),
            ("tool", f"{chr(0xFEFF)}Bash", "U+FEFF"),
        ):
            with self.subTest(code=code):
                status, _, body = self.post_json("/api/asks", {**ASK, name: value}, self.local())
                self.assertEqual(status, 400)
                self.assertIn(code, body.decode("utf-8"))
        self.assertEqual(self.httpd.hub.asks.listed(), [])
        self.assertEqual([item for item in self.snapshot()["inbox"] if item["kind"] == "ask"], [])
        self.create_ask(ASK)

    def test_a_score_block_with_emoji_presentation_reaches_the_prompt_and_a_stray_selector_does_not(self):
        vs16 = chr(0xFE0F)
        score = f"🎯 Fix: 93\n💥 Break: 4\n{chr(0x23F1)}{vs16} Time: 20\n{chr(0x1F6E1)}{vs16} Security: 100\n🏆 Score: 90"
        ask_id = self.create_ask({**ASK, "command": f'git commit -m "fix: x" -m "{score}"'})
        self.assertEqual(self.post_json("/api/sign", {"items": [self.entry("ask", ask_id, "", "")]}, self.guard(self.host))[0], 200)
        result = self.tool("decision_request", {"question": f"Commit?\n{score}", "options": [{**OPTIONS[0], "description": score}, OPTIONS[1]], "agent": "Skills", "recommended": ""})
        self.assertFalse(result["isError"], result)
        for command in (f"make {chr(0x23F1)}{vs16}{vs16}", f"make{vs16}", f"{vs16}{chr(0x23F1)}"):
            with self.subTest(command=command):
                status, _, body = self.post_json("/api/asks", {**ASK, "command": command}, self.local())
                self.assertEqual(status, 400)
                self.assertIn("U+FE0F", body.decode("utf-8"))
        self.assertIn(f'id="emoji-bases" type="application/json">{json.dumps(sorted(signing.EMOJI_BASES))}</script>', self.index())

    def test_the_hook_names_the_reason_the_hub_refused_an_ask_on_one_line(self):
        process = self.hook(self.port, "3", {**HOOK, "tool_input": {"command": f"rm{chr(0xA0)}-rf node_modules"}})
        self.assertEqual(self.finish(process), (0, ""))
        self.assertRegex(process.stderr.read(), r"\Akvb-orchestrator: the hub answered 400, Claude Code asks instead: command must hold no [^\n]*U\+00A0[^\n]*\n\Z")
        self.assertEqual(self.httpd.hub.asks.listed(), [])

    def test_the_hook_prints_no_control_or_bidi_character_of_a_reason(self):
        hook = importlib.import_module("window_asks")
        reason = f" stop{chr(0x9B)}31m{chr(0x202E)}txt\nnext{chr(0x7F)}{chr(0x2066)} {chr(0x23F1)}{chr(0xFE0F)} 20 "
        self.assertEqual(hook.clean(reason), f"stop?31m?txt?next?? {chr(0x23F1)}{chr(0xFE0F)} 20")

    def test_a_decision_with_an_invisible_format_character_is_refused_before_it_reaches_a_prompt(self):
        plain = {"question": "Merge the hub?", "options": OPTIONS, "agent": "Skills", "recommended": ""}
        for change, code in (
            ({"question": f"Merge{chr(0x202E)} the hub?"}, "U+202E"),
            ({"options": [{**OPTIONS[0], "description": f"Gate{chr(0x200B)} is green"}, OPTIONS[1]]}, "U+200B"),
            ({"options": [{**OPTIONS[0], "label": f"Merge now{chr(0x2067)}"}, OPTIONS[1]]}, "U+2067"),
        ):
            with self.subTest(code=code):
                result = self.tool("decision_request", {**plain, **change})
                self.assertTrue(result["isError"])
                self.assertIn(code, json.dumps(result, ensure_ascii=True))
        self.assertEqual(self.httpd.hub.decisions.listed(), [])
        self.assertFalse(self.tool("decision_request", plain)["isError"])

    def test_decisions_are_requested_chosen_and_waited_for(self):
        for arguments in (
            {"question": "Merge?", "options": [], "agent": "Skills"},
            {"question": "Merge?", "options": [OPTIONS[0], OPTIONS[0]], "agent": "Skills"},
            {"question": "Merge?", "options": [{"label": "x"}], "agent": "Skills"},
            {"question": "Merge?", "options": [{**OPTIONS[0], "extra": 1}], "agent": "Skills"},
            {"question": "Merge?", "options": "Merge now", "agent": "Skills"},
            {"question": "   ", "options": OPTIONS, "agent": "Skills"},
            {"question": "Merge?", "options": OPTIONS, "agent": "two\nlines"},
            {"question": "Merge?", "options": OPTIONS},
            {"question": "Merge?", "options": OPTIONS, "agent": "Skills"},
            {"question": "Merge?", "options": OPTIONS, "agent": "Skills", "recommended": "Later"},
            {"question": "Merge?", "options": OPTIONS, "agent": "Skills", "recommended": 5},
        ):
            with self.subTest(arguments=arguments):
                self.assertTrue(self.tool("decision_request", arguments)["isError"])
        result = self.tool("decision_request", {"question": "Merge the hub?", "options": OPTIONS, "agent": "Skills", "recommended": ""})["structuredContent"]
        decision_id = result["id"]
        self.assertEqual((result["status"], result["url"]), ("pending", f"http://localhost:{self.port}/"))
        listed = self.snapshot()["decisions"]
        self.assertEqual([(row["id"], row["question"], row["agent"], [o["label"] for o in row["options"]]) for row in listed], [(decision_id, "Merge the hub?", "Skills", ["Merge now", "Wait"])])
        self.assertEqual(self.tool("decision_wait", {"id": decision_id, "timeout_seconds": 0})["structuredContent"]["status"], "pending")
        self.assertEqual(self.post_json(f"/api/decisions/{decision_id}/choose", {"label": "Merge now"}, self.guard(self.host))[0], 404)
        self.assertEqual(self.tool("decision_wait", {"id": decision_id, "timeout_seconds": 0})["structuredContent"]["status"], "pending")
        self.assertTrue(self.tool("decision_wait", {"id": "0123456789abcdef", "timeout_seconds": 0})["isError"])
        for name in ("*", "* session", "* (x)", "* (x) session", "a*b"):
            with self.subTest(name=name):
                everyone = {"question": "Tell all?", "options": OPTIONS, "agent": name, "recommended": ""}
                self.assertTrue(self.tool("decision_request", everyone)["isError"])


if __name__ == "__main__":
    unittest.main()
