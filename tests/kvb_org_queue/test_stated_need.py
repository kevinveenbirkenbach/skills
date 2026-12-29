from __future__ import annotations

import json
import shutil
import signal
import subprocess
import sys
from unittest import TestCase, main

from kvb_org_queue import support as fixtures

ROW_HOLD = fixtures.REPO_ROOT / "tests" / "fixtures" / "row_hold.py"
CLIENT = fixtures.REPO_ROOT / "orchestrator" / "client"
FULL = {"free_gb": 4.0, "floor": 10.0}
KIND_NEED = 3
SHARE = {"ram": 10, "cpu": 10}


class TestDiskRule(fixtures.Passes, TestCase):
    def verdict(self, fields: dict, **overrides: object) -> str | None:
        """Returns:
            evaluate()'s verdict on a job of these fields beside one that runs.
        """
        entry, running = fixtures.job(1, **{"need_gb": 0, **fields}), fixtures.job(9, status="active", need_gb=0)
        return self.decide([running, entry], **{**FULL, "stage": "stop", "footprints": {"j1": SHARE}, **overrides})[entry["id"]]

    def test_a_row_that_states_a_need_of_zero_starts_at_every_disk_stage_and_below_the_floor(self):
        for stage in ("ok", "warn", "stop", "critical"):
            with self.subTest(stage=stage):
                self.assertIsNone(self.verdict({"need_stated": 0}, stage=stage))
                self.assertIsNone(self.verdict({"need_stated": 0, "override": {"by": "x", "ts": 1}}, stage=stage))

    def test_a_stated_need_above_zero_and_a_need_of_zero_nobody_stated_wait_as_today(self):
        for name, fields in {"5 GB": {"need_stated": 5, "need_gb": 5}, "not stated": {}, "5 GB under an override of 0": {"need_stated": 5}}.items():
            for stage in ("stop", "critical"):
                with self.subTest(name=name, stage=stage):
                    self.assertEqual(self.verdict(fields, stage=stage), f"disk stage {stage}")
            with self.subTest(name=name, stage="ok"):
                self.assertIn("floor", self.verdict(fields, stage="ok"))

    def test_a_row_that_states_a_need_of_zero_still_waits_for_everything_but_the_disk(self):
        for reason, overrides in {
            "memory stage stop": {"memory": "stop"}, "radio silence": {"silenced": True}, "CPU": {"load": {"ram": 0, "cpu": 100}},
            "RAM": {"load": {"ram": 75, "cpu": 0}}, "live": {"loaded": {"j1": "live CPU 99 %"}}, "line": {"workdir": "/w9"},
            "slots": {"slot_limits": {"test": 1}}, "package 95 °C": {"hot": (95.0, 1, 1), "step": self.queue.NONE},
        }.items():
            with self.subTest(reason=reason):
                fields = {"need_stated": 0, **({"workdir": overrides.pop("workdir")} if "workdir" in overrides else {})}
                self.assertIn(reason, str(self.verdict(fields, **overrides)))


class TestFullDisk(fixtures.Commands, TestCase):
    def setUp(self):
        super().setUp()
        self.cfg["thresholds_gb"] = {"warn": 3e9, "stop": 2e9, "critical": 0}
        self.cfg["slot_need_gb"] = {"deploy": KIND_NEED}
        self.cfg["slot_limits"] = {"deploy": 9}
        self.write_config()
        (self.root / "rasci.json").write_text(json.dumps({
            "operator/clean": {"status": "queued"}, "operator/fetch": {"status": "queued"}, "operator/plain": {"status": "queued", "need_gb": 0}, "work/a": {"status": "queued"},
        }), encoding="utf-8")
        self.env.update({"KVB_ROW_COMMAND": "docker system prune", "KVB_ROW_SHELL": shutil.which("true"), "KVB_ROW_PATH": "/usr/bin:/bin", "PATH": f"{CLIENT}:{self.env['PATH']}"})

    def hold(self, task: str, *words: str) -> subprocess.Popen:
        hold = subprocess.Popen(
            [sys.executable, str(ROW_HOLD), str(fixtures.QUEUE), "hold", "--kind", "deploy", "--task", task, "--session", "s1", *words],
            cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.stderr.close)
        self.addCleanup(hold.kill)
        return hold

    def reasons(self) -> dict[str, tuple]:
        held = self.entries() if (self.root / "queue.json").exists() else []
        return {e["task"]: (e["need_gb"], e.get("need_stated"), e.get("reason")) for e in held if e.get("polled")}

    def test_only_the_row_whose_runner_names_a_need_of_zero_starts_whatever_the_register_says(self):
        waiting = [
            self.hold("operator/fetch", "--need-gb", "5", "--", "runner-row", "b" * 16), self.hold("operator/plain", "--", "runner-row", "c" * 16),
            self.hold("work/a", "--need-gb", "0", "--", "true"),
        ]
        held = {"operator/fetch": (5, 5, "disk stage stop"), "operator/plain": (KIND_NEED, None, "disk stage stop"), "work/a": (0, None, "disk stage stop")}
        self.wait_for(lambda: self.reasons() == held)
        clean = self.hold("operator/clean", "--need-gb", "0", "--", "runner-row", "a" * 16)
        self.assertEqual((clean.wait(timeout=60), clean.stderr.read()), (0, ""))
        self.assertEqual({entry["task"]: entry["status"] for entry in self.entries()}, dict.fromkeys(held, "waiting"))
        for hold in waiting:
            hold.send_signal(signal.SIGTERM)
        self.assertEqual([hold.wait(timeout=30) for hold in waiting], [128 + signal.SIGTERM] * 3)


if __name__ == "__main__":
    main()
