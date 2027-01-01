from __future__ import annotations

import json
import os
import signal
import time
import unittest

from kvb_org_queue.support import (
    QUEUE,
    Commands,
    _load,
    everywhere,
    history_row,
    job,
    stored,
)


class TestControls(Commands, unittest.TestCase):
    def test_cancel_removes_only_the_callers_waiting_entry(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.write_store([stored(1, "waiting", (me, mine), (None, None)), stored(2, "active", (me, mine), (me, mine))])
        self.assertEqual(self.run_queue("cancel", "test-1", "--session", "s2").returncode, 2)
        self.assertEqual(self.run_queue("cancel", "test-2", "--session", "s1").returncode, 2)
        result = self.run_queue("cancel", "test-1", "--session", "s1")
        self.assertEqual((result.returncode, result.stdout), (0, "cancelled test-1\n"))
        self.assertEqual([e["id"] for e in self.entries()], ["test-2"])

    def test_operator_cancel_removes_a_waiting_job_of_any_session_and_calls_its_agent_with_the_reason(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.write_store([{**stored(1, "waiting", (me, mine), (None, None)), "session": "s9", "name": "Stage", "cmd": "make test"}, stored(2, "active", (me, mine), (me, mine))])
        before = (self.root / "queue.json").read_bytes()
        for args in (("--operator",), ("--operator", "--reason", "  \n "), ("--reason", "x")):
            with self.subTest(args=args):
                self.assertEqual(self.run_queue("cancel", "test-1", *args).returncode, 2)
        running = self.run_queue("cancel", "test-2", "--operator", "--reason", "too slow")
        self.assertEqual(running.returncode, 2)
        self.assertIn("never cut short", running.stderr)
        self.assertEqual((self.root / "queue.json").read_bytes(), before)
        self.assertFalse((self.root / "news.jsonl").exists())
        result = self.run_queue("cancel", "test-1", "--operator", "--reason", "frees the slot\nfor a hotfix")
        self.assertEqual((result.returncode, result.stdout), (0, "cancelled test-1\n"), result.stderr)
        self.assertEqual([e["id"] for e in self.entries()], ["test-2"])
        [row] = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((row["class"], row["to"], row["from"], row["text"]), ("call", ["Stage"], "Operator", "Operator cancelled queue job test-1 (make test): frees the slot for a hotfix"))

    def test_move_pins_a_waiting_job_before_another_of_its_band_and_refuses_every_other_move(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.cfg["slot_limits"]["test"] = 0
        self.write_config()
        self.write_store([
            {**stored(1, "waiting", (me, mine), (None, None)), "code": queue.CODE},
            {**stored(2, "waiting", (me, mine), (None, None)), "code": queue.CODE},
            {**stored(3, "waiting", (me, mine), (None, None)), "code": queue.CODE},
            {**stored(4, "waiting", (me, mine), (None, None)), "code": queue.CODE, "hotfix": "fix-1", "task": "hotfix/fix-1"},
            {**stored(5, "active", (me, mine), (me, mine)), "code": queue.CODE},
        ])
        before = (self.root / "queue.json").read_bytes()
        for args in (("test-3", "--before", "test-4"), ("test-4", "--before", "test-1"), ("test-3", "--before", "test-3"), ("test-3", "--before", "test-5"),
                     ("test-9", "--before", "test-1")):
            with self.subTest(args=args):
                self.assertEqual(self.run_queue("move", *args).returncode, 2)
        self.assertEqual((self.root / "queue.json").read_bytes(), before)
        moved = self.run_queue("move", "test-3", "--before", "test-1")
        self.assertEqual(moved.returncode, 0, moved.stderr)
        listing = self.run_queue("list", "--json")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        rows = json.loads(listing.stdout)
        self.assertEqual([(row["position"], row["id"], row["moved"]) for row in rows], [
            (None, "test-5", None), (1, "test-4", None), (2, "test-3", "test-1"), (3, "test-1", None), (4, "test-2", None),
        ])
        self.assertIn("moved before test-1", next(row for row in rows if row["id"] == "test-3")["trace"])
        self.assertEqual(moved.stdout, "moved test-3 before test-1: until test-3 starts it stays ahead of test-1 and of the 1 behind it now\n")

    def waiting_rows(self) -> list[dict]:
        return [row for row in json.loads(self.run_queue("list", "--json").stdout) if row["position"] is not None]

    def test_a_moved_job_stays_ahead_after_the_job_it_was_moved_before_started_or_left(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.cfg["slot_limits"]["test"] = 0
        self.write_config()
        waiting = [{**stored(n, "waiting", (me, mine), (None, None)), "code": queue.CODE} for n in range(1, 6)]
        self.write_store(waiting)
        self.assertEqual(self.run_queue("move", "test-5", "--before", "test-2").returncode, 0)
        pinned = next(entry["moved"] for entry in self.entries() if entry["id"] == "test-5")
        self.assertEqual((pinned["before"], pinned["behind"]), ("test-2", ["test-3", "test-4"]))
        moved, later = {**waiting[4], "moved": pinned}, {**stored(6, "waiting", (me, mine), (None, None)), "code": queue.CODE}
        started = {**stored(2, "active", (me, mine), (me, mine)), "code": queue.CODE}
        for name, entries, wanted, before in (
            ("started", [waiting[0], started, waiting[2], waiting[3], moved, later], ["test-1", "test-5", "test-3", "test-4", "test-6"], "test-3"),
            ("cancelled", [waiting[0], waiting[3], moved, later], ["test-1", "test-5", "test-4", "test-6"], "test-4"),
            ("none left", [waiting[0], moved, later], ["test-1", "test-5", "test-6"], None),
        ):
            with self.subTest(name=name):
                self.write_store(entries)
                rows = {row["id"]: row for row in self.waiting_rows()}
                self.assertEqual(list(rows), wanted)
                self.assertEqual((rows["test-5"]["moved"], f"moved before {before}" in rows["test-5"]["trace"]), (before, bool(before)))

    def test_a_later_job_ranks_as_ever_and_a_move_follows_none_into_a_higher_band(self):
        queue = _load(QUEUE)
        pin = {"before": "j9", "behind": ["j2", "j4"], "ts": 1.0}
        with everywhere(queue, "register_view", return_value={"urgent": {"prio": 1}, "first": {"prio": None}, "second": {"prio": None}}):
            ranks = {"urgent": 0, "first": 1, "second": 2}
            order = lambda *entries: [entry["id"] for entry in queue.ordered(list(entries), ranks, {})]
            kept = [job(1, task="first"), job(2, task="second"), job(3, task="second", moved=pin), job(4, task="second")]
            self.assertEqual(order(*kept, job(5, task="first"), job(6, task="second")), ["j1", "j5", "j3", "j2", "j4", "j6"])
            self.assertEqual(order(*kept[:3], job(4, task="urgent")), ["j4", "j1", "j3", "j2"])
            self.assertEqual(order(kept[0], kept[2], job(4, task="urgent")), ["j4", "j1", "j3"])
            self.assertEqual(order(kept[0], kept[2], job(4, task="second", hotfix="fix-4")), ["j4", "j1", "j3"])

    def test_a_moved_job_falls_behind_no_later_one_and_start_now_on_another_does_not_lift_it(self):
        queue = _load(QUEUE)
        ranks = {"first": 0, "second": 1, "third": 2}
        moved = job(3, task="second", moved={"before": "j1", "behind": ["j2"], "ts": 1.0})
        with everywhere(queue, "register_view", return_value={task: {"prio": None} for task in ranks}):
            self.assertEqual([e["id"] for e in queue.ordered([job(2, task="third"), moved, job(4, task="second")], ranks, {})], ["j3", "j4", "j2"])
            for ts, wanted in ((2.0, ["j2", "j5", "j3", "j1"]), (0.5, ["j3", "j2", "j5", "j1"])):
                started = job(2, task="third", override={"mode": "flexible", "ts": ts, "at": 0})
                with self.subTest(started=ts):
                    order = queue.ordered([job(5, task="first"), {**job(1, task="first"), "seq": 9}, started, moved], ranks, {}, {"j2": ("flexible", "own")})
                    self.assertEqual([e["id"] for e in order], wanted)

    def test_the_drain_head_stays_behind_a_job_that_was_moved_before_it(self):
        queue = _load(QUEUE)
        moved = job(3, workdir="/c", moved={"before": "gone", "behind": ["j2"], "ts": 1.0})
        self.assertEqual([entry["id"] for entry in queue.promoted([job(1, workdir="/a"), moved, job(2, workdir="/b")], "j2")], ["j3", "j2", "j1"])

    def test_a_task_pinned_to_a_higher_band_after_the_move_is_passed_neither_in_the_line_nor_at_the_drain(self):
        queue = _load(QUEUE)
        moved = job(3, task="second", moved={"before": "j1", "behind": ["j2"], "ts": 1.0})
        for pinned, wanted in (("j2", ["j2", "j3", "j1"]), ("j1", ["j1", "j3", "j2"])):
            line = [job(int(name[1:]), task="urgent" if name == pinned else "second") for name in (wanted[0], wanted[2])]
            with self.subTest(pinned=pinned), everywhere(queue, "register_view", return_value={"urgent": {"prio": 2}, "second": {"prio": None}}):
                self.assertEqual([entry["id"] for entry in queue.moved_order([line[0], moved, line[1]])], wanted)
                self.assertEqual([entry["id"] for entry in queue.promoted([line[0], moved, line[1]], pinned)], wanted)

    def test_a_parked_job_and_one_whose_holder_is_gone_do_not_pull_a_moved_job_ahead(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.cfg["slot_limits"]["test"] = 0
        self.write_config()
        waiting = [{**stored(n, "waiting", (me, mine), (None, None)), "code": queue.CODE} for n in range(1, 6)]
        waiting[0]["parked"] = {"reason": "later", "ts": 1.0}
        waiting[4]["polled"] = time.time() - 86400
        self.write_store(waiting)
        self.assertEqual(self.run_queue("move", "test-4", "--before", "test-3").returncode, 0)
        self.assertEqual(next(entry["moved"]["behind"] for entry in self.entries() if entry["id"] == "test-4"), [])

    def test_a_move_never_lands_above_a_hotfix_and_one_whose_target_left_keeps_its_rank(self):
        queue = _load(QUEUE)
        hotfix = job(1, hotfix="fix-1", workdir="/h")
        forged = job(3, moved={"before": "j1", "ts": 1.0})
        orphan = job(4, moved={"before": "gone", "ts": 2.0})
        self.assertEqual([e["id"] for e in queue.moved_order([hotfix, job(2), forged, orphan])], ["j1", "j3", "j2", "j4"])
        self.assertEqual([e["id"] for e in queue.moved_order([job(2), job(5), {**job(6), "moved": {"before": "j2", "ts": 1.0}}, {**job(7), "moved": {"before": "j2", "ts": 2.0}}])],
                         ["j6", "j7", "j2", "j5"])

    def test_a_granted_job_drops_its_move_pin(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.write_store([
            {**stored(1, "waiting", (me, mine), (None, None)), "code": queue.CODE, "moved": {"before": "test-2", "ts": 1.0}, "polled": time.time()},
            {**stored(2, "waiting", (me, mine), (None, None)), "code": queue.CODE},
        ])
        wake, other = os.pipe()
        self.addCleanup(os.close, wake)
        self.addCleanup(os.close, other)
        with everywhere(queue, "code_of", return_value=None), everywhere(queue, "SYS", self.base / "cool-sys", create=True):
            granted = queue.wait(queue.config(), "test-1", queue.Listening([], wake))
        self.assertIsNone(granted[0])
        entry = next(e for e in self.entries() if e["id"] == "test-1")
        self.assertEqual((entry["status"], "moved" in entry), ("active", False))

    def test_list_json_gives_every_row_its_needs_and_the_free_values_the_last_poll_measured(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        now = time.time()
        self.write_store([{**stored(1, "waiting", (me, mine), (None, None)), "code": queue.CODE, "need_gb": 2.5}])
        total = queue.watch.meminfo_kb((self.proc / "meminfo").read_text(encoding="utf-8"))["MemTotal"] * 1024
        rows = json.loads(self.run_queue("list", "--json").stdout)
        self.assertEqual(rows[0]["needs"], {"cpu_percent": 100, "ram_bytes": round(75 / 100 * total), "disk_bytes": 2_500_000_000})
        self.assertIsNone(rows[0]["free"]["cpu_percent"])
        self.assertGreater(rows[0]["free"]["disk_bytes"], 0)
        data = json.loads((self.root / "queue.json").read_text(encoding="utf-8"))
        data["sample"] = {"cpu": 30.0, "mem": 40.0, "at": now}
        (self.root / "queue.json").write_text(json.dumps(data), encoding="utf-8")
        free = json.loads(self.run_queue("list", "--json").stdout)[0]["free"]
        self.assertEqual((free["cpu_percent"], free["ram_bytes"]), (70.0, round((100 - 40.0) / 100 * total)))
        data["sample"]["at"] = now - 10 * queue.CLAIM_SECONDS
        (self.root / "queue.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertIsNone(json.loads(self.run_queue("list", "--json").stdout)[0]["free"]["cpu_percent"])

    def test_a_run_below_its_booking_keeps_its_tree_figures_and_steps_the_target_up(self):
        queue = _load(QUEUE)
        cfg = queue.config()
        sample = {"free_gb": 50.0, "mem": 40.0, "cpu": 20.0}
        tree = {"tree_rss_max": 10, "tree_cpu_s": 2.0, "tree_ram": 3.0, "tree_cpu": 4.0}
        for name, booked, expected in (("under", {"ram": 6.0, "cpu": 8.0}, 100), ("over", {"ram": 2.0, "cpu": 8.0}, 99)):
            with self.subTest(run=name):
                (self.root / queue.TARGET).write_text(json.dumps({"ram": 99, "cpu": 99}), encoding="utf-8")
                job = {"id": f"test-{name}", "kind": "test", "signature": "s: make test", "workdir": "/w", "predicted": booked, **tree}
                queue.record(cfg, job, time.time() - 60, 0, [sample, sample], 0)
                self.assertEqual(json.loads((self.root / queue.TARGET).read_text(encoding="utf-8"))["ram"], expected)
        rows = [json.loads(line) for line in self.history_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([{key: row[key] for key in tree} for row in rows], [tree, tree])

    def replay_0753(self, per_job: bool) -> int:
        """Returns:
            The most test jobs running at once when 20 test jobs of 1 to 15
            GB disk need wait at RAM 61 %, each job using 2 % RAM and 4 %
            CPU of its own while other agents' load made the host-wide delta
            of its learned runs 12 % RAM; per_job False learns that delta,
            as the queue did before requirement 267.
        """
        queue = _load(QUEUE)
        self.cfg.update(budget_percent={"ram": 90, "cpu": 100}, slot_limits={"test": 6})
        self.cfg["load_limits"].update(cpu_percent=95, mem_percent=85, sample_seconds=5, band_low=70, band_high=80)
        t = time.time()
        rows = [history_row(n, end=t - 60 * n, mem_before=55.0, mem_max=67.0, cpu_before=15.0, cpu_max=23.0,
                            **({"tree_ram": 2.0, "tree_cpu": 4.0} if per_job else {})) for n in range(10)]
        signatures, kinds = queue.history.learn(rows, t, self.cfg)
        me, mine = os.getpid(), queue.identity(os.getpid())
        entries = [{**stored(n, "waiting", (me, mine), (None, None)), "need_gb": 1 + n % 15, "aliases": [f"w{n}: make test"], "polled": t}
                   for n in range(1, 21)]
        drain, granted, most = None, None, 0
        for _ in range(40):
            running = [e for e in entries if e["status"] == "active"]
            for e in running:
                e[queue.SETTLED] = True
            mem, cpu = 61.0 + 2.0 * len(running), 17.0 + 4.0 * len(running)
            self.assertLess(mem, self.cfg["load_limits"]["mem_percent"])
            live = queue.Live(cpu=cpu, mem=mem, admitted=0.0, now=t, ramp=queue.RAMP_SECONDS)
            load = queue.live_load(entries, signatures, kinds, live)
            loaded = queue.held_back(self.cfg, entries, signatures, kinds, live)
            verdicts, drain, _ = queue.decide(self.cfg, entries, queue.Poll(118.0, t, signatures, kinds, loaded, load, drain,
                                                                            target={"ram": 72.0, "cpu": 84.0}, memory=None, granted=granted, hot=None))
            for e in entries:
                if e["status"] == "waiting" and verdicts.get(e["id"]) is None:
                    e.update(status="active", granted=t, footprint=queue.footprint(e, signatures, kinds), granted_mem=mem, granted_cpu=cpu)
                    granted = t
            for e in entries:
                e["polled"] = t + 5
            most = max(most, sum(e["status"] == "active" for e in entries))
            t += 5
        return most

    def test_replaying_0753_grants_at_least_four_test_jobs_at_once(self):
        self.assertGreaterEqual(self.replay_0753(True), 4)

    def test_negative_control_the_host_wide_delta_lets_one_test_job_run(self):
        self.assertEqual(self.replay_0753(False), 1)


class TestAfterTasks(Commands, unittest.TestCase):
    def after_task(self, status: str) -> dict:
        register = json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))
        register["work/x"] = {"roles": {}, "status": status}
        register["work/a"]["after"] = ["work/done", "work/x"]
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        return register

    def test_a_stopped_after_task_holds_nothing_back(self):
        self.after_task("stopped")
        result = self.run_queue("hold", "--kind", "deploy", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_a_hold_waits_for_an_after_task_until_it_is_done_or_stopped(self):
        register = self.after_task("running")
        hold, err = self.blocked_hold("true")
        reason = (
            "waits for work/x, an after task of work/a not yet done or stopped; "
            "rasci.py set work/a --drop-after work/x lifts it"
        )
        self.assertEqual(self.run_queue("list").stdout.splitlines()[1].split("\t")[-1], reason)
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)
        self.assertEqual(err.read_text(encoding="utf-8"), f"queue: expected wait unknown: waits for work/x; see queue.py list\nqueue: deploy-1 waits at position 1: {reason}\n")
        for status in ("stopped", "done"):
            register["work/x"]["status"] = status
            (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
            result = self.run_queue("hold", "--kind", "deploy", "--task", "work/a", "--session", "s1", "--", "true")
            self.assertEqual((result.returncode, result.stderr), (0, ""), status)
