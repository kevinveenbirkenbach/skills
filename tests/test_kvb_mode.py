from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_support import HUB, REPO_ROOT

SKILLS = REPO_ROOT / "skills"
ORGANIZE = SKILLS / "kvb-org-organize" / "scripts"
HELPER = SKILLS / "kvb-org-operator" / "scripts" / "run_or_row.py"
LEVEL = re.compile(r"^(OK|WARN|FAIL) +([\w.-]+)/(.+?): ")
READS_MODE = re.compile(r"\bKVB_MODE\b")
RECORDER = """import sys
sys.path.pop(0)
import json, os
with open(os.environ["RECORD"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"script": __file__, "argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
"""


def loaded(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


kvb_mode = loaded("kvb_test_kvb_mode", ORGANIZE / "kvb_mode.py")
connect = loaded("kvb_test_connect_mode", HUB / "client" / "connect.py")
GUARDED = {"enabled": True, "allowUnsandboxedCommands": False, "filesystem": {"denyRead": ["~/.ssh"], "allowWrite": ["/srv/agents"]}}


class KvbModeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.skills = self.root / "skills"
        (self.home / ".claude").mkdir(parents=True)
        self.skills.mkdir()
        for patched in (
            mock.patch.dict(os.environ, {"HOME": str(self.home), "CLAUDE_PROJECT_DIR": str(self.root / "project")}),
            mock.patch.object(kvb_mode.MODE, "MANAGED", self.root / "managed.json"),
            mock.patch.object(kvb_mode, "TMP_ROOT", str(self.root / "tmp-root")),
        ):
            patched.start()
            self.addCleanup(patched.stop)

    def settings(self, data: dict) -> None:
        (self.home / ".claude" / "settings.json").write_text(json.dumps(data), encoding="utf-8")

    def declare(self, skill: str, steps: list[dict]) -> None:
        folder = self.skills / skill
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
        (folder / kvb_mode.CONFIGURE).write_text(json.dumps({"steps": steps}), encoding="utf-8")

    def check(self, mode: str) -> tuple[int, list[tuple[str, str, str]]]:
        out = io.StringIO()
        code = kvb_mode.check(kvb_mode.Context(mode, ""), self.skills, out)
        lines = out.getvalue().splitlines()
        parsed = [LEVEL.match(line) for line in lines]
        self.assertTrue(all(parsed), lines)
        return code, [match.groups() for match in parsed]


class TestCheck(KvbModeCase):
    def test_one_line_per_declared_step_and_exit_one_on_any_fail(self):
        self.settings({"sandbox": GUARDED, "env": {"ANSIBLE_LOCAL_TEMP": "/srv/agents/ansible"}})
        self.declare("kvb-a", [{"name": "ansible temp", "modes": ["guarded"], "kind": "env", "var": "ANSIBLE_LOCAL_TEMP", "value": "/srv/agents/ansible", "write": True}])
        self.declare("kvb-b", [{"name": "uv cache", "modes": ["guarded"], "kind": "env", "var": "UV_CACHE_DIR", "value": "{tmp}/uv"},
                               {"name": "sandbox", "modes": ["guarded", "free"], "kind": "sandbox"}])
        code, lines = self.check("guarded")
        self.assertEqual([(skill, name) for _, skill, name in lines], [("kvb-a", "ansible temp"), ("kvb-b", "uv cache"), ("kvb-b", "sandbox")])
        self.assertEqual([level for level, _, _ in lines], ["OK", "FAIL", "OK"])
        self.assertEqual(code, 1)

    def test_all_steps_ok_exit_zero(self):
        self.settings({"sandbox": GUARDED, "env": {"UV_CACHE_DIR": f"{kvb_mode.TMP_ROOT}/uv"}})
        self.declare("kvb-b", [{"name": "uv cache", "modes": ["guarded"], "kind": "env", "var": "UV_CACHE_DIR", "value": "{tmp}/uv", "write": True}])
        self.assertEqual(self.check("guarded"), (0, [("OK", "kvb-b", "uv cache")]))

    def test_a_guarded_write_outside_the_declared_allowlist_fails(self):
        self.settings({"sandbox": GUARDED, "env": {"XDG_CACHE_HOME": str(self.home / ".cache")}})
        self.declare("kvb-c", [{"name": "xdg", "modes": ["guarded"], "kind": "env", "var": "XDG_CACHE_HOME", "value": "{home}/.cache", "write": True},
                               {"name": "scratch", "modes": ["guarded"], "kind": "path", "path": "{home}/scratch", "access": "write"}])
        code, lines = self.check("guarded")
        self.assertEqual(([level for level, _, _ in lines], code), (["FAIL", "FAIL"], 1))

    def test_negative_control_the_same_steps_pass_for_a_free_agent(self):
        self.settings({"env": {"XDG_CACHE_HOME": str(self.home / ".cache")}})
        self.declare("kvb-c", [{"name": "xdg", "modes": ["guarded"], "kind": "env", "var": "XDG_CACHE_HOME", "value": "{home}/.cache", "write": True},
                               {"name": "sandbox", "modes": ["guarded", "free"], "kind": "sandbox"}])
        self.assertEqual(self.check("free"), (0, [("OK", "kvb-c", "xdg"), ("OK", "kvb-c", "sandbox")]))

    def test_a_read_path_under_deny_read_fails_and_a_broken_file_fails(self):
        self.settings({"sandbox": {**GUARDED, "filesystem": {**GUARDED["filesystem"], "denyRead": ["~/.cache"]}}})
        self.declare("kvb-d", [{"name": "db", "modes": ["guarded"], "kind": "path", "path": "{home}/.cache/quality/db", "access": "read"}])
        broken = self.skills / "kvb-e"
        broken.mkdir()
        (broken / kvb_mode.CONFIGURE).write_text("{not json", encoding="utf-8")
        code, lines = self.check("guarded")
        self.assertEqual(([level for level, _, _ in lines], code), (["FAIL", "FAIL"], 1))

    def test_a_script_step_runs_below_its_skill_and_its_exit_decides(self):
        self.settings({})
        self.declare("kvb-f", [{"name": "ok", "kind": "script", "modes": ["guarded"], "check": ["scripts/ok.py"]},
                               {"name": "bad", "kind": "script", "modes": ["guarded"], "check": ["scripts/bad.py"]},
                               {"name": "gone", "kind": "script", "modes": ["guarded"], "check": ["scripts/gone.py"]},
                               {"name": "repo", "kind": "script", "modes": ["guarded"], "check": ["scripts/ok.py", "{repo}"]}])
        scripts = self.skills / "kvb-f" / "scripts"
        scripts.mkdir()
        (scripts / "ok.py").write_text("print('fine')\n", encoding="utf-8")
        (scripts / "bad.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
        code, lines = self.check("guarded")
        self.assertEqual([level for level, _, _ in lines], ["OK", "FAIL", "FAIL", "WARN"])
        self.assertEqual(code, 1)


class TestSetup(KvbModeCase):
    def test_setup_writes_the_env_step_and_its_folder_then_checks(self):
        self.settings({"sandbox": GUARDED, "env": {"KEEP": "1"}})
        value = self.root / "tmp-root" / "ansible"
        self.declare("kvb-a", [{"name": "ansible temp", "modes": ["guarded"], "kind": "env", "var": "ANSIBLE_LOCAL_TEMP", "value": str(value), "write": True}])
        out = io.StringIO()
        with mock.patch.object(kvb_mode, "TMP_ROOT", str(self.root / "tmp-root")):
            code = kvb_mode.setup(kvb_mode.Context("guarded", ""), self.skills, out)
        written = json.loads((self.home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(written["env"], {"KEEP": "1", "ANSIBLE_LOCAL_TEMP": str(value)})
        self.assertTrue(value.is_dir())
        self.assertEqual(code, 0, out.getvalue())

    def test_setup_inside_an_agent_or_its_sandbox_touches_nothing(self):
        self.settings({"env": {}})
        self.declare("kvb-a", [{"name": "x", "modes": ["guarded"], "kind": "env", "var": "X", "value": "{tmp}/x"}])
        for marker in kvb_mode.AGENT_MARKERS:
            with self.subTest(marker=marker), mock.patch.dict(os.environ, {marker: "1", "KVB_SKILLS": str(self.skills)}):
                self.assertEqual(kvb_mode.main(["setup", "guarded"]), 2)
        self.assertEqual(json.loads((self.home / ".claude" / "settings.json").read_text(encoding="utf-8")), {"env": {}})


class TestShippedSteps(unittest.TestCase):
    def test_every_shipped_configure_file_holds_valid_steps_for_known_modes(self):
        steps = kvb_mode.declared(SKILLS)
        self.assertTrue(steps)
        for skill, step in steps:
            with self.subTest(skill=skill, step=step.get("name")):
                self.assertNotEqual(step["kind"], "broken")
                self.assertTrue(set(step["modes"]) <= set(kvb_mode.MODES))
                self.assertTrue((SKILLS / skill / "SKILL.md").is_file())

    def test_every_shipped_guarded_write_stays_inside_the_sandbox_temp_root(self):
        for skill, step in kvb_mode.declared(SKILLS):
            writes = step.get("write") or step.get("access") == "write"
            if "guarded" in step.get("modes", []) and writes:
                with self.subTest(skill=skill, step=step["name"]):
                    value = kvb_mode.expand(str(step.get("value") or step.get("path")), "")
                    self.assertTrue(Path(value).is_relative_to(kvb_mode.TMP_ROOT), value)


class TestMakeAndHubRunTheSameSetup(unittest.TestCase):
    def test_the_hub_row_runs_the_make_target_that_runs_kvb_mode_setup(self):
        with tempfile.TemporaryDirectory() as repo:
            Path(repo, "Makefile").write_text("", encoding="utf-8")
            with mock.patch.object(connect, "checkout", return_value=repo):
                for kind, mode in connect.MODES.items():
                    with self.subTest(kind=kind):
                        self.assertEqual(connect.steps(connect.parser().parse_args([kind])), [["make", "-C", repo, "mode-setup", f"MODE={mode}"]])
        dry =subprocess.run(["make", "-n", "-C", str(REPO_ROOT), "mode-setup", "MODE=guarded"], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("kvb_mode.py setup \"guarded\"", dry.stdout)


class TestRunOrRow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.record = self.root / "record.jsonl"
        for script in ("kvb-org-queue/scripts/queue.py", "kvb-org-operator/scripts/operator.py"):
            path = self.root / script
            path.parent.mkdir(parents=True)
            path.write_text(RECORDER, encoding="utf-8")

    def run_helper(self, mode: str | None) -> tuple[int, list[dict]]:
        self.record.unlink(missing_ok=True)
        env = {key: value for key, value in os.environ.items() if key != "KVB_MODE"}
        env.update({"KVB_SKILLS": str(self.root), "RECORD": str(self.record), **({"KVB_MODE": mode} if mode is not None else {})})
        argv = [sys.executable, str(HELPER), "push-fix", "--kind", "light", "--task", "skills/push-fix", "--reason", "push the fix", "--dir", str(self.root), "--", "git", "push", "origin", "fix"]
        done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60, check=False)
        calls = [json.loads(line) for line in self.record.read_text(encoding="utf-8").splitlines()] if self.record.exists() else []
        return done.returncode, calls

    def test_a_free_agent_runs_the_step_through_the_queue_at_once(self):
        code, calls = self.run_helper("free")
        self.assertEqual(code, 0)
        self.assertEqual([Path(call["script"]).name for call in calls], ["queue.py"])
        self.assertEqual(calls[0]["argv"], ["hold", "--kind", "light", "--task", "skills/push-fix", "--", "git", "push", "origin", "fix"])

    def test_a_guarded_step_becomes_a_cli_only_row_with_the_same_command(self):
        for mode in ("guarded", "partly guarded", "unknown", None):
            with self.subTest(mode=mode):
                code, calls = self.run_helper(mode)
                self.assertEqual(code, 75)
                self.assertEqual([Path(call["script"]).name for call in calls], ["operator.py"])
                argv = calls[0]["argv"]
                self.assertEqual(argv[:2], ["add", "push-fix"])
                self.assertEqual(argv[argv.index("--command") + 1], "git push origin fix")
                self.assertTrue(argv[argv.index("--reason") + 1].startswith("CLI ONLY: "))
                self.assertEqual(argv[-1], "--cli")

    def test_no_skill_script_but_the_helper_and_the_mode_scripts_reads_kvb_mode(self):
        allowed = {HELPER, ORGANIZE / "agent_mode.py", ORGANIZE / "kvb_mode.py", ORGANIZE / "mode-env.sh"}
        readers = [path for path in sorted(SKILLS.glob("*/scripts/**/*")) if path.is_file() and path.suffix in (".py", ".sh", ".js")
                   and READS_MODE.search(path.read_text(encoding="utf-8", errors="replace")) and path not in allowed]
        self.assertEqual(readers, [])

    def test_the_mode_lint_finds_a_planted_reader_and_skips_lookalikes(self):
        self.assertTrue(READS_MODE.search('if os.environ.get("KVB_MODE") == "free":'))
        self.assertTrue(READS_MODE.search('[ "$KVB_MODE" = free ]'))
        self.assertIsNone(READS_MODE.search('os.environ.get("KVB_MODE_DIR")'))


if __name__ == "__main__":
    unittest.main()
