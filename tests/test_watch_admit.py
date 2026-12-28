from __future__ import annotations

import fcntl
import json
import re
import subprocess
import time
import unittest
from pathlib import Path

from _watch_support import SHUT_MEMORY, WatchCase, _load


class TestWatchCommands(WatchCase):
    def test_a_block_hook_that_cannot_read_its_input_refuses_the_command(self):
        self._stage("ok")
        for payload in ("not json", json.dumps({"tool_input": ["make test"]})):
            with self.subTest(payload=payload):
                refused = self._run("block", stdin=payload)
                self.assertEqual(refused.returncode, 2, refused.stderr)
                self.assertIn("counts as heavy", refused.stderr)

    def test_block_counts_discovered_files_in_the_payload_cwd_and_an_unusable_cwd_as_unknown(self):
        self._stage("stop")
        for name in ("tree/a/test_main.py", "tree/b/test_main.py"):
            (self.base / name).parent.mkdir(parents=True, exist_ok=True)
            (self.base / name).write_text("", encoding="utf-8")
        command = {"command": "python3 -m unittest discover -s tree -p test_main.py"}
        self.assertEqual(self._run("block", stdin=json.dumps({"tool_input": command, "cwd": str(self.base)})).returncode, 2)
        for cwd in (str(self.base / "tree"), 5, ["/"], {"a": 1}, "tree", None):
            with self.subTest(cwd=cwd):
                blocked = self._run("block", stdin=json.dumps({"tool_input": command, "cwd": cwd}))
                self.assertEqual((blocked.returncode, blocked.stderr), (0, ""))

    def test_block_heavy_jobs_while_a_mayday_holds_radio_silence(self):
        self._stage("ok")
        self.root.mkdir(exist_ok=True)
        silence = self.root / "radio-silence.json"
        now = time.time()
        silence.write_text(json.dumps({"since": now, "until": now + 60, "by": "One", "text": "fire"}), encoding="utf-8")
        blocked = self._run("block", stdin=self._bash("make compose-deploy"))
        self.assertEqual(blocked.returncode, 2)
        self.assertEqual(("mayday holds radio silence" in blocked.stderr, "One" in blocked.stderr, "fire" in blocked.stderr), (True, False, False))
        self.assertEqual(self._run("block", stdin=self._bash("make swarm-down")).returncode, 0)
        silence.write_text(json.dumps({"since": now - 120, "until": now - 60, "by": "One", "text": "fire"}), encoding="utf-8")
        self.assertEqual(self._run("block", stdin=self._bash("make compose-deploy")).returncode, 0)

    def test_admit_keeps_the_stop_floor(self):
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self._write_config()
        self.assertEqual(self._run("admit", "--need-gb", "0.001", "--", "true").returncode, 0)
        self.assertEqual(self._run("admit", "--need-gb", "1e9", "--", "true").returncode, 3)

    def test_every_admit_also_needs_cpu_and_ram_below_the_limits_and_memory_short_of_stop(self):
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self._write_config()
        granted = self._run("admit", "--kind", "test", "--", "true")
        self.assertEqual(granted.returncode, 0)
        self.assertIn("memory stage ok", granted.stdout)
        self.cfg["load_limits"]["cpu_percent"] = 0
        self._write_config()
        for args in (("--kind", "test"), ("--kind", "swarm"), ("--need-gb", "0.001")):
            with self.subTest(args=args):
                denied = self._run("admit", *args, "--", "true")
                self.assertEqual(denied.returncode, 3)
                self.assertIn("cpu", denied.stdout)
        self.cfg["load_limits"]["cpu_percent"] = 101
        self.cfg["memory_limits"]["stop"] = dict(SHUT_MEMORY)
        self._write_config()
        short = self._run("admit", "--need-gb", "0.001", "--", "true")
        self.assertEqual(short.returncode, 3)
        self.assertIn("memory stage stop", short.stdout)

    def test_admit_refuses_while_the_ram_cap_is_broken_and_grants_under_a_valid_one(self):
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self.cfg["ram_cap_percent"] = {"test": "30"}
        self._write_config()
        denied = self._run("admit", "--kind", "test", "--", "true")
        self.assertEqual(denied.returncode, 3)
        self.assertIn("ram_cap_percent is no {kind: percent above 0 up to 100} map", denied.stdout)
        self.cfg["ram_cap_percent"] = {"test": 30}
        self._write_config()
        self.assertEqual(self._run("admit", "--kind", "test", "--", "true").returncode, 0)

    def _admit_beside(self, entries: list[dict], ram_share: float) -> subprocess.CompletedProcess:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "queue.json").write_text(json.dumps({"seq": 2, "entries": entries}), encoding="utf-8")
        rows = [
            {"id": f"r{n}", "kind": "test-nostack", "signature": "s", "end": time.time(), "minutes": 1, "disk_gb": 0,
             "mem_before": 0, "mem_max": ram_share, "cpu_before": 0, "cpu_max": 1}
            for n in range(5)
        ]
        (self.root / "queue-history.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return self._run("admit", "--kind", "test-nostack", "--", "true")

    def _light_config(self) -> None:
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self.cfg["slot_need_gb"]["test-nostack"] = 0
        self.cfg["load_limits"]["mem_percent"] = 200
        self.cfg |= {"exclusive_kinds": ["quality-high"], "light_kinds": ["test-nostack"]}
        self._write_config()

    def test_a_light_run_beside_a_young_gate_is_admitted_while_memory_stays_under_warn(self):
        self._light_config()
        (self.root / "holds").mkdir(parents=True)
        lock = (self.root / "holds" / "7-1.lock").open("w", encoding="utf-8")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX)
        gate = {"id": "quality-high-1", "kind": "quality-high", "status": "active", "lock": "7-1", "granted": time.time() - 60,
                "footprint": {"ram": 150.0, "cpu": 1.0}, "aliases": ["g"], "workdir": "/w", "need_gb": 0}
        calm = self._admit_beside([gate], 50)
        self.assertEqual(calm.returncode, 0, calm.stdout)
        self.cfg["memory_limits"]["warn"] = dict(SHUT_MEMORY)
        self._write_config()
        warned = self._admit_beside([gate], 50)
        self.assertEqual(warned.returncode, 3, warned.stdout)
        self.assertRegex(warned.stdout, r"RAM \d+ % used \+ 200 % still to come reach the limit 200 %")
        self.assertEqual(self._admit_beside([{**gate, "lock": "7-2"}], 50).returncode, 0)

    def test_two_admits_count_each_other_until_the_record_expires(self):
        self._light_config()
        first = self._admit_beside([], 100)
        self.assertEqual(first.returncode, 0, first.stdout)
        [record] = json.loads((self.root / "queue.json").read_text(encoding="utf-8"))["admits"]
        self.assertEqual(record["ram"], 100)
        self.assertGreater(record["expires"], time.time())
        second = self._run("admit", "--kind", "test-nostack", "--", "true")
        self.assertEqual(second.returncode, 3, second.stdout)
        self.assertRegex(second.stdout, r"RAM \d+ % used \+ 200 % still to come reach the limit 200 %")
        stored = json.loads((self.root / "queue.json").read_text(encoding="utf-8"))
        stored["admits"] = [{**record, "expires": time.time() - 1}]
        (self.root / "queue.json").write_text(json.dumps(stored), encoding="utf-8")
        third = self._run("admit", "--kind", "test-nostack", "--", "true")
        self.assertEqual(third.returncode, 0, third.stdout)

    def test_admit_needs_the_command_and_refuses_a_gate_run_like_the_block_hook(self):
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self.cfg["slot_need_gb"]["test-nostack"] = 0
        self._write_config()
        bare = self._run("admit", "--kind", "test-nostack")
        self.assertEqual(bare.returncode, 2)
        self.assertIn("command", bare.stderr)
        gated = self._run("admit", "--kind", "test-nostack", "--", "python3", "gate.py", "run", "--target", "lint")
        self.assertEqual(gated.returncode, 3, gated.stdout)
        self.assertIn("queue.py hold --kind test --task <register task> -- python3 gate.py run --target lint", gated.stdout)

    def test_block_refuses_heavy_jobs_at_memory_stop_only(self):
        self._stage("ok")
        self.cfg["memory_limits"]["warn"] = dict(SHUT_MEMORY)
        self._write_config()
        self.assertEqual(self._run("block", stdin=self._bash("make compose-deploy")).returncode, 0)
        self.cfg["memory_limits"]["stop"] = dict(SHUT_MEMORY)
        self._write_config()
        blocked = self._run("block", stdin=self._bash("make compose-deploy"))
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("memory stage is stop", blocked.stderr)
        self.assertEqual(self._run("block", stdin=self._bash("docker compose up -d --build")).returncode, 2)
        self.assertEqual(self._run("block", stdin=self._bash("make swarm-down")).returncode, 0)
        self.assertEqual(self._run("block", stdin=self._bash("ls")).returncode, 0)

    def test_segments_split_at_newlines_and_drop_a_redirection_with_its_target(self):
        self.assertEqual(
            _load().segments("pytest a.py 2>&1 | tee log\ncd x; make 'a b' # pytest\n>/tmp/o make 2>/dev/null install &>x\ndiff <(pytest t) y"),
            [["pytest", "a.py"], ["tee", "log"], ["cd", "x"], ["make", "a b"], ["make", "install"], ["diff"], ["pytest", "t"], ["y"]],
        )

    def _stale_ok_below_stop(self) -> Path:
        self.cfg["thresholds_gb"] = {"warn": 1e9, "stop": 1e9, "critical": -1}
        self._write_config()
        self.root.mkdir()
        state = self.root / "watch.json"
        state.write_text(json.dumps({"stage": "ok", "checked": time.time() - 9000, "samples": []}), encoding="utf-8")
        return state

    def test_status_prints_the_live_stage_and_the_age_of_the_stored_one(self):
        self._stale_ok_below_stop()
        out = self._run("status").stdout
        self.assertIn("stage=stop", out)
        age = re.search(r"age=(\d+)s", out)
        self.assertIsNotNone(age, out)
        self.assertTrue(9000 <= int(age.group(1)) < 9060, out)

    def test_block_measures_a_stale_stage_live_without_writing_it(self):
        state = self._stale_ok_below_stop()
        stale = state.read_text(encoding="utf-8")
        self.assertEqual(self._run("block", stdin=self._bash("make compose-deploy")).returncode, 2)
        self.assertEqual(state.read_text(encoding="utf-8"), stale)
        self._stage("ok")
        self.assertEqual(self._run("block", stdin=self._bash("make compose-deploy")).returncode, 0)

    def test_the_block_hook_reads_a_state_that_is_no_object_as_none(self):
        self.cfg["thresholds_gb"] = {"warn": 0, "stop": 0, "critical": 0}
        self._write_config()
        self.root.mkdir()
        (self.root / "watch.json").write_text("[]", encoding="utf-8")
        (self.root / "radio-silence.json").write_text("[]", encoding="utf-8")
        payload = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_input": {"command": "make compose-deploy"}}
        result = self._run("block", stdin=json.dumps(payload))
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
