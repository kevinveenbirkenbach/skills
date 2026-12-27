from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

from kvb_org_queue import support as fixtures

NOW, HOUR = fixtures.NOW, fixtures.HOUR
RANKS = {f"work/{name}": index for index, name in enumerate("abcdefghijkl")}


def jump(ts: float, at: int = 0) -> dict:
    return {"jump": {"ts": ts, "at": at}}


def barrier(*ahead: str) -> dict:
    return {"barrier": {"ts": NOW - 10, "ahead": list(ahead)}}


class TestOperatorControls(fixtures.Passes, unittest.TestCase):
    def crowded(self, **fields: object) -> tuple[list[dict], dict]:
        entries = [
            fixtures.job(1, status="active"), fixtures.job(5, task="work/c", **fields),
            fixtures.job(6, task="work/a"), fixtures.job(8, task="work/b", hotfix="fix-1"), fixtures.job(9, task="work/b", enqueued=NOW - 3 * HOUR),
        ]
        shares = {"j1": {"ram": 60, "cpu": 0}, "j5": {"ram": 30, "cpu": 0}, "j6": {"ram": 1, "cpu": 0}, "j8": {"ram": 1, "cpu": 0}, "j9": {"ram": 1, "cpu": 0}}
        return entries, shares

    def test_negative_control_the_starving_stream_overtakes_a_normal_job(self):
        entries, shares = self.crowded()
        verdicts = self.decide(entries, footprints=shares)
        self.assertTrue(verdicts["j5"].startswith("would reach"), verdicts)
        self.assertEqual({key: verdicts[key] for key in ("j6", "j8", "j9")}, {"j6": None, "j8": None, "j9": None})

    def test_a_barrier_holds_every_entry_behind_it_through_backfill_rank_and_hotfix(self):
        entries, shares = self.crowded(**barrier())
        verdicts = self.decide(entries, footprints=shares)
        self.assertEqual(next(iter(verdicts)), "j5")
        self.assertEqual(verdicts["j5"], "would reach 90 % RAM > 75 %")
        self.assertEqual({key: verdicts[key] for key in ("j6", "j8", "j9")}, dict.fromkeys(("j6", "j8", "j9"), "held by barrier j5"))

    def test_the_entries_that_stood_before_the_barrier_still_start(self):
        entries, shares = self.crowded(**barrier("j6"))
        verdicts = self.decide(entries, footprints=shares)
        self.assertEqual(list(verdicts)[:2], ["j6", "j5"])
        self.assertIsNone(verdicts["j6"])
        self.assertEqual(verdicts["j9"], "held by barrier j5")

    def test_the_barrier_holds_until_its_job_really_started_then_the_rest_runs(self):
        entries, shares = self.crowded(**barrier())
        idle = [e for e in entries if e["id"] != "j1"]
        verdicts = self.decide(idle, footprints=shares)
        self.assertIsNone(verdicts["j5"])
        self.assertEqual(verdicts["j6"], "held by barrier j5")
        started = [{**e, "status": "active"} if e["id"] == "j5" else e for e in idle]
        started[0] = {k: v for k, v in started[0].items() if k != "barrier"}
        self.assertEqual(self.decide(started, footprints=shares), {"j8": None, "j6": None, "j9": None})

    def test_jump_puts_the_job_first_and_it_still_shows_its_band_reason(self):
        entries, shares = self.crowded(**jump(NOW))
        verdicts = self.decide(entries, footprints=shares)
        self.assertEqual(next(iter(verdicts)), "j5")
        self.assertEqual(verdicts["j5"], "would reach 90 % RAM > 75 %")
        self.assertIsNone(verdicts["j6"])

    def test_negative_control_without_a_jump_the_job_waits_behind_the_hotfix_and_the_ranked_ones(self):
        entries, shares = self.crowded()
        self.assertNotEqual(next(iter(self.decide(entries, footprints=shares))), "j5")

    def test_one_jump_keeps_the_order_of_its_ids_and_a_newer_jump_goes_first(self):
        entries = [fixtures.job(1), fixtures.job(2, **jump(NOW - 5, 1)), fixtures.job(3, **jump(NOW - 5, 0)), fixtures.job(4, **jump(NOW - 1))]
        self.assertEqual(list(self.decide(entries)), ["j4", "j3", "j2", "j1"])

    def test_start_now_passes_the_band_target_and_its_line_and_comes_first(self):
        band = {"low": {"ram": 75, "cpu": 100}, "high": {"ram": 75, "cpu": 100}, "target": {"ram": 50, "cpu": 50}}
        entries = [fixtures.job(1, status="active"), fixtures.job(2, task="work/c", workdir="/w1"), fixtures.job(3, task="work/b")]
        shares = {"j1": {"ram": 40, "cpu": 40}, "j2": {"ram": 20, "cpu": 20}, "j3": {"ram": 1, "cpu": 1}}
        held = self.decide(entries, footprints=shares, band=band)
        self.assertEqual(held["j2"], "waits in line behind j1")
        entries[1]["override"] = {"ts": NOW - 5, "at": 0}
        verdicts = self.decide(entries, footprints=shares, band=band)
        self.assertEqual(next(iter(verdicts)), "j2")
        self.assertIsNone(verdicts["j2"])

    def test_start_now_passes_the_cpu_band_upper_too_and_never_a_hard_guard(self):
        entries = [fixtures.job(1, status="active"), fixtures.job(2, task="work/c", override={"ts": NOW - 5, "at": 0})]
        hot = {"j1": {"ram": 1, "cpu": 100}, "j2": {"ram": 1, "cpu": 5}}
        self.assertIsNone(self.decide(entries, footprints=hot)["j2"])
        for rules, reason in (({"memory": "stop"}, "override held by memory stage stop"), ({"stage": "stop"}, "override held by disk stage stop"),
                              ({"loaded": {"j2": "CPU 95 % busy reaches the limit 90 %"}}, "override held by the live guard load_limits: CPU 95 % busy reaches the limit 90 %")):
            with self.subTest(reason=reason):
                self.assertEqual(self.decide(entries, footprints=hot, **rules)["j2"], reason)

    def test_a_held_start_now_still_leads_the_order(self):
        entries = [fixtures.job(1), fixtures.job(2, task="work/c", override={"ts": NOW - 5, "at": 0})]
        verdicts = self.decide(entries, memory="stop")
        self.assertEqual(list(verdicts), ["j2", "j1"])

    def test_the_time_waited_never_moves_a_job_ahead_of_a_higher_rank(self):
        waited = fixtures.job(3, task="work/l", enqueued=NOW - 30 * HOUR)
        pinned = fixtures.job(1, task="work/a")
        hotfix = fixtures.job(4, task="work/a", hotfix="fix-1")
        held = fixtures.job(5, task="work/k", **barrier())
        self.assertEqual(list(self.decide([pinned, waited], ranks=RANKS)), ["j1", "j3"])
        self.assertEqual(list(self.decide([pinned, waited, hotfix, held], ranks=RANKS)), ["j5", "j4", "j1", "j3"])


class TestControlCommands(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue
    wait_for = fixtures.Commands.wait_for

    def waiting(self, count: int) -> None:
        me = os.getpid()
        queue = fixtures._load(fixtures.QUEUE)
        mine = queue.identity(me)
        self.write_store([{**fixtures.stored(n, "waiting", (me, mine), (None, None)), "polled": time.time(), "code": queue.CODE} for n in range(1, count + 1)])

    def test_every_verb_takes_several_ids_and_keeps_their_order(self):
        self.waiting(3)
        self.assertEqual(self.run_queue("jump", "test-3", "test-1").returncode, 0)
        rows = json.loads(self.run_queue("list", "--json").stdout)
        self.assertEqual([r["id"] for r in rows], ["test-3", "test-1", "test-2"])
        self.assertEqual([r["jump"] for r in rows], [True, True, False])
        self.assertEqual(self.run_queue("override", "test-2", "test-1").returncode, 0)
        marks = {e["id"]: e.get("override", {}).get("at") for e in self.entries()}
        self.assertEqual(marks, {"test-1": 1, "test-2": 0, "test-3": None})
        self.assertEqual(self.run_queue("barrier", "test-1", "test-2").returncode, 0)
        self.assertEqual({e["id"]: "barrier" in e for e in self.entries()}, {"test-1": True, "test-2": True, "test-3": False})
        self.assertEqual(self.run_queue("barrier", "test-1", "--lift").returncode, 0)
        self.assertEqual({e["id"]: "barrier" in e for e in self.entries()}, {"test-1": False, "test-2": True, "test-3": False})

    def test_an_unknown_or_repeated_id_exits_2_and_changes_nothing(self):
        self.waiting(2)
        before = (self.root / "queue.json").read_bytes()
        for argv in (["jump", "test-1", "test-9"], ["override", "test-1", "test-1"], ["barrier", "test-9"], ["barrier", "test-2", "test-2", "--lift"]):
            with self.subTest(argv=argv):
                done = self.run_queue(*argv)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertEqual((self.root / "queue.json").read_bytes(), before)

    def test_list_marks_the_barrier_row_and_the_rows_behind_it(self):
        self.waiting(2)
        self.assertEqual(self.run_queue("barrier", "test-1").returncode, 0)
        rows = {r["id"]: r for r in json.loads(self.run_queue("list", "--json").stdout)}
        self.assertTrue(rows["test-1"]["barrier"])
        self.assertEqual(rows["test-2"]["reason"], "held by barrier test-1")

    def hold(self, kind: str, cwd: str, stamp: str) -> tuple[subprocess.Popen, Path]:
        err = self.base / f"{stamp}.err"
        os.makedirs(cwd, exist_ok=True)
        code = f"import time; open({str(self.base / stamp)!r}, 'w').write(repr(time.time()))"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen([sys.executable, str(fixtures.QUEUE), "hold", "--kind", kind, "--task", "work/a", "--session", "s1", "--",
                                     sys.executable, "-c", code], cwd=cwd, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle)
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        return hold, err

    def test_two_real_holds_a_barrier_keeps_the_second_waiting_until_the_first_starts(self):
        self.cfg["slot_limits"]["deploy"] = 0
        self.write_config()
        first, first_err = self.hold("deploy", str(self.base / "one"), "first")
        self.wait_for(lambda: "waits at position 1" in first_err.read_text(encoding="utf-8"))
        done = self.run_queue("barrier", "deploy-1")
        self.assertEqual(done.returncode, 0, done.stderr)
        second, second_err = self.hold("test", str(self.base / "two"), "second")
        self.wait_for(lambda: "held by barrier deploy-1" in second_err.read_text(encoding="utf-8"))
        self.assertFalse((self.base / "second").exists())
        self.cfg["slot_limits"]["deploy"] = 1
        self.write_config()
        self.assertEqual(first.wait(timeout=90), 0)
        self.assertEqual(second.wait(timeout=90), 0)
        self.assertLessEqual(float((self.base / "first").read_text()), float((self.base / "second").read_text()))


if __name__ == "__main__":
    sys.exit(unittest.main())
