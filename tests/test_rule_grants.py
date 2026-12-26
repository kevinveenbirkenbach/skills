from __future__ import annotations

import importlib
import json
import subprocess
import sys
import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import ASK, HOOK, HOOK_ONCE, signing
from kvb_orchestrator import batches
from kvb_orchestrator.signed import matcher as hub_matcher
from kvb_orchestrator.signed import suggester
from test_rule_segments import (
    ANY,
    BLOCKED,
    EVERYWHERE,
    NODE,
    NODE_PICKS,
    OTHER_NODE,
    anywhere,
    problem,
    rule_of,
    rule_scopes,
)

permission_hook = importlib.import_module("permission_hook")

RELAYED = ("quoted rm option", "& in the middle", "2>&1", "builtin cd in a chain", "rm option after the operand", "docker container rm", "sink behind a launcher option",
           "program read from stdin")
UNSENT = ("exec", "versioned shell by its path", "run0", "getopts in a chain")
UNSHOWN = ("escaped push --force", "quoted sudo", "quoted shell after a pipe", "shell by its path after a pipe", "env after a pipe", "ANSI-C quote", "indexed PATH")
SRV = "/srv/skills"


class TestHubRuleGrants(HubCase):
    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills")
        self.snapshot()

    def post(self, path: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(path, payload, self.guard(self.host))
        return status, body

    def draft(self, pattern: str, scope: str) -> dict:
        return {"kind": "ask", "tool": "Bash", "pattern": pattern, "scope": scope, "expires": signing.NEVER, "syntax": "regex"}

    def suggested(self, asked: str, scope: str | None) -> dict:
        status, body = self.post("/api/rules/suggest", {"ask": asked, "picks": NODE_PICKS, "tool": None, "scope": scope, "agents": None})
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def hooked(self, command: str, timeout: str) -> subprocess.Popen:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "hook.json")]
        process = subprocess.Popen([sys.executable, str(HOOK_ONCE), str(self.masking), "--port", str(self.port), "--timeout", timeout, *trust], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        process.stdin.write(json.dumps({**HOOK, "tool_input": {**HOOK["tool_input"], "command": command}}))
        process.stdin.close()
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stderr.close)
        return process

    def behaviour(self, process: subprocess.Popen) -> tuple[str, str]:
        process.wait(30)
        out = process.stdout.read()
        return (json.loads(out)["hookSpecificOutput"]["decision"]["behavior"] if out else "", process.stderr.read())

    def asked(self, commands: list[str]) -> dict[str, str]:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            found = {row["command"]: row["id"] for row in self.snapshot()["asks"]}
            if all(command in found for command in commands):
                return found
            time.sleep(0.05)
        self.fail("the hook asked nothing")

    def test_suggest_counts_the_graphql_ask_under_a_repo_scope_and_leaves_it_out_of_refused(self):
        asked = self.create_ask({**ASK, "command": NODE})
        self.create_ask({**ASK, "command": OTHER_NODE, "cwd": "/repo/.worktrees/two"})
        found = self.suggested(asked, "repo:/repo")
        self.assertEqual(found["matched"], 2)
        self.assertNotIn(NODE, found["refused"])

    def test_negative_control_suggest_under_the_old_scope_form_counts_none_and_lists_the_ask_as_refused(self):
        asked = self.create_ask({**ASK, "command": NODE})
        found = self.suggested(asked, "/repo")
        self.assertEqual(found["matched"], 0)
        self.assertIn(NODE, found["refused"])

    def test_suggest_offers_the_hubs_scopes_drafts_the_repo_the_hook_found_and_words_it_with_the_full_path(self):
        cwd = f"{SRV}/.state/one"
        found = self.suggested(self.create_ask({**ASK, "command": NODE, "cwd": cwd, "repo": SRV}), None)
        self.assertEqual(found["scopes"], rule_scopes.roots(cwd, SRV))
        self.assertEqual((found["scope"], found["never"]), (f"repo:{SRV}", signing.NEVER))
        self.assertIn(SRV, found["where"])
        for name, reported in (("unproven", {}), ("forged", {"repo": "/"}), ("another", {"repo": "/srv/other"})):
            with self.subTest(name=name):
                narrow = self.suggested(self.create_ask({**ASK, "command": NODE, "cwd": cwd, **reported}), None)
                self.assertEqual((narrow["scope"], narrow["scopes"]), (f"repo:{cwd}", rule_scopes.roots(cwd, "")))
                self.assertIn(cwd, narrow["where"])

    def test_a_rule_request_validates_its_typed_scope_like_a_draft_and_its_card_words_it_with_the_full_path(self):
        request = {"kind": "ask", "tool": "Bash", "pattern": "make test*", "expires": int(time.time()) + 86400, "agent": "Skills", "why": "the gate runs make test all day"}
        for scope in ("repo:relative", "repo:/a/../b", "global:/x"):
            with self.subTest(scope=scope):
                self.assertTrue(self.tool("rule_request", {**request, "scope": scope})["isError"])
        result = self.tool("rule_request", {**request, "scope": f"repo:{SRV}"})
        self.assertFalse(result["isError"], result)
        card = next(item for item in self.snapshot()["inbox"] if item["kind"] == "rule" and item["id"] == result["structuredContent"]["id"])
        self.assertEqual(card["rule"]["where"], rule_scopes.described(f"repo:{SRV}"))
        self.assertIn(SRV, card["rule"]["where"])
        self.pin()
        status, _, body = self.post_json(f"/api/rule-requests/{card['id']}/sign", {key: card["rule"][key] for key in ("kind", "tool", "pattern", "scope", "expires")}, self.guard(self.host))
        self.assertEqual((status, card["rule"]["agents"]), (200, json.loads(body)["payload"][signing.TARGET]))

    def test_a_draft_that_does_not_allow_its_own_ask_is_refused_with_the_reason_and_never_offered(self):
        echo = self.create_ask({**ASK, "command": "echo x > f"})
        node = self.create_ask({**ASK, "command": NODE})
        refused = {**self.draft("^echo x > f$", "repo:/repo"), "ask": echo}
        for path in ("/api/rules/match", "/api/rules/sign"):
            with self.subTest(path=path):
                status, body = self.post(path, refused)
                self.assertEqual(status, 400, body)
                self.assertIn(b"`>` at position 8", body)
        for name, change, reason in (("scope", {"scope": "repo:/other", "pattern": "^make deploy$"}, b"scope: /repo"), ("tool", {"tool": "Edit", "pattern": "^make deploy$"}, b"tool: Bash")):
            with self.subTest(name=name):
                status, body = self.post("/api/rules/match", {**self.draft("^x$", "repo:/repo"), **change, "ask": self.create_ask(ASK)})
                self.assertEqual(status, 400, body)
                self.assertIn(reason, body)
        self.assertEqual(self.post("/api/rules/match", {**self.draft(suggester.suggest(NODE, NODE_PICKS), "repo:/repo"), "ask": node})[0], 200)
        self.assertEqual(self.post("/api/rules/match", {**refused, "ask": "0" * 16})[0], 404)

    def test_negative_control_the_same_draft_without_its_ask_is_counted(self):
        self.assertEqual(self.post("/api/rules/match", self.draft("^echo x > f$", "repo:/repo"))[0], 200)

    def test_signed_repo_rules_grant_a_pipe_of_two_from_another_worktree_and_nothing_outside_or_blocked(self):
        signer = self.pin()
        self.signed_rule(signer, self.draft(suggester.suggest(NODE, NODE_PICKS), "repo:/repo"))
        self.signed_rule(signer, self.draft("^git log$", "repo:/repo"))
        self.signed_rule(signer, self.draft("^head -[0-9]+$", "repo:/repo"))
        with mock.patch.object(batches, "UNDO", 0.05):
            other = self.create_ask({**ASK, "command": OTHER_NODE, "cwd": "/repo/.worktrees/two"})
            piped = self.create_ask({**ASK, "command": "git log | head -5"})
            outside = self.create_ask({**ASK, "command": OTHER_NODE, "cwd": "/elsewhere"})
            chained = self.create_ask({**ASK, "command": f"{NODE} && rm -rf x"})
            shelled = self.create_ask({**ASK, "command": "git log | sh"})
            self.settle(lambda: self.ask_status(other, "0") == "allowed" and self.ask_status(piped, "0") == "allowed")
        self.assertEqual([self.ask_status(ask_id, "0") for ask_id in (outside, chained, shelled)], ["pending"] * 3)

    def test_the_hook_allows_a_pipe_two_live_signed_rules_cover_and_a_revoked_expired_or_out_of_scope_one_leaves_it_asking(self):
        signer = self.pin()
        self.signed_rule(signer, self.draft("^ls$", "directory:/repo"))
        self.signed_rule(signer, self.draft("^head -[0-9]+$", "directory:/repo"))
        self.signed_rule(signer, self.draft("^tail -[0-9]+$", "directory:/elsewhere"))
        revoked = self.signed_rule(signer, self.draft("^wc -l$", "directory:/repo"))
        expires = int(time.time()) + 3
        self.signed_rule(signer, {**self.draft("^sort$", "directory:/repo"), "expires": expires})
        self.assertEqual(self.call("POST", f"/api/rules/{revoked['id']}/disable", b"", self.guard(self.host))[0], 200)
        time.sleep(max(expires - time.time(), 0) + 0.5)
        expected = {"ls | head -5": "allow", "ls | tail -5": "", "ls | wc -l": "", "ls | sort": ""}
        with mock.patch.object(batches, "UNDO", 0.05):
            processes = {command: self.hooked(command, "4") for command in expected}
            self.asked([command for command, behaviour in expected.items() if not behaviour])
            found = {command: self.behaviour(process)[0] for command, process in processes.items()}
        self.assertEqual(found, expected)

    def test_the_hook_refuses_a_relayed_rule_allowing_everything_for_each_blocked_form_and_allows_a_plain_command(self):
        proof = self.pin().proof(rule_of(ANY, EVERYWHERE, signing.NEVER), self.origin)
        cases = {blocked: reason for name, blocked, _, reason in BLOCKED if name in RELAYED}
        commands = [*cases, "make deploy"]
        processes = [self.hooked(command, "20") for command in commands]
        asks = self.asked(commands)
        for command in commands:
            self.httpd.hub.asks.decide(asks[command], {"status": "allowed", "proof": proof})
        found = dict(zip(commands, (self.behaviour(process) for process in processes), strict=True))
        self.assertEqual(found.pop("make deploy")[0], "allow")
        self.assertEqual(len(found), len(RELAYED))
        for command, (behaviour, said) in found.items():
            with self.subTest(command=command):
                self.assertEqual(behaviour, "")
                self.assertIn(cases[command], said)

    def test_a_blocked_form_its_pre_filter_refuses_reaches_the_hub_raw_only_as_a_plain_call_and_a_relayed_rule_allowing_everything_grants_none(self):
        proof = self.pin().proof(rule_of(ANY, EVERYWHERE, signing.NEVER), self.origin)
        hidden = [self.hooked(blocked, "20") for name, blocked, _, _ in BLOCKED if name in UNSHOWN]
        self.assertEqual(([self.behaviour(process)[0] for process in hidden], self.httpd.hub.asks.listed()), ([""] * len(UNSHOWN), []))
        commands = [blocked for name, blocked, _, _ in BLOCKED if name in UNSENT]
        processes = [self.hooked(command, "20") for command in commands]
        asks = self.asked(commands)
        self.assertEqual([self.httpd.hub.asks.get(asks[command])["raw"] for command in commands], [True] * len(UNSENT))
        for command in commands:
            self.httpd.hub.asks.decide(asks[command], {"status": "allowed", "proof": proof})
        self.assertEqual([self.behaviour(process)[0] for process in processes], [""] * len(UNSENT))

    def test_a_stored_rule_grants_a_plain_ask_and_never_the_same_line_sent_raw(self):
        self.signed_rule(self.pin(), self.draft("^make deploy$", "repo:/repo"))
        with mock.patch.object(batches, "UNDO", 0.05):
            raw = self.create_ask({**ASK, "raw": True})
            plain = self.create_ask(ASK)
            self.settle(lambda: self.ask_status(plain, "0") == "allowed")
        self.assertEqual(self.ask_status(raw, "0"), "pending")
        status, body = self.post("/api/rules/match", {**self.draft("^make deploy$", "repo:/repo"), "ask": raw})
        self.assertEqual(status, 400, body)

    def test_a_background_call_is_signed_as_its_whole_input_which_no_rule_allows(self):
        call = {"command": "make deploy", "run_in_background": True}
        self.assertEqual(json.loads(permission_hook.summary("Bash", call)), call)
        self.assertIsNotNone(problem([anywhere(ANY)], permission_hook.summary("Bash", call)))
        self.assertIsNone(problem([anywhere(ANY)], permission_hook.summary("Bash", {**call, "run_in_background": False})))

    def test_the_count_and_the_own_ask_check_decide_through_rules_problem(self):
        asked = self.create_ask({**ASK, "command": NODE})
        draft = {**self.draft(suggester.suggest(NODE, NODE_PICKS), "repo:/repo"), "ask": asked}
        with mock.patch.object(hub_matcher, "rules_problem", return_value="planted"):
            self.assertEqual(self.suggested(asked, "repo:/repo")["matched"], 0)
            status, body = self.post("/api/rules/match", draft)
            self.assertEqual(status, 400, body)
            self.assertIn(b"planted", body)
        self.assertEqual(self.suggested(asked, "repo:/repo")["matched"], 1)
        self.assertEqual(self.post("/api/rules/match", draft)[0], 200)


if __name__ == "__main__":
    unittest.main()
