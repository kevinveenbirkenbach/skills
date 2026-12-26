from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
MASTER = REPO_ROOT / "skills" / "kvb-cleanup" / "scripts" / "master.py"
spec = importlib.util.spec_from_file_location("kvb_master_cleanup", MASTER)
master = importlib.util.module_from_spec(spec)
spec.loader.exec_module(master)

PLAN = {"items": [
    {"kind": "worktree", "name": "/r/.worktrees/done", "risk": "low", "reason": "merged and clean", "repo": "/r", "head": "a" * 40, "size_bytes": 10},
    {"kind": "worktree", "name": "/r/.worktrees/dirty", "risk": "high", "reason": "dirty", "repo": "/r", "head": "b" * 40},
    {"kind": "branch", "name": "open", "risk": "medium", "reason": "unmerged", "repo": "/r"},
    {"kind": "compose-image", "name": "gone/debian", "risk": "medium", "reason": "working_dir gone", "size_bytes": 5},
    {"kind": "compose-volume", "name": "gone_data", "risk": "high", "reason": "working_dir gone"},
    {"kind": "tmp", "name": str(Path(tempfile.gettempdir(), "old")), "risk": "low", "reason": "ended", "size_bytes": 3},
    {"kind": "remote-ref", "name": "/r:refs/remotes/origin/x", "risk": "low", "reason": "stale"},
], "warnings": ["forge unavailable"]}
class FakePkgmgr:
    def __init__(self, plan: dict) -> None:
        self.folder = Path(tempfile.mkdtemp())
        self.log = self.folder / "calls.jsonl"
        self.plan = self.folder / "plan.json"
        self.plan.write_text(json.dumps(plan), encoding="utf-8")
        self.path = stub("skills/master-pkgmgr.py", self.folder / "pkgmgr")

    def calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []


def isolated():
    return mock.patch.multiple(master, queue_items=mock.Mock(return_value=[]), cache_items=mock.Mock(return_value=[]), sudo_items=mock.Mock(return_value=[]), call_items=mock.Mock(return_value=[]), scratch_items=mock.Mock(return_value=([], [])), swap_items=mock.Mock(return_value=([], [])))


class TestPlan(unittest.TestCase):
    def setUp(self):
        self.pkgmgr = FakePkgmgr(PLAN)

    def planned(self) -> dict:
        with isolated():
            return master.plan(str(self.pkgmgr.path), None, str(self.pkgmgr.folder))

    def test_only_released_git_items_offer_and_each_kind_maps_to_its_colour_and_owner_command(self):
        found = self.planned()
        items = {entry["name"]: entry for entry in found["items"]}
        self.assertEqual(set(items), {"worktree:/r/.worktrees/done", "compose-image:gone/debian", "compose-volume:gone_data", "low items"})
        self.assertEqual((items["worktree:/r/.worktrees/done"]["risk"], items["worktree:/r/.worktrees/done"]["command"][2:]), ("medium", ["--apply", "--json", "--branch", "/r/.worktrees/done"]))
        self.assertEqual(items["compose-image:gone/debian"]["command"][-2:], ["--pick", "compose-image:gone/debian"])
        self.assertEqual((items["compose-volume:gone_data"]["risk"], items["compose-volume:gone_data"]["command"]), ("high", ""))
        low = items["low items"]
        self.assertEqual((low["risk"], low["size_bytes"]), ("low", 3))
        self.assertEqual(low["command"][1:], ["gc", "--apply", "--risk", "low", "--json", "--exclude", "/r/.worktrees/done"])
        self.assertNotIn("--all", [part for entry in found["items"] for part in entry["command"]])
        self.assertEqual(found["warnings"], ["forge unavailable"])

    def test_two_plans_of_an_unchanged_host_give_the_same_ids_and_fingerprints(self):
        first, second = self.planned(), self.planned()
        self.assertEqual([(entry["id"], entry["fingerprint"]) for entry in first["items"]], [(entry["id"], entry["fingerprint"]) for entry in second["items"]])

    def test_the_plan_reports_its_fast_items_before_each_slow_source_and_ends_whole(self):
        seen = []
        with isolated(), mock.patch.object(master, "legacy_items", mock.Mock(return_value=([], ["legacy said"]))):
            found = master.plan(str(self.pkgmgr.path), "/skills", str(self.pkgmgr.folder), seen.append)
        self.assertEqual([(partial["partial"], partial["pending"], len(partial["items"])) for partial in seen], [(True, ["RAM disk", "pkgmgr", "skills"], 0), (True, ["pkgmgr", "skills"], 0), (True, ["skills"], 4)])
        self.assertEqual((found["partial"], found["pending"], len(found["items"]), found["warnings"]), (False, [], 4, ["forge unavailable", "legacy said"]))

    def test_negative_control_without_progress_the_plan_reports_nothing_early(self):
        with isolated():
            found = master.plan(str(self.pkgmgr.path), None, str(self.pkgmgr.folder))
        self.assertEqual((found["partial"], found["pending"]), (False, []))

    def test_plan_out_writes_the_partial_plan_first_then_the_whole_one(self):
        out = self.pkgmgr.folder / "out.json"
        written = []
        real = master.write_out

        def keep(path, text):
            written.append(json.loads(text))
            real(path, text)

        with isolated(), mock.patch.object(master, "write_out", keep):
            self.assertEqual(master.main(["plan", "--out", str(out), "--pkgmgr", str(self.pkgmgr.path), "--repo", str(self.pkgmgr.folder)]), 0)
        self.assertEqual([entry["partial"] for entry in written], [True, True, True, False])
        self.assertFalse(json.loads(out.read_text(encoding="utf-8"))["partial"])

    def test_the_plan_carries_items_and_progress_but_no_storage_reading_which_the_hub_takes_from_its_samples(self):
        self.assertEqual(set(self.planned()), {"generated_at", "items", "warnings", "partial", "pending"})


class TestApply(unittest.TestCase):
    def setUp(self):
        self.pkgmgr = FakePkgmgr(PLAN)
        with isolated():
            self.items = {entry["name"]: entry for entry in master.plan(str(self.pkgmgr.path), None, str(self.pkgmgr.folder))["items"]}

    def applied(self, picks: list[str], expect: dict[str, str], signed: set[str]) -> list[dict]:
        with isolated():
            return master.apply([self.items[name]["id"] for name in picks], {self.items[name]["id"]: value for name, value in expect.items()}, {self.items[name]["id"] for name in signed}, str(self.pkgmgr.path), None, str(self.pkgmgr.folder))

    def test_a_signed_unchanged_pick_runs_only_its_owner_command(self):
        image = self.items["compose-image:gone/debian"]
        before = len(self.pkgmgr.calls())
        [result] = self.applied(["compose-image:gone/debian"], {"compose-image:gone/debian": image["fingerprint"]}, {"compose-image:gone/debian"})
        self.assertEqual(result["status"], "done", result)
        self.assertEqual(self.pkgmgr.calls()[before + 1:], [image["command"][1:]])

    def test_a_changed_unsigned_or_commandless_pick_is_refused_and_runs_nothing(self):
        before = len(self.pkgmgr.calls())
        results = self.applied(["compose-image:gone/debian", "worktree:/r/.worktrees/done", "compose-volume:gone_data"],
                               {"compose-image:gone/debian": "0" * 64}, {"compose-volume:gone_data"})
        self.assertEqual([(result["status"], result["reason"]) for result in results],
                         [("refused", "changed since the plan"), ("refused", "needs the operator's signature"), ("refused", "kvb-pkgmgr-gc applies no high item; remove it by hand")])
        self.assertEqual(len(self.pkgmgr.calls()), before + 1)


NOW = 1_800_000_000.0


class TestQueueItem(unittest.TestCase):
    def item(self, answer: tuple[int, str, str]) -> dict:
        with mock.patch.object(master, "ran", mock.Mock(return_value=answer)) as asked:
            [found] = master.queue_items(NOW)
        self.assertEqual(asked.call_args.args[0][1:], [str(master.QUEUE_CLEANUP), "status", "--json"])
        return found

    def test_a_running_round_gives_the_queue_item_its_delete_time_and_the_item_still_requests_a_round(self):
        found = self.item((0, json.dumps({"phase": "warn", "delete": NOW + 300, "request": None}), ""))
        self.assertEqual((found["earliest"], found["command"][1:]), (NOW + 300, [str(master.QUEUE_CLEANUP), "request"]))

    def test_without_a_round_the_item_waits_both_windows_from_when_a_request_is_accepted(self):
        later = self.item((0, json.dumps({"phase": "done", "delete": None, "request": NOW + 600}), ""))
        free = self.item((0, json.dumps({"phase": None, "delete": None, "request": NOW}), ""))
        self.assertEqual((later["earliest"], free["earliest"]), (NOW + 2400, NOW + 1800))

    def test_a_refused_or_unreadable_status_shows_no_time_rather_than_a_guess(self):
        for answer in ((2, "", "refused"), (0, "not json", ""), (0, "[]", ""), (0, json.dumps({"phase": "need", "delete": None, "request": None}), "")):
            with self.subTest(answer=answer):
                self.assertIsNone(self.item(answer)["earliest"])

    def test_the_delete_time_leaves_the_items_id_and_fingerprint_alone(self):
        running = self.item((0, json.dumps({"phase": "need", "delete": NOW + 1500, "request": None}), ""))
        idle = self.item((0, json.dumps({"phase": None, "delete": None, "request": NOW}), ""))
        self.assertNotEqual(running["earliest"], idle["earliest"])
        self.assertEqual((running["id"], running["fingerprint"]), (idle["id"], idle["fingerprint"]))


class TestQueueRound(unittest.TestCase):
    def test_the_plan_reads_the_delete_time_of_the_round_the_real_queue_cleanup_runs(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        root, home = base / "council", base / "home"
        root.mkdir(mode=0o700)
        kept = home / ".local" / "state" / "agents-council"
        kept.mkdir(parents=True, mode=0o700)
        now = time.time()
        state = {"round": "12:00", "start": now - 100, "beat": now, "phase": "need", "deadline": now + 500, "window": 900.0}
        (kept / "queue-cleanup.json").write_text(json.dumps(state), encoding="utf-8")
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(root), "HOME": str(home), "AGENTS_COUNCIL_CONFIG": str(base / "config.json")}):
            os.environ.pop("XDG_STATE_HOME", None)
            [running] = master.queue_items(now)
            (kept / "queue-cleanup.json").write_text(json.dumps({**state, "beat": now - 3600}), encoding="utf-8")
            [stalled] = master.queue_items(now)
        self.assertEqual(running["earliest"], now + 1400)
        self.assertGreaterEqual(stalled["earliest"], now + 1800)
        self.assertLess(stalled["earliest"], now + 1860)


if __name__ == "__main__":
    unittest.main()
