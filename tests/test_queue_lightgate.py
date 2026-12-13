from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
QUEUE = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
SHIPPED = REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json"
PYTEST = "python3 -m pytest tests/x.py"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"{path.stem}_lightgate_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unsampled() -> float:
    raise AssertionError("an ungated call sampled the CPU")


class GateCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)
        cls.gate, cls.watch = cls.queue.lightgate, cls.queue.watch

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        (self.dir / "tests").mkdir()
        (self.dir / "tests" / "x.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
        self.band = self.gate.Band(80.0, 90.0, 19, 5.0)

    def event(self, tool: str, command: str | None = None) -> dict:
        given = {"command": command, "description": "run"} if tool == "Bash" else {"description": "d", "prompt": "p", "subagent_type": "Explore"}
        return {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": given, "cwd": str(self.dir)}

    def answer(self, event: dict, cpu, band=None) -> dict | None:
        return self.gate.answer(event, band or self.band, cpu if callable(cpu) else (lambda: cpu), self.watch)


class TestVerdicts(GateCase):
    def test_at_92_percent_a_light_run_and_an_agent_spawn_are_denied_naming_the_cpu_and_the_retry_rule(self):
        for event in (self.event("Bash", PYTEST), self.event("Agent"), self.event("Task")):
            with self.subTest(tool=event["tool_name"]):
                verdict = self.answer(event, 92.0)["hookSpecificOutput"]
                self.assertEqual(verdict["permissionDecision"], "deny")
                self.assertIn("92 %", verdict["permissionDecisionReason"])
                self.assertIn("retry once below 90 %", verdict["permissionDecisionReason"])

    def test_at_85_percent_the_run_starts_at_nice_19_with_its_other_fields_and_the_spawn_passes(self):
        verdict = self.answer(self.event("Bash", PYTEST), 85.0)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", verdict)
        self.assertEqual(verdict["updatedInput"], {"command": f"nice -n 19 {PYTEST}", "description": "run"})
        piped = self.answer(self.event("Bash", f"{PYTEST} 2>&1 | tee /tmp/x.log"), 85.0)["hookSpecificOutput"]
        self.assertEqual(piped["updatedInput"]["command"], f"nice -n 19 {PYTEST} 2>&1 | tee /tmp/x.log")
        self.assertIsNone(self.answer(self.event("Agent"), 85.0))

    def test_at_60_percent_both_pass_unchanged(self):
        self.assertIsNone(self.answer(self.event("Bash", PYTEST), 60.0))
        self.assertIsNone(self.answer(self.event("Agent"), 60.0))

    def test_what_light_rejects_and_inert_reads_pass_untouched_without_a_cpu_sample(self):
        for command in ("make test", "python3 -m pytest tests", "docker compose up -d", "pkill -f pytest", "cat tests/x.py", "cd tests"):
            with self.subTest(command=command):
                self.assertIsNone(self.answer(self.event("Bash", command), unsampled))
        self.assertIsNone(self.answer({"tool_name": "Edit", "tool_input": {"file_path": "x"}}, unsampled))

    def test_inside_the_band_a_run_nice_cannot_wrap_whole_passes_with_a_note(self):
        for command in (f"cd {self.dir} && {PYTEST}", f"timeout 60 {PYTEST}", f"nice -n 5 {PYTEST}"):
            with self.subTest(command=command):
                verdict = self.answer(self.event("Bash", command), 85.0)["hookSpecificOutput"]
                self.assertNotIn("updatedInput", verdict)
                self.assertNotIn("permissionDecision", verdict)
                self.assertIn("nice 19", verdict["additionalContext"])

    def test_negative_controls_without_the_gate_or_the_upper_edge_the_92_percent_run_is_allowed(self):
        with mock.patch.object(self.gate, "gated", return_value=False):
            self.assertIsNone(self.answer(self.event("Bash", PYTEST), 92.0))
        lifted = self.answer(self.event("Bash", PYTEST), 92.0, self.gate.Band(80.0, 100.5, 19, 5.0))["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", lifted)
        self.assertEqual(lifted["updatedInput"]["command"], f"nice -n 19 {PYTEST}")


class TestSettings(GateCase):
    def test_missing_or_broken_settings_fall_back_to_80_90_and_nice_19(self):
        defaults = self.gate.Band(80.0, 90.0, 19, 5.0)
        for cfg in (None, {}, {"load_limits": "x"}, {"load_limits": {"band_low": 95, "band_high": 90}}, {"heavy_commands": [".*"]}):
            with self.subTest(cfg=cfg):
                self.assertEqual(self.gate.settings(cfg, self.queue.band), defaults)
        for nice in (0, 20, True, 7.5, "19"):
            with self.subTest(nice=nice):
                cfg = {"load_limits": {"band_low": 60, "band_high": 70, "light_nice": nice, "sample_seconds": 3}}
                self.assertEqual(self.gate.settings(cfg, self.queue.band), self.gate.Band(60, 70, 19, 3))

    def test_the_limits_file_in_force_sets_the_edges(self):
        cfg = {"load_limits": {"band_low": 60, "band_high": 70, "light_nice": 10}, "limits": {"cpu": {"lower": 50, "upper": 75}, "ram": {"lower": 40, "upper": 85}}}
        self.assertEqual(self.gate.settings(cfg, self.queue.band), self.gate.Band(50, 75, 10, 5.0))

    def gated_call(self, cfg: dict, cpu: float) -> dict:
        config = self.dir / "config.json"
        config.write_text(json.dumps(cfg), encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(self.watch, "CONFIG", config), mock.patch.object(self.watch, "ROOT", self.dir), \
                mock.patch.object(self.watch, "quick_cpu", return_value=cpu), \
                mock.patch("sys.stdin", io.StringIO(json.dumps(self.event("Bash", PYTEST)))), contextlib.redirect_stdout(out):
            self.assertEqual(self.queue.cmd_gate(), 0)
        return json.loads(out.getvalue())["hookSpecificOutput"]

    def test_an_upper_edge_of_70_in_the_live_config_denies_75_and_a_change_applies_on_the_next_call(self):
        shipped = json.loads(SHIPPED.read_text(encoding="utf-8"))
        cfg = {**shipped, "load_limits": {**shipped["load_limits"], "band_low": 60, "band_high": 70}}
        self.assertEqual(self.gated_call(cfg, 75.0)["permissionDecision"], "deny")
        cfg["load_limits"] |= {"band_high": 80, "light_nice": 7}
        self.assertEqual(self.gated_call(cfg, 75.0)["updatedInput"]["command"], f"nice -n 7 {PYTEST}")

    def test_config_set_takes_only_a_whole_nice_level_from_1_to_19(self):
        key = "load_limits.light_nice"
        self.assertIsNone(self.queue.bound_problem(key, 19))
        for value in (0, 20, 7.5):
            with self.subTest(value=value):
                self.assertIsNotNone(self.queue.bound_problem(key, value))


class TestQuickCpu(GateCase):
    def sampled(self, stored: list[list[float]], now: float, times: list[tuple[int, int]]) -> tuple[float, list]:
        readings = self.dir / "cpu-readings.json"
        readings.write_text(json.dumps({"readings": stored}), encoding="utf-8")
        with mock.patch.object(self.watch, "ROOT", self.dir), mock.patch.object(self.watch, "CPU_READINGS", readings), \
                mock.patch.object(self.watch, "cpu_times", side_effect=times), mock.patch.object(self.watch.time, "time", return_value=now), \
                mock.patch.object(self.watch.time, "sleep") as slept:
            busy = self.watch.quick_cpu(5.0)
        return busy, [slept.call_count, json.loads(readings.read_text(encoding="utf-8"))["readings"]]

    def test_a_kept_reading_inside_the_window_gives_the_cpu_without_sleeping_and_rolls_forward(self):
        busy, (slept, kept) = self.sampled([[990.0, 1000, 800]], 1000.0, [(2000, 1300)])
        self.assertEqual((busy, slept), (50.0, 0))
        self.assertEqual(kept, [[990.0, 1000, 800], [1000.0, 2000, 1300]])

    def test_without_a_fresh_enough_reading_it_samples_briefly(self):
        busy, (slept, _) = self.sampled([[700.0, 1000, 800]], 1000.0, [(2000, 1300), (2000, 1300), (2100, 1325)])
        self.assertEqual((busy, slept), (75.0, 1))


if __name__ == "__main__":
    unittest.main()
