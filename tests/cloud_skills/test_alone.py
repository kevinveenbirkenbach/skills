from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2] / "skills"
ALONE = ("kvb-org-robot", "kvb-org-route", "kvb-org-perform", "kvb-org-parallel", "kvb-org-serial", "kvb-org-swarm", "kvb-org-coordinate", "kvb-help")
FOLDER_OF_THE_SESSION = "import os\nfrom pathlib import Path\n\n\ndef root():\n    return Path(os.environ['HOME']) / 'session'\n\n\ndurable = root\n"


class CloudCase(unittest.TestCase):
    """The eight skills beside one stand-in, in an empty home of a cloud session."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.skills, self.bin = self.base / "home", self.base / "skills", self.base / "bin"
        for folder in (self.home, self.bin):
            folder.mkdir()
        for name in ALONE:
            shutil.copytree(SKILLS / name, self.skills / name, ignore=shutil.ignore_patterns("__pycache__"))
        stand_in = self.skills / "kvb-org-organize" / "scripts" / "councilroot.py"
        stand_in.parent.mkdir(parents=True)
        stand_in.write_text(FOLDER_OF_THE_SESSION, encoding="utf-8")
        self.env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true", "CLAUDE_CODE_SESSION_ID": "s1", "PYTHONDONTWRITEBYTECODE": "1"}

    def run_script(self, script: str, *args: object) -> subprocess.CompletedProcess:
        """Args:
            script: SKILL/NAME of a script of the eight skills.
            args: its command line.
        """
        skill, name = script.split("/")
        starter = ["bash"] if name.endswith(".sh") else [sys.executable, "-I", "-B"]
        return subprocess.run([*starter, str(self.skills / skill / "scripts" / name), *map(str, args)], cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=60)

    def printed(self, script: str, *args: object) -> list[str]:
        done = self.run_script(script, *args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout.splitlines()


class TestRoute(CloudCase):
    def spawn(self, task_class: str, *args: str) -> dict[str, str]:
        lines = self.printed("kvb-org-route/route.py", "resolve", task_class, "--harness", "claude-code", *args)
        return dict(line.split(": ", 1) for line in lines)

    def test_small_work_runs_on_haiku_and_all_other_work_on_opus_for_a_caller_that_costs_as_much(self):
        for caller in ("claude-opus-9", "fable"):
            for task_class, model in (("lookup", "haiku"), ("mechanical-edit", "haiku"), ("review-lens", "opus"), ("verify", "opus"), ("judgement", "opus")):
                with self.subTest(caller=caller, task_class=task_class):
                    self.assertEqual(self.spawn(task_class, "--caller", caller)["model"], model)

    def test_a_spawn_never_costs_more_than_its_caller(self):
        for args in (("--caller", "sonnet"), ("--caller", "haiku"), ()):
            with self.subTest(args=args):
                self.assertNotIn("model", self.spawn("judgement", *args))
                self.assertEqual(self.spawn("lookup", *args)["model"], "haiku")

    def test_a_checked_class_starts_small_and_goes_up_once_on_red(self):
        self.assertEqual(self.spawn("spec-fix", "--caller", "opus")["model"], "haiku")
        self.assertEqual(self.spawn("spec-fix", "--caller", "opus", "--red")["model"], "opus")

    def test_disjoint_files_run_in_three_lanes_and_any_overlap_one_after_another(self):
        self.assertEqual(self.spawn("judgement", "--files", "src/a.py", "--busy", "src/b.py", "docs")["mode"], "parallel, lanes 3")
        for files, busy in ((["src/a.py"], ["src/a.py"]), (["src/a.py"], ["src"]), (["src"], ["./src/a.py"]), ([], ["src"])):
            with self.subTest(files=files, busy=busy):
                self.assertEqual(self.spawn("judgement", "--files", *files, "--busy", *busy)["mode"], "serial")

    def test_no_other_session_starts_whatever_the_spawn_names(self):
        self.assertEqual(self.spawn("judgement", "--files", "a.py", "--branch", "cloud/x", "--ci-jobs", "1")["where"], "local")

    def test_another_harness_and_the_laptops_commands_are_refused_with_the_reason(self):
        for args in (("resolve", "judgement", "--harness", "codex"), ("resolve", "judgement", "--harness", "claude-code", "--caller", "gpt-5"),
                     ("downgrades",), ("downgrade", "judgement", "fast"), ("session", "t", "--harness", "claude-code", "--agent", "a", "--url", "https://claude.ai/code/x")):
            with self.subTest(args=args):
                done = self.run_script("kvb-org-route/route.py", *args)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertTrue(done.stderr.strip())

    def test_the_classes_are_listed(self):
        self.assertIn("judgement", [line.split("\t")[0] for line in self.printed("kvb-org-route/route.py", "classes")])

    def test_without_the_spawn_log_the_answer_still_comes(self):
        shutil.rmtree(self.skills / "kvb-org-perform")
        done = self.run_script("kvb-org-route/route.py", "resolve", "lookup", "--harness", "claude-code", "--log", "find it")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("not logged", done.stderr)


class TestPerform(CloudCase):
    LOG = "kvb-org-perform/log.py"

    def test_a_routed_spawn_is_rated_and_counted_without_any_hook(self):
        self.printed("kvb-org-route/route.py", "resolve", "lookup", "--harness", "claude-code", "--log", "find it")
        self.printed(self.LOG, "run", "--description", "find it", "--minutes", "2", "--tokens", "10", "--outcome", "ok")
        self.printed(self.LOG, "feedback", "--description", "find it", "--completed", "yes", "--tests", "none", "--redo", "no")
        self.assertEqual(self.printed(self.LOG, "report")[1:], ["lookup\thaiku\tlow\t1\t1\t1\t100%\tno"])
        written = [json.loads(line) for line in (self.home / "session" / "subagent-model.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([line["kind"] for line in written], ["spawn", "run", "feedback"])

    def test_a_link_in_place_of_the_log_is_never_written_through(self):
        (self.home / "session").mkdir()
        elsewhere = self.home / "elsewhere"
        elsewhere.write_text("", encoding="utf-8")
        (self.home / "session" / "subagent-model.jsonl").symlink_to(elsewhere)
        self.assertTrue(self.printed(self.LOG, "followup", "--description", "d", "--text", "t")[0].startswith("pending: "))
        self.assertEqual(elsewhere.read_text(encoding="utf-8"), "")

    def test_the_model_lookup_names_the_router_instead_of_a_missing_hub(self):
        done = self.run_script("kvb-org-perform/models.py", "resolve", "judgement", "--harness", "claude-code")
        self.assertEqual(done.returncode, 2)
        self.assertIn("route.py resolve", done.stderr)
        table = self.base / "models.json"
        table.write_text(json.dumps({"resolved": {"judgement": {"claude-code": {"model": "opus", "effort": "high", "tier": "deep"}}}}), encoding="utf-8")
        self.assertEqual(self.printed("kvb-org-perform/models.py", "resolve", "judgement", "--harness", "claude-code", "--file", table), ["opus\thigh\tdeep"])


if __name__ == "__main__":
    unittest.main()
