from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "hooks.py"
SHIPPED = REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json"
QUEUE = "kvb-org-queue/scripts/queue.py"
LIGHT = ("ls -la src", "git status && git diff --stat", "cat a.md | head -5", "cd /tmp; pwd", "echo 'gate.py run'")
GATED = ("grep -rn foo src", "python3 -m pytest tests/x.py", "timeout 60 ruff check .", "cd tests && rg foo")
QUEUED = (
    "python3 queue.py hold --kind test --task t -- make test", "python3 qu\"\"eue.py hold --kind test --task t -- rm -rf /x",
    "python3 q.py; python3 'queue.py' hold", "python3 queue.py list", "bash -c \"python3 queue.py hold --kind test --task t -- make test\"",
)
HEAVY = (
    "make test", "docker build .", "python3 -m pytest tests", "python3 gate.py run --target lint", "bash -c 'python3 ga\"\"te.py run'",
    "echo $(python3 gate.py hold -- x)", "bash <<EOF\npython3 gate.py run\nEOF", "sh -c \"sh -c 'gate.py  run'\"", "echo 'open quote", "queue 'open quote",
)
COMMANDS = (*LIGHT, *GATED, *QUEUED, *HEAVY)
CPUS = (10.0, 65.0, 75.0, 85.0, 95.0)
DRIVER = """import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("hooks_under_test", sys.argv[1])
hooks = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = hooks
spec.loader.exec_module(hooks)
asked = json.load(sys.stdin)
stdin, stdout = sys.stdin, sys.stdout
watch = hooks.imported(hooks.SKILLS / "kvb-org-organize/scripts/watch.py")
queue = hooks.imported(hooks.SKILLS / asked["queue"]) if asked["whole"] else None
answers = []
for sub, cpu, raw in asked["calls"]:
    for loaded in (watch, *([queue.watch] if queue else [])):
        loaded.quick_cpu = lambda window, cpu=cpu: cpu
    answers.append([hooks.handle(asked["queue"], sub, raw)])
    if asked["whole"]:
        quick, hooks.QUICK = hooks.QUICK, {}
        answers[-1].append(hooks.handle(asked["queue"], sub, raw))
        hooks.QUICK = quick
json.dump({"answers": answers, "loaded": [name for name in sys.modules if name.startswith(("kvbq_", "urllib.request"))]}, stdout)
"""


class TestQuickHook(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.council, self.config = self.base / "council", self.base / "config.json"
        self.council.mkdir(mode=0o700)
        (self.base / "tests").mkdir()
        (self.base / "tests" / "x.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
        self.shipped = json.loads(SHIPPED.read_text(encoding="utf-8"))
        self.config.write_text(json.dumps(self.shipped), encoding="utf-8")

    def event(self, command: object, tool: str = "Bash") -> str:
        return json.dumps({"session_id": "s", "tool_name": tool, "tool_input": {"command": command, "description": "d"}, "cwd": str(self.base)})

    def ask(self, calls: list[tuple[str, float, str]], whole: bool) -> dict:
        """Args:
            calls: (block or gate, the host CPU percent, the raw event) each.
            whole: whether queue.py answers each call too.

        Returns:
            {"answers": per call hooks.handle() with the quick file and, when
            whole, without it; "loaded": the core modules and the HTTP
            stack loaded by then}.
        """
        env = {
            "PATH": os.environ["PATH"], "HOME": str(self.base), "CLAUDE_PROJECT_DIR": str(self.base),
            "AGENTS_COUNCIL_ROOT": str(self.council), "AGENTS_COUNCIL_CONFIG": str(self.config),
        }
        given = json.dumps({"queue": QUEUE, "calls": calls, "whole": whole})
        done = subprocess.run([sys.executable, "-B", "-c", DRIVER, str(HOOKS)], input=given, env=env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def assert_same(self) -> list[list]:
        """Returns:
            queue.py's own answers, each equal to the one with the quick file.
        """
        raws = [*map(self.event, COMMANDS), self.event(""), self.event(None), self.event(7), "[]", "{", "{}"]
        calls = [("block", 10.0, raw) for raw in raws] + [("gate", cpu, raw) for cpu in CPUS for raw in (*raws, self.event(None, "Agent"), self.event("x", "Edit"))]
        answers = self.ask(calls, True)["answers"]
        for call, (quick, whole) in zip(calls, answers, strict=True):
            with self.subTest(call=call):
                self.assertEqual(quick, whole)
        return [whole for _, whole in answers]

    def test_the_shipped_config_gives_the_answers_of_the_queue_for_every_kind_of_call(self):
        answers = self.assert_same()
        self.assertEqual({code for code, _, _ in answers}, {0, 2})
        self.assertTrue(any("permissionDecision" in out for _, out, _ in answers))
        self.assertTrue(any("updatedInput" in out for _, out, _ in answers))

    def test_a_changed_absent_or_broken_config_gives_the_answers_of_the_queue(self):
        limits = {**self.shipped["load_limits"], "band_low": 60, "band_high": 70, "light_nice": 7}
        unset = {key: value for key, value in self.shipped["load_limits"].items() if key not in ("band_low", "band_high")}
        for name, text in (
            ("own band", json.dumps({**self.shipped, "load_limits": limits})), ("not enforced", json.dumps({**self.shipped, "queue_enforce": False})),
            ("edges of cpu alone", json.dumps({**self.shipped, "limits": {"cpu": {"lower": 10, "upper": 99}}})),
            ("edges of both", json.dumps({**self.shipped, "limits": {name: {"lower": 10, "upper": 99} for name in ("cpu", "ram")}})),
            ("no limits", json.dumps({key: value for key, value in self.shipped.items() if key != "load_limits"})), ("broken", "{"), ("empty", ""), ("absent", None),
            ("default edges", json.dumps({**self.shipped, "load_limits": unset})),
            ("one own edge", json.dumps({**self.shipped, "load_limits": {**unset, "band_low": 60}})),
            ("an exempt heavy command", json.dumps({**self.shipped, "never_block": [*self.shipped["never_block"], "make test"]})),
        ):
            with self.subTest(config=name):
                self.config.unlink(missing_ok=True)
                if text is not None:
                    self.config.write_text(text, encoding="utf-8")
                self.assert_same()

    def test_the_limits_file_gives_the_answers_of_the_queue_and_its_edges_count(self):
        others = {"ram": (70, 85, 92, 97), "swap": (20, 60, 90, 97), "disk": (70, 85, 95, 98), "psi": (1, 10, 30, 60)}
        for name, edges, given, denied in (
            ("early", (5, 60, 70, 99), others, [65.0, 75.0, 85.0, 95.0]), ("late", (70, 86, 98, 99), others, [95.0]),
            ("refused, so the config counts", (5, 60, 70, 99), {}, [95.0]),
        ):
            with self.subTest(limits=name):
                held = {metric: dict(zip(("lower", "upper", "stop", "mayday"), levels, strict=True)) for metric, levels in {"cpu": edges, **given}.items()}
                (self.council / "limits.json").write_text(json.dumps(held), encoding="utf-8")
                self.assert_same()
                answers = self.ask([("gate", cpu, self.event(None, "Agent")) for cpu in CPUS], False)["answers"]
                self.assertEqual([cpu for cpu, [(_, out, _)] in zip(CPUS, answers, strict=True) if "deny" in out], denied)
                for kept in self.council.glob("limits*"):
                    kept.unlink()

    def test_a_deny_or_ask_rule_for_a_held_command_gives_the_answers_of_the_queue(self):
        rules = self.base / ".claude" / "settings.json"
        rules.parent.mkdir()
        rules.write_text(json.dumps({"permissions": {"deny": ["Bash(rm:*)", "Bash(ls:*)"], "ask": ["Bash(make:*)"]}}), encoding="utf-8")
        answers = self.assert_same()
        self.assertTrue(any("deny rule" in err for _, _, err in answers))
        self.assertTrue(any("ask rule" in out for _, out, _ in answers))

    def test_a_council_root_others_can_write_gives_the_answers_of_the_queue(self):
        self.council.chmod(0o777)
        self.assertTrue(all(code == 0 and "must be a directory" in out for code, out, _ in self.assert_same()))

    def copied(self) -> Path:
        """Returns:
            A skills folder of the hooks and the queue alone, to break.
        """
        skills = self.base / "skills"
        for name in ("kvb-org-organize", "kvb-org-queue"):
            shutil.copytree(REPO_ROOT / "skills" / name, skills / name, ignore=shutil.ignore_patterns("__pycache__"))
        return skills

    def hooked(self, skills: Path, sub: str, command: str) -> tuple[int, str, str]:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.base), "AGENTS_COUNCIL_ROOT": str(self.council), "AGENTS_COUNCIL_CONFIG": str(self.config)}
        script = skills / HOOKS.relative_to(REPO_ROOT / "skills")
        done = subprocess.run([sys.executable, "-B", str(script), sub], input=self.event(command), env=env, capture_output=True, text=True, timeout=60, check=False)
        return done.returncode, done.stdout, done.stderr

    def test_a_queue_that_cannot_load_shows_and_leaves_the_other_answers_of_the_session_start(self):
        skills = self.copied()
        other = skills / "kvb-org-rasci" / "scripts" / "reboot_check.py"
        other.parent.mkdir(parents=True)
        other.write_text("def main():\n    print('{\"systemMessage\": \"the host booted\"}')\n    return 0\n", encoding="utf-8")
        started = {"systemMessage": "the host booted"}
        code, answer, shown = self.hooked(skills, "session-start", "")
        self.assertEqual((code, json.loads(answer), shown), (0, started, ""))
        for broken in ("core/holder.py", "history.py", "../../kvb-org-organize/scripts/watch.py"):
            with self.subTest(broken=broken):
                file = skills / "kvb-org-queue" / "scripts" / broken
                whole = file.read_text(encoding="utf-8")
                file.write_text(f'{whole}\nraise RuntimeError("half an install")\n', encoding="utf-8")
                code, answer, shown = self.hooked(skills, "session-start", "")
                self.assertEqual((code, json.loads(answer)), (0, started))
                self.assertIn("half an install", shown)
                self.assertIn("half an install", self.hooked(skills, "pre-bash", "make test")[2])
                file.write_text(whole, encoding="utf-8")

    def test_a_session_start_judges_nothing_whatever_the_config_and_the_root(self):
        skills = self.copied()
        for name, text, mode in (("broken config", "{", 0o700), ("no config", None, 0o700), ("open root", "{}", 0o777)):
            with self.subTest(case=name):
                self.config.unlink(missing_ok=True)
                if text is not None:
                    self.config.write_text(text, encoding="utf-8")
                self.council.chmod(mode)
                before = sorted(self.council.iterdir())
                self.assertEqual((self.hooked(skills, "session-start", ""), sorted(self.council.iterdir())), ((0, "", ""), before))

    def test_a_new_rule_of_the_queue_holds_for_a_light_command_too(self):
        skills = self.copied()
        self.assertEqual(self.hooked(skills, "pre-bash", "ls"), (0, "", ""))
        core = skills / "kvb-org-queue" / "scripts" / "core"
        for name, rule in (
            ("block", 'def enforce_answer(raw, payload):\n    print("heavy jobs", file=sys.stderr)\n    return 2'),
            ("common", 'GATE = re.compile(r"\\bls\\b")'), ("settings", 'raise RuntimeError("heavy jobs")'),
        ):
            with self.subTest(file=name):
                file = core / f"{name}.py"
                whole = file.read_text(encoding="utf-8")
                file.write_text(f"{whole}\n\n{rule}\n", encoding="utf-8")
                self.assertIn("heavy jobs", self.hooked(skills, "pre-bash", "ls")[2])
                file.write_text(whole, encoding="utf-8")

    def test_a_quick_file_that_ends_the_process_leaves_every_call_to_the_queue(self):
        skills = self.copied()
        quick = skills / "kvb-org-queue" / "scripts" / "quickhook.py"
        code, _, refused = self.hooked(skills, "pre-bash", "make test")
        self.assertEqual(code, 2)
        for text in ("raise SystemExit(0)\n", "def settled(sub, raw):\n    raise SystemExit(0)\n", "def settled(\n", ""):
            with self.subTest(quick=text):
                quick.write_text(text, encoding="utf-8")
                self.assertEqual(self.hooked(skills, "pre-bash", "make test"), (2, "", refused))

    def test_a_watch_cut_off_half_way_refuses_light_commands_as_the_queue_does(self):
        skills = self.copied()
        watch = skills / "kvb-org-organize" / "scripts" / "watch.py"
        lines = watch.read_text(encoding="utf-8").splitlines(keepends=True)
        heavy = next(number for number, line in enumerate(lines) if line.startswith("def heavy("))
        cut = next(number for number, line in enumerate(lines) if number > heavy and line.startswith("def "))
        watch.write_text("".join(lines[:cut]), encoding="utf-8")
        with_quick = self.hooked(skills, "pre-bash", "ls")
        (skills / "kvb-org-queue" / "scripts" / "quickhook.py").unlink()
        self.assertEqual((with_quick[0], self.hooked(skills, "pre-bash", "ls")[0]), (2, 2))

    def test_only_a_call_the_queue_has_to_judge_loads_its_core(self):
        quick = [(sub, 10.0, self.event(command)) for sub in ("block", "gate") for command in (*LIGHT, *GATED)]
        self.assertEqual(self.ask([*quick, ("gate", 95.0, self.event(None, "Agent"))], False)["loaded"], [])
        for command in (*QUEUED, *HEAVY):
            with self.subTest(command=command):
                loaded = self.ask([("block", 10.0, self.event(command))], False)["loaded"]
                self.assertIn("kvbq_block", loaded)
                self.assertNotIn("urllib.request", loaded)


if __name__ == "__main__":
    unittest.main()
