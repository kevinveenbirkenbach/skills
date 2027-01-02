from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB
from stubs import stub
from test_agent_start import HUB_MCP, ROW, item

agentlines = importlib.import_module("agentlines")
agentrun = importlib.import_module("agentrun")
agentstart = importlib.import_module("agentstart")
signing = importlib.import_module("signing")

SCRIPT = HUB / "client" / "agentlines.py"
FULL = ["set", "agent", "Ada", "--model", "opus", "--effort", "high", "--compact", "300000"]
HUB_LINE = ["set", "hub", "all", "--model", "sonnet", "--effort", "low", "--compact", "150000"]


class LinesCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.kept = Path(folder.name).resolve()
        self.file = self.kept / agentlines.FILE

    def apply(self, *changes: list[str]) -> None:
        for argv in changes:
            agentlines.apply(self.kept, agentlines.argv_of(argv))


class TestShape(unittest.TestCase):
    def refused(self, *argv: str) -> str:
        with self.assertRaises(signing.Refused) as caught:
            agentlines.argv_of(list(argv))
        return str(caught.exception)

    def test_a_line_may_name_any_of_the_three_for_an_agent_the_hubs_starts_and_the_cloud(self):
        for argv in (FULL, FULL[:5], [*FULL[:3], *FULL[7:]], HUB_LINE, ["set", "cloud", "all", "--effort", "max"], ["clear", "agent", "Hub skills/hub-1"], ["clear", "cloud", "all"]):
            with self.subTest(argv=argv):
                self.assertEqual(agentlines.argv_of(argv), argv)

    def test_a_size_outside_what_claude_code_takes_is_refused(self):
        for size in ("99999", "1000001", "0", "-100000", "1e5", "200 000", ""):
            with self.subTest(size=size):
                self.assertIn("from 100000 to 1000000", self.refused("set", "agent", "Ada", "--compact", size))
        for size in ("100000", "1000000"):
            self.assertTrue(agentlines.argv_of(["set", "agent", "Ada", "--compact", size]))

    def test_an_effort_claude_code_does_not_know_and_a_model_that_reads_as_an_option_are_refused(self):
        self.assertIn("low, medium, high, xhigh, max", self.refused("set", "agent", "Ada", "--effort", "ultra"))
        self.assertIn("no model name", self.refused("set", "agent", "Ada", "--model", "--restricted"))

    def test_the_size_of_a_cloud_agent_is_refused_with_the_place_that_sets_it(self):
        self.assertIn("cloud environment", self.refused("set", "cloud", "all", "--compact", "200000"))

    def test_any_other_shape_is_refused(self):
        for argv in ([], ["set", "agent", "Ada"], ["clear", "agent", "Ada", "--effort", "low"], ["set", "agent", "-x", "--effort", "low"], ["set", "hub", "Ada", "--effort", "low"], ["set", "team", "Ada", "--effort", "low"],
                     ["set", "agent", "Ada", "--effort"], ["set", "agent", "Ada", "--effort", "low", "--effort", "high"], ["set", "agent", "Ada", "--effort", "low", "--model", "opus"], ["set", "agent", "Ada", "--to", "x"], ["drop", "agent", "Ada"]):
            with self.subTest(argv=argv):
                self.assertIn("an agent settings change is", self.refused(*argv))
        with self.assertRaises(signing.Refused):
            agentlines.argv_of("set agent Ada")


class TestFile(LinesCase):
    def test_a_set_replaces_the_whole_line_and_a_clear_removes_it_and_leaves_the_others(self):
        self.apply(FULL, HUB_LINE, ["set", "agent", "Ada", "--effort", "low"])
        self.assertEqual(agentlines.read(self.kept), {"agent": {"Ada": {"effort": "low"}}, "hub": {"all": {"model": "sonnet", "effort": "low", "compact": 150000}}, "cloud": {}})
        self.apply(["clear", "agent", "Ada"])
        self.assertEqual(agentlines.read(self.kept)["agent"], {})
        self.assertEqual(agentlines.read(self.kept)["hub"]["all"]["model"], "sonnet")
        self.assertEqual([path.name for path in self.kept.iterdir()], [agentlines.FILE])

    def test_without_the_file_no_agent_has_a_line(self):
        self.assertEqual(agentlines.read(self.kept), {"agent": {}, "hub": {}, "cloud": {}})

    def test_a_file_that_holds_something_else_is_named_and_never_replaced(self):
        good = {"agent": {}, "hub": {}, "cloud": {}}
        for held in ("{", "[]", "{}", json.dumps({**good, "agent": {"Ada": {"compact": 5}}}), json.dumps({**good, "agent": {"Ada": {"compact": "300000"}}}), json.dumps({**good, "agent": {"Ada": {"compact": True}}}),
                     json.dumps({**good, "agent": {"Ada": {"effort": "ultra"}}}), json.dumps({**good, "agent": {"Ada": {"model": 7}}}), json.dumps({**good, "agent": {"Ada": {}}}), json.dumps({**good, "cloud": {"all": {"compact": 300000}}}),
                     json.dumps({**good, "hub": {"Ada": {"effort": "low"}}}), json.dumps({**good, "agent": {"Ada": {"effort": "low", "env": {}}}})):
            with self.subTest(held=held):
                self.file.write_text(held, encoding="utf-8")
                with self.assertRaisesRegex(LookupError, "agent-settings.json"):
                    self.apply(FULL)
                self.assertEqual(self.file.read_text(encoding="utf-8"), held)

    def test_the_file_takes_no_line_beyond_its_limit_but_changes_the_ones_it_holds(self):
        full = {"agent": {f"a{at}": {"effort": "low"} for at in range(agentlines.NAMES)}, "hub": {}, "cloud": {}}
        self.file.write_text(json.dumps(full), encoding="utf-8")
        with self.assertRaises(signing.Refused):
            self.apply(FULL)
        self.apply(["set", "agent", "a1", "--effort", "max"])
        self.assertEqual(agentlines.read(self.kept)["agent"]["a1"], {"effort": "max"})


class TestStart(LinesCase):
    def setUp(self):
        super().setUp()
        self.register = (Path("/rasci.py"), Path("/council"), self.kept)

    def launched(self) -> tuple[list[list[str]], list[dict]]:
        calls, told = [], []
        job = {"id": "j1", "item": item(), "prompt": "go"}

        def run(argv: list[str], *_rest: object) -> int:
            calls.append(argv)
            return 0

        agentrun.launch(job, self.register, "http://127.0.0.1:8484", told.append, run)
        return [argv for argv in calls if argv[0] == agentstart.BOX], told

    def test_a_hub_start_takes_model_and_effort_as_options_and_the_size_as_a_variable_inside_the_box(self):
        self.apply(HUB_LINE)
        ((argv,), _) = self.launched()
        at = argv.index("env")
        self.assertEqual(argv[at:at + 7], ["env", "CLAUDE_CODE_AUTO_COMPACT_WINDOW=150000", "claude", "--model", "sonnet", "--effort", "low"])
        self.assertLess(argv.index("run"), at)
        self.assertIsNone(agentrun.launch_problem(argv))

    def test_the_line_of_exactly_that_agent_counts_before_the_one_of_all(self):
        self.apply(HUB_LINE, ["set", "agent", agentstart.agent_name(ROW["task"]), "--effort", "max"])
        ((argv,), _) = self.launched()
        self.assertEqual(argv[argv.index("--effort") + 1], "max")
        self.assertNotIn("--model", argv)
        self.assertNotIn("env", argv)

    def test_without_a_line_it_starts_as_before(self):
        self.apply(FULL, ["set", "cloud", "all", "--effort", "max"])
        ((argv,), _) = self.launched()
        self.assertEqual(argv, agentstart.launch_argv(item(), HUB_MCP))
        self.register = None
        self.assertEqual(self.launched()[0], [argv])

    def test_a_file_that_cannot_be_read_starts_nothing_and_says_why(self):
        self.file.write_text("{", encoding="utf-8")
        started, told = self.launched()
        self.assertEqual(started, [])
        self.assertTrue(told[0]["refused"])
        self.assertIn("agent-settings.json cannot be read", told[0]["output"])

    def test_a_folder_that_is_not_the_runners_own_starts_nothing_and_says_why(self):
        self.apply(HUB_LINE)
        linked = self.kept.with_name(f"{self.kept.name}-linked")
        linked.symlink_to(self.kept, target_is_directory=True)
        self.addCleanup(linked.unlink)
        for folder, word in ((linked, "is a symlink"), (Path(""), "is no absolute path")):
            with self.subTest(folder=folder):
                self.register = (Path("/rasci.py"), Path("/council"), folder)
                started, told = self.launched()
                self.assertEqual(started, [])
                self.assertTrue(told[0]["refused"])
                self.assertIn(word, told[0]["output"])
        self.register = (Path("/rasci.py"), Path("/council"), self.kept / "gone")
        ((argv,), _) = self.launched()
        self.assertEqual(argv, agentstart.launch_argv(item(), HUB_MCP))


class TestCommand(LinesCase):
    def run_it(self, *args: str) -> subprocess.CompletedProcess:
        tools = self.kept / "bin"
        if not tools.exists():
            stub("agent/claude.sh", tools / "claude")
        env = {key: value for key, value in os.environ.items() if key != agentlines.VARIABLE}
        return subprocess.run([sys.executable, "-B", str(SCRIPT), "--kept", str(self.kept), *args], capture_output=True, text=True, check=False, timeout=60, env={**env, "PATH": f"{tools}:{os.environ['PATH']}"})

    def test_the_command_for_a_terminal_starts_claude_code_with_the_line_of_the_agent(self):
        self.apply(FULL, HUB_LINE)
        done = self.run_it("start", "Ada", "--", "--continue")
        self.assertEqual(done.stdout.splitlines(), ["--name", "Ada", "--model", "opus", "--effort", "high", "--continue", "size=300000"])
        other = self.run_it("start", "Bob")
        self.assertEqual(other.stdout.splitlines(), ["--name", "Bob", "size=none"])
        self.assertIn("no line, the default counts", other.stderr)

    def test_a_file_that_cannot_be_read_starts_nothing(self):
        self.file.write_text("{", encoding="utf-8")
        done = self.run_it("start", "Ada")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("cannot be read", done.stderr)

    def test_show_names_every_line(self):
        self.apply(FULL, HUB_LINE)
        self.assertEqual(self.run_it("show").stdout.splitlines(), ["agent Ada: model opus, effort high, compact 300000", "hub all: model sonnet, effort low, compact 150000"])
        self.assertEqual(self.run_it("show", "Bob").stdout.strip(), "no line, the default counts")


if __name__ == "__main__":
    unittest.main()
