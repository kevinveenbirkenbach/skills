from __future__ import annotations

import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue.support import GATES, QUEUE, Commands, _load, history_row, stored


class TestHoldList(Commands, unittest.TestCase):
    def test_a_blocked_hold_reports_once_shows_in_list_and_leaves_on_sigterm(self):
        self.cfg["slot_limits"]["deploy"] = 0
        self.write_config()
        hold, err = self.blocked_hold("true")
        listing = self.run_queue("list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        row = ["1", "deploy-1", "waiting", "deploy", "work/a", "0", "0", "0", str(self.base), "all 0 deploy slots taken"]
        self.assertEqual(listing.stdout.splitlines()[1], "\t".join(row))
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)
        self.assertEqual(
            err.read_text(encoding="utf-8"), "queue: deploy-1 waits at position 1: all 0 deploy slots taken\n"
        )
        self.assertEqual(self.entries(), [])

    def test_list_shows_the_host_load_the_holder_saw_at_its_last_poll(self):
        self.cfg["load_limits"]["mem_percent"] = 0
        self.write_config()
        self.blocked_hold("true")
        reason = self.run_queue("list").stdout.splitlines()[1].split("\t")[-1]
        self.assertRegex(reason, r"^RAM \d+ % used \+ \d+ % still to come reach the limit 0 %$")

    def install_host_skills(self) -> Path:
        skills = self.base / "home" / ".agents" / "skills"
        for name in ("kvb-org-queue", "kvb-org-organize", "kvb-org-rasci"):
            shutil.copytree(QUEUE.parents[2] / name, skills / name)
        return skills / "kvb-org-queue" / "scripts" / "queue.py"

    def test_a_hold_on_other_code_than_the_host_install_restarts_with_it_before_any_grant(self):
        host = self.install_host_skills()
        ran = self.base / "ran"
        args = ("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "touch", str(ran))
        same = self.run_queue(*args)
        self.assertEqual((same.returncode, same.stderr), (0, ""))
        self.assertTrue(ran.exists())
        ran.unlink()
        seen = self.base / "argv.json"
        host.write_text(f"import json, sys\njson.dump(sys.argv[1:], open({str(seen)!r}, 'w'))\nsys.exit(9)\n", encoding="utf-8")
        other = self.run_queue(*args)
        self.assertEqual(other.returncode, 9, other.stderr)
        self.assertIn(f"grants nothing on its own code. Restarting this hold with {host};", other.stderr)
        self.assertEqual(json.loads(seen.read_text(encoding="utf-8")), list(args))
        self.assertFalse(ran.exists())
        self.assertEqual(self.entries(), [])

    def test_a_host_install_from_before_the_split_counts_as_other_code_and_none_as_no_install(self):
        host = self.install_host_skills()
        ran = self.base / "ran"
        args = ("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "touch", str(ran))
        shutil.rmtree(host.parent / "core")
        seen = self.base / "argv.json"
        host.write_text(f"import json, sys\njson.dump(sys.argv[1:], open({str(seen)!r}, 'w'))\nsys.exit(9)\n", encoding="utf-8")
        legacy = self.run_queue(*args)
        self.assertEqual(legacy.returncode, 9, legacy.stderr)
        self.assertIn("the queue code installed on this host is pre-split", legacy.stderr)
        self.assertFalse(ran.exists())
        host.unlink()
        absent = self.run_queue(*args)
        self.assertEqual((absent.returncode, absent.stderr), (0, ""))
        self.assertTrue(ran.exists())

    def test_r4_a_restart_onto_the_installed_code_keeps_the_entry_its_place_and_its_enqueue_time(self):
        host = self.install_host_skills()
        host.write_text(host.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        self.cfg["slot_limits"]["deploy"] = 0
        self.write_config()
        hold, err = self.blocked_hold("true")
        data = json.loads((self.root / "queue.json").read_text(encoding="utf-8"))
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)
        self.assertIn("Restarting this hold with", err.read_text(encoding="utf-8"))
        self.assertEqual(([e["id"] for e in data["entries"]], data["seq"], data.get("handover")), (["deploy-1"], 1, {}))

    def test_list_marks_an_entry_on_other_code_than_the_host_install(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.install_host_skills()
        self.write_store([
            {**stored(1, "waiting", me, mine, None, None), "code": queue.CODE},
            stored(2, "waiting", me, mine, None, None),
        ])
        reasons = [line.split("\t")[-1] for line in self.run_queue("list").stdout.splitlines()[1:]]
        self.assertEqual(reasons[0], "granted on its next poll")
        self.assertTrue(reasons[1].startswith(f"queue code without a stamp, the host runs {queue.CODE}: "), reasons[1])

    def test_list_names_the_line_the_backfill_and_the_escalated_head(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.cfg["slot_limits"] = {"test": 5, "deploy": 1}
        self.write_config()

        def entry(seq: int, status: str, **fields: object) -> dict:
            return {**stored(seq, status, me, mine, me if status == "active" else None, mine if status == "active" else None),
                    "code": queue.CODE, **fields}

        (self.root / "queue.json").write_text(json.dumps({"seq": 4, "entries": [
            entry(1, "waiting", id="deploy-1", kind="deploy", workdir="/core"),
            entry(2, "waiting", workdir="/core"),
            entry(3, "waiting", workdir="/x"),
            entry(4, "active", kind="deploy", workdir="/y", reason="backfilled", footprint={"ram": 0, "cpu": 0}),
        ], "stall": {"grant": 0, "since": 0, "fired": ["post"], "cleaned": False}}), encoding="utf-8")
        listing = self.run_queue("list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual({line.split("\t")[1]: line.split("\t")[-1] for line in listing.stdout.splitlines()[1:]}, {
            "test-4": "backfilled", "deploy-1": "escalated post: all 1 deploy slots taken",
            "test-2": "waits in line behind deploy-1", "test-3": "backfilled",
        })

    def test_r5_list_json_gives_each_row_its_class_prio_wsjf_waits_and_the_trace_of_the_pass_that_set_its_reason(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.cfg["slot_limits"] = {"test": 5, "deploy": 0}
        self.write_config()
        register = json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))
        register["work/a"].update(prio=2, estimates={"Operator": {"value": 8, "complexity": 2}})
        (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
        now = time.time()

        def entry(seq: int, status: str, **fields: object) -> dict:
            return {**stored(seq, status, me, mine, me if status == "active" else None, mine if status == "active" else None),
                    "code": queue.CODE, "enqueued": now - 120, **fields}

        polled = ["unranked", "arrival 2", "line /core behind deploy-1"]
        (self.root / "queue.json").write_text(json.dumps({"seq": 3, "entries": [
            entry(1, "waiting", id="deploy-1", kind="deploy", workdir="/core", hotfix="fix-1"),
            entry(2, "waiting", workdir="/core", name="Main", polled=now, reason="waits in line behind deploy-1", trace=polled),
            entry(3, "active", workdir="/y", granted=now - 60, reason="backfilled", trace=["arrival 3"], footprint={"ram": 0, "cpu": 0}),
        ]}), encoding="utf-8")
        listing = self.run_queue("list", "--json")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        rows = json.loads(listing.stdout)
        self.assertEqual([list(row) for row in rows], [[
            "position", "id", "status", "kind", "task", "session", "agent", "cmd", "title", "class", "prio", "wsjf", "waited_s", "eta_s", "reason", "trace", "override",
        ]] * 3)
        shown = {row["id"]: row for row in rows}
        self.assertEqual([(row["position"], row["id"]) for row in rows], [(None, "test-3"), (1, "deploy-1"), (2, "test-2")])
        self.assertEqual({i: (r["class"], r["prio"], r["wsjf"], r["agent"]) for i, r in shown.items()}, {
            "test-3": ("fix", 2, 4.0, "s1"), "deploy-1": ("hotfix", 2, 4.0, "s1"), "test-2": ("main", 2, 4.0, "Main"),
        })
        self.assertEqual({i: (r["reason"], r["trace"]) for i, r in shown.items()}, {
            "test-3": ("backfilled", ["arrival 3"]),
            "deploy-1": ("all 0 deploy slots taken", ["hotfix first", "rank 0", "arrival 1", "all 0 deploy slots taken"]),
            "test-2": ("waits in line behind deploy-1", polled),
        })
        self.assertTrue(all(118 <= r["waited_s"] <= 180 for i, r in shown.items() if i != "test-3"))
        self.assertEqual((shown["test-3"]["waited_s"], shown["test-2"]["eta_s"]), (60, None))

    def test_a_poll_of_a_stalled_queue_escalates_over_the_radio_once(self):
        self.cfg["slot_limits"]["deploy"] = 0
        self.write_config()
        holds = self.root / "holds"
        holds.mkdir()
        script = "import fcntl, sys, time; h = open(sys.argv[1], 'w'); fcntl.flock(h, fcntl.LOCK_EX); print('locked', flush=True); time.sleep(60)"
        holder = subprocess.Popen([sys.executable, "-c", script, str(holds / "5-6.lock")], stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.addCleanup(holder.stdout.close)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        now = time.time()
        head = {**stored(1, "waiting", 1, "1", None, None), "id": "deploy-1", "kind": "deploy", "lock": "5-6",
                "workdir": "/core", "enqueued": now - 40 * 60, "polled": now}
        (self.root / "queue.json").write_text(json.dumps({"seq": 1, "entries": [head], "granted_at": now - 31 * 60}),
                                              encoding="utf-8")
        err = self.base / "hold.err"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen(
                [sys.executable, str(QUEUE), "hold", "--kind", "deploy", "--task", "work/a", "--session", "s1", "--", "true"],
                cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle,
            )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.wait_for(lambda: "waits at position 2" in err.read_text(encoding="utf-8"))
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)
        self.assertEqual(err.read_text(encoding="utf-8").splitlines(), [
            "queue: escalated post", "queue: deploy-2 waits at position 2: all 0 deploy slots taken",
        ])
        [row] = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((row["class"], row["to"], row["from"], row["text"]), (
            "post", ["Main"], "s1",
            "kvb-org-queue: no grant for 30 min; head deploy-1 (deploy, work/a) waits: all 0 deploy slots taken",
        ))
        data = json.loads((self.root / "queue.json").read_text(encoding="utf-8"))
        self.assertEqual((data["stall"]["fired"], data["cleanup"]["head"], data["cleanup"]["cleaned"]), (["post"], "deploy-1", False))

    def test_r3_any_radio_silence_stops_a_grant_even_one_in_the_queues_own_words(self):
        now = time.time()
        silence = {"since": now, "until": now + 7200, "by": "s1",
                   "text": "kvb-org-queue: no grant for 1440 min; head deploy-9 (deploy, work/a) waits: x"}
        (self.root / "radio-silence.json").write_text(json.dumps(silence), encoding="utf-8")
        hold, err = self.blocked_hold("true")
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)
        self.assertEqual(err.read_text(encoding="utf-8"), "queue: deploy-1 waits at position 1: radio silence\n")

    def test_hold_refuses_bad_input_with_exit_2_and_enqueues_nothing(self):
        def hold(*args: str) -> list[str]:
            return ["hold", "--session", "s1", *args]

        cases = (
            ("unknown kind", hold("--kind", "nope", "--task", "work/a", "--", "true"), "kind 'nope'"),
            ("unknown task", hold("--kind", "test", "--task", "work/zzz", "--", "true"), "no open task"),
            ("ended task", hold("--kind", "test", "--task", "work/done", "--", "true"), "no open task"),
            ("missing hotfix row", hold("--kind", "test", "--task", "work/a", "--hotfix", "nope", "--", "true"),
             "hotfix/nope"),
            ("negative need", hold("--kind", "test", "--task", "work/a", "--need-gb", "-1", "--", "true"),
             "--need-gb"),
            ("no command", hold("--kind", "test", "--task", "work/a"), "required"),
        )
        for name, args, message in cases:
            with self.subTest(name):
                result = self.run_queue(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)
        self.config.unlink()
        missing_config = self.run_queue(*hold("--kind", "test", "--task", "work/a", "--", "true"))
        self.assertEqual(missing_config.returncode, 2)
        self.assertIn("no config", missing_config.stderr)
        self.assertFalse((self.root / "queue.json").exists())

    def test_list_drops_entries_of_dead_holders(self):
        queue = _load(QUEUE)
        gone = subprocess.Popen(["true"])
        gone.wait()
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.write_store([
            stored(1, "waiting", gone.pid, "1", None, None),
            stored(2, "waiting", me, "0", None, None),
            stored(3, "active", gone.pid, "1", gone.pid, "1"),
            stored(4, "active", gone.pid, "1", me, mine),
            stored(5, "waiting", me, mine, None, None),
        ])
        listing = self.run_queue("list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual([e["id"] for e in self.entries()], ["test-4", "test-5"])
        self.assertEqual(
            [line.split("\t")[:3] for line in listing.stdout.splitlines()[1:]],
            [["run", "test-4", "active"], ["1", "test-5", "waiting"]],
        )

    def test_list_keeps_a_lock_holder_whose_pid_another_namespace_hides(self):
        gone = subprocess.Popen(["true"])
        gone.wait()
        holds = self.root / "holds"
        holds.mkdir(parents=True)
        script = (
            "import fcntl, sys, time; h = open(sys.argv[1], 'w'); fcntl.flock(h, fcntl.LOCK_EX); "
            "print('locked', flush=True); time.sleep(60)"
        )
        holder = subprocess.Popen(
            [sys.executable, "-c", script, str(holds / "5-6.lock")], stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.addCleanup(holder.stdout.close)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        (holds / "1-2.lock").write_text("", encoding="utf-8")
        outside = self.root / "outside.lock"
        outside.write_text("", encoding="utf-8")
        self.write_store([
            {**stored(1, "waiting", gone.pid, "1", None, None), "lock": "5-6"},
            {**stored(2, "waiting", gone.pid, "1", None, None), "lock": "1-2"},
            {**stored(3, "active", gone.pid, "1", gone.pid, "1"), "lock": "3-4"},
            {**stored(4, "waiting", gone.pid, "1", None, None), "lock": "../outside"},
        ])
        listing = self.run_queue("list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual([e["id"] for e in self.entries()], ["test-1"])
        self.assertFalse((holds / "1-2.lock").exists())
        self.assertTrue(outside.exists())
        holder.kill()
        holder.wait()
        self.assertEqual(self.run_queue("list").returncode, 0)
        self.assertEqual(self.entries(), [])

    def test_hold_locks_while_waiting_and_cleans_up(self):
        self.cfg["slot_limits"]["deploy"] = 0
        self.write_config()
        hold, _ = self.blocked_hold("true")
        entry = self.entries()[0]
        lock = self.root / "holds" / f"{entry['lock']}.lock"
        with lock.open(encoding="utf-8") as handle, self.assertRaises(BlockingIOError):
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)
        self.assertFalse(lock.exists())
        self.assertEqual(self.entries(), [])

    def test_a_waiting_hold_is_granted_once_the_config_it_waits_on_changes(self):
        self.cfg["slot_limits"]["deploy"] = 0
        self.write_config()
        hold, err = self.blocked_hold("true")
        self.cfg["slot_limits"]["deploy"] = 1
        self.write_config()
        self.assertEqual(hold.wait(timeout=60), 0)
        self.assertEqual(self.entries(), [])
        self.assertEqual(err.read_text(encoding="utf-8").splitlines()[-1], "queue: deploy-1 granted after waiting; running true")

    def test_fresh_takes_the_new_config_and_keeps_the_last_good_one_on_a_broken_or_partial_file(self):
        queue = _load(QUEUE)
        good = dict(self.cfg)
        new = {**self.cfg, "slot_limits": {"test": 2, "deploy": 2}}
        partial = {key: value for key, value in self.cfg.items() if key != "budget_percent"}
        for loaded, expected in ((new, new), (None, good), (partial, good), ([], good)):
            with self.subTest(loaded=loaded), mock.patch.object(queue.watch, "load_config", return_value=loaded):
                self.assertEqual(queue.fresh(good), expected)
        for error in (ValueError("half-saved"), OSError("gone")):
            with self.subTest(error=error), mock.patch.object(queue.watch, "load_config", side_effect=error):
                self.assertEqual(queue.fresh(good), good)

    def test_a_broken_ram_cap_keeps_the_last_good_config_and_a_hold_refuses_it(self):
        queue = _load(QUEUE)
        good = {**self.cfg, "ram_cap_percent": {"test": 30}}
        capped = {**self.cfg, "ram_cap_percent": {"test": 30, "quality-high": 100}}
        with mock.patch.object(queue.watch, "load_config", return_value=capped):
            self.assertEqual(queue.fresh(good), capped)
        for caps in ({"test": 0}, {"test": 101}, {"test": "30"}, {"test": True}, {"test": float("nan")}, [30]):
            with self.subTest(caps=caps), mock.patch.object(queue.watch, "load_config", return_value={**self.cfg, "ram_cap_percent": caps}):
                self.assertEqual(queue.fresh(good), good)
        self.config.write_text(json.dumps({**self.cfg, "ram_cap_percent": {"test": 101}}), encoding="utf-8")
        result = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual(result.returncode, 2)
        self.assertIn("ram_cap_percent is no {kind: percent above 0 up to 100} map", result.stderr)
        self.assertFalse((self.root / "queue.json").exists())

    def test_a_band_whose_low_is_not_below_its_high_keeps_the_last_good_config_and_a_hold_refuses_it(self):
        queue = _load(QUEUE)
        inverted = {**self.cfg, "load_limits": {**self.cfg["load_limits"], "band_low": 90, "band_high": 80}}
        with mock.patch.object(queue.watch, "load_config", return_value=inverted):
            self.assertEqual(queue.fresh(self.cfg), self.cfg)
        self.config.write_text(json.dumps(inverted), encoding="utf-8")
        result = self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual(result.returncode, 2)
        self.assertIn("band_low below band_high", result.stderr)
        self.assertFalse((self.root / "queue.json").exists())

    def test_hold_takes_the_need_learned_for_its_command_from_both_history_files(self):
        self.cfg["slot_limits"]["deploy"] = 0
        self.write_config()
        now = time.time()
        rows = [
            history_row(n, kind="deploy", signature=f"{self.base.name}: true", end=now, disk_gb=gb)
            for n, gb in enumerate((4, 1, 10, 3, 2))
        ]
        self.write_history(self.history_file, rows[:3])
        self.write_history(self.kept, [{**rows[0], "disk_gb": 100}, *rows[3:]])
        hold, _ = self.blocked_hold("true")
        listing = self.run_queue("list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual(listing.stdout.splitlines()[1].split("\t")[5], "9")
        hold.send_signal(signal.SIGTERM)
        self.assertEqual(hold.wait(timeout=30), 128 + signal.SIGTERM)

    def test_list_estimates_from_the_learned_median_minutes(self):
        queue = _load(QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        now = time.time()
        self.write_history(
            self.history_file, [history_row(n, signature="w: make compose-deploy", end=now) for n in range(5)]
        )
        deploy = {"cmd": "make compose-deploy apps=x", "workdir": "/w"}
        self.write_store([
            {**stored(1, "active", me, mine, me, mine), **deploy, "granted": now - 240},
            {**stored(2, "waiting", me, mine, None, None), **deploy},
            {**stored(3, "waiting", me, mine, None, None), **deploy},
            stored(4, "waiting", me, mine, None, None),
            stored(5, "waiting", me, mine, None, None),
        ])
        listing = self.run_queue("list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual([line.split("\t")[7] for line in listing.stdout.splitlines()], [
            "eta_min", "6", "6", "16", "26", "-",
        ])

    def test_history_prints_a_table_per_signature_and_per_kind(self):
        self.cfg["slot_need_gb"]["build"] = 5
        self.cfg["slot_limits"] = {"deploy": 9, "test": 0}
        self.write_config()
        now = time.time()
        deploys = [
            history_row(n, kind="deploy", signature="make compose-deploy", end=now, disk_gb=n + 1, minutes=10 + n,
                        cpu_before=1, cpu_max=21)
            for n in range(5)
        ]
        self.write_history(self.history_file, [*deploys, *(history_row(n, signature="true", end=now) for n in (5, 6))])
        result = self.run_queue("history")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, (
            "| Signature | Kind | Runs | Median min | p90 disk GB | p95 RAM % | Margin | Need GB |\n"
            "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
            "| make compose-deploy | deploy | 5 | 12.0 | 4.6 | 10.0 | 1.00 | 6 |\n"
            "| true | test | 2 | - | - | - | 1.00 | - |\n"
            "\n"
            "| Kind | Runs | p90 RAM share % | Median CPU share % | Slot limit | Source |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| build | 0 | - | - | 1 | seed |\n"
            "| deploy | 5 | 10.0 | 20.0 | 5 | learned |\n"
            "| test | 2 | - | - | 0 | capped by config |\n"
        ))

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
        self.assertEqual(err.read_text(encoding="utf-8"), f"queue: deploy-1 waits at position 1: {reason}\n")
        for status in ("stopped", "done"):
            register["work/x"]["status"] = status
            (self.root / "rasci.json").write_text(json.dumps(register), encoding="utf-8")
            result = self.run_queue("hold", "--kind", "deploy", "--task", "work/a", "--session", "s1", "--", "true")
            self.assertEqual((result.returncode, result.stderr), (0, ""), status)

    def test_hold_with_a_receipt_records_one_only_for_a_green_run_on_an_unchanged_tree(self):
        repo = self.base / "repo"
        repo.mkdir()

        def git(*args: str) -> str:
            return subprocess.run(
                ["git", *args], cwd=repo, env=self.env, capture_output=True, text=True, check=True
            ).stdout.strip()

        git("init", "-q", "-b", "main")
        git("config", "user.email", "t@example.org")
        git("config", "user.name", "t")
        (repo / "a").write_text("a", encoding="utf-8")
        git("add", "a")
        git("commit", "-q", "-m", "a")
        (repo / "staged").write_text("s", encoding="utf-8")
        git("add", "staged")
        (repo / "untracked").write_text("u", encoding="utf-8")
        log = self.base / "gate.log"
        receipts = self.root / "gate-receipts.jsonl"

        def hold(*command: str, receipt: tuple[str, ...] = ("--receipt", "test")) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, str(QUEUE), "hold", "--kind", "test", "--task", "work/a", "--session", "s1", *receipt,
                 "--log", str(log), "--", *command],
                cwd=repo, env={**self.env, "INFINITO_TEST_GPU": "false"}, capture_output=True, text=True, timeout=60,
                check=False,
            )

        tree = subprocess.run(
            [sys.executable, str(GATES), "tree", "--worktree", str(repo)], env=self.env, capture_output=True, text=True,
            check=True,
        ).stdout.strip()
        self.assertNotEqual(tree, git("rev-parse", "HEAD^{tree}"))
        green = hold(sys.executable, "-c", "print('ran')")
        self.assertEqual((green.returncode, green.stderr), (0, f"queue: receipt test for tree {tree}\n"))
        self.assertEqual(log.read_text(encoding="utf-8"), "ran\n")
        [row] = [json.loads(line) for line in receipts.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            [row[k] for k in ("repo", "tree", "level", "gpu", "log")], [str(repo), tree, "test", "false", str(log)]
        )
        self.assertEqual(hold("false").returncode, 1)
        changed = hold("touch", str(repo / "made"))
        self.assertEqual(changed.returncode, 0)
        self.assertIn(f"queue: the command changed the tree from {tree} to ", changed.stderr)
        self.assertEqual(len(receipts.read_text(encoding="utf-8").splitlines()), 1)
        refused = hold("true", receipt=())
        self.assertEqual(refused.returncode, 2)
        self.assertIn("--log goes with --receipt", refused.stderr)
