"""The subagent spawn and resume gate (326, 327, 329) and the watch's stop line."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import signing
from kvb_orchestrator import wiplimit
from kvb_orchestrator.errors import ToolError

REPO_ROOT = Path(__file__).resolve().parents[1]
GUARD_PY = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "spawnguard.py"
LOG_PY = REPO_ROOT / "skills" / "kvb-org-perform" / "scripts" / "log.py"
GB = 10**9
UID = 4242


def load_guard():
    spec = importlib.util.spec_from_file_location("test_spawnguard", GUARD_PY)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


guard = load_guard()
LINES = dict(guard.LINES)
DEFAULT_WIP = {"per_session": 4.0, "hub": 12.0}


def seen(editor: float | None = None, meminfo: str = "", rates: list[float] | None = None, wip: dict | None = None):
    return guard.Signals(None if editor is None else ("app-code-oss-1.scope", editor * GB), meminfo, rates or [], wip or DEFAULT_WIP, "defaults: the hub is unreachable")


def agent(model: str = "opus", key: str = "t", name: str = "lane") -> dict:
    return {"session_id": "s1", "tool_name": "Agent", "tool_use_id": key, "tool_input": {"description": name, "prompt": "p", "model": model}}


def message(to: str) -> dict:
    return {"session_id": "s1", "tool_name": "SendMessage", "tool_input": {"to": to, "message": "go on"}}


class GuardCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "council"
        self.root.mkdir(mode=0o700)
        self.projects = Path(tmp.name) / "projects"
        patch = mock.patch.dict(os.environ, {"KVB_PROJECTS_DIR": str(self.projects)})
        patch.start()
        self.addCleanup(patch.stop)

    def finish(self, key: str, agent_id: str, at: float = 1500.0, session: str = "s1") -> None:
        meta = self.projects / "-repo" / session / "subagents" / f"agent-{agent_id}.meta.json"
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text(json.dumps({"toolUseId": key, "finished": True}), encoding="utf-8")
        os.utime(meta, (at, at))

    def gate(self, payload: dict, signals=None) -> str | None:
        return guard.gate(payload, self.root, LINES, signals or seen(), 1000.0)

    def stop(self, **fields: str) -> None:
        guard.stopped({"session_id": "s1", **fields}, self.root, 2000.0)


class TestMemoryGate(GuardCase):
    def test_above_the_spawn_line_the_gate_refuses_and_names_the_line_and_the_editors_memory(self):
        refused = self.gate(agent(), seen(editor=22.0))
        self.assertIn("app-code-oss-1.scope holds 22.0 GB, above the line 21.0 GB (60 % of 35 GB)", refused)
        self.assertIsNone(self.gate(agent(key="u"), seen(editor=20.0)))

    def test_a_resume_of_a_finished_subagent_is_refused_the_same_way_a_live_or_peer_message_is_not(self):
        self.assertIsNone(self.gate(agent(name="worker")))
        self.stop(agent_id="a1")
        refused = self.gate(message("a1"), seen(editor=22.0))
        self.assertTrue(refused.startswith("resume refused: the editor"), refused)
        self.assertIsNone(self.gate(message("Main 2.0"), seen(editor=22.0)))
        self.assertIsNone(self.gate(message("a1")))
        self.assertEqual(len(guard.ledger(self.root, "s1")["live"]), 1)
        self.assertIsNone(self.gate(message("a1"), seen(editor=22.0)))

    def test_without_an_editor_scope_only_swap_decides(self):
        self.assertIsNone(self.gate(agent(), seen(editor=None)))
        swapping = "MemTotal: 100 kB\nMemAvailable: 50 kB\nSwapTotal: 1000 kB\nSwapFree: 250 kB\n"
        self.assertIn("swap used 75 %, above 70 %", self.gate(agent(key="u"), seen(meminfo=swapping)))
        calm = "MemTotal: 100 kB\nMemAvailable: 50 kB\nSwapTotal: 1000 kB\nSwapFree: 400 kB\n"
        self.assertIsNone(self.gate(agent(key="v"), seen(meminfo=calm)))

    def test_two_swap_out_readings_in_a_row_hold_one_alone_does_not(self):
        page = 4096
        pages = int(1.5 * GB / page)
        readings = [[0.0, 0], [60.0, pages], [120.0, 2 * pages]]
        rates = guard.swap_rates(readings, page)
        self.assertEqual(len(rates), 2)
        self.assertTrue(guard.swap_hot(rates, LINES["swap_out_mb_min"], LINES["swap_out_samples"]))
        self.assertFalse(guard.swap_hot(rates[:1], LINES["swap_out_mb_min"], LINES["swap_out_samples"]))
        self.assertFalse(guard.swap_hot([rates[0], 10.0], LINES["swap_out_mb_min"], LINES["swap_out_samples"]))
        self.assertIn("swap-out", self.gate(agent(), seen(rates=rates)))

    def test_readings_closer_than_the_span_are_not_kept_and_a_counter_reset_drops_the_old_ones(self):
        kept = guard.kept_readings([[0.0, 10]], [30.0, 20], 3)
        self.assertEqual(kept, [[0.0, 10]])
        self.assertEqual(guard.kept_readings([[0.0, 10]], [60.0, 5], 3), [[60.0, 5]])

    def test_the_lines_come_from_the_config_load_limits_with_the_shipped_ones_as_default(self):
        self.assertEqual(guard.lines({"load_limits": {"editor_gb": 40, "swap_used_percent": "x"}})["editor_gb"], 40)
        self.assertEqual(guard.lines({"load_limits": {"swap_used_percent": "x"}})["swap_used_percent"], 70.0)
        shipped = json.loads((REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json").read_text(encoding="utf-8"))["load_limits"]
        self.assertEqual({key: shipped[key] for key in guard.LINES}, guard.LINES)


class TestWipGate(GuardCase):
    def test_the_fifth_opus_spawn_at_limit_four_is_refused_naming_the_cap_and_the_live_ones(self):
        for key in "abcd":
            self.assertIsNone(self.gate(agent(key=key)))
        refused = self.gate(agent(key="e"))
        self.assertIn("the WIP limit 4 units per session (defaults: the hub is unreachable) with 4 live (4 opus) = 4 units", refused)
        self.stop()
        self.assertIsNone(self.gate(agent(key="f")))

    def test_with_two_opus_live_sonnets_count_half_and_the_eighth_is_refused(self):
        self.assertIsNone(self.gate(agent(key="a")))
        self.assertIsNone(self.gate(agent(key="b")))
        answers = [self.gate(agent("sonnet", key=f"s{index}")) for index in range(8)]
        self.assertEqual([answer is None for answer in answers], [True] * 4 + [False] * 4)
        self.assertIn("6 live (2 opus, 4 sonnet) = 4 units", answers[-1])

    def test_the_hub_wide_ceiling_counts_every_session(self):
        for session in ("s2", "s3", "s4"):
            for key in "abcd":
                self.assertIsNone(guard.gate({**agent(key=key), "session_id": session}, self.root, LINES, seen(), 1.0))
        self.assertIn("the hub-wide WIP limit 12 units", self.gate(agent("haiku")))

    def test_a_subagent_the_harness_marks_finished_leaves_the_count_without_a_stop_hook_and_stays_resumable(self):
        for key in "abcd":
            self.assertIsNone(self.gate(agent(key=key)))
        self.assertIn("4 live (4 opus) = 4 units", self.gate(agent(key="e")))
        self.finish("a", "x1")
        self.assertIsNone(self.gate(agent(key="e")))
        self.assertEqual([row["agent_id"] for row in guard.ledger(self.root, "s1")["stopped"]], ["x1"])
        self.assertTrue(self.gate(message("x1"), seen(editor=22.0)).startswith("resume refused"))

    def silent(self, key: str, agent_id: str, written: float) -> None:
        folder = self.projects / "-repo" / "s1" / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        meta, transcript = folder / f"agent-{agent_id}.meta.json", folder / f"agent-{agent_id}.jsonl"
        meta.write_text(json.dumps({"toolUseId": key}), encoding="utf-8")
        transcript.write_text("{}\n", encoding="utf-8")
        for path in (meta, transcript):
            os.utime(path, (written, written))

    def test_a_subagent_silent_past_the_idle_cap_without_a_finished_meta_leaves_the_count(self):
        self.assertIsNone(self.gate(agent(key="a")))
        self.assertIsNone(self.gate(agent(key="b")))
        self.silent("a", "x1", time.time() - guard.IDLE_S - 60)
        self.silent("b", "x2", time.time() - 60)
        self.assertEqual([row["key"] for row in guard.ledger(self.root, "s1")["live"]], ["b"])
        self.assertEqual([row["agent_id"] for row in guard.ledger(self.root, "s1")["stopped"]], ["x1"])

    def test_a_spawn_refused_after_the_guard_leaves_the_count_once_a_later_spawn_started(self):
        self.assertIsNone(guard.gate(agent(key="refused"), self.root, LINES, seen(), 900.0))
        self.assertIsNone(self.gate(agent(key="ran")))
        self.assertEqual(len(guard.ledger(self.root, "s1")["live"]), 2)
        self.silent("ran", "x1", time.time())
        self.assertEqual([row["key"] for row in guard.ledger(self.root, "s1")["live"]], ["ran"])
        self.assertEqual(guard.ledger(self.root, "s1")["stopped"], [])

    def test_a_finish_older_than_the_live_row_is_the_run_before_its_resume_and_keeps_it_live(self):
        self.assertIsNone(self.gate(agent(key="a")))
        self.finish("a", "x1", at=500.0)
        self.assertEqual(len(guard.ledger(self.root, "s1")["live"]), 1)

    def test_a_late_stop_hook_for_a_retired_subagent_stops_no_other_one(self):
        self.assertIsNone(self.gate(agent(key="a")))
        self.assertIsNone(self.gate(agent(key="b")))
        self.finish("b", "x1")
        self.stop(agent_id="x1")
        self.assertEqual([row["key"] for row in guard.ledger(self.root, "s1")["live"]], ["a"])

    def test_finished_subagents_of_other_sessions_free_the_hub_wide_ceiling(self):
        for session in ("s2", "s3", "s4"):
            for key in "abcd":
                self.assertIsNone(guard.gate({**agent(key=key), "session_id": session}, self.root, LINES, seen(), 1.0))
        self.finish("a", "x2", session="s2")
        self.assertIsNone(self.gate(agent("haiku")))

    def test_units_count_by_model_family_and_an_unknown_model_counts_as_opus(self):
        self.assertEqual([guard.units(model) for model in ("opus", "claude-sonnet-4-5", "haiku", "", None, "inherit", "fable")], [1.0, 0.5, 0.25, 1.0, 1.0, 1.0, 1.0])

    def test_an_unreachable_hub_applies_the_defaults_and_says_so(self):
        self.assertEqual(guard.hub_wip(1), (DEFAULT_WIP, "defaults: the hub is unreachable"))


class TestLedgerThatCannotBeKept(GuardCase):
    def said(self, step) -> str:
        with contextlib.redirect_stderr(io.StringIO()) as said:
            step()
        return said.getvalue()

    def test_a_subagent_no_ledger_counts_is_told_at_its_start_and_at_its_stop(self):
        self.assertEqual(self.said(lambda: self.gate(agent())), "")
        with mock.patch.object(guard.nofollow, "replace", side_effect=OSError("Read-only file system")):
            for step in (lambda: self.gate(agent("opus", "u")), self.stop):
                self.assertRegex(self.said(step), r"spawnguard: the limits count \d live .* wrongly, .*Read-only file system")


class TestStopLine(GuardCase):
    def setUp(self):
        super().setUp()
        for session, count in (("s1", 2), ("s2", 5)):
            for index in range(count):
                guard.gate({**agent("haiku", key=f"{session}-{index}"), "session_id": session}, self.root, LINES, seen(wip={"per_session": 64.0, "hub": 256.0}), float(index))
        patch = mock.patch.object(guard, "session_names", lambda: {"s2": "Heavy"})
        patch.start()
        self.addCleanup(patch.stop)

    def test_above_the_stop_line_exactly_one_call_goes_to_the_session_with_most_live_subagents(self):
        call = guard.stop_call(self.root, LINES, seen(editor=27.0), 100.0)
        self.assertEqual((call["session"], call["name"], call["stop"]), ("s2", "Heavy", 3))
        self.assertIn("stop your youngest 3 of 5 live subagents", call["text"])
        self.assertIsNone(guard.stop_call(self.root, LINES, seen(editor=27.0), 160.0))

    def test_no_second_call_while_that_sessions_count_falls(self):
        guard.stop_call(self.root, LINES, seen(editor=27.0), 100.0)
        guard.stopped({"session_id": "s2"}, self.root, 120.0)
        self.assertIsNone(guard.stop_call(self.root, LINES, seen(editor=27.0), 100.0 + guard.STOP_REPEAT + 1))
        self.assertEqual(json.loads((self.root / guard.STOP_FILE).read_text(encoding="utf-8"))["count"], 4)

    def test_below_the_stop_line_or_without_an_editor_there_is_no_call(self):
        self.assertIsNone(guard.stop_call(self.root, LINES, seen(editor=26.0), 100.0))
        self.assertIsNone(guard.stop_call(self.root, LINES, seen(editor=None), 100.0))


class TestEditorReading(GuardCase):
    def test_the_editor_reads_anon_of_its_scope_and_falls_back_to_memory_current(self):
        app = self.root / "cg" / "user.slice" / f"user-{UID}.slice" / f"user@{UID}.service" / "app.slice"
        first, second = app / "app-code-oss-1.scope", app / "app-code-oss-2.scope"
        first.mkdir(parents=True)
        second.mkdir()
        (first / "memory.stat").write_text(f"anon {3 * GB}\nfile {30 * GB}\n", encoding="utf-8")
        (second / "memory.current").write_text(f"{5 * GB}\n", encoding="utf-8")
        self.assertEqual(guard.editor_reading(self.root / "cg", UID), ("app-code-oss-2.scope", 5.0 * GB))
        self.assertIsNone(guard.editor_reading(self.root / "none", UID))


class TestSpawnHook(GuardCase):
    def run_hook(self, payload: dict, cgroup: Path) -> subprocess.CompletedProcess:
        proc = self.root.parent / "proc"
        proc.mkdir(exist_ok=True)
        (proc / "meminfo").write_text("MemTotal: 64000000 kB\nMemAvailable: 32000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n", encoding="utf-8")
        env = {"SUBAGENT_MODEL_LOG": str(self.root.parent / "model.jsonl"), "SUBAGENT_MODEL_PROC": str(proc), "KVB_PROC_ROOT": str(proc), "KVB_CGROUP_ROOT": str(cgroup),
               "KVB_ORCHESTRATOR_PORT": "1", "AGENTS_COUNCIL_ROOT": str(self.root), "HOME": str(self.root.parent), "AGENTS_COUNCIL_CONFIG": str(self.root.parent / "none.json")}
        return subprocess.run([sys.executable, str(LOG_PY), "spawn"], input=json.dumps(payload), capture_output=True, text=True, env=env, check=False)

    def test_the_hook_refuses_a_recorded_agent_payload_above_the_line_and_passes_below_it(self):
        app = self.root.parent / "cg" / "user.slice" / f"user-{os.getuid()}.slice" / f"user@{os.getuid()}.service" / "app.slice" / "app-code-oss-9.scope"
        app.mkdir(parents=True)
        (app / "memory.stat").write_text(f"anon {22 * GB}\n", encoding="utf-8")
        refused = self.run_hook(agent(), self.root.parent / "cg")
        self.assertEqual(refused.returncode, 2, refused.stderr)
        self.assertIn("spawn refused: the editor app-code-oss-9.scope holds 22.0 GB", refused.stderr)
        (app / "memory.stat").write_text(f"anon {20 * GB}\n", encoding="utf-8")
        self.assertEqual(self.run_hook(agent(), self.root.parent / "cg").returncode, 0)

    def test_the_stop_and_end_hooks_shrink_and_drop_the_ledger(self):
        self.assertIsNone(self.gate(agent()))
        env = {"AGENTS_COUNCIL_ROOT": str(self.root), "HOME": str(self.root.parent)}
        for sub, live in (("stop", 0), ("end", None)):
            done = subprocess.run([sys.executable, str(GUARD_PY), sub], input=json.dumps({"session_id": "s1"}), capture_output=True, text=True, env=env, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            path = self.root / guard.LEDGERS / "s1.json"
            self.assertEqual(None if not path.exists() else len(json.loads(path.read_text(encoding="utf-8"))["live"]), live)


class TestWipSetting(unittest.TestCase):
    def test_the_defaults_are_valid_and_bad_values_are_refused(self):
        self.assertEqual(wiplimit.wip_setting(wiplimit.DEFAULTS), wiplimit.DEFAULTS)
        for bad in ({"per_session": 5, "hub": 4}, {"per_session": 0, "hub": 12}, {"per_session": 4.5, "hub": 12}, {"per_session": True, "hub": 12}, {"per_session": 4}, {"per_session": 4, "hub": 999}):
            with self.subTest(bad=bad), self.assertRaises(ToolError):
                wiplimit.wip_setting(bad)


class TestHubWip(HubCase):
    def view(self) -> dict:
        status, _, body = self.get(wiplimit.WIP_ROUTE)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_without_a_saved_setting_the_route_answers_the_defaults_and_the_units(self):
        self.assertEqual(self.view(), {"setting": {"per_session": 4, "hub": 12}, "units": {"opus": 1.0, "sonnet": 0.5, "haiku": 0.25}, "defaults": {"per_session": 4, "hub": 12},
                                       "live": {"sessions": [], "units": 0}})
        self.assertEqual(guard.hub_wip(self.port), ({"per_session": 4.0, "hub": 12.0}, "hub"))

    def test_an_unsigned_change_is_refused_and_a_signed_one_reaches_the_gate(self):
        setting = {"per_session": 2, "hub": 6}
        payload = {**self.snapshot()["settings"], "wip": setting}
        status, _, body = self.post_json("/api/settings", {**payload, "proof": None}, self.guard(self.host))
        self.assertEqual((status, body), (400, b"not signed: no signature\n"))
        self.signer = self.pin()
        status, _, body = self.post_json("/api/settings/sign", payload, self.guard(self.host))
        self.assertEqual(status, 200, body)
        request = json.loads(body)["payload"]
        self.assertEqual(request["items"], [signing.item_hash(signing.wip_item(setting))])
        status, _, body = self.post_json("/api/settings", {**payload, "proof": self.signer.proof(request, self.origin)}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.view()["setting"], setting)
        self.assertEqual(guard.hub_wip(self.port), ({"per_session": 2.0, "hub": 6.0}, "hub"))


if __name__ == "__main__":
    unittest.main()
