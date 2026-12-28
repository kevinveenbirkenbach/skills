from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
from unittest import TestCase, main, mock

from kvb_org_queue import support as fixtures

ROW_HOLD = fixtures.REPO_ROOT / "tests" / "fixtures" / "row_hold.py"
CLIENT = fixtures.REPO_ROOT / "orchestrator" / "client"
FULL = {"free_gb": 4.0, "floor": 10.0}
KIND_NEED = 3
SHARE = {"ram": 10, "cpu": 10}
ROWS = {"0 GB": {"need_stated": True}, "5 GB": {"need_stated": True, "need_gb": 5}, "not stated": {}}


class TestDiskRule(fixtures.Passes, TestCase):
    def verdict(self, fields: dict, **overrides: object) -> str | None:
        """Returns:
            evaluate()'s verdict on a job of these fields beside one that runs.
        """
        entry, running = fixtures.job(1, **{"need_gb": 0, **fields}), fixtures.job(9, status="active", need_gb=0)
        return self.decide([running, entry], **{**FULL, "stage": "stop", "footprints": {"j1": SHARE}, **overrides})[entry["id"]]

    def test_no_stated_need_passes_a_full_disk(self):
        for name, fields in ROWS.items():
            for stage in ("stop", "critical"):
                with self.subTest(name=name, stage=stage):
                    self.assertEqual(self.verdict(fields, stage=stage), f"disk stage {stage}")
            with self.subTest(name=name, stage="ok"):
                self.assertIn("floor", self.verdict(fields, stage="ok"))


class TestStated(fixtures.Commands, TestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, {"HOME": self.env["HOME"]}))
        self.queue = fixtures._load(fixtures.QUEUE)
        self.cfg["slot_need_gb"]["deploy"] = KIND_NEED

    def need(self, stated: dict, row: str | None) -> float:
        """Args:
            stated: {need_gb} as the register row states it, {} without.
            row: hubrows.command() of the hold.

        Returns:
            hold_need() of a deploy whose command never ran.
        """
        tasks = {"operator/a": stated}
        (self.root / "rasci.json").write_text(json.dumps(tasks), encoding="utf-8")
        args = argparse.Namespace(kind="deploy", need_gb=None, task="operator/a", max_gb=None, seed_gb=None)
        return self.queue.hold_need(args, self.cfg, ("w: git pull",), self.queue.row_need("operator/a", row))

    def test_a_stated_need_only_raises_the_need_of_the_kind(self):
        self.assertEqual([self.need(stated, "git pull") for stated in ({"need_gb": 0}, {"need_gb": 5}, {"need_gb": 2.5}, {})], [KIND_NEED, 5, KIND_NEED, KIND_NEED])

    def test_only_a_row_of_the_hub_runs_under_what_its_register_row_states(self):
        self.assertEqual(self.need({"need_gb": 5}, None), KIND_NEED)

    def test_a_stated_need_that_is_no_number_from_zero_ends_the_hold(self):
        for wrong in (-1, "0", True, float("nan"), float("inf"), [0]):
            with self.subTest(wrong=wrong), self.assertRaises(SystemExit) as ended, mock.patch.object(sys, "stderr"):
                self.need({"need_gb": wrong}, "git pull")
            self.assertEqual(ended.exception.code, 2)


class TestFullDisk(fixtures.Commands, TestCase):
    def setUp(self):
        super().setUp()
        self.cfg["thresholds_gb"] = {"warn": 3e9, "stop": 2e9, "critical": 0}
        self.cfg["slot_need_gb"] = {"deploy": KIND_NEED}
        self.cfg["slot_limits"] = {"deploy": 9}
        self.write_config()
        (self.root / "rasci.json").write_text(json.dumps({
            "operator/clean": {"status": "queued", "need_gb": 0}, "operator/fetch": {"status": "queued", "need_gb": 5}, "operator/plain": {"status": "queued"},
        }), encoding="utf-8")
        self.env.update({"KVB_ROW_COMMAND": "docker system prune", "KVB_ROW_SHELL": shutil.which("true"), "KVB_ROW_PATH": "/usr/bin:/bin", "PATH": f"{CLIENT}:{self.env['PATH']}"})

    def row(self, slug: str, digit: str) -> subprocess.Popen:
        hold = subprocess.Popen(
            [sys.executable, str(ROW_HOLD), str(fixtures.QUEUE), "hold", "--kind", "deploy", "--task", f"operator/{slug}", "--session", "s1", "--", "runner-row", digit * 16],
            cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.stderr.close)
        self.addCleanup(hold.kill)
        return hold

    def reasons(self) -> dict[str, tuple]:
        held = self.entries() if (self.root / "queue.json").exists() else []
        return {e["task"]: (e["need_gb"], e.get("need_stated"), e.get("reason")) for e in held if e.get("polled")}

    def test_of_three_rows_none_starts_and_only_the_higher_need_counts_as_stated(self):
        waiting = [self.row(slug, digit) for slug, digit in (("fetch", "b"), ("plain", "c"), ("clean", "a"))]
        kind = (KIND_NEED, None, "disk stage stop")
        held = {"operator/fetch": (5, True, "disk stage stop"), "operator/plain": kind, "operator/clean": kind}
        self.wait_for(lambda: self.reasons() == held)
        for hold in waiting:
            hold.send_signal(signal.SIGTERM)
        self.assertEqual([hold.wait(timeout=30) for hold in waiting], [128 + signal.SIGTERM] * 3)


if __name__ == "__main__":
    main()
