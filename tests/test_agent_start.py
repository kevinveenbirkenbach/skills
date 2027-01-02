from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import subprocess
import unittest

from hub_support import HUB
from kvb_orchestrator.signed import agentstart as hub_start

start = importlib.import_module("agentstart")
agentrun = importlib.import_module("agentrun")

ROW = {"task": "skills/hub-324", "title": "Start an agent", "objective": "Put work in motion", "ended": False, "worktree": "/home/op/skills/.state/hub-324"}
RESULTS = ["the item is signed", "a forged item starts nothing"]
GUARDED = {"permissions": {"defaultMode": "default", "disableBypassPermissionsMode": "disable"}, "sandbox": {"enabled": True, "allowUnsandboxedCommands": False, "autoAllowBashIfSandboxed": False}}
HUB_MCP = "http://127.0.0.1:8484/mcp"
TEMPLATES = HUB / "templates"
PAGE = r"""
const AgentStart = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const shown = JSON.parse(process.argv[3]);
console.log(JSON.stringify({startable: cases.map((row) => AgentStart.startable(row)), item: AgentStart.item(shown, shown.digest), limits: AgentStart.limitRows(shown),
  stopped: ["", "It may go on"].map((words) => AgentStart.stopped("Hub x", {goes_on: words})),
  bench: AgentStart.workbenchTasks(cases, "github.com/me/demo").map((row) => row.task), all: AgentStart.workbenchTasks(cases, null).map((row) => row.task)}));
"""


def prompt(note: str = "") -> str:
    return start.prompt_of(ROW, RESULTS, note)


def item(**changes: object) -> dict:
    return {**start.start_item(ROW, prompt(), "claude"), **changes}


class TestStartable(unittest.TestCase):
    def test_an_open_task_with_a_worktree_is_startable(self):
        self.assertIsNone(start.startable(ROW))

    def test_operator_and_hotfix_tasks_ended_tasks_and_tasks_without_a_worktree_are_not(self):
        for row in ({**ROW, "task": "operator/row-7"}, {**ROW, "task": "hotfix/core-1"}, {**ROW, "ended": True}, {**ROW, "ended": None}, {**ROW, "worktree": ""}, {**ROW, "worktree": "relative/path"}, {**ROW, "task": ""}):
            with self.subTest(row=row):
                self.assertIsNotNone(start.startable(row))

    def test_a_task_whose_agent_name_is_past_the_worker_limit_or_not_one_line_is_not(self):
        fits = "t" * (start.NAME_LIMIT - len(start.NAME_PREFIX))
        self.assertIsNone(start.startable({**ROW, "task": fits}))
        for task in (fits + "x", "skills/a\nb", "skills/a\u200bb"):
            with self.subTest(task=task[:20]):
                self.assertIsNotNone(start.startable({**ROW, "task": task}))

    def test_the_hub_loads_the_very_checks_the_runner_imports(self):
        self.assertEqual(hub_start.start_item(ROW, prompt(), "claude"), start.start_item(ROW, prompt(), "claude"))
        self.assertEqual(hub_start.prompt_of(ROW, RESULTS, "n"), start.prompt_of(ROW, RESULTS, "n"))


class TestPrompt(unittest.TestCase):
    def test_the_prompt_names_the_agent_its_binding_then_task_title_objective_every_key_result_and_the_note_last(self):
        lines = prompt("mind the queue").splitlines()
        self.assertEqual(lines[0], "You are Hub skills/hub-324, an agent the operator started from the hub.")
        self.assertIn('caller_bind with agent "Hub skills/hub-324"', lines[1])
        self.assertEqual(lines[2:], [
            "Task skills/hub-324: Start an agent", "Objective: Put work in motion",
            "Key result: the item is signed", "Key result: a forged item starts nothing", "Operator note: mind the queue"])

    def test_without_a_note_no_note_line_is_added(self):
        self.assertFalse(prompt().splitlines()[-1].startswith("Operator note"))

    def test_a_note_of_two_lines_a_control_character_or_past_the_limit_is_refused(self):
        for note in ("one\ntwo", "bell\x07", "hidden\u200bjoin", "x" * (start.NOTE_LIMIT + 1)):
            with self.subTest(note=note[:20]), self.assertRaises(ValueError):
                prompt(note)

    def test_negative_control_a_note_at_the_limit_passes(self):
        self.assertTrue(prompt("x" * start.NOTE_LIMIT).endswith("x"))


class TestItem(unittest.TestCase):
    def test_the_item_covers_the_prompt_by_its_digest_and_names_the_fixed_profile_and_limits(self):
        found = item()
        self.assertEqual(tuple(found), start.FIELDS)
        self.assertEqual(found["prompt_sha256"], hashlib.sha256(prompt().encode("utf-8")).hexdigest())
        self.assertEqual((found["kind"], found["profile"], found["limits"]), (start.KIND, start.PROFILE, start.LIMITS))

    def test_the_exact_item_passes(self):
        self.assertIsNone(start.item_problem(item(), ROW, prompt(), 0))

    def test_one_changed_byte_in_the_prompt_a_changed_limit_another_task_or_worktree_is_refused(self):
        changed = prompt()[:-1] + "X"
        cases = [
            (item(), changed),
            (item(limits={**start.LIMITS, "wall_seconds": start.LIMITS["wall_seconds"] + 1}), prompt()),
            (item(task="skills/other"), prompt()),
            (item(worktree="/home/op"), prompt()),
            (item(profile="host"), prompt()),
        ]
        for signed, built in cases:
            with self.subTest(signed=signed):
                self.assertIsNotNone(start.item_problem(signed, ROW, built, 0))

    def test_a_missing_or_added_field_an_unknown_runtime_or_no_object_is_refused(self):
        missing = item()
        del missing["limits"]
        for signed in (missing, {**item(), "argv": ["--dangerously-skip-permissions"]}, item(runtime="shell"), None, []):
            with self.subTest(signed=signed):
                self.assertIsNotNone(start.item_problem(signed, ROW, prompt(), 0))

    def test_a_second_start_while_one_runs_is_refused_with_the_reason(self):
        self.assertIn("runs already", start.item_problem(item(), ROW, prompt(), 1))

    def test_an_item_for_a_task_that_ended_since_signing_is_refused(self):
        self.assertIsNotNone(start.item_problem(item(), {**ROW, "ended": True}, prompt(), 0))


class TestLaunch(unittest.TestCase):
    def test_the_launch_runs_the_runtime_in_the_tasks_box_restricted_with_guarded_settings_and_only_the_signing_proxy(self):
        argv = start.launch_argv(item(), HUB_MCP)
        self.assertEqual(argv[:4], [start.BOX, "--workspace", ROW["worktree"], "run"])
        self.assertEqual(argv[4:7], ["timeout", f"--kill-after={start.KILL_AFTER}", str(start.LIMITS["wall_seconds"])])
        self.assertEqual(argv[7:9], ["claude", "-p"])
        self.assertIn("--restricted", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], start.MODE)
        self.assertEqual(argv[argv.index("--name") + 1], "Hub skills/hub-324")
        self.assertIn("--strict-mcp-config", argv)
        servers = json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]
        self.assertEqual(servers, {start.SERVER: {"type": "stdio", "command": start.BOX_PYTHON, "args": [start.BOX_PROXY, HUB_MCP]}})
        self.assertIsNone(start.settings_problem(json.loads(argv[argv.index("--settings") + 1])))
        self.assertIsNone(start.argv_problem(argv))
        self.assertIsNone(agentrun.launch_problem(argv))

    def test_the_proxy_takes_only_the_hubs_mcp_url_on_loopback(self):
        for url in ("http://10.0.0.2:8484/mcp", "https://127.0.0.1:8484/mcp", "http://127.0.0.1:8484/mcp/x", "http://localhost:8484/mcp"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                start.mcp_config(url)

    def test_negative_control_a_launch_with_a_bypass_flag_or_open_settings_is_refused_before_it_starts(self):
        argv = start.launch_argv(item(), HUB_MCP)
        at = argv.index("--settings") + 1
        opened = [*argv[:at], json.dumps({**start.settings_of(), "sandbox": {"enabled": True, "allowUnsandboxedCommands": False}}), *argv[at + 1:]]
        for bad in ([*argv, "--dangerously-skip-permissions"], [*argv, "--permission-mode=bypassPermissions"], opened, argv[:at - 1]):
            with self.subTest(tail=bad[-1][:40]):
                self.assertIsNotNone(agentrun.launch_problem(bad))


class TestBypass(unittest.TestCase):
    def test_every_bypass_form_in_the_argv_is_refused(self):
        for argv in (["claude", "--dangerously-skip-permissions", "-p"], ["claude", "--allow-dangerously-skip-permissions"],
                     ["claude", "--permission-mode", "bypassPermissions"], ["claude", "--permission-mode=bypassPermissions"]):
            with self.subTest(argv=argv):
                self.assertIsNotNone(start.argv_problem(argv))

    def test_negative_control_a_guarded_argv_passes(self):
        self.assertIsNone(start.argv_problem(["claude", "-p", "--permission-mode", "manual", "--output-format", "stream-json"]))

    def test_settings_with_a_bypass_an_allow_rule_no_sandbox_unsandboxed_or_unasked_commands_are_refused(self):
        sandbox = GUARDED["sandbox"]
        for settings in ({**GUARDED, "permissions": {"defaultMode": "bypassPermissions", "disableBypassPermissionsMode": "disable"}}, {**GUARDED, "permissions": {}},
                         {**GUARDED, "permissions": {**GUARDED["permissions"], "allow": ["Bash(*)"]}},
                         {**GUARDED, "sandbox": {**sandbox, "enabled": False}}, {**GUARDED, "sandbox": {"enabled": True, "autoAllowBashIfSandboxed": False}},
                         {**GUARDED, "sandbox": {**sandbox, "allowUnsandboxedCommands": True}}, {**GUARDED, "sandbox": {"enabled": True, "allowUnsandboxedCommands": False}}, {}, None):
            with self.subTest(settings=settings):
                self.assertIsNotNone(start.settings_problem(settings))

    def test_negative_control_guarded_settings_and_the_launchs_own_pass(self):
        self.assertIsNone(start.settings_problem(GUARDED))
        self.assertIsNone(start.settings_problem(start.settings_of()))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPageTwin(unittest.TestCase):
    def test_the_page_builds_the_hubs_item_and_offers_start_exactly_where_the_hub_would_start(self):
        rows = [
            {**ROW, "repo": "github.com/me/demo"}, {**ROW, "task": "operator/row-1", "repo": "github.com/me/demo"}, {**ROW, "task": "hotfix/x", "repo": "github.com/me/demo"},
            {**ROW, "task": "skills/done", "ended": True, "repo": "github.com/me/demo"}, {**ROW, "task": "skills/no-tree", "worktree": "", "repo": "github.com/me/demo"},
            {**ROW, "task": "t" * 61, "repo": "github.com/me/demo"}, {**ROW, "task": "skills/other", "repo": "github.com/me/other"},
        ]
        found = item()
        shown = {**{key: found[key] for key in ("task", "worktree", "runtime", "profile", "limits")}, "digest": found["prompt_sha256"], "down": start.ending(found["worktree"])}
        done = subprocess.run(["node", "-e", PAGE, str(TEMPLATES / "agentstart.js"), json.dumps(rows), json.dumps(shown)], capture_output=True, text=True, timeout=60, check=True)
        page = json.loads(done.stdout)
        self.assertEqual([reason is None for reason in page["startable"]], [start.startable(row) is None for row in rows])
        self.assertEqual(page["item"], found)
        self.assertEqual(page["bench"], ["skills/hub-324"])
        self.assertEqual(page["all"], ["skills/hub-324", "skills/other"])
        self.assertEqual([label for label, _ in page["limits"]], ["Wall clock", "Memory", "Token budget", "After Stop or the budget"])
        self.assertEqual(page["limits"][0][1], "2 h")
        self.assertIn(f"may go on until the 2 h are over; this ends it there: agentbox --workspace {ROW['worktree']} down", page["limits"][-1][1])
        self.assertEqual(page["stopped"], [{"title": "Stopped: Hub x", "lines": []}, {"title": "Stop goes to the runner: Hub x", "lines": ["It may go on"]}])


if __name__ == "__main__":
    unittest.main()
