from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ROUTE_PY = REPO_ROOT / "skills" / "kvb-org-route" / "scripts" / "route.py"
MATRIX = REPO_ROOT / "skills" / "kvb-org-route" / "matrix.json"
TIERS = ["fast", "balanced", "deep"]
SPAWN_FLAGS = ("harness: ", "model: ", "effort: ", "-c ")
QUALITY = {"quality": 1.0, "speed": 0.0, "tokens": 0.0}
TOKENS = {"quality": 0.0, "speed": 0.0, "tokens": 1.0}
HUB = {"tiers": {"claude-code": {"fast": "tiny", "standard": "mid", "deep": "large"}, "codex": {"fast": "gpt-mini", "deep": "gpt-5"}, "hermes": {"fast": "kvb-fast"}}}

SHIPPED = {name: adapter["tiers"] for name, adapter in json.loads(MATRIX.read_text(encoding="utf-8"))["adapters"].items()}
FAST, BALANCED, DEEP = (f"model: {SHIPPED['claude-code'][tier]}" for tier in TIERS)


def load_route():
    spec = importlib.util.spec_from_file_location("kvb_test_route", ROUTE_PY)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


route = load_route()


def cell(runs: int, ok: float, minutes: float, tokens: float | None) -> dict:
    return {"runs": runs, "ok": ok, "minutes": minutes, "tokens": tokens}


def evidence(deep_runs: int = 20, fast_ok: float = 0.85) -> dict:
    return {"deep": cell(deep_runs, 1.0, 10.0, 100000.0), "fast": cell(20, fast_ok, 2.0, 10000.0)}


class TestScore(unittest.TestCase):
    def test_the_quality_corner_keeps_deep_and_the_tokens_corner_flips_to_fast(self):
        self.assertEqual(route.choose("deep", evidence(), QUALITY, TIERS)[0], "deep")
        self.assertEqual(route.choose("deep", evidence(), TOKENS, TIERS)[0], "fast")
        found = route.scores(evidence(), {"quality": 0.5, "speed": 0.2, "tokens": 0.3}, TIERS)
        self.assertAlmostEqual(found["fast"], 0.355)
        self.assertAlmostEqual(found["deep"], 0.0)

    def test_nineteen_runs_on_the_start_tier_keep_the_matrix_tier_twenty_score(self):
        tier, why = route.choose("deep", evidence(deep_runs=19), TOKENS, TIERS)
        self.assertEqual((tier, why), ("deep", "deep: matrix tier, 19 runs < 20"))
        self.assertEqual(route.choose("deep", evidence(deep_runs=20), TOKENS, TIERS)[0], "fast")

    def test_a_tier_under_eighty_percent_ok_is_never_chosen(self):
        tasks = [{"tier": "deep", "ok": True, "minutes": 10.0, "tokens": 100000} for _ in range(20)]
        fast = [{"tier": "fast", "ok": index < 79, "minutes": 2.0, "tokens": 10000} for index in range(100)]
        self.assertEqual(route.choose("deep", route.cells(tasks + fast), TOKENS, TIERS)[0], "deep")
        fast[79]["ok"] = True
        self.assertEqual(route.choose("deep", route.cells(tasks + fast), TOKENS, TIERS)[0], "fast")

    def test_no_qualifying_tier_resolves_the_top_tier(self):
        found = {"fast": cell(20, 0.5, 1.0, 10.0)}
        self.assertEqual(route.choose("fast", found, QUALITY, TIERS), ("deep", "deep: no tier holds 20 runs at 80% ok"))

    def test_unknown_tokens_are_skipped_not_read_as_zero(self):
        tasks = [{"tier": "fast", "ok": True, "minutes": 1.0, "tokens": None}, {"tier": "fast", "ok": True, "minutes": 3.0, "tokens": 30}]
        self.assertEqual(route.cells(tasks), {"fast": cell(2, 1.0, 2.0, 30.0)})
        point = {"quality": 0.5, "speed": 0.0, "tokens": 0.5}
        self.assertEqual(route.choose("deep", evidence(), point, TIERS)[0], "fast")
        silent = {**evidence(), "fast": cell(20, 0.85, 2.0, None)}
        self.assertEqual(route.scores(silent, point, TIERS), {"fast": 0.425, "deep": 0.5})


class TestRouteCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.council = self.base / "council"
        self.council.mkdir()
        self.log = self.base / "state" / "subagent-model.jsonl"

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        env = {"AGENTS_COUNCIL_ROOT": str(self.council), "SUBAGENT_MODEL_LOG": str(self.log), "HOME": str(self.base)}
        return subprocess.run([sys.executable, "-I", str(ROUTE_PY), *args], capture_output=True, text=True, env=env, check=False)

    def lines(self, *args: str) -> list[str]:
        found = self.run_cli(*args)
        self.assertEqual(found.returncode, 0, found.stderr)
        return found.stdout.splitlines()

    def flags(self, task_class: str, harness: str, *extra: str) -> list[str]:
        return [line for line in self.lines("resolve", task_class, "--harness", harness, *extra) if line.startswith(SPAWN_FLAGS)]

    def labelled(self, label: str, *args: str) -> str:
        return next(line for line in self.lines(*args) if line.startswith(f"{label}: "))

    def matrix(self, **pins: str) -> str:
        data = json.loads(MATRIX.read_text(encoding="utf-8"))
        for name, pin in pins.items():
            data["classes"][name.replace("_", "-")]["pin"] = pin
        path = self.base / "matrix.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def inheriting(self) -> str:
        """Returns:
            The path of a matrix whose Claude Code adapter leaves the deep tier
            on the caller's model.
        """
        path = Path(self.matrix())
        data = json.loads(path.read_text(encoding="utf-8"))
        data["adapters"]["claude-code"]["tiers"]["deep"] = "inherit"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_without_a_hub_the_shipped_adapters_resolve_each_harness(self):
        lookup = self.lines("resolve", "lookup", "--harness", "claude-code")
        self.assertEqual(lookup[:3], [FAST, "effort: low", "mode: serial"])
        self.assertTrue(lookup[-1].startswith("reason: lookup on claude-code: fast: matrix tier, 0 runs < 20; point q=0.5 s=0.2 t=0.3"), lookup[-1])
        self.assertEqual(self.flags("judgement", "claude-code"), [DEEP, "effort: high"])
        self.assertEqual(self.flags("judgement", "codex"), [f"-c model={SHIPPED['codex']['deep']}", "-c model_reasoning_effort=high"])
        self.assertEqual(self.flags("lookup", "openclaw"), [])
        self.assertIn("openclaw adapter unverified", self.labelled("reason", "resolve", "lookup", "--harness", "openclaw"))

    def test_the_hub_fills_tiers_but_never_an_inherit_and_a_models_json_without_tier_table_leaves_the_shipped_models(self):
        (self.council / "models.json").write_text(json.dumps(HUB), encoding="utf-8")
        self.assertEqual(self.flags("lookup", "claude-code"), ["model: tiny", "effort: low"])
        self.assertEqual(self.flags("review-lens", "claude-code"), ["model: mid", "effort: medium"])
        self.assertEqual(self.flags("judgement", "claude-code"), ["model: large", "effort: high"])
        self.assertEqual(self.flags("judgement", "claude-code", "--matrix", self.inheriting()), ["effort: high"])
        self.assertEqual(self.flags("judgement", "codex"), ["-c model=gpt-5", "-c model_reasoning_effort=high"])
        self.assertEqual(self.flags("lookup", "hermes"), ["model: kvb-fast"])
        (self.council / "models.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.run_cli("resolve", "lookup", "--harness", "claude-code").returncode, 2)
        (self.council / "models.json").write_text(json.dumps({"resolved": {}}), encoding="utf-8")
        self.assertEqual(self.flags("lookup", "claude-code"), [FAST, "effort: low"])
        (self.council / "models.json").write_text(json.dumps({"tiers": {"codex": {}}}), encoding="utf-8")
        found = self.run_cli("resolve", "lookup", "--harness", "claude-code")
        self.assertEqual((found.returncode, found.stdout), (2, ""))
        self.assertIn("no tier table for claude-code", found.stderr)

    def test_a_pin_of_another_harness_moves_the_spawn_and_says_so(self):
        found = self.lines("resolve", "review-lens", "--harness", "claude-code", "--matrix", self.matrix(review_lens="codex:gpt-5"))
        self.assertEqual(found[:3], ["harness: codex", "-c model=gpt-5", "-c model_reasoning_effort=medium"])
        self.assertIn("pinned codex:gpt-5 (general), not claude-code", found[-1])
        self.assertEqual(self.run_cli("resolve", "review-lens", "--harness", "claude-code", "--matrix", self.matrix(review_lens="vim:x")).returncode, 2)

    def test_unknown_class_or_harness_exits_2_and_prints_nothing(self):
        for args in (("resolve", "poetry", "--harness", "claude-code"), ("resolve", "lookup", "--harness", "vim")):
            with self.subTest(args=args):
                found = self.run_cli(*args)
                self.assertEqual((found.returncode, found.stdout), (2, ""))

    def test_a_checked_class_starts_one_tier_lower_and_escalates_once_on_red(self):
        self.assertEqual(self.flags("spec-fix", "claude-code"), [FAST, "effort: medium"])
        self.assertEqual(self.flags("spec-fix", "claude-code", "--red"), [BALANCED, "effort: medium"])

    def test_logged_runs_sum_rework_and_skip_unknown_tokens(self):
        rows = []
        for index in range(20):
            rows.append({"tier": "deep", "task": f"d{index}", "minutes": 10, "tokens": "unknown" if index == 0 else 100000, "outcome": "ok"})
            if index < 3:
                rows.append({"tier": "fast", "task": f"f{index}", "minutes": 1, "tokens": 5000, "outcome": "rework"})
                rows.append({"tier": "balanced", "task": f"f{index}", "minutes": 1, "tokens": 5000, "outcome": "ok"})
            else:
                rows.append({"tier": "fast", "task": f"f{index}", "minutes": 2, "tokens": 10000, "outcome": "ok"})
        self.log.parent.mkdir()
        self.log.write_text("".join(json.dumps({"kind": "run", "session": "s1", "description": row["task"], "task_class": "judgement", **row}) + "\n" for row in rows), encoding="utf-8")
        found = self.lines("resolve", "judgement", "--harness", "claude-code")
        self.assertEqual(found[:2], [FAST, "effort: high"])
        self.assertIn("fast: best score 0.355 of fast 0.355, deep 0.000", found[-1])
        self.assertEqual(self.flags("lookup", "claude-code"), [FAST, "effort: low"])

    def test_without_a_hub_every_effective_value_comes_from_the_general_level(self):
        found = self.labelled("effective", "resolve", "lookup", "--harness", "codex", "--agent", "Stage", "--package", "t1")
        self.assertEqual(found, "effective: point q=0.5 s=0.2 t=0.3 (general), mode serial (general), lanes 4 (general), tiers fast,balanced,deep (general), "
                                "tier fast (general), effort low (general), pin - (general)")

    def routing(self, routing: dict) -> None:
        (self.council / "routing.json").write_text(json.dumps(routing), encoding="utf-8")

    def test_package_over_agent_over_general_for_point_mode_tier_and_pin(self):
        self.routing({
            "general": {"point": {"quality": 20, "speed": 30, "tokens": 50}, "mode": "parallel", "lanes": 3, "classes": {"judgement": {"tier": "balanced", "effort": "medium", "pin": None}}},
            "agents": {"Stage": {"point": {"quality": 100, "speed": 0, "tokens": 0}, "mode": "serial", "tiers": ["balanced", "deep"], "pins": {"lookup": "codex:gpt-5"}}},
            "packages": {"t1": {"mode": "parallel", "lanes": 2, "tier": "deep", "pin": "claude-code:sonnet"}},
        })
        general = self.labelled("effective", "resolve", "judgement", "--harness", "claude-code")
        self.assertEqual(general, "effective: point q=0.2 s=0.3 t=0.5 (general), mode parallel (general), lanes 3 (general), tiers fast,balanced,deep (general), "
                                  "tier balanced (general), effort medium (general), pin - (general)")
        agent = self.labelled("effective", "resolve", "lookup", "--harness", "claude-code", "--agent", "Stage")
        self.assertEqual(agent, "effective: point q=1.0 s=0.0 t=0.0 (agent), mode serial (agent), lanes 3 (general), tiers balanced,deep (agent), "
                                "tier fast (general), effort low (general), pin codex:gpt-5 (agent)")
        package = self.labelled("effective", "resolve", "lookup", "--harness", "claude-code", "--agent", "Stage", "--package", "t1")
        self.assertEqual(package, "effective: point q=1.0 s=0.0 t=0.0 (agent), mode parallel (package), lanes 2 (package), tiers balanced,deep (agent), "
                                  "tier deep (package), effort low (general), pin claude-code:sonnet (package)")
        self.assertEqual(self.flags("lookup", "claude-code", "--agent", "Stage", "--package", "t1"), ["model: sonnet", "effort: low"])

    def test_an_agents_allowed_tiers_lift_a_class_below_them(self):
        self.routing({"agents": {"Stage": {"tiers": ["balanced", "deep"]}}})
        self.assertEqual(self.flags("lookup", "claude-code", "--agent", "Stage"), [BALANCED, "effort: low"])
        self.assertEqual(self.flags("lookup", "claude-code"), [FAST, "effort: low"])

    def test_a_package_tier_is_used_as_set_and_says_so(self):
        self.routing({"packages": {"t1": {"tier": "balanced"}}})
        self.assertIn("balanced: set by the package", self.labelled("reason", "resolve", "judgement", "--harness", "claude-code", "--package", "t1"))

    def test_a_routing_file_that_does_not_parse_exits_2(self):
        (self.council / "routing.json").write_text("[1, 2]", encoding="utf-8")
        self.assertEqual(self.run_cli("resolve", "lookup", "--harness", "claude-code").returncode, 2)

    def test_a_package_without_files_or_sharing_a_running_file_is_serial_whatever_the_setting(self):
        self.routing({"general": {"mode": "parallel", "lanes": 3}, "packages": {"t1": {"mode": "parallel"}}})
        self.assertEqual(self.labelled("mode", "resolve", "lookup", "--harness", "claude-code", "--package", "t1"), "mode: serial")
        shared = self.lines("resolve", "lookup", "--harness", "claude-code", "--package", "t1", "--files", "a.py", "b.py", "--busy", "b.py")
        self.assertIn("mode: serial", shared)
        self.assertIn("serial: b.py is touched by a running package", shared[-1])
        apart = self.lines("resolve", "lookup", "--harness", "claude-code", "--files", "a.py", "--busy", "b.py")
        self.assertIn("mode: parallel, lanes 3", apart)

    def packages(self, mode: str, count: int, minutes: float, troubled: int) -> list[dict]:
        return [{"kind": "package", "session": "s1", "time": "t", "package": f"{mode}{index}", "mode": mode, "minutes": minutes, "tokens": 1000,
                 "conflicts": int(index < troubled), "reruns": 0} for index in range(count)]

    def test_the_mode_score_follows_the_point_once_both_modes_hold_twenty_packages(self):
        self.log.parent.mkdir()
        rows = self.packages("serial", 20, 30.0, 0) + self.packages("parallel", 20, 10.0, 3)
        self.log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        files = ("--files", "a.py")
        self.routing({"general": {"point": {"quality": 100, "speed": 0, "tokens": 0}, "mode": "serial", "lanes": 4}})
        self.assertEqual(self.labelled("mode", "resolve", "lookup", "--harness", "claude-code", *files), "mode: serial")
        self.routing({"general": {"point": {"quality": 0, "speed": 100, "tokens": 0}, "mode": "serial", "lanes": 4}})
        self.assertEqual(self.labelled("mode", "resolve", "lookup", "--harness", "claude-code", *files), "mode: parallel, lanes 4")

    def test_a_planned_class_resolves_its_deep_planner_and_another_class_refuses_one(self):
        self.assertEqual(self.flags("judgement", "codex", "--planner", "--matrix", self.planned()), [f"-c model={SHIPPED['codex']['deep']}", "-c model_reasoning_effort=high"])
        self.assertIn("planned: the executor runs the brief", self.labelled("reason", "resolve", "judgement", "--harness", "codex", "--matrix", self.planned()))
        refused = self.run_cli("resolve", "lookup", "--harness", "codex", "--planner")
        self.assertEqual((refused.returncode, refused.stdout), (2, ""))

    def planned(self) -> str:
        data = json.loads(MATRIX.read_text(encoding="utf-8"))
        data["classes"]["judgement"]["planned"] = True
        path = self.base / "planned.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_resolve_with_log_appends_one_spawn_line_with_class_tier_model_effort_and_mode(self):
        self.lines("resolve", "lookup", "--harness", "codex", "--log", "find the callers")
        [line] = [json.loads(text) for text in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual({key: line[key] for key in ("kind", "description", "task_class", "harness", "tier", "model", "effort", "mode")},
                         {"kind": "spawn", "description": "find the callers", "task_class": "lookup", "harness": "codex", "tier": "fast", "model": SHIPPED["codex"]["fast"], "effort": "low", "mode": "serial"})


class TestDowngrades(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.log = self.base / "subagent-model.jsonl"
        self.repo = self.base / "repo"
        self.matrix = self.repo / "skills" / "kvb-org-route" / "matrix.json"
        self.matrix.parent.mkdir(parents=True)
        self.matrix.write_text(MATRIX.read_text(encoding="utf-8"), encoding="utf-8")

    def write_runs(self, runs: int, ok: int) -> None:
        rows = [{"kind": "run", "session": "s1", "description": f"r{index}", "task": f"r{index}", "task_class": "review-lens", "tier": "fast",
                 "minutes": 1, "tokens": 10, "outcome": "ok" if index < ok else "rework"} for index in range(runs)]
        self.log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        env = {"AGENTS_COUNCIL_ROOT": str(self.base / "council"), "SUBAGENT_MODEL_LOG": str(self.log), "HOME": str(self.base)}
        return subprocess.run([sys.executable, "-I", str(ROUTE_PY), *args, "--matrix", str(self.matrix)], capture_output=True, text=True, env=env, check=False)

    def test_twenty_runs_at_ninety_percent_on_the_cheaper_tier_propose_one_downgrade_nineteen_or_eighty_nine_none(self):
        for runs, ok, expected in ((20, 18, ["review-lens\tbalanced\tfast\t20\t90%"]), (19, 19, [""]), (100, 89, [""])):
            with self.subTest(runs=runs, ok=ok):
                self.write_runs(runs, ok)
                found = self.run_cli("downgrades")
                self.assertEqual(found.returncode, 0, found.stderr)
                self.assertEqual(found.stdout.splitlines() or [""], expected)

    def test_a_picked_downgrade_moves_only_that_class_and_refuses_without_evidence(self):
        before = json.loads(self.matrix.read_text(encoding="utf-8"))
        self.write_runs(19, 19)
        refused = self.run_cli("downgrade", "review-lens", "fast")
        self.assertEqual((refused.returncode, json.loads(self.matrix.read_text(encoding="utf-8"))), (2, before))
        self.write_runs(20, 20)
        self.assertEqual(self.run_cli("downgrade", "review-lens", "deep").returncode, 2)
        done = self.run_cli("downgrade", "review-lens", "fast")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "review-lens: balanced -> fast"))
        before["classes"]["review-lens"]["tier"] = "fast"
        self.assertEqual(json.loads(self.matrix.read_text(encoding="utf-8")), before)

    def test_a_proposal_raises_its_decision_card_once_with_keep_recommended(self):
        self.write_runs(20, 20)
        calls = self.base / "operator.log"
        fake = self.base / "skills"
        script = fake / "kvb-org-operator" / "scripts" / "operator.py"
        script.parent.mkdir(parents=True)
        script.write_text(f"import sys\nsys.path.pop(0)\nimport json\nopen({str(calls)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n", encoding="utf-8")
        route = load_route()
        route.OPERATOR = script
        route.hub_file = lambda name: self.base / "council" / name
        matrix = json.loads(self.matrix.read_text(encoding="utf-8"))
        tasks = route.perform("log")
        tasks.LOG = self.log
        route.perform = lambda name: tasks
        first = route.downgrades(matrix, self.repo)
        second = route.downgrades(matrix, self.repo)
        self.assertEqual((first[-1], [line for line in second if line.startswith("card: ")]), ("card: review-lens:fast", []))
        [argv] = [json.loads(text) for text in calls.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(argv[argv.index("--recommended") + 1], "Keep balanced")
        self.assertEqual([argv[index + 1] for index, item in enumerate(argv) if item == "--option"], ["Keep balanced", "Downgrade to fast"])
        self.assertIn(f"downgrade review-lens fast --matrix {self.matrix}", argv[argv.index("--command") + 1])


if __name__ == "__main__":
    unittest.main()
