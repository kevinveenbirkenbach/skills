from __future__ import annotations

import json
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import TestCase, main, mock

from queue_support import NO_DEFECT, Polls, RealHolds

from kvb_org_queue import support as fixtures

GB = 1024**3
OPEN, REST = 600, 120
NOW = fixtures.NOW - fixtures.NOW % (OPEN + REST)
SHORT, LONG = "w: ruff check", "w: make deploy"
PROGRAMS = fixtures.REPO_ROOT / "tests" / "fixtures"
SHARE = {"ram": 2.0, "cpu": 5.0}
HIGH = {"ram": 90, "cpu": 90}
BAND = {"low": {"ram": 70, "cpu": 70}, "high": HIGH}
SLOTS = {"test": 9, "deploy": 9}


def run_row(seq: int, seconds: float, **fields: object) -> dict:
    """Returns:
        The history row of a successful run of SHORT that ended seq seconds
        after NOW - 1000, on half a core and 100 MB of its own tree.
    """
    end = NOW - 1000 + seq
    return fixtures.history_row(seq, **{"signature": SHORT, "command_id": SHORT, "start": end - seconds, "end": end, "minutes": round(seconds / 60, 2), "tree_rss_max": 100 << 20,
                                        "tree_cpu_s": seconds / 2, "tree_ram": 0.6, "tree_cpu": 2.5, **fields})


def without(row: dict, *keys: str) -> dict:
    return {key: value for key, value in row.items() if key not in keys}


class Lanes(fixtures.Passes):
    def lane(self, *small: str, **fields: object) -> object:
        return self.queue.shortlane.Lane(**{"small": frozenset(small), "share": SHARE, "high": HIGH, "running": 0, "rests": False, "ahead": None,
                                            "taken": {}, **fields})

    def verdicts(self, entries: list[dict], *small: str, lane: dict | None = None, **overrides: object) -> dict:
        """Args:
            entries: the queue's entries.
            small: the ids whose command is short.
            lane: Lane fields to change.
            overrides: Pass fields to change.

        Returns:
            evaluate()'s verdicts on a host whose load lies above the low
            edge of the band, so nothing starts the usual way.
        """
        fields = {"now": NOW, "band": BAND, "slot_limits": SLOTS, "load": {"ram": 40, "cpu": 75}, **overrides}
        return self.decide(entries, lane=self.lane(*small, **(lane or {})), **fields)


class TestProof(fixtures.Passes, TestCase):
    def proven(self, *rows: dict) -> bool:
        return self.queue.shortlane.proven(list(rows))

    def test_three_runs_below_a_minute_one_core_and_one_gigabyte_prove_a_short_command(self):
        self.assertTrue(self.proven(*(run_row(n, 20) for n in range(3))))
        self.assertTrue(self.proven(*(run_row(n, 59.9, tree_cpu_s=59.9, tree_rss_max=GB) for n in range(3))))

    def test_one_run_too_long_too_wide_or_too_large_among_the_newest_three_proves_nothing(self):
        for name, fields in {
            "a minute": {"seconds": 60}, "two cores": {"seconds": 20, "tree_cpu_s": 40.0}, "memory": {"seconds": 20, "tree_rss_max": GB + 1},
            "stood still": {"seconds": 20, self.queue.history.HUNG: {"still_min": 1}}, "hit its cap": {"seconds": 20, self.queue.memcap.CAPPED: {"max_gb": 1, "rss": 1}},
            "failed late": {"seconds": 600, "exit": 1}, "a clock set back while it ran": {"seconds": -1800},
        }.items():
            for place in range(3):
                with self.subTest(run=name, place=place):
                    runs = [run_row(n, 20) for n in range(3)]
                    runs[place] = run_row(place, **fields)
                    self.assertFalse(self.proven(*runs))

    def test_two_runs_and_runs_nobody_measured_prove_nothing(self):
        self.assertFalse(self.proven(run_row(0, 20), run_row(1, 20)))
        for keys in (("tree_rss_max", "tree_cpu_s", "tree_ram", "tree_cpu"), ("tree_ram", "tree_cpu")):
            with self.subTest(missing=keys):
                self.assertFalse(self.proven(*(without(run_row(n, 20), *keys) for n in range(3))))

    def test_a_job_that_overran_gets_the_lane_back_after_three_new_short_runs(self):
        rows = [*(run_row(n, 20) for n in range(3)), run_row(3, 90)]
        after = [run_row(4 + n, 20) for n in range(3)]
        self.assertEqual([self.proven(*rows, *after[:n]) for n in range(4)], [False, False, False, True])

    def test_a_command_line_has_one_id_in_every_worktree_and_another_for_every_other_line_of_its_signature(self):
        def of(command: str, workdir: str, cwd: str) -> str:
            return self.queue.shortlane.command_id("w: python3 -c", command, cwd, workdir)
        self.assertEqual(of("cd /w/a && make -C /w/a/docs lint", "/w/a", "/w/a"), of("cd /w/b && make -C /w/b/docs lint", "/w/b", "/w/b"))
        lines = {of(line, "/w/a", cwd) for line, cwd in (("python3 -c 'print(1)'", "/w/a"), ("python3 -c 'print(2)'", "/w/a"), ("cat /w/a/x", "/w/a"), ("cat /w/ab/x", "/w/a"), ("cat ./b/x", "/w/a"), ("cat /w/a/x", "/w/a/docs"))}
        self.assertEqual(len(lines), 6)

    def test_a_quick_failure_neither_proves_nor_takes_the_lane(self):
        runs = [run_row(n, 20) for n in range(3)]
        failed = [run_row(3 + n, 1, exit=1) for n in range(4)]
        self.assertTrue(self.proven(*runs, *failed))
        self.assertFalse(self.proven(*runs[:2], *failed))


class TestLane(Lanes, TestCase):
    def setUp(self):
        self.running = fixtures.job(9, status="active", granted=NOW - 60, workdir="/r")
        self.long = fixtures.job(1, enqueued=NOW - 1800)
        self.small = [fixtures.job(n, task="work/c") for n in (2, 3, 4)]

    def test_a_short_job_passes_the_long_one_before_it_and_the_long_one_keeps_its_place(self):
        found = self.verdicts([self.running, self.long, self.small[0]], "j2")
        self.assertEqual(found, {"j1": "load 75 % CPU >= 70 % band", "j2": None})

    def test_negative_control_without_a_measured_command_the_same_job_waits_whatever_its_caller_claims(self):
        claimed = {**self.small[0], "minutes": 0.1, "cpus": 1, "seed_ram": 0.1, "cap_ram": 0.1, "small": True, "lane": 0, "need_gb": 0}
        self.assertEqual(self.verdicts([self.running, self.long, claimed])["j2"], "load 75 % CPU >= 70 % band")

    def test_a_third_short_job_waits_while_two_run_and_two_places_are_all(self):
        entries = [self.running, self.long, *self.small]
        waits = "load 85 % CPU >= 70 % band"
        self.assertEqual(self.verdicts(entries, "j2", "j3", "j4"), {"j1": "load 75 % CPU >= 70 % band", "j2": None, "j3": None, "j4": waits})
        self.assertEqual(self.verdicts(entries, "j2", "j3", "j4", lane={"running": 2})["j2"], "load 75 % CPU >= 70 % band")
        with mock.patch.object(self.queue.shortlane, "PLACES", 3):
            self.assertIsNone(self.verdicts(entries, "j2", "j3", "j4")["j4"])

    def test_no_short_job_starts_past_the_upper_edge_of_the_band_or_the_memory_target(self):
        entries = [self.running, self.long, self.small[0]]
        for load, starts in (({"ram": 40, "cpu": 85}, True), ({"ram": 40, "cpu": 85.1}, False), ({"ram": 88, "cpu": 20}, True), ({"ram": 88.1, "cpu": 20}, False)):
            with self.subTest(load=load):
                self.assertEqual(self.verdicts(entries, "j2", load=load)["j2"] is None, starts)
        aimed = {**BAND, "target": {"ram": 60, "cpu": 60}}
        self.assertIsNotNone(self.verdicts(entries, "j2", band=aimed, load={"ram": 58.1, "cpu": 75})["j2"])

    def test_every_limit_of_the_host_holds_a_short_job_too(self):
        entries = [self.running, self.long, self.small[0]]
        limits = {
            "memory stage": {"memory": "stop"}, "radio silence": {"silenced": True}, "disk stage": {"stage": "stop"}, "disk warning": {"stage": "warn"},
            "disk floor": {"free_gb": 10.5}, "live guard or swap": {"loaded": {"j2": "RAM 90 % used"}}, "slots": {"slot_limits": {"test": 0}},
            "heat": {"hot": (95.0, 1, 1), "step": self.queue.NONE}, "settle window": {"settle": (5, NOW - 2)},
        }
        for limit, fields in limits.items():
            with self.subTest(limit=limit):
                self.assertIsNotNone(self.verdicts(entries, "j2", **fields)["j2"])
        self.assertIsNone(self.verdicts(entries, "j2")["j2"])

    def test_nothing_short_passes_a_hotfix_a_barrier_a_pause_or_the_line_of_its_worktree(self):
        short = self.small[0]
        hotfix = {**self.long, "hotfix": "main-red"}
        self.assertEqual(self.verdicts([self.running, hotfix, short], "j2")["j2"], "waits behind hotfix j1")
        self.assertIsNotNone(self.verdicts([self.running, hotfix, short], "j2", light={"test"})["j2"])
        barrier = {**self.long, "barrier": {"by": "s1", "ahead": []}}
        self.assertEqual(self.verdicts([self.running, barrier, short], "j2")["j2"], "held by barrier j1")
        self.assertEqual(self.verdicts([self.running, self.long, short], "j2", paused=lambda _entry: "queue paused")["j2"], "queue paused")
        same = {**short, "workdir": self.long["workdir"]}
        self.assertEqual(self.verdicts([self.running, self.long, same], "j2")["j2"], "waits in line behind j1")
        beside = {**short, "workdir": self.running["workdir"]}
        self.assertEqual(self.verdicts([self.running, self.long, beside], "j2")["j2"], "waits in line behind j9")

    def test_strict_rank_and_an_exclusive_job_that_runs_keep_the_lane_shut(self):
        entries = [self.running, self.long, self.small[0]]
        self.assertIsNotNone(self.verdicts(entries, "j2", backfill=False)["j2"])
        gate = {**self.running, "kind": "gate"}
        self.assertEqual(self.verdicts([gate, self.long, self.small[0]], "j2", exclusive={"gate"})["j2"], "gate runs only beside nothing")

    def test_a_short_job_passes_an_exclusive_one_that_still_waits_for_a_long_run(self):
        gate = {**self.long, "kind": "gate"}
        rules = {"exclusive": {"gate"}, "load": {"ram": 20, "cpu": 20}, "drain": "j1", "slot_limits": {**SLOTS, "gate": 1}}
        entries = [self.running, gate, self.small[0]]
        self.assertIsNone(self.verdicts(entries, "j2", **rules)["j2"])
        self.assertEqual(self.verdicts(entries, **rules)["j2"], "drained for j1")

    def test_the_lane_rests_while_a_longer_job_waits_and_only_then(self):
        rest = {"rests": True}
        self.assertIsNotNone(self.verdicts([self.running, self.long, self.small[0]], "j2", lane=rest)["j2"])
        self.assertIsNotNone(self.verdicts([self.running, {**self.long, "task": "work/z"}, self.small[0]], "j2", lane=rest)["j2"])
        self.assertIsNone(self.verdicts([self.running, self.small[0]], "j2", lane=rest)["j2"])
        self.assertIsNotNone(self.verdicts([self.running, self.small[0], self.long], "j2", lane={"ahead": "j1"})["j2"])

    def test_the_lane_rests_120_seconds_after_every_600_from_the_first_job_it_let_pass(self):
        resting = self.queue.shortlane.resting
        self.assertEqual([resting(NOW, NOW + s) for s in (0, OPEN - 1, OPEN, OPEN + REST - 1, OPEN + REST)], [False, False, True, True, False])
        self.assertFalse(resting(None, NOW + OPEN))


class TestCore(fixtures.Passes, TestCase):
    def test_a_short_job_takes_the_highest_free_core_beside_the_other_one_and_shares_one_when_all_are_held(self):
        core_of = self.queue.shortlane.core_of
        lane = [{"status": "active", "lane": 7}]
        self.assertEqual(core_of([], [0, 1, 6, 7], set()), 7)
        self.assertEqual(core_of([], [0, 1, 6, 7], {7}), 6)
        self.assertEqual(core_of(lane, [0, 1, 6, 7], set()), 6)
        self.assertEqual(core_of(lane, [0, 1, 6, 7], {0, 1, 6}), 6)
        self.assertEqual(core_of(lane, [7], {7}), 7)


class LanePolls(Polls, fixtures.Commands):
    def setUp(self):
        super().setUp()
        self.cfg["load_limits"] = {**self.cfg["load_limits"], "band_low": 5, "band_high": 100, "cpu_percent": 101, "mem_percent": 101}
        self.cfg["slot_limits"] = {"test": 9, "deploy": 9}
        self.write_config()
        self.start_polls()
        self.enterContext(mock.patch.object(self.queue.watch, "load", return_value=(30.0, 30.0)))
        self.enterContext(mock.patch.object(self.queue.watch, "core_busy", return_value={}))
        self.ran(3)

    def ran(self, count: int, *more: dict) -> None:
        shift = time.time() - NOW
        rows = [run_row(n, 20, kind="deploy", signature=SHORT) for n in range(count)] + list(more)
        self.write_history(self.history_file, [{**row, "start": row["start"] + shift, "end": row["end"] + shift} for row in rows])
        self.queue.forget()

    def short(self, seq: int, status: str, **fields: object) -> dict:
        return self.stored(seq, status, **{"aliases": [SHORT], "command_id": SHORT, "cmd": "ruff check", **fields})

    def long(self, seq: int, status: str, **fields: object) -> dict:
        return self.stored(seq, status, **{"aliases": [LONG], "cmd": "make deploy", "granted": None if status == "waiting" else time.time() - 3600, **fields})


class TestGrant(LanePolls, TestCase):
    def test_a_poll_starts_the_short_job_on_one_core_it_holds_for_nobody_and_leaves_the_stall_and_the_settle_window(self):
        before = {"grant": time.time() - 900, "since": time.time() - 900, "seen": time.time(), "fired": ["post"]}
        self.keep({"seq": 3, "granted_at": before["grant"], "stall": before, "entries": [self.long(1, "active", cores=[0]), self.long(2, "waiting"), self.short(3, "waiting")]})
        code, concurrent, overridden, booked, cores = self.queue.wait(self.queue.config(), "deploy-3", self.queue.Listening([], -1))
        self.assertEqual((code, concurrent, overridden, booked, len(cores)), (None, 1, False, None, 1))
        data = self.store()
        found = {e["id"]: e for e in data["entries"]}["deploy-3"]
        self.assertEqual((found["status"], found["lane"], found["cores"], found["reason"]), ("active", cores[0], [], "short lane"))
        self.assertEqual(found["footprint"], {"ram": 100 * GB / (16_000_000 * 1024), "cpu": 100 / len(self.queue.watch.core_times())})
        self.assertEqual((data["granted_at"], data["stall"]["fired"]), (before["grant"], ["post"]))
        self.assertIn("short lane: its last 3 runs stayed below 60 s, one core and 1 GB; place 1 of 2", found["trace"])

    def test_a_job_in_the_lane_neither_repeats_nor_delays_the_alarm_of_the_job_it_passed(self):
        since = time.time() - 1900
        held = [self.long(1, "active", granted=since, enqueued=since, cores=[0]), self.long(2, "waiting", enqueued=since)]
        started = {"granted": time.time() - 30, "lane": 3, "cores": []}
        for name, passing in (("runs in the lane", [self.short(3, "active", **started)]), ("runs there as a hotfix", [self.short(3, "active", hotfix="fix", **started)]), ("starts there next", [self.short(3, "waiting")])):
            both = [*held, *passing]
            for order, turns in (("from the start", [both] * 3), ("later", [held, both, held, both, held])):
                with self.subTest(short_job=name, comes=order):
                    self.sent.clear()
                    self.keep({"seq": 3, "granted_at": since, "entries": held})
                    for entries in turns:
                        self.keep({**self.store(), "entries": entries})
                        self.polled("deploy-2", 1)
                    self.assertEqual([step for sends, _ in self.sent for step, _ in sends], ["escalated post"])

    def test_a_job_the_operator_books_more_for_than_the_lane_waits_its_turn(self):
        for field, value, starts in (("cpu", 60, False), ("ram", 60, False), ("cores_min", 4, False), ("cpu", 0.5, True), ("cores_min", 1, True), ("disk", 0, True)):
            with self.subTest(field=field, value=value):
                record = {"scope": "deploy", "field": field, "value": value, "repository": None, "job": "deploy-3", "expires": None}
                self.keep({"seq": 3, "overrides": [record], "entries": [self.long(1, "active"), self.long(2, "waiting"), self.short(3, "waiting")]})
                self.assertEqual(self.polled("deploy-3", 1) is None, starts)

    def test_two_runs_or_a_newer_long_one_leave_it_waiting(self):
        later = [run_row(1000 + 86400 + n, 20, kind="deploy") for n in range(3)]
        for name, count, more in (("two runs", 2, ()), ("overran", 3, (run_row(9, 300, kind="deploy"),)), ("overran just as the pass began", 3, (run_row(1010, 300, kind="deploy"),)), ("overran after runs a wrong clock dates ahead", 0, (*later, run_row(9, 300, kind="deploy")))):
            with self.subTest(name):
                self.ran(count, *more)
                self.write_store([self.long(1, "active"), self.long(2, "waiting"), self.short(3, "waiting")])
                self.assertEqual(self.polled("deploy-3", 1), 143)

    def test_negative_control_another_command_line_of_the_same_signature_and_an_entry_of_older_code_wait(self):
        for name, fields in (("other arguments", {"command_id": "ruff check --watch"}), ("no id", {"command_id": None}), ("proven", {})):
            with self.subTest(name):
                self.write_store([self.long(1, "active"), self.long(2, "waiting"), without(self.short(3, "waiting", **fields), *(["command_id"] if name == "no id" else []))])
                self.assertEqual(self.polled("deploy-3", 1), None if name == "proven" else 143)

    def test_a_job_the_lane_takes_keeps_no_core_of_its_kind_from_the_next_job(self):
        self.cfg["slot_limits"]["quality-high"] = 9
        self.cfg["load_limits"]["band_low"] = 90
        self.write_config()
        self.ran(0, *(run_row(n, 20, kind="quality-high") for n in range(3)), *(run_row(3 + n, 600, kind="deploy", signature=LONG, command_id=LONG) for n in range(3)))
        self.enterContext(mock.patch.object(self.queue.cores, "online", return_value=list(range(20))))
        self.keep({"seq": 3, "entries": [self.long(1, "active", cores=list(range(5))), {**self.short(2, "waiting", cpus=20), "id": "gate-2", "kind": "quality-high"},
                                         self.long(3, "waiting", reason="needs 1 free cores, 0 of the 17 budget cores are free")]})
        self.assertIsNone(self.polled("deploy-3", 1))
        self.keep({**self.store(), "granted_at": time.time() - 60})
        self.assertIsNone(self.polled("gate-2", 1))
        started = {entry["id"]: entry for entry in self.store()["entries"]}
        self.assertEqual((len(started["deploy-3"]["cores"]), started["gate-2"]["reason"]), (4, "short lane"))

    def gates(self) -> None:
        self.cfg["slot_limits"]["quality-high"] = 9
        self.write_config()
        self.ran(0, *(run_row(n, 20, kind="quality-high") for n in range(3)))
        self.enterContext(mock.patch.object(self.queue.cores, "online", return_value=list(range(20))))

    def gate(self, entry: dict, **fields: object) -> dict:
        return {**entry, "id": f"gate-{entry['seq']}", "kind": "quality-high", **fields}

    def test_a_short_job_gets_the_turn_from_another_hold_although_its_kind_lacks_cores(self):
        self.gates()
        waiting = [self.gate(self.short(n, "waiting", workdir=f"/w{n}"), cpus=20) for n in (3, 4)]
        self.keep({"seq": 4, "entries": [self.gate(self.long(1, "active"), cores=list(range(12))), self.long(2, "waiting", workdir="/w2"), *waiting]})
        self.assertEqual(self.polled("deploy-2", 1), 143)
        self.assertEqual(self.store()["evaluated"]["turn"], "gate-3")
        self.assertIsNone(self.polled("gate-3", 1))
        self.assertEqual(self.store()["evaluated"]["turn"], "gate-4")

    def test_a_job_that_only_lacks_cores_does_not_mute_the_alarm_of_the_queue(self):
        self.gates()
        self.cfg["load_limits"]["band_low"] = 90
        self.write_config()
        self.ran(0, *(run_row(n, 600, kind="quality-high", signature=LONG, command_id=LONG) for n in range(3)))
        since = time.time() - 1900
        ran = self.gate(self.long(1, "active", workdir="/w1", granted=since, enqueued=since), cores=list(range(12)))
        self.keep({"seq": 3, "granted_at": since, "entries": [ran, self.long(2, "waiting", workdir="/w1", enqueued=since),
                                                             self.gate(self.long(3, "waiting", workdir="/w3", enqueued=since))]})
        self.assertEqual(self.polled("deploy-2", 2), 143)
        self.assertIn("free cores", self.store()["entries"][2]["reason"])
        self.assertEqual([step for sends, _ in self.sent for step, _ in sends], ["escalated post"])

    def test_a_longer_job_that_can_start_right_now_is_not_overtaken_while_the_lane_is_empty(self):
        self.cfg["load_limits"]["band_low"] = 31
        self.write_config()
        for name, polled, starts in (("polls", time.time(), False), ("polls no more", time.time() - 600, True)):
            with self.subTest(name):
                self.write_store([self.long(2, "waiting", polled=polled, need_gb=0), self.short(3, "waiting")])
                self.assertEqual(self.polled("deploy-3", 1) is None, starts)

    def test_a_command_that_overruns_right_now_loses_the_lane_before_its_row_says_so(self):
        for ran, starts in ((70, True), (90, False)):
            with self.subTest(seconds=ran):
                self.write_store([self.long(4, "active"), self.short(1, "active", granted=time.time() - ran, lane=0, cores=[]), self.long(2, "waiting"), self.short(3, "waiting")])
                self.assertEqual(self.polled("deploy-3", 1) is None, starts)

    def test_the_lane_closes_for_a_longer_job_only_the_short_runs_keep_waiting(self):
        self.cfg["slot_limits"] = {"deploy": 1, "test": 9}
        self.write_config()
        self.ran(0, *(run_row(n, 20, kind="test") for n in range(3)))
        held = self.short(1, "active", granted=time.time(), lane=0, cores=[])
        other = {**self.short(3, "waiting"), "id": "test-3", "kind": "test"}
        self.write_store([held, self.long(2, "waiting"), other])
        self.assertEqual(self.polled("test-3", 1), 143)
        self.write_store([{key: value for key, value in held.items() if key != "lane"}, self.long(2, "waiting"), other])
        self.assertIsNone(self.polled("test-3", 1))

    def test_the_clock_of_the_rest_starts_with_the_first_job_passed_and_stops_once_no_longer_job_waits(self):
        long = [self.long(1, "active"), self.long(2, "waiting")]
        self.write_store([*long, self.short(3, "waiting")])
        self.assertIsNone(self.polled("deploy-3", 1))
        since = self.store()["lane_since"]
        self.assertLess(time.time() - since, 60)
        for ago, starts in ((OPEN - 30, True), (OPEN + 30, False), (OPEN + REST + 30, True)):
            with self.subTest(ago=ago):
                self.keep({"seq": 3, "lane_since": time.time() - ago, "entries": [*long, self.short(3, "waiting")]})
                self.assertEqual(self.polled("deploy-3", 1) is None, starts)
        self.keep({"seq": 3, "lane_since": time.time() - OPEN - 30, "entries": [long[0], self.short(3, "waiting")]})
        self.assertIsNone(self.polled("deploy-3", 1))
        self.assertNotIn("lane_since", self.store())

    def test_what_a_lane_run_took_teaches_no_margin(self):
        entry = {**self.short(1, "active"), "lane": 0}
        row = self.queue.finished(entry, SHORT, None, False, None)
        self.assertEqual((row["lane"], "predicted" in row), (True, False))
        self.assertNotIn("lane", self.queue.finished(self.short(1, "active"), SHORT, None, False, None))


class TestMeasuredShortRuns(fixtures.Passes, TestCase):
    def measured(self, **load: float) -> dict:
        """Args:
            load: the arguments of tree_load.py by name.

        Returns:
            tree_usage() of its run, which hold supervised from its start to
            its end, below one poll.
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        samples = [{"free_gb": 50.0, "mem": 20.0, "cpu": 10.0}]
        started = time.monotonic()
        child = subprocess.Popen([sys.executable, "-I", str(PROGRAMS / "tree_load.py"), *(f"--{name}={amount}" for name, amount in load.items())], start_new_session=True)
        with fixtures.everywhere(self.queue, "measure", return_value=samples[0]):
            self.assertEqual(self.queue.supervise({}, child, samples, ("j1", [0], Path(tmp.name), None)), (0, None))
        return self.queue.tree_usage(samples, time.monotonic() - started, self.queue.host_ram(), 1)

    def test_a_run_shorter_than_one_poll_leaves_its_memory_and_its_processor_time(self):
        usage = self.measured(sleep=0, mib=64, held=0.3, cpu=0.6, rest=0)
        self.assertGreater(usage["tree_rss_max"], 64 << 20)
        self.assertGreater(usage["tree_cpu_s"], 0.55)
        self.assertLess(usage["tree_cpu_s"], 5)
        self.assertLessEqual({"tree_ram", "tree_cpu"}, usage.keys())

    def test_negative_control_without_the_early_readings_nothing_is_known_about_it(self):
        with fixtures.everywhere(self.queue, "EARLY_SECONDS", ()):
            self.assertEqual(self.measured(sleep=0, mib=0, held=0, cpu=0, rest=0.5), {})

    def test_a_peak_between_two_readings_reaches_the_row_and_the_run_proves_nothing(self):
        with fixtures.everywhere(self.queue, "EARLY_SECONDS", (0.4,)):
            usage = self.measured(sleep=0.45, mib=1100, held=0, cpu=0, rest=0.1)
        self.assertGreater(usage["tree_rss_max"], GB)
        self.assertFalse(self.queue.shortlane.proves(run_row(0, 1, **usage)))


class TestRealQueue(RealHolds, TestCase):
    write_config = fixtures.Commands.write_config
    write_history = fixtures.Commands.write_history
    entries = fixtures.Commands.entries

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.queue = fixtures._load(fixtures.QUEUE)
        self.cfg["slot_limits"] = {"test": 9, "deploy": 1}
        self.cfg["exclusive_kinds"] = ["deploy"]
        self.cfg["budget_percent"] = {"ram": 10, "cpu": 10}
        self.write_config()

    def proofs(self, command: list[str], places: list[Path]) -> list[dict]:
        """Returns:
            Three short runs of command in each place, the last seconds ago.
        """
        now, line = time.time(), shlex.join(command)
        return [run_row(10 * at + n, 20, signature=f"{place.name}: held_until.py", command_id=self.queue.shortlane.command_id(f"{place.name}: held_until.py", line, str(place), str(place)), start=now - 60 * n - 25, end=now - 60 * n - 5)
                for at, place in enumerate(places) for n in range(3)]

    def states(self) -> list[str]:
        return [entry["status"] for entry in self.entries()]

    def settled(self) -> bool:
        entries = self.entries()
        return len(entries) == 5 and sum("lane" in entry for entry in entries) == 2 and all(entry.get("polled") for entry in entries)

    def test_one_long_job_waits_and_two_of_three_short_ones_pass_it(self):
        done = self.base / "done"
        command = [sys.executable, str(PROGRAMS / "held_until.py"), str(done)]
        places = [self.base / f"w{n}" for n in range(5)]
        rows = self.proofs(command, places[2:])
        self.write_history(self.root / "queue-history.jsonl", rows)
        for place in places:
            place.mkdir()
        self.real_hold("running", NO_DEFECT, "test", "sleep", "300", cwd=places[0])
        self.wait_for(lambda: self.states() == ["active"])
        self.real_hold("long", NO_DEFECT, "deploy", "sleep", "300", cwd=places[1])
        self.wait_for(lambda: len(self.entries()) == 2 and self.entries()[1].get("polled"))
        for n, place in enumerate(places[2:]):
            self.real_hold(f"short-{n}", NO_DEFECT, "test", *command, cwd=place)
        self.wait_for(self.settled)
        self.assertEqual(self.states()[:2], ["active", "waiting"])
        self.assertEqual(sorted(self.states()[2:]), ["active", "active", "waiting"])
        done.touch()
        self.wait_for(lambda: len(self.entries()) == 2)
        self.assertEqual([e["id"] for e in self.entries()], ["test-1", "deploy-2"])
        kept = [json.loads(line) for line in (self.root / "queue-history.jsonl").read_text(encoding="utf-8").splitlines()][len(rows):]
        self.assertEqual([(row["exit"], row.get("lane")) for row in kept], [(0, True)] * 3)


if __name__ == "__main__":
    main()
