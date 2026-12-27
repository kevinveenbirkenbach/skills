"""Exercise the kvb-org-perform log: spawn hook, feedback, sandbox persist, report."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LOG_PY = REPO_ROOT / "skills" / "kvb-org-perform" / "scripts" / "log.py"
GUARD_PY = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "spawnguard.py"


class TestSubagentModelLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.log = self.base / "state" / "subagent-model.jsonl"
        self.proc = self.base / "proc"
        self._memory(available_kb=32_000_000, some=0.5)

    def _memory(self, available_kb: int, some: float) -> None:
        (self.proc / "pressure").mkdir(parents=True, exist_ok=True)
        (self.proc / "meminfo").write_text(f"MemTotal: 64000000 kB\nMemAvailable: {available_kb} kB\n", encoding="utf-8")
        (self.proc / "pressure" / "memory").write_text(
            f"some avg10={some:.2f} avg60=0.00 avg300=0.00 total=1\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=1\n",
            encoding="utf-8",
        )

    def _run(
        self, *args: str, stdin: str = "", log: Path | None = None
    ) -> subprocess.CompletedProcess:
        env = {
            "SUBAGENT_MODEL_LOG": str(log or self.log),
            "CLAUDE_CODE_SESSION_ID": "s1",
            "SUBAGENT_MODEL_PROC": str(self.proc),
            "AGENTS_COUNCIL_ROOT": str(self.base / "council"),
            "HOME": str(self.base),
            "KVB_PROC_ROOT": str(self.proc),
            "KVB_CGROUP_ROOT": str(self.base / "cgroup"),
            "KVB_ORCHESTRATOR_PORT": "1",
            "AGENTS_COUNCIL_CONFIG": str(self.base / "config.json"),
        }
        return subprocess.run(
            [sys.executable, str(LOG_PY), *args], capture_output=True, text=True, env=env, input=stdin, check=False
        )

    def _spawn(self, description: str, prompt: str, **tool: str) -> None:
        payload = {"session_id": "s1", "tool_name": "Agent", "tool_input": {"description": description, "prompt": prompt, **tool}}
        self.assertEqual(self._run("spawn", stdin=json.dumps(payload)).returncode, 0)
        stop = subprocess.run([sys.executable, str(GUARD_PY), "stop"], capture_output=True, text=True, check=False, input=json.dumps({"session_id": "s1"}),
                              env={"AGENTS_COUNCIL_ROOT": str(self.base / "council"), "HOME": str(self.base)})
        self.assertEqual(stop.returncode, 0, stop.stderr)

    def _feedback(self, description: str, completed: str = "yes", redo: str = "no", tests: str = "none") -> None:
        result = self._run(
            "feedback", "--description", description, "--completed", completed, "--tests", tests, "--redo", redo
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def _lines(self) -> list[dict]:
        return [json.loads(text) for text in self.log.read_text(encoding="utf-8").splitlines()]

    def _report(self) -> dict[str, list[str]]:
        rows = self._run("report").stdout.splitlines()[1:]
        return {row.split("\t")[0]: row.split("\t") for row in rows}

    def test_spawn_logs_class_model_and_effort_or_the_defaults(self):
        self._spawn("find callers", "task-class: lookup\nFind every caller.", model="haiku", effort="low")
        self._spawn("fix it", "Find the root cause.")
        first, second = self._lines()
        self.assertEqual((first["task_class"], first["model"], first["effort"]), ("lookup", "haiku", "low"))
        self.assertEqual((second["task_class"], second["model"], second["effort"]), ("unclassified", "default", "default"))

    def test_spawn_waits_while_memory_is_short_or_under_pressure_and_logs_nothing(self):
        payload = json.dumps({"session_id": "s1", "tool_input": {"description": "d", "prompt": "p"}})
        for available_kb, some in ((15_000_000, 0.5), (32_000_000, 25.0)):
            with self.subTest(available_kb=available_kb, some=some):
                self._memory(available_kb, some)
                result = self._run("spawn", stdin=payload)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("a subagent waits until MemAvailable >= 25 % and PSI < 20", result.stderr)
        self.assertFalse(self.log.exists())
        self._memory(16_000_000, 19.9)
        self.assertEqual(self._run("spawn", stdin=payload).returncode, 0)
        self.assertEqual(len(self._lines()), 1)

    def _pending_feedback(self) -> str:
        blocked = self.base / "file"
        blocked.write_text("", encoding="utf-8")
        result = self._run(
            "feedback", "--description", "d", "--completed", "yes", "--tests", "none", "--redo", "no",
            log=blocked / "log.jsonl",
        )
        self.assertTrue(result.stdout.startswith("pending: "), result.stdout)
        return result.stdout

    def _persist(self, command: str, stdout: str, session: str = "s1") -> None:
        payload = {"session_id": session, "tool_input": {"command": command}, "tool_response": {"stdout": stdout}}
        self.assertEqual(self._run("persist", stdin=json.dumps(payload)).returncode, 0)

    def test_sandboxed_feedback_is_printed_and_stored_by_the_persist_hook(self):
        stdout = self._pending_feedback()
        self._persist("python3 /x/skills/kvb-org-perform/scripts/log.py feedback --description 'd'", stdout)
        self.assertEqual(self._lines()[0]["kind"], "feedback")

    def test_persist_rejects_pending_lines_it_did_not_get_from_a_bare_log_call(self):
        stdout = self._pending_feedback()
        line = json.loads(stdout[len("pending: "):])
        call = "/x/skills/kvb-org-perform/scripts/log.py feedback --description d"
        for command, output, session in (
            ("cat ci.log", stdout, "s1"),
            (f"{call}; cat ci.log", stdout, "s1"),
            (f"{call} | tee /tmp/x", stdout, "s1"),
            (f"echo $({call})", stdout, "s1"),
            (call, stdout, "other-session"),
            (call, stdout + stdout, "s1"),
            (call, "pending: " + json.dumps({**line, "extra": 1}), "s1"),
            (call, "pending: " + json.dumps({**line, "completed": "yes"}), "s1"),
            ("/x/skills/kvb-org-perform/scripts/log.py followup --description d", stdout, "s1"),
            ("/x/skills/kvb-org-route/scripts/route.py resolve lookup --harness codex --log d", stdout, "s1"),
        ):
            self._persist(command, output, session)
        self.assertFalse(self.log.exists())

    def test_report_qualifies_a_row_only_at_ninety_percent_over_twenty_rated_runs(self):
        for i in range(20):
            self._spawn(f"q{i}", "task-class: lookup", model="haiku", effort="low")
            self._feedback(f"q{i}", redo="yes" if i < 2 else "no")
        for i in range(19):
            self._spawn(f"r{i}", "task-class: mechanical-edit", model="haiku", effort="low")
            self._feedback(f"r{i}")
        self._run("followup", "--description", "q5", "--text", "that list missed a caller")
        report = self._report()
        self.assertEqual(report["lookup"][3:], ["20", "20", "17", "85%", "no"])
        self.assertEqual(report["mechanical-edit"][3:], ["19", "19", "19", "100%", "no"])
        self._spawn("r19", "task-class: mechanical-edit", model="haiku", effort="low")
        self._feedback("r19")
        self.assertEqual(self._report()["mechanical-edit"][-1], "yes")

    def _hooked(self, description: str, prompt: str, **tool: str) -> dict:
        payload = {"session_id": "s1", "tool_input": {"description": description, "prompt": prompt, **tool}}
        result = self._run("spawn", stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["hookSpecificOutput"]["updatedInput"] if result.stdout.strip() else {}

    def test_the_spawn_hook_fills_a_missing_model_and_effort_from_the_router_and_logs_tier_and_mode(self):
        updated = self._hooked("find callers", "task-class: lookup\nFind every caller.")
        self.assertEqual(updated, {"description": "find callers", "prompt": "task-class: lookup\nFind every caller.", "model": "haiku", "effort": "low"})
        line = self._lines()[0]
        self.assertEqual({key: line[key] for key in ("task_class", "model", "effort", "tier", "mode", "filled")},
                         {"task_class": "lookup", "model": "haiku", "effort": "low", "tier": "fast", "mode": "serial", "filled": ["effort", "model"]})

    def test_the_spawn_hook_never_overrides_a_set_value_and_leaves_other_agent_types_alone(self):
        self.assertEqual(self._hooked("a", "task-class: lookup", model="sonnet"), {"description": "a", "prompt": "task-class: lookup", "model": "sonnet", "effort": "low"})
        self.assertEqual(self._hooked("c", "task-class: lookup", subagent_type="Explore"), {})
        self.assertEqual(self._hooked("d", "task-class: poetry"), {})
        self.assertEqual(self._hooked("e", "task-class: lookup", model="haiku", effort="medium"), {})
        self.assertEqual([line["filled"] for line in self._lines()], [["effort"], [], [], []])

    def test_a_tier_that_inherits_the_session_model_sets_none(self):
        spec = importlib.util.spec_from_file_location("perform_log", LOG_PY)
        log = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(log)
        spawn = {"harness": log.HARNESS, "model": log.INHERIT, "effort": "high"}
        self.assertEqual((log.filled({}, spawn), log.filled({}, {**spawn, "model": "opus"})), ({"effort": "high"}, {"model": "opus", "effort": "high"}))

    def test_a_run_line_carries_the_spawns_class_tier_model_effort_and_mode_with_time_tokens_and_outcome(self):
        self._hooked("find callers", "task-class: lookup")
        done = self._run("run", "--description", "find callers", "--minutes", "1.5", "--tokens", "4200", "--outcome", "rework", "--task", "t1", "--planner", "p1")
        self.assertEqual(done.returncode, 0, done.stderr)
        run = self._lines()[-1]
        self.assertEqual({key: run[key] for key in ("kind", "task", "task_class", "tier", "model", "effort", "mode", "minutes", "tokens", "outcome", "planner")},
                         {"kind": "run", "task": "t1", "task_class": "lookup", "tier": "fast", "model": "haiku", "effort": "low", "mode": "serial", "minutes": 1.5, "tokens": 4200,
                          "outcome": "rework", "planner": "p1"})
        unknown = self._run("run", "--description", "never spawned", "--minutes", "1", "--tokens", "unknown", "--outcome", "ok")
        self.assertNotEqual(unknown.returncode, 0)
        self.assertIn("no spawn of this session", unknown.stderr)
        bad = self._run("run", "--description", "find callers", "--minutes", "1", "--tokens", "many", "--outcome", "ok")
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(len(self._lines()), 2)

    def _done(self, description: str, response: dict) -> None:
        payload = {"session_id": "s1", "tool_name": "Agent", "tool_input": {"description": description, "prompt": "p"}, "tool_response": response}
        result = self._run("done", stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_done_hook_writes_the_run_line_of_a_foreground_spawn_and_a_hand_line_replaces_it(self):
        self._hooked("find callers", "task-class: lookup")
        self._done("find callers", {"status": "completed", "totalDurationMs": 90000, "totalTokens": 4200})
        self._done("find callers", {"status": "async_launched", "agentId": "a1"})
        self._done("never spawned", {"status": "completed", "totalDurationMs": 1000, "totalTokens": 1})
        self._done("find callers", {"status": "completed"})
        run = self._lines()[-1]
        self.assertEqual(len(self._lines()), 2)
        self.assertEqual({key: run[key] for key in ("kind", "by", "task", "task_class", "tier", "model", "effort", "mode", "minutes", "tokens", "outcome")},
                         {"kind": "run", "by": "hook", "task": "find callers", "task_class": "lookup", "tier": "fast", "model": "haiku", "effort": "low", "mode": "serial",
                          "minutes": 1.5, "tokens": 4200, "outcome": "ok"})
        self._hooked("broke", "task-class: lookup")
        self._done("broke", {"status": "failed", "totalDurationMs": 60000})
        self.assertEqual((self._lines()[-1]["outcome"], self._lines()[-1]["tokens"]), ("failed", "unknown"))
        self.assertEqual(self._run("run", "--description", "find callers", "--minutes", "2", "--tokens", "10", "--outcome", "rework").returncode, 0)
        spec = importlib.util.spec_from_file_location("log_under_test", LOG_PY)
        log = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(log)
        log.LOG = self.log
        self.assertEqual(sorted((task["minutes"], task["ok"]) for task in log.tasks("lookup")), [(1.0, False), (2.0, False)])

    def test_the_routing_evidence_and_the_flow_records_read_minutes_from_one_reader(
        self,
    ):
        self._hooked("find callers", "task-class: lookup")
        self._done(
            "find callers",
            {"status": "completed", "totalDurationMs": 90000, "totalTokens": 4200},
        )
        self.assertEqual(
            self._run(
                "run",
                "--description",
                "find callers",
                "--minutes",
                "2",
                "--tokens",
                "10",
                "--outcome",
                "ok",
            ).returncode,
            0,
        )
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write("{broken\n")
        spec = importlib.util.spec_from_file_location("log_under_test", LOG_PY)
        log = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(log)
        log.LOG = self.log
        self.assertEqual([line["minutes"] for line in log.run_lines()], [2.0])
        self.assertEqual([line["minutes"] for line in log.run_lines("lookup")], [2.0])
        self.assertEqual(log.run_lines("other"), [])
        self.assertEqual(
            [task["minutes"] for task in log.tasks("lookup")],
            [line["minutes"] for line in log.run_lines("lookup")],
        )

    def test_a_package_line_records_mode_conflicts_and_reruns_and_refuses_negative_counts(
        self,
    ):
        done = self._run(
            "package",
            "--package",
            "p1",
            "--mode",
            "parallel",
            "--minutes",
            "12",
            "--tokens",
            "unknown",
            "--conflicts",
            "1",
            "--reruns",
            "0",
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        line = self._lines()[0]
        self.assertEqual({key: line[key] for key in ("kind", "package", "mode", "minutes", "tokens", "conflicts", "reruns")},
                         {"kind": "package", "package": "p1", "mode": "parallel", "minutes": 12.0, "tokens": "unknown", "conflicts": 1, "reruns": 0})
        self.assertEqual(self._run("package", "--package", "p2", "--mode", "serial", "--minutes", "1", "--tokens", "1", "--conflicts", "-1", "--reruns", "0").returncode, 2)
        self.assertEqual(len(self._lines()), 1)


if __name__ == "__main__":
    unittest.main()
