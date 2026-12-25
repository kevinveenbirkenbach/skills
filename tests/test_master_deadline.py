from __future__ import annotations

import importlib.util
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
MASTER = REPO_ROOT / "skills" / "kvb-cleanup" / "scripts" / "master.py"
UNIT = REPO_ROOT / "orchestrator" / "systemd" / "kvb-orchestrator-master.service"
spec = importlib.util.spec_from_file_location("kvb_master_deadline", MASTER)
master = importlib.util.module_from_spec(spec)
spec.loader.exec_module(master)
HANG = 5


def isolated():
    return mock.patch.multiple(master, queue_items=mock.Mock(return_value=[]), cache_items=mock.Mock(return_value=[]), sudo_items=mock.Mock(return_value=[]), call_items=mock.Mock(return_value=[]), scratch_items=mock.Mock(return_value=([], [])), swap_items=mock.Mock(return_value=([], [])), legacy_items=mock.Mock(return_value=([], [])))


class TestPlanDeadline(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.slow = Path(folder.name) / "pkgmgr"
        self.slow.write_text(f"#!/bin/sh\nexec sleep {HANG}\n", encoding="utf-8")
        self.slow.chmod(0o700)
        self.folder = folder.name

    def planned(self, budget: int, headroom: int) -> tuple[dict, float]:
        """Args:
            budget: the unit timeout the plan must end inside.
            headroom: the seconds it keeps after pkgmgr's deadline.

        Returns:
            (the plan of a pkgmgr that hangs HANG seconds, the seconds the plan took).
        """
        started = time.monotonic()
        with isolated(), mock.patch.multiple(master, UNIT_TIMEOUT=budget, HEADROOM=headroom):
            found = master.plan(str(self.slow), None, self.folder)
        return found, time.monotonic() - started

    def test_a_hanging_pkgmgr_ends_the_plan_whole_inside_the_unit_budget_with_a_warning_naming_pkgmgr(self):
        found, took = self.planned(3, 1)
        self.assertLess(took, 3)
        self.assertEqual((found["partial"], found["items"], [warning.split(":")[0] for warning in found["warnings"]]), (False, [], ["pkgmgr gc --risk high is too slow"]))

    def test_negative_control_a_deadline_past_the_hang_waits_for_pkgmgr(self):
        found, took = self.planned(HANG + 30, 1)
        self.assertGreaterEqual(took, HANG)
        self.assertNotIn("pkgmgr gc --risk high is too slow", " ".join(found["warnings"]))

    def test_the_plan_budget_is_the_units_timeout_and_its_headroom_holds_the_legacy_scan(self):
        service = UNIT.read_text(encoding="utf-8")
        self.assertRegex(service, r"(?m)^ExecStart=\S+python3 -I \S+/kvb-cleanup/scripts/master\.py plan ")
        self.assertEqual(int(re.search(r"^TimeoutStartSec=(\d+)$", service, re.MULTILINE)[1]), master.UNIT_TIMEOUT)
        self.assertGreater(master.HEADROOM, master.LEGACY_SECONDS)


if __name__ == "__main__":
    unittest.main()
