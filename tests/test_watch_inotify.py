from __future__ import annotations

import json
import os
import shutil
import time
import unittest
from unittest import mock

import hub_support
import inotify_usage as stage
from test_bounded_files import DAY, Council
from test_inotify_limits import fake_proc

CLIENT = hub_support.HUB / "client"
CFG = {"thresholds_gb": {"warn": -1, "stop": -2, "critical": -3}, "projection_minutes": 30, "cache_interval_seconds": DAY}


def found(watches: int, watches_max: int | None, instances: int, instances_max: int) -> dict:
    return {"inotify_watches": watches, "inotify_watches_max": watches_max, "inotify_instances": instances, "inotify_instances_max": instances_max, "inotify_holders": []}


class TestStages(unittest.TestCase):
    def test_either_limit_at_80_percent_warns_and_at_95_stops(self):
        self.assertEqual([stage.stage_of(found(watches, 100, 1, 100)) for watches in (79, 80, 94, 95, 120)], ["ok", "warn", "warn", "stop", "stop"])
        self.assertEqual(stage.stage_of(found(1, 100, 820, 1024)), "warn")
        self.assertEqual(stage.stage_of(found(1, 100, 1000, 1024)), "stop")

    def test_negative_control_unknown_limits_judge_ok(self):
        self.assertEqual(stage.stage_of(found(900, None, 5, 0)), "ok")


class TestWatchAlerts(Council):
    def setUp(self):
        super().setUp()
        if os.geteuid() == 0:
            self.skipTest("root reads the mode 0 fdinfo")
        self.proc = fake_proc(self.base)
        self.enterContext(mock.patch.dict(os.environ, {"KVB_PROC_ROOT": str(self.proc)}))

    def install_client(self) -> None:
        folder = self.home / ".local" / "share" / "kvb-orchestrator" / "client"
        folder.mkdir(parents=True)
        shutil.copyfile(CLIENT / "inotify_usage.py", folder / "inotify_usage.py")

    def walk(self, limits: list[int]) -> tuple[list[dict], dict]:
        """Args:
            limits: max_user_watches before each measurement, the fake /proc holding 8 watches.

        Returns:
            (the alert rows watch.py wrote, its state after the last measurement).
        """
        watch = self.watch()
        state = {"caches_checked": time.time()}
        with mock.patch.object(watch, "disk", return_value=(100.0, 200.0)), mock.patch.object(watch, "memory", return_value=None):
            for step, limit in enumerate(limits):
                (self.proc / "sys" / "fs" / "inotify" / "max_user_watches").write_text(f"{limit}\n", encoding="utf-8")
                watch.measure_and_act(CFG, state, time.time() + step, None)
        rows = [json.loads(line) for line in watch.ALERTS.read_text(encoding="utf-8").splitlines()] if watch.ALERTS.exists() else []
        return rows, state

    def test_ok_warn_stop_and_back_to_ok_alert_once_per_stage_change_naming_the_top_holders(self):
        self.install_client()
        rows, state = self.walk([20, 10, 9, 9, 8, 8, 100, 100])
        texts = [row["text"] for row in rows if "INOTIFY" in row["text"]]
        self.assertEqual([text.split(":")[0] for text in texts], ["RESOURCE INOTIFY WARN", "RESOURCE INOTIFY STOP", "RESOURCE INOTIFY OK"])
        self.assertIn("Top watch holders: claude 5, code 3", texts[0])
        self.assertIn("inotify watches 8 of 10", texts[0])
        self.assertEqual([row["chair"] for row in rows if "INOTIFY" in row["text"]], [False, False, True])
        self.assertEqual(state[stage.KEY], "ok")

    def test_negative_control_without_the_installed_hub_client_no_stage_is_judged(self):
        rows, state = self.walk([8, 8])
        self.assertEqual([row for row in rows if "INOTIFY" in row["text"]], [])
        self.assertNotIn(stage.KEY, state)


if __name__ == "__main__":
    unittest.main()
