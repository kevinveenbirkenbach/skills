from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kvb_org_queue.support import BASE, HOUR, NOW, Passes, idle, job


class TestBackfill(Passes, unittest.TestCase):
    def test_the_live_case_small_jobs_backfill_past_a_65_gb_head_and_the_head_takes_the_next_capacity(self):
        rules = {"floor": 15.0, "slot_limits": {"gui-dind": 1, "iteration": 8}}
        head = job(1926, kind="gui-dind", need_gb=65, workdir="/store")
        small = [job(n, kind="iteration", task="work/b", need_gb=gb) for n, gb in enumerate((9, 12, 20, 15, 10, 18, 14, 11), 1)]

        def queue(running: set[int], waiting: list[int]) -> list[dict]:
            return [head] + [{**small[n - 1], "status": "active", "granted": NOW - 60} for n in running] + [
                small[n - 1] for n in waiting
            ]

        verdicts, drain, _ = self.run_pass(queue(set(), list(range(1, 9))), free_gb=47.0, **rules)
        self.assertEqual(self.queue.labelled(verdicts, []), {
            "j1926": "65 GB would cut into the 15 GB floor", "j1": "backfilled", "j2": "backfilled",
            "j3": "20 GB fit once running jobs give back 21 GB of 47 GB free", "j4": "15 GB fit once running jobs give back 21 GB of 47 GB free", "j5": "backfilled",
            "j6": "18 GB fit once running jobs give back 31 GB of 47 GB free", "j7": "14 GB fit once running jobs give back 31 GB of 47 GB free",
            "j8": "11 GB fit once running jobs give back 31 GB of 47 GB free",
        })
        self.assertIsNone(drain)
        verdicts, drain, order = self.run_pass(queue({1, 2, 5}, [3, 4, 6, 7, 8]), free_gb=47.0, **rules)
        self.assertNotIn(None, verdicts.values())
        self.assertEqual((verdicts["j1926"], verdicts["j8"]), ("65 GB would cut into the 15 GB floor", "11 GB fit once running jobs give back 31 GB of 47 GB free"))
        self.assertEqual(drain, "j3", "47 GB free never holds 65 GB above the floor, so the queue drains for the next job that could start")
        self.assertEqual(self.queue.stalled({"entries": queue({1, 2, 5}, [])}, order, verdicts, self.queue.DiskState(15.0, 47.0, lambda: (False, []), NOW))[:2], ([], True))
        verdicts, drain, _ = self.run_pass(queue({1, 2, 5}, [3, 4, 6, 7, 8]), free_gb=85.0, **rules)
        self.assertEqual((verdicts["j3"], verdicts["j4"], drain), (None, None, "j1926"))
        verdicts, drain, _ = self.run_pass(queue({1, 2, 3, 4, 5}, [6, 7, 8]), free_gb=85.0, **rules)
        self.assertNotIn(None, verdicts.values())
        self.assertEqual(drain, "j1926")
        backfill = self.decide(queue({2, 3, 4, 5}, [6, 7, 8]), free_gb=85.0, **rules)
        drained = self.decide(queue({2, 3, 4, 5}, [6, 7, 8]), free_gb=85.0, drain="j1926", **rules)
        self.assertEqual((backfill["j8"], drained["j8"]), (None, "reserved for j1926"))
        self.assertEqual(drained["j6"], "18 GB fit once running jobs give back 57 GB of 85 GB free")
        verdicts, _, order = self.run_pass(queue(set(), [6, 7, 8]), free_gb=85.0, drain="j1926", **rules)
        self.assertEqual((order[0]["id"], verdicts["j1926"]), ("j1926", None))

    def test_a_line_runs_strictly_in_order_by_worktree_and_stack_and_exclusive_kinds_form_none(self):
        load = "CPU 95 % busy reaches the limit 90 %"
        disk, older = job(13, status="active", workdir="/z", need_gb=10), job(1, workdir="/core", need_gb=25)
        younger, other, last = job(2, task="work/b", workdir="/core"), job(3, task="work/b", workdir="/x"), job(4, task="work/c", workdir="/core")
        self.assertEqual(self.decide([disk, older, younger, other, last], free_gb=40.0), {
            "j1": "25 GB fit once running jobs give back 10 GB of 40 GB free", "j2": "waits in line behind j1", "j3": None,
            "j4": "waits in line behind j1",
        })
        self.assertEqual(self.decide([{**older, "need_gb": 50}, younger, other, last], free_gb=40.0), {
            "j1": "50 GB would cut into the 10 GB floor", "j2": None, "j3": None, "j4": "waits in line behind j2",
        })
        stacked = [job(5, claims=["/a", "stack:core"]), job(6, task="work/b", claims=["/b", "stack:core"]), job(7, task="work/b", claims=["/c"])]
        self.assertEqual(self.decide(stacked, loaded={"j5": load}), {"j5": load, "j6": "waits in line behind j5", "j7": None})
        rules = {"exclusive": {"test"}, "slot_limits": {"test": 5, "deploy": 1}}
        machine = [job(8, workdir="/g"), job(9, task="work/b", workdir="/h"), job(10, kind="deploy", task="work/c", workdir="/i")]
        self.assertEqual(self.decide(machine, loaded={"j8": load}, **rules), {"j8": load, "j9": "waits behind exclusive j8", "j10": "waits behind exclusive j8"})
        running = [job(11, workdir="/core", status="active"), job(12, task="work/b", workdir="/core", hotfix="fix-1")]
        self.assertEqual(self.decide(running), {"j12": "waits in line behind j11"})

    def test_r5_a_blocked_hotfix_head_that_could_start_is_passed_only_by_light_jobs_taking_nothing_it_lacks(self):
        rules = {"free_gb": 40.0, "light": {"test-nostack"}, "slot_limits": {"test": 5, "test-nostack": 5}}
        light = job(3, kind="test-nostack", task="work/c", need_gb=0, workdir="/l")
        hotfix, small, disk = job(1, need_gb=15, hotfix="main-red"), job(2, task="work/b", workdir="/s"), job(8, status="active", need_gb=20, workdir="/d")
        self.assertEqual(self.decide([disk, hotfix, small, light], **rules), {
            "j1": "15 GB fit once running jobs give back 20 GB of 40 GB free", "j2": "waits behind hotfix j1", "j3": None,
        })
        self.assertEqual(self.decide([{**hotfix, "need_gb": 50}, small, light], **rules),
                         {"j1": "50 GB would cut into the 10 GB floor", "j2": None, "j3": None})
        running, fixing = job(9, status="active", workdir="/r"), job(1, hotfix="main-red")
        shares = {"j9": {"ram": 50, "cpu": 10}, "j1": {"ram": 30, "cpu": 10}, "j2": {"ram": 5, "cpu": 5}, "j3": {"ram": 10, "cpu": 5}}
        self.assertEqual(self.decide([running, fixing, small, light], footprints=shares, **rules), {
            "j1": "would reach 80 % RAM > 75 %", "j2": "waits behind hotfix j1", "j3": "waits behind hotfix j1",
        })
        self.assertEqual(self.decide([running, fixing, light], footprints=shares | {"j3": {"ram": 0, "cpu": 5}}, **rules)["j3"], None)
        pressed = self.decide([running, fixing, light], loaded={"j1": "CPU 95 % busy reaches the limit 90 %"}, **rules)
        self.assertEqual(pressed["j3"], "waits behind hotfix j1")
        second = job(4, task="work/c", hotfix="fix-2", workdir="/f")
        self.assertEqual(self.decide([disk, hotfix, second], **rules)["j4"], "waits behind hotfix j1")
        normal = {**hotfix, "hotfix": None, "need_gb": 50}
        self.assertEqual(self.decide([normal, small, light], **rules), {"j1": "50 GB would cut into the 10 GB floor", "j2": None, "j3": None})

    def test_a_drain_starts_once_its_head_is_blocked_and_moves_on_when_its_head_leaves_or_cannot_fit_the_disk(self):
        running = job(9, need_gb=40, status="active", workdir="/r")
        big, small = job(1, need_gb=50), job(2, task="work/b", need_gb=25, workdir="/s")
        late, light = job(3, task="work/c", need_gb=5, workdir="/t"), job(4, kind="test-nostack", task="work/c", need_gb=0, workdir="/l")
        rules = {"free_gb": 70.0, "light": {"test-nostack"}, "slot_limits": {"test": 5, "test-nostack": 5}}
        self.assertEqual(self.run_pass([running, big, small, late], **rules)[1], "j1")
        self.assertIsNone(self.run_pass([running, {**late, "task": "work/a"}, small], **rules)[1])
        self.assertEqual(self.run_pass([running, big, small], **rules)[1], "j1")
        self.assertEqual(self.decide([running, big, small, late, light], drain="j1", **rules), {
            "j1": "50 GB fit once running jobs give back 40 GB of 70 GB free", "j2": "25 GB fit once running jobs give back 40 GB of 70 GB free",
            "j3": "reserved for j1", "j4": None,
        })
        self.assertEqual(self.run_pass([running, big, small, late], drain="j1", **rules)[1], "j1")
        self.assertEqual(self.decide([big, small, late], drain="j1", **rules), {
            "j1": None, "j2": "25 GB fit once running jobs give back 50 GB of 70 GB free", "j3": None,
        })
        self.assertEqual(self.run_pass([running, small, late], drain="j1", **rules)[1], "j2")
        self.assertEqual(self.run_pass([running, big, small], drain="j1", **{**rules, "free_gb": 55.0})[1], "j2")
        self.assertIsNone(self.run_pass([running, big], drain="j1", **{**rules, "free_gb": 55.0})[1])
        deploying, head = job(9, kind="deploy", need_gb=0, status="active", workdir="/r"), job(1, kind="deploy", need_gb=20)
        fits, wide = job(3, task="work/c", need_gb=5, workdir="/t"), job(5, task="work/c", need_gb=45, workdir="/u")
        slots = {**rules, "slot_limits": {"test": 5, "deploy": 1}}
        self.assertEqual(self.decide([deploying, head, fits, wide], drain="j1", **slots), {
            "j1": "all 1 deploy slots taken", "j3": None, "j5": "reserved for j1",
        })

    def test_claims_name_the_worktree_and_the_compose_stack_its_directory_derives(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain, named, stack = Path(tmp, "plain"), Path(tmp, "Core.Stack_1"), Path(tmp, "pinned")
            for path in (plain, named, stack):
                path.mkdir()
            (named / "compose.yml").write_text("services: {}\n", encoding="utf-8")
            (stack / "docker-compose.yaml").write_text("services: {}\n", encoding="utf-8")
            (stack / ".env").write_text("A=1\nCOMPOSE_PROJECT_NAME='shared'\n", encoding="utf-8")
            self.assertEqual(self.queue.claims_of(str(plain)), [str(plain)])
            self.assertEqual(self.queue.claims_of(str(named)), [str(named), "stack:corestack_1"])
            self.assertEqual(self.queue.claims_of(str(stack)), [str(stack), "stack:shared"])
        self.assertEqual(self.queue.claims(job(1, kind="test")), ["/w1"])
        self.assertEqual(self.queue.claims(job(1, claims=["/a", "stack:x"])), ["/a", "stack:x"])

    def test_only_a_command_that_can_reach_a_stack_claims_its_stack_and_slot(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp, "core")
            core.mkdir()
            (core / "compose.yml").write_text("name: infinito\nservices: {}\n", encoding="utf-8")
            (core / "default.env").write_text("INFINITO_INSTANCE=0\n", encoding="utf-8")
            full = [str(core), "stack:infinito", "slot:0"]
            host = ["python3 -m pytest -q tests/unit", "/x/security.py --repo /r --base HEAD", "ruff check .", "python3 review.py run --lens quality", "python3 -m pytest tests/test_compact.py"]
            stack = ["make compose-up", "make test", "bash -c 'docker compose ps'", "act -j lint", "make swarm-up name=a"]
            found = {command: self.queue.claims_for(str(core), command) for command in host + stack}
        self.assertEqual({command: found[command] for command in host}, {command: [str(core)] for command in host})
        self.assertEqual({command: found[command] for command in stack}, {command: full for command in stack})

    def test_r2_worktrees_pinned_to_one_slot_share_a_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pins = {"a": ("custom.env", "INFINITO_INSTANCE=174\n"), "b": (".env", 'X=1\nINFINITO_INSTANCE="174"\n'),
                    "c": ("custom.env", "INFINITO_INSTANCE=175\n"), "core": ("default.env", "INFINITO_INSTANCE=0\n")}
            for name, (pin, text) in pins.items():
                (base / name).mkdir()
                (base / name / "compose.yml").write_text("services: {}\n", encoding="utf-8")
                (base / name / pin).write_text(text, encoding="utf-8")
            (base / "a" / "default.env").write_text("INFINITO_INSTANCE=0\n", encoding="utf-8")
            claims = {name: self.queue.claims_of(str(base / name)) for name in pins}
            (base / "d").mkdir()
            (base / "d" / "custom.env").write_text("INFINITO_INSTANCE=174\n", encoding="utf-8")
            (base / "d" / ".env").write_text("INFINITO_INSTANCE=180\n", encoding="utf-8")
            drifted = self.queue.claims_of(str(base / "d"))
        self.assertEqual(claims["a"], [str(base / "a"), "stack:a", "slot:174"])
        self.assertEqual(claims["b"], [str(base / "b"), "stack:b", "slot:174"])
        self.assertEqual(claims["core"], [str(base / "core"), "stack:core", "slot:0"])
        self.assertEqual(drifted, [str(base / "d"), "slot:174"])
        load = "CPU 95 % busy reaches the limit 90 %"
        entries = [job(1, claims=claims["a"]), job(2, task="work/b", claims=claims["b"]), job(3, task="work/b", claims=claims["c"])]
        self.assertEqual(self.decide(entries, loaded={"j1": load}), {"j1": load, "j2": "waits in line behind j1", "j3": None})

    def test_disk_reservation_keeps_smaller_jobs_from_starving_a_big_one(self):
        big, small, later = job(1, workdir="/w", need_gb=50, enqueued=NOW - 60), job(2, workdir="/w", need_gb=5, enqueued=NOW - 30), job(3, workdir="/w", need_gb=5)
        verdicts, _, order = self.run_pass([big, small], free_gb=64.0, floor=15.0)
        self.assertEqual(verdicts, {"j1": "50 GB would cut into the 15 GB floor", "j2": None})
        data = {"entries": [big, small], "granted_at": NOW}
        self.assertEqual(self.queue.stalled(data, order, verdicts, self.queue.DiskState(15.0, 64.0, idle, NOW))[:2], ([], True))
        sends, clean, _ = self.queue.stalled(data, order, verdicts, self.queue.DiskState(15.0, 64.0, idle, NOW + 60))
        self.assertEqual(([label for label, _ in sends], clean), (["noticed that the head cannot fit"], False))
        self.assertIn("head j1 needs 50 GB, max reachable 49 GB", " ".join(word for _, words in sends for word in words))
        self.assertEqual(self.decide([big, later], free_gb=66.0, floor=15.0), {"j1": None, "j3": "waits in line behind j1"})

    def test_labels_mark_backfilled_entries_and_the_escalated_head(self):
        verdicts = {"h": "blocked", "a": None, "b": "waits in line behind h"}
        self.assertEqual(self.queue.labelled(verdicts, ["post", "call"]), {
            "h": "escalated call: blocked", "a": "backfilled", "b": "waits in line behind h",
        })
        self.assertEqual(self.queue.labelled({"a": None, "h": "blocked"}, []), {"a": None, "h": "blocked"})

    def test_r3_p1_disk_alone_in_the_warn_and_stop_bands_starts_the_cleanup_and_the_notice(self):
        head = job(1, kind="deploy", need_gb=20, enqueued=NOW - 60)
        bands = ((30.0, "ok", "20 GB would cut into the 15 GB floor", 15), (35.0, "warn", "disk stage warn admits only jobs that need no disk", 0),
                 (14.0, "stop", "disk stage stop", 0))
        for free, stage, reason, reach in bands:
            with self.subTest(stage=stage):
                verdicts, _, order = self.run_pass([head], free_gb=free, stage=stage, floor=15.0)
                data = {"entries": [head], "granted_at": NOW - 60}
                polls = [self.queue.stalled(data, order, verdicts, self.queue.DiskState(15.0, free, idle, NOW + at)) for at in (0, 20, 40)]
                text = f"kvb-org-queue: head j1 needs 20 GB, max reachable {reach} GB after cleanup ({reason}); operator cleanup needed"
                self.assertEqual(verdicts, {"j1": reason})
                self.assertEqual(polls, [
                    ([], True, None), ([("noticed that the head cannot fit", ["post", text, "--to", "Main"])], False,
                                       "low-risk cleanup ended without a report"), ([], False, None),
                ])

    def test_r3_s2_a_head_live_load_holds_behind_the_floor_is_no_disk_alone_stall(self):
        head, load = job(1, need_gb=70), "CPU 95 % busy reaches the limit 90 %"
        verdicts, _, order = self.run_pass([head], free_gb=80.0, floor=15.0, loaded={"j1": load})
        self.assertEqual(verdicts, {"j1": "70 GB would cut into the 15 GB floor"})
        self.assertEqual(self.queue.stalled({"entries": [head], "granted_at": NOW}, order, verdicts, self.queue.DiskState(15.0, 80.0, idle, NOW)), ([], False, None))

    def test_r3_p4_a_line_runs_by_enqueue_time_whatever_the_rank(self):
        load = "CPU 95 % busy reaches the limit 90 %"
        older, younger, other = job(1, task="work/c", workdir="/core", enqueued=NOW - 1800), job(2, workdir="/core"), job(3, task="work/b", workdir="/x")
        verdicts = self.decide([younger, other, older], loaded={"j1": load})
        self.assertEqual(list(verdicts.items()), [("j1", load), ("j2", "waits in line behind j1"), ("j3", None)])
        normal, hotfix = job(4, workdir="/core", need_gb=50, enqueued=NOW - 60), job(5, workdir="/core", hotfix="main-red")
        self.assertEqual(self.decide([hotfix, normal, job(6, task="work/b", workdir="/s")], free_gb=40.0), {
            "j5": None, "j4": "waits in line behind j5", "j6": None,
        })

    def test_r3_p5_a_drain_head_that_live_load_holds_holds_back_every_entry_after_it(self):
        running, head, small = job(9, status="active", workdir="/r", granted=NOW - HOUR), job(1), job(2, task="work/b", workdir="/s")
        shares = {"j9": {"ram": 30, "cpu": 10}, "j1": {"ram": 40, "cpu": 10}, "j2": {"ram": 5, "cpu": 5}}
        ram = "RAM 60 % used + 40 % still to come reach the limit 90 %"
        self.assertEqual(self.run_pass([running, head, small], footprints=shares, loaded={"j1": ram, "j2": ram})[1], "j1")
        self.assertEqual(self.decide([running, head, small], footprints=shares, loaded={"j1": ram}, drain="j1"), {
            "j1": ram, "j2": "drained for j1",
        })
        self.assertEqual(self.decide([running, head, small], footprints=shares, loaded={"j1": ram}), {"j1": ram, "j2": None})

    def test_r3_p6_a_light_job_takes_nothing_the_drain_head_still_lacks(self):
        rules = {"light": {"test-nostack"}, "slot_limits": {"test": 5, "test-nostack": 5}, "drain": "j1"}
        running, head = job(9, status="active", workdir="/r"), job(1)
        light = job(2, kind="test-nostack", task="work/b", workdir="/l")
        shares = {"j9": {"ram": 40, "cpu": 0}, "j1": {"ram": 45, "cpu": 0}, "j2": {"ram": 35, "cpu": 0}}
        self.assertEqual(self.decide([running, head, light], footprints=shares, **rules), {
            "j1": "would reach 85 % RAM > 75 %", "j2": "drained for j1",
        })
        self.assertIsNone(self.decide([running, head, light], footprints={**shares, "j2": {"ram": 0, "cpu": 0}}, **rules)["j2"])

    def test_r3_p7_one_spike_poll_never_starts_a_drain_and_a_minute_of_blocked_polls_does(self):
        running, head = job(9, need_gb=5, status="active", workdir="/r"), job(1, need_gb=5)
        small, spike = job(2, task="work/b", need_gb=5, workdir="/s"), "CPU 99 % busy reaches the limit 90 %"
        data: dict = {"drain": None}

        def poll(at: float, loaded: dict[str, str]) -> str | None:
            _, drain, _ = self.run_pass([running, head, small], loaded=loaded, drain=data["drain"], now=at)
            data["drain"] = self.queue.latched(data, drain, at)
            return data["drain"]

        self.assertEqual([poll(NOW, {"j1": spike, "j2": spike}), poll(NOW + 20, {})], [None, None])
        self.assertNotIn(self.queue.BLOCKED, data)
        self.assertEqual([poll(NOW + 40 + 20 * n, {"j1": spike}) for n in range(4)], [None, None, None, "j1"])

    def test_r3_s1_a_steady_stream_starts_the_head_within_the_age_limit_plus_one_job(self):
        rules = {"free_gb": 100.0, "floor": 15.0, "slot_limits": {"test": 1000}}
        head = job(1, need_gb=70, workdir="/h")
        active, waiting, data = [job(2, need_gb=20, status="active", granted=NOW - 60, workdir="/w2")], [head], {"drain": None}
        for poll in range(4 * 180):
            at = NOW + poll * 20
            active = [e for e in active if at - e["granted"] < 1800]
            waiting.append(job(poll + 3, task="work/b", need_gb=0 if poll % 45 else 20, enqueued=at))
            verdicts, drain, _ = self.run_pass([*active, *waiting], drain=data["drain"], now=at, **rules)
            data["drain"] = self.queue.latched(data, drain, at)
            if verdicts["j1"] is None:
                self.assertLessEqual(at - NOW, self.queue.DRAIN_AFTER_SECONDS + 1800 + self.queue.DEBOUNCE_SECONDS)
                return
            active += [{**e, "status": "active", "granted": at} for e in waiting if verdicts[e["id"]] is None]
            waiting = [e for e in waiting if verdicts[e["id"]] is not None]
        self.fail("a steady stream starved the head")

    def test_a_stream_that_ranks_before_a_waiting_job_keeps_it_waiting_since_the_time_waited_moves_nothing(self):
        rules = {"free_gb": 100.0, "floor": 15.0, "slot_limits": {"test": 1000}, "ranks": {"work/b": 0, "work/z": 50}}
        waited = job(1, task="work/z", need_gb=70, workdir="/h", enqueued=NOW - 30 * HOUR)
        running = job(2, need_gb=20, status="active", workdir="/w2")
        for n, need in enumerate((20, 0, 20), 3):
            stream = job(n, task="work/b", need_gb=need, workdir=f"/s{n}")
            verdicts, drain, order = self.run_pass([running, waited, stream], now=NOW + n * HOUR, **rules)
            with self.subTest(stream=stream["id"]):
                self.assertEqual((order[0]["id"], drain == "j1", verdicts["j1"] is None), (stream["id"], False, False))

    def test_r4_load_from_outside_the_queue_drains_for_no_head_and_holds_back_no_job_while_queue_load_holds_heavy_ones_behind_an_exclusive_one(self):
        rules = {"exclusive": {"quality-high", "test"}, "light": {"test-nostack"},
                 "slot_limits": {"quality-high": 1, "test": 1, "test-nostack": 4, "iteration": 3}}
        head, light = job(1, kind="quality-high", enqueued=NOW - 3700), job(2, kind="test-nostack", task="work/b", workdir="/l")
        heavy, running = job(3, kind="iteration", task="work/b", workdir="/i"), job(9, kind="test-nostack", status="active", workdir="/r")
        ram = "RAM 45 % used + 41 % still to come reach the limit 85 %"
        outside = self.queue.Outside(ram)
        self.assertEqual(self.run_pass([head, light, heavy], loaded={"j1": ram}, drain="j1", **rules)[:2],
                         ({"j1": ram, "j2": None, "j3": "waits behind exclusive j1"}, None))
        self.assertEqual(self.run_pass([running, head, light, heavy], loaded={"j1": outside}, drain="j1", **rules)[:2],
                         ({"j1": ram, "j2": None, "j3": None}, None))
        self.assertEqual(self.run_pass([running, head, light, heavy], loaded={"j1": ram}, drain="j1", **rules)[:2],
                         ({"j1": ram, "j2": None, "j3": "drained for j1"}, "j1"))
        self.assertEqual(self.run_pass([{**head, "kind": "iteration"}, light, heavy], loaded={"j1": ram}, drain="j1", **rules)[:2],
                         ({"j1": ram, "j2": None, "j3": None}, None))
        twin = job(4, kind="test", task="work/c", workdir="/w1")
        self.assertEqual((self.decide([head, twin], loaded={"j1": outside}, **rules), self.decide([head, twin], loaded={"j1": ram}, **rules)),
                         ({"j1": ram, "j4": None}, {"j1": ram, "j4": "waits in line behind j1"}))

    def test_r12_a_test_job_never_backfills_past_an_exclusive_head_the_load_holds_while_no_job_runs(self):
        rules = {"exclusive": {"quality-high"}, "light": {"test-nostack"}, "slot_limits": {"quality-high": 1, "test": 1, "test-nostack": 4}}
        cpu = "CPU 30 % busy + 62 % still to come reach the limit 90 %"
        head = job(1, id="quality-high-1060", kind="quality-high", workdir="/core", name="Main")
        scan, light = job(2, id="test-1008", task="work/b", workdir="/skills"), job(3, id="test-nostack-1", kind="test-nostack", task="work/c", workdir="/l")
        shares = {"quality-high-1060": {"ram": 41, "cpu": 62}, "test-1008": {"ram": 10, "cpu": 13}, "test-nostack-1": {"ram": 6, "cpu": 10}}
        trace: dict[str, list[str]] = {}
        verdicts = self.run_pass([head, scan, light], loaded={"quality-high-1060": cpu}, footprints=shares, trace=trace, **rules)[0]
        self.assertEqual(verdicts, {"quality-high-1060": cpu, "test-1008": "waits behind exclusive quality-high-1060", "test-nostack-1": None})
        self.assertEqual(trace["test-1008"][-1], "exclusive quality-high-1060 blocked ahead: load holds it, test beside it would keep it out")
        self.assertNotIn("backfilled past quality-high-1060", trace["test-1008"])
        plain = {**rules, "exclusive": set()}
        self.assertEqual(self.decide([head, scan, light], loaded={"quality-high-1060": cpu}, footprints=shares, **plain)["test-1008"], None)
        self.assertEqual(self.decide([head, scan, light], footprints=shares, **rules),
                         {"quality-high-1060": None, "test-1008": "quality-high runs only beside test-nostack", "test-nostack-1": None})

    def test_r4_a_head_aged_out_waiting_only_for_an_exclusive_job_holds_back_no_light_job(self):
        rules = {"exclusive": {"quality-high", "test"}, "light": {"test-nostack"}, "band": BASE["band"],
                 "slot_limits": {"quality-high": 1, "test": 1, "test-nostack": 4}}
        running = job(9, kind="test", status="active", workdir="/r", granted=NOW - 300)
        head, light = job(1, kind="quality-high", enqueued=NOW - 3700), job(2, kind="test-nostack", task="work/b", workdir="/l")
        shares = {"j9": {"ram": 34.5, "cpu": 24.5}, "j1": {"ram": 40.6, "cpu": 59.8}, "j2": {"ram": 7.2, "cpu": 9.8}}
        verdicts, drain, _ = self.run_pass([running, head, light], footprints=shares, drain="j1", **rules)
        self.assertEqual((verdicts, drain), ({"j1": "quality-high runs only beside test-nostack, but test runs", "j2": None}, "j1"))
        greedy = {**shares, "j2": {"ram": 40.0, "cpu": 9.8}}
        self.assertEqual(self.decide([running, head, light], footprints=greedy, drain="j1", **rules)["j2"], "reserved for j1")
