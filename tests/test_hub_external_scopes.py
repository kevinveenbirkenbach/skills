from __future__ import annotations

import json
import time
import unittest
from collections.abc import Callable
from unittest import mock

from hub_support import OPTIONS, key
from kvb_orchestrator import principals
from kvb_orchestrator.errors import Conflict, ToolError, Unavailable
from kvb_orchestrator.externalagents import LEARNINGS_FILE
from kvb_orchestrator.mcp import Mcp
from kvb_orchestrator.principalcalls import DECISION_FIELDS, PrincipalCalls
from kvb_orchestrator.rules import rule_matches, subject_of
from kvb_orchestrator.skillindex import SKILLS_INDEX
from test_hub_external_agents import ExternalCase

TASK = "work/open"
LEARNINGS = [
    {"id": "l1", "text": "keep the gate green", "label": "private"},
    {"id": "l2", "text": "crew lore", "label": "team"},
    {"id": "l3", "text": "everyone may know", "label": "shared"},
    {"id": "l4", "text": "never labelled"},
]
FUNCTIONS = ("radio_post", "radio_read", "task_claim", "memory_read", "decision_request", "decision_wait")
QUESTION = {"question": "Ship it?", "options": OPTIONS, "recommended": "Wait"}
SECRET = "planted-" + "z" * 17
PLANTED = {"token": SECRET, "password": SECRET, "api_key": SECRET, "proof": {"assertion": SECRET}, "sealed": SECRET, "note": SECRET}
ARGUMENTS = {"radio_post": {"class": "newsletter", "text": "contract"}, "radio_read": {}, "task_claim": {"task": TASK}, "memory_read": {"scope": "shared"},
             "decision_request": QUESTION, "decision_wait": {"id": "0123456789abcdef", "timeout_seconds": 0}}


def planted_answer(_caller: dict, _arguments: dict) -> dict:
    return {**PLANTED, "rows": [{**PLANTED, "text": "kept"}], "learnings": [{**PLANTED, "id": "x"}], "to": [PLANTED], "id": PLANTED}


def raising(error: Exception) -> Callable[[dict, dict], dict]:
    def call(_caller: dict, _arguments: dict) -> dict:
        raise error
    return call


class ScopeCase(ExternalCase):
    def setUp(self):
        super().setUp()
        now = time.time()
        self.write_council({
            "rasci.json": {TASK: {"title": "Open work", "status": "queued", "roles": {"Operator": "A"}}},
            "news.jsonl": self.jsonl([
                {"ts": now - 50, "from": "Stage", "to": [], "text": "main is green", "class": "newsletter", "v": 2},
                {"ts": now - 40, "from": "Stage", "to": ["Ext Agent"], "text": "for you", "class": "post", "v": 2},
                {"ts": now - 35, "from": "Stage", "to": ["Ext Agent", "Docs"], "text": "for you and docs", "class": "post", "v": 2},
                {"ts": now - 30, "from": "Stage", "to": ["Docs"], "text": "not for you", "class": "post", "v": 2},
                {"ts": now - 20, "from": "Maintainer", "to": [], "text": "rotate keys", "class": "security", "v": 2},
            ]),
        })
        self.httpd.hub.humans.file.with_name(LEARNINGS_FILE).write_text(json.dumps({"learnings": LEARNINGS}), encoding="utf-8")
        self.tree_file.with_name(SKILLS_INDEX).write_text(json.dumps({"skills": [{"name": "kvb-org-radio", "description": "Radio", "source": "/skills"}, {"name": "..", "description": "x", "source": "/skills"},
                                                                               {"name": "caveman:caveman", "description": "plugin", "source": "/plugins"}]}), encoding="utf-8")

    def raw_rpc(self, method: str, params: dict, auth: tuple) -> bytes:
        status, _, body = self.send("/principal/mcp", {"jsonrpc": "2.0", "id": next(self.ids), "method": method, "params": params}, auth)
        self.assertEqual(status, 200, body)
        return body


class TestChannelsAndScopes(ScopeCase):
    def test_task_claim_is_refused_with_rasci_read_and_succeeds_with_rasci_write(self):
        auth = self.grant(self.agent, self.agent_key, ([], []), {"rasci": "read"}, False)
        status, text = self.rest("task_claim", {"task": TASK}, auth)
        self.assertEqual(status, 403, text)
        self.assertEqual([args for script, args in self.scripts.calls if script.endswith("rasci.py")], [])
        self.access(self.agent, self.agent_key, ([], []), {"rasci": "write"}, False)
        status, found = self.rest("task_claim", {"task": TASK}, auth)
        self.assertEqual((status, found), (200, {"task": TASK, "worker": "Ext Agent", "status": "running"}))
        self.assertEqual([args for script, args in self.scripts.calls if script.endswith("rasci.py")], [["set", TASK, "--worker=Ext Agent", "--status", "running"]])

    def test_a_post_outside_the_acl_is_refused_before_the_radio_runs(self):
        auth = self.grant(self.agent, self.agent_key, (["newsletter"], ["newsletter"]), {}, False)
        status, text = self.rest("radio_post", {"class": "broadcast", "text": "everyone listen"}, auth)
        self.assertEqual(status, 403, text)
        self.assertTrue(self.tool_call("radio_post", {"class": "broadcast", "text": "everyone listen"}, auth)["isError"])
        self.assertEqual(self.radio_calls(), [])
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "fine"}, auth)[0], 200)
        self.assertEqual(len(self.radio_calls()), 1)

    def test_reading_returns_only_the_allowed_channels_to_all_or_to_the_principal_and_no_other_addressee(self):
        auth = self.grant(self.agent, self.agent_key, (["post", "newsletter"], []), {}, False)
        status, found = self.rest("radio_read", {}, auth)
        self.assertEqual(status, 200, found)
        self.assertEqual([(row["text"], row["to"]) for row in found["rows"]], [("main is green", []), ("for you", ["Ext Agent"]), ("for you and docs", ["Ext Agent"])])
        mute = self.grant(self.person("Mute Agent", "external", ["guest"]), key(-8, "external-mute"), ([], []), {}, False)
        status, found = self.rest("radio_read", {}, mute)
        self.assertEqual((status, found["rows"]), (200, []))

    def test_memory_read_returns_only_shared_learnings_and_private_never_leaves(self):
        auth = self.grant(self.agent, self.agent_key, ([], []), {"memory": "read"}, False)
        status, found = self.rest("memory_read", {"scope": "shared"}, auth)
        self.assertEqual((status, [row["id"] for row in found["learnings"]]), (200, ["l3"]))
        for label in ("team", "private"):
            with self.subTest(label=label):
                self.assertEqual(self.rest("memory_read", {"scope": label}, auth)[0], 403)
                self.assertTrue(self.tool_call("memory_read", {"scope": label}, auth)["isError"])
        status, _, body = self.get("/api/learnings/export")
        self.assertEqual((status, [row["id"] for row in json.loads(body)["learnings"]]), (200, ["l3"]))
        for leaked in ("keep the gate green", "never labelled", "crew lore"):
            self.assertNotIn(leaked.encode(), body)
        self.access(self.agent, self.agent_key, ([], []), {}, False)
        self.assertEqual(self.rest("memory_read", {"scope": "shared"}, auth)[0], 403)

    def test_decisions_and_prompts_need_their_scope(self):
        auth = self.grant(self.agent, self.agent_key, ([], []), {}, False)
        before = len(self.httpd.hub.decisions.listed())
        self.assertEqual(self.rest("decision_request", QUESTION, auth)[0], 403)
        self.assertEqual(self.rest("decision_wait", ARGUMENTS["decision_wait"], auth)[0], 403)
        self.assertEqual(len(self.httpd.hub.decisions.listed()), before)
        for method, params in (("prompts/list", {}), ("prompts/get", {"name": "kvb-org-radio"})):
            with self.subTest(method=method):
                self.assertEqual(set(json.loads(self.raw_rpc(method, params, auth))) - {"jsonrpc", "id"}, {"error"})
        self.access(self.agent, self.agent_key, ([], []), {"rasci": "write", "repos": "read"}, False)
        self.assertEqual(self.rest("decision_request", QUESTION, auth)[0], 200)
        self.assertEqual(set(json.loads(self.raw_rpc("prompts/list", {}, auth))) - {"jsonrpc", "id"}, {"result"})


class TestTwins(ScopeCase):
    def setUp(self):
        super().setUp()
        self.auth = self.grant(self.agent, self.agent_key, (["post", "newsletter"], ["newsletter"]), {"memory": "read", "rasci": "write", "repos": "read"}, False)

    def test_tools_list_holds_the_four_tools_and_prompts_list_the_skills(self):
        tools = {entry["name"]: entry for entry in self.mcp("tools/list", {}, self.auth)["result"]["tools"]}
        self.assertTrue({"radio_post", "task_claim", "memory_read", "decision_request"} <= set(tools), tools)
        self.assertEqual(set(tools), set(FUNCTIONS))
        self.assertEqual(set(tools["decision_request"]["inputSchema"]["properties"]), set(DECISION_FIELDS))
        self.assertEqual(self.mcp("prompts/list", {}, self.auth)["result"]["prompts"], [{"name": "kvb-org-radio", "description": "Radio"}])
        prompt = self.mcp("prompts/get", {"name": "kvb-org-radio"}, self.auth)["result"]
        self.assertEqual(prompt["messages"][0]["content"]["text"], (self.scripts.skills / "kvb-org-radio" / "SKILL.md").read_text(encoding="utf-8"))
        for name in ("..", "caveman:caveman", "kvb-org-rasci"):
            with self.subTest(name=name):
                self.assertEqual(set(self.mcp("prompts/get", {"name": name}, self.auth)) - {"jsonrpc", "id"}, {"error"})

    def test_each_tool_has_a_rest_twin_with_the_same_result(self):
        calls = [("memory_read", {"scope": "shared"}), ("memory_read", {"scope": "private"}), ("radio_read", {}), ("radio_post", {"class": "newsletter", "text": "twin"}),
                 ("radio_post", {"class": "call", "text": "no"}), ("task_claim", {"task": "work/missing"}), ("decision_wait", ARGUMENTS["decision_wait"])]
        for name, arguments in calls:
            with self.subTest(tool=name, arguments=arguments):
                status, rest = self.rest(name, arguments, self.auth)
                result = self.tool_call(name, arguments, self.auth)
                if status == 200:
                    self.assertEqual(result["structuredContent"], rest)
                else:
                    self.assertTrue(result["isError"])
                    self.assertEqual(result["content"][0]["text"], rest)

    def test_rest_and_mcp_map_every_error_alike_and_never_carry_its_payload(self):
        for error in (Conflict({"token": SECRET}), OSError(13, "denied", SECRET), ToolError("x" * 5000), Unavailable("busy")):
            with self.subTest(error=type(error).__name__), mock.patch.object(PrincipalCalls, "principal_functions", lambda _hub, error=error: dict.fromkeys(FUNCTIONS, raising(error))):
                status, rest = self.rest("memory_read", {"scope": "shared"}, self.auth)
                result = self.tool_call("memory_read", {"scope": "shared"}, self.auth)
            self.assertNotEqual(status, 200)
            self.assertEqual((result["isError"], result["content"][0]["text"]), (True, rest))
            self.assertNotIn(SECRET, rest)
            self.assertLessEqual(len(rest), principals.DETAIL_LIMIT)

    def test_decision_request_names_the_principal_and_only_its_asker_waits_on_it(self):
        status, made = self.rest("decision_request", QUESTION, self.auth)
        self.assertEqual(status, 200, made)
        mcp = self.tool_call("decision_request", QUESTION, self.auth)["structuredContent"]
        record = self.httpd.hub.decisions.get(made["id"])
        self.assertEqual((record["agent"], record["principal"]), ("Ext Agent", self.agent))
        self.assertEqual((made["status"], set(made)), (mcp["status"], {"id", "status"}))
        _, _, body = self.send("/principal/api/decision_request", QUESTION, self.auth)
        self.assertNotIn(self.host.encode(), body)
        state = self.rest("decision_wait", {"id": made["id"], "timeout_seconds": 0}, self.auth)
        self.assertEqual((state[0], state[1]["status"]), (200, "pending"))
        other = self.grant(self.person("Other Agent", "external", ["guest"]), key(-8, "external-other"), ([], []), {"rasci": "read"}, False)
        self.assertEqual(self.rest("decision_wait", {"id": made["id"], "timeout_seconds": 0}, other)[0], 404)

    def test_scores_documents_or_an_agent_name_from_a_principal_are_refused_and_store_nothing(self):
        before = len(self.httpd.hub.decisions.listed())
        for extra in ({"scores": {}}, {"documents": {}}, {"agent": "Operator"}):
            with self.subTest(extra=list(extra)):
                self.assertEqual(self.rest("decision_request", {**QUESTION, **extra}, self.auth)[0], 400)
                self.assertTrue(self.tool_call("decision_request", {**QUESTION, **extra}, self.auth)["isError"])
        self.assertEqual(len(self.httpd.hub.decisions.listed()), before)

    def test_decision_requests_waits_and_radio_reads_of_one_principal_are_rate_limited_each(self):
        other = self.grant(self.person("Other Agent", "external", ["guest"]), key(-8, "external-other"), ([], []), {"rasci": "write"}, False)
        with mock.patch.object(principals, "ACT_LIMIT", 2):
            asked = [self.rest("decision_request", QUESTION, self.auth) for _ in range(3)]
            wait = {"id": asked[0][1]["id"], "timeout_seconds": 0}
            waits = [self.rest("decision_wait", wait, self.auth)[0] for _ in range(3)]
            reads = [self.rest("radio_read", {}, self.auth)[0] for _ in range(3)]
            others = (self.rest("decision_request", QUESTION, other)[0], self.rest("radio_read", {}, other)[0])
        self.assertEqual(([status for status, _ in asked], waits, reads, others), ([200, 200, 503], [200, 200, 503], [200, 200, 503], (200, 200)))

    def test_posts_claims_memory_reads_and_prompt_gets_of_one_principal_are_rate_limited_each(self):
        with mock.patch.object(principals, "ACT_LIMIT", 2):
            posts = [self.rest("radio_post", {"class": "newsletter", "text": f"flood {count}"}, self.auth)[0] for count in range(3)]
            claims = [self.rest("task_claim", {"task": "work/missing"}, self.auth)[0] for _ in range(3)]
            memories = [self.rest("memory_read", {"scope": "shared"}, self.auth)[0] for _ in range(3)]
            prompts = [set(json.loads(self.raw_rpc("prompts/get", {"name": "kvb-org-radio"}, self.auth))) - {"jsonrpc", "id"} for _ in range(3)]
        self.assertEqual((posts, claims, memories), ([200, 200, 503], [400, 400, 503], [200, 200, 503]))
        self.assertEqual(prompts, [{"result"}, {"result"}, {"error"}])
        self.assertEqual(len(self.radio_calls()), 2)

    def test_initialize_and_both_lists_of_one_principal_share_one_rate_limit_of_their_own_and_pings_pass_beyond_it(self):
        calls = (("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {}), ("ping", {}), ("ping", {}), ("ping", {}), ("prompts/list", {}), ("ping", {}))
        with mock.patch.object(principals, "ACT_LIMIT", 2):
            found = [set(json.loads(self.raw_rpc(method, params, self.auth))) - {"jsonrpc", "id"} for method, params in calls]
            read = self.rest("radio_read", {}, self.auth)[0]
        self.assertEqual((found, read), ([{"result"}, {"result"}, {"result"}, {"result"}, {"result"}, {"error"}, {"result"}], 200))

    def test_a_lone_surrogate_or_a_control_character_in_any_text_is_refused_before_the_radio_runs(self):
        for text in ("a\ud800b", "a\u0000b", "a\u001bb", "a\u007fb"):
            with self.subTest(text=ascii(text)):
                self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": text}, self.auth)[0], 400)
                self.assertEqual(self.rest("radio_post", {"class": "post", "text": "hi", "to": [f"Do{text}cs"]}, self.auth)[0], 400)
        self.assertEqual(self.radio_calls(), [])
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": "tab\tand\nline"}, self.auth)[0], 200)

    def test_the_tools_name_no_operator_only_tool(self):
        listed = self.raw_rpc("tools/list", {}, self.auth)
        for name in {entry["name"] for entry in self.httpd.hub.tools()} - set(FUNCTIONS):
            with self.subTest(name=name):
                self.assertNotIn(name.encode(), listed)

    def test_only_a_rule_naming_the_principals_id_decides_its_decisions(self):
        now = int(time.time())
        for pattern in ("*", "Ext*", "Ext Agent", self.agent):
            self.signed_rule(self.signer, {"kind": "decision", "tool": "", "pattern": pattern, "scope": "*", "expires": now + 3600})
        hub = self.httpd.hub

        def matching(decision_id: str) -> list[str]:
            record = hub.decisions.get(decision_id)
            subject = subject_of("decision", record, hub.deciders("decision", record))
            return sorted(rule["pattern"] for rule in hub.rules.listed() if rule_matches(rule, "decision", subject, time.time()))

        made = self.rest("decision_request", QUESTION, self.auth)[1]
        self.assertEqual(matching(made["id"]), [self.agent])
        asked = hub.decision_request({**QUESTION, "agent": "Ext Agent"}, "")
        self.assertEqual(matching(asked["id"]), sorted(["*", "Ext*", "Ext Agent"]))
        posing = hub.decision_request({**QUESTION, "agent": self.agent}, "")
        self.assertEqual(matching(posing["id"]), ["*"])


class TestAllowlist(ScopeCase):
    def setUp(self):
        super().setUp()
        self.auth = self.grant(self.agent, self.agent_key, (["post", "newsletter"], ["newsletter"]), {"memory": "read", "rasci": "write", "repos": "read"}, False)

    def test_a_secret_like_field_planted_in_any_function_answer_never_leaves(self):
        with mock.patch.object(PrincipalCalls, "principal_functions", lambda _hub: dict.fromkeys(FUNCTIONS, planted_answer)):
            for name in FUNCTIONS:
                with self.subTest(function=name):
                    status, _, rest = self.send(f"/principal/api/{name}", ARGUMENTS[name], self.auth)
                    self.assertEqual(status, 200, rest)
                    self.assertNotIn(SECRET.encode(), rest)
                    self.assertNotIn(SECRET.encode(), self.raw_rpc("tools/call", {"name": name, "arguments": ARGUMENTS[name]}, self.auth))

    def test_a_secret_like_field_planted_in_any_mcp_method_result_or_deep_in_an_input_schema_never_leaves(self):
        real = Mcp.initialize
        prompt = {**PLANTED, "description": "d", "messages": [{**PLANTED, "role": "user", "content": {**PLANTED, "type": "text", "text": "kept"}}]}
        schema = {**PLANTED, "type": "object", "properties": {"text": {**PLANTED, "type": "string"}, SECRET: {"type": "string"}, "to": {"type": "array", "items": {**PLANTED, "type": "string"}}}}
        patches = (
            mock.patch.object(Mcp, "initialize", lambda hub, params: {**real(hub, params), **PLANTED, "serverInfo": {**PLANTED, "name": "hub", "version": "1"}}),
            mock.patch.object(PrincipalCalls, "principal_tools", lambda _hub: [{**PLANTED, "name": "t", "description": "d", "inputSchema": schema}]),
            mock.patch.object(PrincipalCalls, "principal_prompts", lambda _hub, _caller: [{**PLANTED, "name": "p", "description": "d"}]),
            mock.patch.object(PrincipalCalls, "principal_prompt", lambda _hub, _caller, _params: prompt),
        )
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        for method, params in (("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {}), ("prompts/list", {}), ("prompts/get", {"name": "p"})):
            with self.subTest(method=method):
                body = self.raw_rpc(method, params, self.auth)
                self.assertIn("result", json.loads(body))
                self.assertNotIn(SECRET.encode(), body)

    def test_negative_control_tools_list_carries_every_real_input_schema_whole(self):
        listed = {entry["name"]: entry["inputSchema"] for entry in self.mcp("tools/list", {}, self.auth)["result"]["tools"]}
        self.assertEqual(listed, {entry["name"]: entry["inputSchema"] for entry in self.httpd.hub.principal_tools()})

    def test_negative_control_a_value_under_a_key_the_allowlist_names_does_leave(self):
        named = {"scope": "shared", "learnings": [{"id": "x", "text": SECRET, "label": "shared"}]}
        with mock.patch.object(PrincipalCalls, "principal_functions", lambda _hub: {**dict.fromkeys(FUNCTIONS, planted_answer), "memory_read": lambda _caller, _arguments: named}):
            status, _, body = self.send("/principal/api/memory_read", {"scope": "shared"}, self.auth)
        self.assertEqual(status, 200, body)
        self.assertIn(SECRET.encode(), body)


class TestEquality(ScopeCase):
    def setUp(self):
        super().setUp()
        self.human = self.person("Hanna Hart", "internal", ["guest"])
        same = ((["newsletter"], ["newsletter"]), {"memory": "read", "rasci": "write", "repos": "read"})
        self.human_auth = self.grant(self.human, key(-8, "internal-hanna"), *same, True)
        self.agent_auth = self.grant(self.agent, self.agent_key, *same, False)

    def answers(self, auth: tuple, name: str) -> list[object]:
        found = [self.rest("memory_read", {"scope": "shared"}, auth), self.rest("memory_read", {"scope": "team"}, auth), self.rest("radio_read", {}, auth),
                 self.rest("task_claim", {"task": "work/missing"}, auth), self.rest("decision_wait", ARGUMENTS["decision_wait"], auth),
                 self.mcp("tools/list", {}, auth)["result"], self.mcp("prompts/list", {}, auth)["result"]]
        return json.loads(json.dumps(found).replace(name, "<principal>"))

    def test_an_internal_human_and_an_external_agent_with_the_same_scopes_get_the_same_answers(self):
        self.assertEqual((self.row(self.human)["external"], self.row(self.agent)["external"]), (False, True))
        human = self.answers(self.human_auth, "Hanna Hart")
        self.assertEqual(human, self.answers(self.agent_auth, "Ext Agent"))
        self.assertEqual([row["id"] for row in human[0][1]["learnings"]], ["l3"])
        self.assertEqual(human[1][0], 403)

    def test_the_assign_action_is_offered_and_taken_for_assignable_principals_only(self):
        self.assertEqual((self.row(self.human)["offers"], self.row(self.agent)["offers"]), (["assign"], []))
        status, body = self.sheet_signed("/api/externals/assign", {"task": TASK, "principal": self.agent})
        self.assertEqual(status, 403, body)
        status, body = self.sheet_signed("/api/externals/assign", {"task": TASK, "principal": self.human})
        self.assertEqual(status, 200, body)
        self.assertEqual([args for script, args in self.scripts.calls if script.endswith("rasci.py")], [["set", TASK, "--worker=Hanna Hart"]])


if __name__ == "__main__":
    unittest.main()
