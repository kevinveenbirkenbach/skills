from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from kvb_org_queue.support import HISTORY, HOUR, NOW, Passes, _load, history_row, job


class TestEvaluate(Passes, unittest.TestCase):
    def test_the_band_refuses_a_job_whose_share_would_pass_its_high_and_a_smaller_one_backfills(self):
        running = job(1, kind="test", status="active")
        candidate = job(2, kind="gui-dind", workdir="/x")
        small = job(3, task="work/b", workdir="/y")
        shares = {"j1": {"ram": 60, "cpu": 40}, "j2": {"ram": 30, "cpu": 20}, "j3": {"ram": 10, "cpu": 5}}
        verdicts = self.decide([running, candidate, small], slot_limits={"test": 5, "gui-dind": 1}, footprints=shares)
        self.assertEqual(verdicts["j2"], "would reach 90 % RAM > 75 %")
        self.assertIsNone(verdicts["j3"])
        fat = {**shares, "j3": {"ram": 16, "cpu": 5}}
        verdicts = self.decide([running, candidate, small], slot_limits={"test": 5, "gui-dind": 1}, footprints=fat)
        self.assertEqual(verdicts["j3"], "would reach 76 % RAM > 75 %")
        unbounded = {"ram": 1000, "cpu": 1000}
        self.assertEqual(
            self.decide([running, candidate, small], slot_limits={"test": 5, "gui-dind": 1}, footprints=shares,
                        band={"low": unbounded, "high": unbounded}),
            {"j2": None, "j3": None},
        )

    def test_a_job_alone_always_fits_and_cpu_counts_like_ram(self):
        alone = self.decide([job(1)], footprints={"j1": {"ram": 90, "cpu": 150}})
        self.assertEqual(alone, {"j1": None})
        busy = self.decide([job(1, status="active"), job(2)], footprints={"j1": {"ram": 1, "cpu": 70}, "j2": {"ram": 1, "cpu": 40}})
        self.assertEqual(busy, {"j2": "would reach 110 % CPU > 100 %"})

    def test_a_share_beyond_the_band_runs_only_alone_even_beside_a_job_of_no_share(self):
        whole = {"ram": 80, "cpu": 1}
        beside = self.decide([job(1, status="active"), job(2)], footprints={"j1": {"ram": 0, "cpu": 0}, "j2": whole})
        self.assertEqual(beside, {"j2": "would reach 80 % RAM > 75 %"})
        self.assertEqual(self.decide([job(2)], footprints={"j2": whole}), {"j2": None})

    def test_below_the_low_band_jobs_start_until_the_load_reaches_it_and_none_passes_the_high_band(self):
        band = {"low": {"ram": 70, "cpu": 70}, "high": {"ram": 90, "cpu": 90}}
        running = job(1, status="active")
        waiting = [job(n, task="work/b", workdir=f"/b{n}") for n in (2, 3, 4, 5)]
        shares = {f"j{n}": {"ram": 15, "cpu": 10} for n in (1, 2, 3, 4, 5)}
        idle = {"ram": 36.0, "cpu": 30.0}
        self.assertEqual(self.decide([running, *waiting], footprints=shares, band=band, load=idle),
                         {"j2": None, "j3": None, "j4": None, "j5": "load 81 % RAM >= 70 % band"})
        self.assertEqual(self.decide([running, *waiting], footprints=shares, band=band, load={"ram": 72.0, "cpu": 30.0}),
                         dict.fromkeys(("j2", "j3", "j4", "j5"), "load 72 % RAM >= 70 % band"))
        self.assertEqual(self.decide([running, *waiting], footprints=shares, band=band, load={"ram": 70.0, "cpu": 71.0}),
                         dict.fromkeys(("j2", "j3", "j4", "j5"), "load 70 % RAM >= 70 % band, load 71 % CPU >= 70 % band"))
        big = {**shares, "j2": {"ram": 30, "cpu": 10}}
        self.assertEqual(self.decide([running, *waiting], footprints=big, band=band, load={"ram": 63.0, "cpu": 30.0}),
                         {"j2": "would reach 93 % RAM > 90 %", "j3": None, "j4": "load 78 % RAM >= 70 % band",
                          "j5": "load 78 % RAM >= 70 % band"})
        self.assertIsNone(self.decide([running, *waiting], footprints=big, band=band, load={"ram": 60.0, "cpu": 30.0})["j2"])

    def test_backfill_around_a_big_head_keeps_its_room_and_never_starves_it(self):
        band = {"low": {"ram": 70, "cpu": 70}, "high": {"ram": 90, "cpu": 90}}
        rules = {"band": band, "free_gb": 70.0, "drain": "j1"}
        running = job(9, status="active", need_gb=40, workdir="/r")
        head, small, greedy = job(1, need_gb=50), job(2, task="work/b", workdir="/s", need_gb=0), job(3, task="work/c", workdir="/t", need_gb=0)
        shares = {"j9": {"ram": 30, "cpu": 20}, "j1": {"ram": 30, "cpu": 20}, "j2": {"ram": 10, "cpu": 5}, "j3": {"ram": 25, "cpu": 5}}
        load = {"ram": 40.0, "cpu": 20.0}
        trace: dict[str, list[str]] = {}
        verdicts = self.run_pass([running, head, small, greedy], footprints=shares, load=load, trace=trace, **rules)[0]
        self.assertEqual(verdicts, {"j1": "50 GB would cut into the 10 GB floor", "j2": None, "j3": "reserved for j1"})
        self.assertIn("takes nothing j1 lacks", trace["j2"])
        self.assertEqual(trace["j3"][-1], "reserved for j1: takes RAM")
        self.assertIsNone(self.decide([running, head, greedy], footprints=shares, load=load, **{**rules, "drain": None})["j3"])
        freed = self.decide([head, small, greedy], footprints=shares, load={"ram": 10.0, "cpu": 5.0}, **rules)
        self.assertEqual(freed["j1"], None)

    def test_the_drain_blocks_backfill_only_when_the_head_cannot_fit_even_with_nothing_backfilled(self):
        band = {"low": {"ram": 70, "cpu": 70}, "high": {"ram": 90, "cpu": 90}}
        running = job(9, status="active", workdir="/r")
        head, small = job(1), job(2, kind="iteration", task="work/b", workdir="/s")
        shares = {"j9": {"ram": 20, "cpu": 10}, "j1": {"ram": 40, "cpu": 10}, "j2": {"ram": 6, "cpu": 5}}
        crowded = self.decide([running, head, small], footprints=shares, band=band, load={"ram": 55.0, "cpu": 20.0}, drain="j1")
        self.assertEqual(crowded, {"j1": "would reach 95 % RAM > 90 %", "j2": "drained for j1"})
        capped = {"band": band, "load": {"ram": 45.0, "cpu": 20.0}, "drain": "j1", "slot_limits": {"test": 1}}
        self.assertEqual(self.decide([running, head, small], footprints=shares, **capped),
                         {"j1": "all 1 test slots taken", "j2": "reserved for j1"})
        fits = {**shares, "j2": {"ram": 5, "cpu": 5}}
        self.assertEqual(self.decide([running, head, small], footprints=fits, **capped), {"j1": "all 1 test slots taken", "j2": None})

    def test_the_band_comes_from_load_limits_with_defaults_70_and_90_and_low_below_high(self):
        limits = {"cpu_percent": 90, "mem_percent": 85, "sample_seconds": 5}
        self.assertEqual(self.queue.band({"load_limits": limits}), {"low": {"ram": 70, "cpu": 70}, "high": {"ram": 90, "cpu": 90}})
        self.assertEqual(self.queue.band({"load_limits": {**limits, "band_low": 60, "band_high": 80}}),
                         {"low": {"ram": 60, "cpu": 60}, "high": {"ram": 80, "cpu": 80}})
        self.assertIsNone(self.queue.band_problem({"load_limits": limits}))
        self.assertIsNone(self.queue.band_problem({"load_limits": {**limits, "band_low": 50.5, "band_high": 95}}))
        problem = "load_limits.band_low and load_limits.band_high are percentages above 0, band_low below band_high"
        for bad in ({"band_low": 90, "band_high": 90}, {"band_low": 95}, {"band_high": 60}, {"band_low": 0}, {"band_low": -5},
                    {"band_low": "70"}, {"band_low": True}, {"band_high": float("nan")}):
            with self.subTest(bad=bad):
                self.assertEqual(self.queue.band_problem({"load_limits": {**limits, **bad}}), problem)
        self.assertEqual(self.queue.band_problem({"load_limits": [70, 90]}), problem)

    def test_a_kind_without_a_configured_cap_has_no_slot_limit_and_a_cap_of_0_never_starts(self):
        many = [job(n, status="active", workdir=f"/a{n}") for n in range(1, 8)]
        self.assertEqual(self.decide([*many, job(8, kind="gui-dind")], slot_limits={}), {"j8": None})
        self.assertEqual(self.decide([*many, job(8)], slot_limits={"test": 7}), {"j8": "all 7 test slots taken"})
        self.assertEqual(self.decide([job(8, kind="swarm")], slot_limits={"swarm": 0}), {"j8": "all 0 swarm slots taken"})

    def test_load_counts_the_ram_in_use_plus_what_is_still_to_come(self):
        limits = {"cpu_percent": 90, "mem_percent": 90}
        reason = self.queue.load_reason
        self.assertIsNone(reason(limits, 50, 60, 29))
        self.assertEqual(reason(limits, 50, 60, 30), "RAM 60 % used + 30 % still to come reach the limit 90 %")
        self.assertIsNone(reason(limits, 50, 89, 0))
        self.assertEqual(reason(limits, 90, 10, 0), "CPU 90 % busy reaches the limit 90 %")

    def test_pending_ram_adds_what_active_jobs_have_not_taken_yet_and_seeds_an_unlearned_kind(self):
        history = _load(HISTORY)
        rows = [history_row(n, kind=kind, signature=f"w: {kind}", mem_before=20, mem_max=20 + share)
                for n, (kind, share) in enumerate([("a", 30)] * 5 + [("b", 25)] * 5 + [("c", 10)] * 5)]
        signatures, kinds = history.learn(rows, NOW, {"load_limits": {"mem_percent": 90, "cpu_percent": 90}})
        self.assertEqual(history.seed_ram(kinds), 30)
        self.assertEqual(history.seed_ram({}), 0)
        cmd = {"workdir": "/w"}
        fresh = {**job(2, kind="b"), **cmd, "cmd": "b"}
        young = {**job(1, kind="a", status="active", granted=NOW - 60), **cmd, "cmd": "a"}
        overshooting = {**job(5, kind="c", status="active", granted=NOW - 120), **cmd, "cmd": "c"}
        old = {**job(4, kind="c", status="active", granted=NOW - self.queue.RAMP_SECONDS), **cmd, "cmd": "c"}
        pending = self.queue.pending_ram
        self.assertEqual(pending([young, overshooting, old, fresh], "j2", signatures, kinds, self.sample(0, 50, 0)), 30 + 10 + 25)
        undated = {k: v for k, v in old.items() if k != "granted"}
        self.assertEqual(pending([undated, fresh], "j2", signatures, kinds, self.sample(0, 50, 0)), 10 + 25)
        unknown = {**job(3, kind="new"), **cmd, "cmd": "new"}
        self.assertEqual(pending([unknown], "j3", signatures, kinds, self.sample(0, 50, 0)), 30)
        self.assertEqual(pending([fresh], "j2", signatures, kinds, self.sample(0, 50, 12)), 25 + 12)

    def test_a_young_job_counts_only_what_it_has_not_added_since_its_grant(self):
        history = _load(HISTORY)
        rows = [history_row(n, kind="b", signature="w: b", mem_before=20, mem_max=45) for n in range(5)]
        signatures, kinds = history.learn(rows, NOW, {"load_limits": {"mem_percent": 90, "cpu_percent": 90}})
        fresh = {**job(2, kind="b"), "workdir": "/w", "cmd": "b"}

        def gate(seq: int, ram: float, granted_mem: float) -> dict:
            return {**job(seq, kind="g", status="active", granted=NOW - 60), "workdir": "/w", "cmd": "g",
                    "footprint": {"ram": ram, "cpu": 1}, "granted_mem": granted_mem}

        pending = self.queue.pending_ram
        self.assertEqual(pending([gate(1, 40, 10), fresh], "j2", signatures, kinds, self.sample(0, 10, 0)), 25 + 40)
        self.assertEqual(pending([gate(1, 40, 10), fresh], "j2", signatures, kinds, self.sample(0, 45, 0)), 25 + 5)
        self.assertEqual(pending([gate(1, 40, 10), fresh], "j2", signatures, kinds, self.sample(0, 60, 0)), 25)
        self.assertEqual(pending([gate(1, 40, 10), gate(3, 20, 30), fresh], "j2", signatures, kinds, self.sample(0, 45, 0)), 25 + 25)
        undated = {k: v for k, v in gate(1, 40, 10).items() if k != "granted_mem"}
        self.assertEqual(pending([undated, fresh], "j2", signatures, kinds, self.sample(0, 60, 0)), 25 + 40)
        ramp = self.queue.ramping_ram
        for mem in (70, 40, 20):
            with self.subTest(mem=mem):
                self.assertEqual(ramp([gate(1, 40, 70)], NOW, signatures, kinds, mem), 40)
        self.assertEqual(ramp([gate(1, 40, 70), {**undated, "id": "j3"}], NOW, signatures, kinds, 20), 80)
        self.assertEqual(self.queue.admitted_ram({"admits": [{"ram": 7, "expires": NOW + 1}, {"ram": 9, "expires": NOW}]}, NOW), 7)
        self.assertEqual(self.queue.admitted_ram({"entries": []}, NOW), 0)

    def test_the_live_load_adds_the_young_jobs_ramp_on_ram_and_cpu_and_the_admits(self):
        gate = {**job(1, kind="g", status="active", granted=NOW - 60), "workdir": "/w", "cmd": "g",
                "footprint": {"ram": 40, "cpu": 30}, "granted_mem": 10, "granted_cpu": 20}
        ramped = {**gate, "id": "j2", "granted": NOW - self.queue.RAMP_SECONDS}
        self.assertEqual(self.queue.live_load([gate, ramped], {}, {}, self.sample(30.0, 20.0, 5.0)), {"ram": 20 + 5 + 30, "cpu": 30 + 20})
        undated = {k: v for k, v in gate.items() if k != "granted_cpu"}
        self.assertEqual(self.queue.live_load([undated], {}, {}, self.sample(30.0, 20.0, 0.0)), {"ram": 20 + 30, "cpu": 30 + 30})

    def test_a_signature_names_the_repository_every_worktree_shares(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            main = base / "skills"
            main.mkdir()
            identity = {**os.environ, "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "T",
                        "GIT_COMMITTER_EMAIL": "t@x", "GIT_CONFIG_NOSYSTEM": "1"}
            for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"], ["worktree", "add", "-q", str(base / "wt")]):
                subprocess.run(["git", *args], cwd=main, env=identity, check=True, capture_output=True)
            def qualified(workdir: Path, argv: list[str]) -> str:
                return self.queue.aliases(str(workdir), argv, None)[0]

            self.assertEqual(qualified(main, ["make", "test"]), "skills: make test")
            self.assertEqual(qualified(base / "wt", ["make", "test"]), "skills: make test")
            plain = base / "plain"
            plain.mkdir()
            self.assertEqual(qualified(plain, ["true"]), "plain: true")
            self.assertEqual(qualified(base / "gone", ["true"]), "gone: true")
            for argv, expected in {
                ("env", "TMPDIR=/t", "-i", "make", "test"): "make test",
                ("nice", "-n", "10", "make", "compose-deploy"): "make compose-deploy",
                ("timeout", "3600", "make", "lint"): "make lint",
                ("python3", "/s/gate.py", "hold", "--repo", ".", "--", "make", "verify-test"): "make verify-test",
                ("python3", "/s/operator.py", "granted", "operator/x", "--dir", "/a", "--check", "manual", "--",
                 "zsh", "-ic", "make -C /a/core compose-deploy"): "make compose-deploy",
                ("bash", "-c", "cd core && make test 2>&1 | tee /tmp/log"): "make test",
                ("python3", "/s/x.py", "--"): "x.py",
                ("bash", "-c", "set -e; make verify-test"): "make verify-test",
                ("bash", "-c", "source .venv/bin/activate && make test"): "make test",
            }.items():
                with self.subTest(argv=argv):
                    self.assertEqual(qualified(plain, list(argv)), f"plain: {expected}")
            module = ["python3", "-m", "pytest", "--", "tests/"]
            self.assertEqual(self.queue.command_words(module), module)
            single = ["env", "PYTHONDONTWRITEBYTECODE=1", "/v/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                      "tests/unit/test_x.py"]
            self.assertEqual(qualified(plain, single), "plain: pytest files=1")
            self.assertEqual(self.queue.aliases(str(plain), single, None),
                             ("plain: pytest files=1", "plain: pytest no:cacheprovider"))
            self.assertEqual(self.queue.aliases(str(plain), ["make", "test"], None), ("plain: make test",))

    def test_a_test_run_is_named_by_the_files_or_paths_it_names_and_its_xdist_workers(self):
        nine = [f"tests/unit/test_{n}.py" for n in range(9)]
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("tests/test_x.py", "tree/a/test_main.py", "tree/b/test_main.py", "a/x/test_main.py",
                         "a/y/test_main.py"):
                (Path(tmp) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / name).write_text("", encoding="utf-8")

            def runner(argv: list[str], cwd: str | None) -> str | None:
                return self.queue.runner_signature(self.queue.command_words(argv), argv, cwd)

            discover = ["python3", "-m", "unittest", "discover"]
            self.assertEqual(runner([*discover, "-s", "tests", "-p", "test_x.py"], tmp), "unittest files=1")
            self.assertEqual(runner(["env", "-C", "tree", "env", "--chdir=a", *discover, "-p", "test_main.py"], tmp),
                             "unittest files=1")
            self.assertEqual(runner([*discover, "-s", "tree", "-p", "test_main.py"], tmp), "unittest paths=1")
            self.assertEqual(runner([*discover, "-s", "tree", "-p", "test_main.py"], None), "unittest files=1")
            self.assertEqual(runner([*discover, "-s", "nowhere", "-p", "test_main.py"], tmp), "unittest files=1")
            self.assertEqual(runner([*discover, "-s", "nowhere", "-p", "test_*.py"], tmp), "unittest paths=1")
            there = ("env", "-C", tmp, "python3", "-m", "unittest", "discover")
            for argv, expected in {
                ("python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/unit/test_x.py"): "pytest files=1",
                ("pytest", "tests/unit/test_x.py::TestA::test_b", "-k", "a or b"): "pytest files=1",
                ("python3", "-m", "pytest", "-q", "-p", "no:cacheprovider", *nine): "pytest files=9",
                ("python3", "-m", "pytest", "tests/unit", "tests/integration", "-p", "no:cacheprovider"): "pytest paths=2",
                ("pytest", "tests/unit/test_x.py", "tests/lint"): "pytest paths=2",
                ("python3", "-m", "pytest", "-q"): "pytest paths=0",
                ("pytest", "-n", "auto", "tests/x.py"): "pytest files=1 workers=auto",
                ("pytest", "-n4", "tests/"): "pytest paths=1 workers=4",
                ("pytest", "-n=4", "tests/x.py"): "pytest files=1 workers=4",
                ("pytest", "--numprocesses", "6", "tests/x.py"): "pytest files=1 workers=6",
                ("py.test", "--numprocesses=8"): "pytest paths=0 workers=8",
                ("env", "PYTEST_ADDOPTS=-q -n 4", "pytest", "tests/x.py"): "pytest files=1 workers=4",
                ("env", "PYTEST_ADDOPTS=-n 4", "pytest", "-n", "2", "tests/x.py"): "pytest files=1 workers=2",
                (*there, "-s", "tests", "-p", "test_x.py"): "unittest files=1",
                (*there, "--start-directory", "tests", "--pattern", "test_x.py"): "unittest files=1",
                (*there, "-s", "tree", "-p", "test_main.py"): "unittest paths=1",
                (*there, "-s", "tests", "-p", "test_gone.py"): "unittest paths=1",
                (*there, "-s", "tests", "-p", "test_*.py"): "unittest files=1",
                (*there, "-s", "tree", "-p", "test_*.py"): "unittest paths=1",
                (*there, "-s", "tests"): "unittest paths=0",
                ("python3", "-m", "unittest", "-v", "tests.test_queue", "tests.test_watch"): "unittest files=2",
                ("python3", "-m", "unittest"): "unittest paths=0",
            }.items():
                with self.subTest(argv=argv):
                    self.assertEqual(runner(list(argv), "/"), expected)
        for argv in (["make", "test"], ["python3", "/s/gate.py", "run"], ["python3", "-c", "print(1)"], ["true"]):
            with self.subTest(argv=argv):
                self.assertIsNone(self.queue.runner_signature(argv, argv, "/"))

    def test_an_active_entry_keeps_the_footprint_it_was_granted_on_while_history_moves(self):
        history = _load(HISTORY)
        rows = [history_row(n, signature="w: make test", mem_max=70, cpu_max=90) for n in range(5)]
        signatures, kinds = history.learn(rows, NOW, {"load_limits": {"mem_percent": 90, "cpu_percent": 90}})
        granted = {"ram": 12.0, "cpu": 30.0}
        running = {**job(1, status="active", granted=NOW - 60), "workdir": "/w", "cmd": "make test", "footprint": granted}
        self.assertEqual(self.queue.footprint(running, signatures, kinds), granted)
        unlearned = {**running, "footprint": None}
        self.assertIsNone(self.queue.footprint(unlearned, signatures, kinds))
        waiting = {**running, "status": "waiting"}
        self.assertEqual(self.queue.footprint(waiting, signatures, kinds), {"ram": 50, "cpu": 80})
        older = {k: v for k, v in running.items() if k != "footprint"}
        self.assertEqual(self.queue.footprint(older, signatures, kinds), {"ram": 50, "cpu": 80})
        self.assertEqual(self.queue.pending_ram([running], "j1", signatures, kinds, self.sample(0, 50, 0)), 12 + 12)

    def test_an_active_entry_an_older_queue_granted_never_books_less_than_that_queue_did(self):
        history = _load(HISTORY)
        light = [history_row(n, kind="test-nostack", signature="w: gate.py hold", mem_max=23, cpu_max=22) for n in range(5)]
        heavy = [history_row(n + 5, kind="quality-high", signature="w: gate.py hold", mem_max=60, cpu_max=80) for n in range(5)]
        signatures, kinds = history.learn([*light, *heavy], NOW, {"load_limits": {"mem_percent": 90, "cpu_percent": 90},
                                                                  "light_kinds": ["test-nostack"]})
        landed = {**job(1, kind="test-nostack", status="active", granted=NOW - 60), "workdir": "/w",
                  "cmd": "python3 /x/gate.py hold --repo ."}
        self.assertEqual(self.queue.footprint(landed, signatures, kinds), {"ram": 40, "cpu": 41})
        self.assertEqual(self.queue.footprint({**landed, "status": "waiting"}, signatures, kinds), {"ram": 3, "cpu": 12})
        self.assertEqual(self.queue.footprint({**landed, "footprint": {"ram": 3, "cpu": 12}}, signatures, kinds),
                         {"ram": 3, "cpu": 12})
        self.assertIsNone(self.queue.footprint({**landed, "kind": "gui-dind"}, signatures, kinds))

    def test_memory_stage_stop_blocks_every_job_and_warn_none(self):
        entries = [job(1, need_gb=0), job(2, task="work/b")]
        self.assertEqual(set(self.decide(entries, memory="stop").values()), {"memory stage stop"})
        self.assertEqual(self.decide(entries, memory="warn"), {"j1": None, "j2": None})

    def test_hotfix_goes_first_then_rank_then_arrival_and_unknown_tasks_last(self):
        entries = [
            job(1, task="work/c"), job(2, task="work/gone"), job(3), job(4), job(5, task="work/c", hotfix="fix-1"),
        ]
        self.assertEqual(list(self.decide(entries)), ["j5", "j3", "j4", "j1", "j2"])

    def test_each_whole_hour_waited_moves_one_rank_up(self):
        fresh = job(1)
        aged = job(2, task="work/c", enqueued=NOW - 3 * HOUR)
        almost = job(3, task="work/b", enqueued=NOW - HOUR + 1)
        self.assertEqual(list(self.decide([fresh, aged, almost])), ["j2", "j1", "j3"])
        tied = job(4, task="work/c", enqueued=NOW - 2 * HOUR)
        self.assertEqual(list(self.decide([tied, fresh])), ["j1", "j4"])

    def test_the_agent_order_breaks_ties_of_equal_rank_only(self):
        entries = [job(1, name="Beta"), job(2, name="Alpha"), job(3, task="work/b", name="Alpha"), job(4, name="Stranger")]
        self.assertEqual(list(self.decide(entries)), ["j1", "j2", "j4", "j3"])
        self.assertEqual(list(self.decide(entries, agents={"Alpha": 0, "Beta": 1})), ["j2", "j1", "j4", "j3"])
        tied = [job(5, task="work/b", name="Beta", enqueued=NOW - HOUR), job(6, name="Alpha")]
        self.assertEqual(list(self.decide(tied)), ["j5", "j6"])
        self.assertEqual(list(self.decide(tied, agents={"Alpha": 0, "Beta": 1})), ["j6", "j5"])

    def test_an_exclusive_kind_runs_only_beside_light_kinds_in_both_directions(self):
        gates = {"exclusive": {"quality-high", "test"}, "light": {"test-nostack"}}
        slots = {"slot_limits": {"quality-high": 1, "iteration": 2, "test-nostack": 2}}
        gate, deploy, light = job(1, kind="quality-high", status="active"), job(2, kind="iteration", workdir="/d"), job(3, kind="test-nostack", workdir="/l")
        self.assertEqual(self.decide([gate, deploy, light], **slots), {"j2": None, "j3": None})
        self.assertEqual(
            self.decide([gate, deploy, light], **slots, **gates),
            {"j2": "quality-high runs only beside test-nostack", "j3": None},
        )
        running, waiting = job(2, kind="iteration", status="active", workdir="/d"), job(1, kind="quality-high")
        self.assertEqual(
            self.decide([running, waiting], **slots, **gates),
            {"j1": "quality-high runs only beside test-nostack, but iteration runs"},
        )

    def test_r5_an_exclusive_entry_kept_out_by_a_running_job_holds_back_lower_non_light_entries_at_once(self):
        gates = {
            "exclusive": {"quality-high"}, "light": {"test-nostack"},
            "slot_limits": {"quality-high": 1, "iteration": 2, "test-nostack": 2},
        }
        running = job(1, kind="iteration", status="active")
        gate, deploy, light = job(2, kind="quality-high"), job(3, kind="iteration", task="work/b"), job(4, kind="test-nostack", task="work/c")
        held = {"j2": "quality-high runs only beside test-nostack, but iteration runs", "j3": "drained for j2", "j4": None}
        verdicts, drain, _ = self.run_pass([running, gate, deploy, light], **gates)
        self.assertEqual((verdicts, drain), (held, None))
        self.assertEqual(self.decide([running, gate, deploy, light], drain="j2", **gates), held)
        greedy = {"j1": {"ram": 30, "cpu": 30}, "j2": {"ram": 40, "cpu": 40}, "j3": {"ram": 5, "cpu": 5}, "j4": {"ram": 30, "cpu": 5}}
        self.assertEqual(self.decide([running, gate, deploy, light], footprints=greedy, **gates)["j4"], None)
        self.assertEqual(self.decide([running, gate, deploy, light], footprints=greedy | {"j4": {"ram": 40, "cpu": 70}}, **gates)["j4"],
                         "reserved for j2")
        self.assertEqual(
            self.decide([gate, deploy, light], **gates),
            {"j2": None, "j3": "quality-high runs only beside test-nostack", "j4": None},
        )

    def test_the_slot_limit_counts_active_jobs_per_kind(self):
        verdicts = self.decide([job(1, kind="deploy", status="active"), job(2, kind="deploy"), job(3)])
        self.assertEqual(verdicts, {"j2": "all 1 deploy slots taken", "j3": None})

    def test_a_higher_waiter_is_granted_virtually_before_a_lower_one(self):
        verdicts = self.decide([job(1, task="work/b", kind="deploy"), job(2, kind="deploy")])
        self.assertEqual(verdicts, {"j2": None, "j1": "all 1 deploy slots taken"})

    def test_a_waiter_that_stopped_polling_reserves_nothing_and_the_next_one_is_granted(self):
        behind = job(3, task="work/b", kind="deploy", polled=NOW)
        verdicts = self.decide([job(2, kind="deploy", polled=NOW - 61), behind])
        self.assertEqual(verdicts, {"j3": None, "j2": "no poll for 61 s; reserves nothing until it polls again"})
        for polling in (job(2, kind="deploy", polled=NOW - 59), job(2, kind="deploy")):
            self.assertEqual(self.decide([polling, behind]), {"j2": None, "j3": "all 1 deploy slots taken"})

    def test_a_silent_waiter_rejoins_at_the_back_once_it_polls_again(self):
        data = {"seq": 7, "entries": []}
        silent = job(2, polled=NOW - 61, enqueued=NOW - 2 * HOUR)
        self.queue.rejoin(data, silent, NOW)
        self.assertEqual((silent["seq"], silent["enqueued"], silent["polled"], data["seq"]), (8, NOW, NOW, 8))
        polling = job(3, polled=NOW - 30, enqueued=NOW - HOUR)
        self.queue.rejoin(data, polling, NOW)
        self.assertEqual((polling["seq"], polling["enqueued"], polling["polled"], data["seq"]), (3, NOW - HOUR, NOW, 8))

    def test_a_smaller_job_backfills_past_a_big_head_the_disk_floor_blocks(self):
        big, small = job(1, need_gb=50), job(2, task="work/b", need_gb=5)
        verdicts, drain, _ = self.run_pass([big, small], free_gb=40.0)
        self.assertEqual(verdicts, {"j1": "50 GB would cut into the 10 GB floor", "j2": None})
        self.assertIsNone(drain)
        self.assertIsNone(self.decide([small], free_gb=40.0)["j2"])
        running = job(3, need_gb=25, status="active")
        self.assertIsNone(self.decide([running, job(4, need_gb=5)], free_gb=40.0)["j4"])
        self.assertIsNotNone(self.decide([running, job(4, need_gb=6)], free_gb=40.0)["j4"])

    def test_warn_admits_only_jobs_without_disk_and_stop_admits_none(self):
        entries = [job(1, need_gb=0), job(2, task="work/b")]
        verdicts = self.decide(entries, stage="warn")
        self.assertEqual(verdicts, {"j1": None, "j2": "disk stage warn admits only jobs that need no disk"})
        for stage in ("stop", "critical"):
            with self.subTest(stage=stage):
                self.assertEqual(set(self.decide(entries, stage=stage).values()), {f"disk stage {stage}"})

    def test_radio_silence_blocks_every_job(self):
        verdicts = self.decide([job(1, need_gb=0), job(2)], silenced=True)
        self.assertEqual(set(verdicts.values()), {"radio silence"})

    def test_a_busy_workdir_blocks_a_second_job_there(self):
        verdicts = self.decide([
            job(1, workdir="/w", status="active"), job(2, workdir="/w"), job(3, workdir="/x"),
            job(4, task="work/b", workdir="/x"),
        ])
        self.assertEqual(verdicts, {"j2": "waits in line behind j1", "j3": None, "j4": "waits in line behind j3"})

    def test_a_hotfix_the_host_load_holds_back_holds_back_every_entry_after_it_and_a_normal_one_does_not(self):
        load = "RAM 55 % used + 42 % still to come reach the limit 90 %"
        hotfix, light = job(1, hotfix="main-red"), job(2, task="work/b")
        self.assertEqual(self.decide([hotfix, light], loaded={"j1": load}), {"j1": load, "j2": "waits behind hotfix j1"})
        self.assertEqual(self.decide([job(1), light], loaded={"j1": load}), {"j1": load, "j2": None})
        self.assertEqual(self.decide([hotfix, light]), {"j1": None, "j2": None})

    def test_r5_a_head_the_host_load_keeps_out_reserves_nothing_but_its_exclusivity_and_exclusive_kinds_share_no_line(self):
        load = "RAM 55 % used + 41 % still to come reach the limit 90 %"
        head, twin = job(1, kind="quality-high"), job(2, kind="quality-high", task="work/b")
        gate, light = job(3, task="work/b"), job(4, kind="test-nostack", task="work/c")
        shares = {"j1": {"ram": 41, "cpu": 62}, "j2": {"ram": 41, "cpu": 62}, "j3": {"ram": 20, "cpu": 40}, "j4": {"ram": 6, "cpu": 40}}
        rules = {"slot_limits": {"quality-high": 1, "test": 5, "test-nostack": 6}, "exclusive": {"quality-high", "test"}, "light": {"test-nostack"}}
        loaded = {"j1": load, "j2": load}
        line = {"j2": load, "j3": "waits behind exclusive j1", "j4": None}
        self.assertEqual(self.decide([head, twin, gate, light], loaded=loaded, footprints=shares, **rules), {"j1": load, **line})
        running = job(5, kind="test-nostack", task="work/c", status="active")
        self.assertEqual(
            self.decide([running, head, twin, gate, light], loaded=loaded, footprints=shares | {"j5": {"ram": 6, "cpu": 11}}, **rules),
            {"j1": load, **line},
        )

    def test_a_blocked_entry_reserves_nothing_for_light_and_heavy_kinds_alike(self):
        rules = {"slot_limits": {"test": 5, "test-nostack": 5, "deploy": 1}, "light": {"test-nostack"}}
        with self.subTest("band"):
            running, head, twin = job(1, status="active"), job(2), job(3, task="work/b")
            light, heavy = job(4, kind="test-nostack", task="work/c", need_gb=0), job(5, task="work/c")
            shares = {
                "j1": {"ram": 30, "cpu": 50}, "j2": {"ram": 50, "cpu": 60}, "j3": {"ram": 50, "cpu": 60},
                "j4": {"ram": 6, "cpu": 11}, "j5": {"ram": 5, "cpu": 5},
            }
            self.assertEqual(self.decide([running, head, twin, light, heavy], footprints=shares, **rules), {
                "j2": "would reach 80 % RAM > 75 %, would reach 110 % CPU > 100 %",
                "j3": "would reach 80 % RAM > 75 %, would reach 110 % CPU > 100 %",
                "j4": None,
                "j5": None,
            })
        with self.subTest("disk"):
            big, small, late = job(1, need_gb=50), job(2, kind="test-nostack", task="work/b", need_gb=0), job(3, task="work/c", need_gb=5)
            self.assertEqual(self.decide([big, small, late], free_gb=40.0, **rules), {
                "j1": "50 GB would cut into the 10 GB floor", "j2": None, "j3": None,
            })
        with self.subTest("a granted light counts for every later entry"):
            running = job(1, status="active")
            first, second = job(2, kind="test-nostack", need_gb=0), job(3, kind="test-nostack", task="work/b", need_gb=0)
            heavy = job(4, task="work/c")
            shares = {"j1": {"ram": 10, "cpu": 60}, "j2": {"ram": 0, "cpu": 30}, "j3": {"ram": 0, "cpu": 30}, "j4": {"ram": 5, "cpu": 5}}
            self.assertEqual(self.decide([running, first, second, heavy], footprints=shares, **rules), {
                "j2": None, "j3": "would reach 120 % CPU > 100 %", "j4": None,
            })
        with self.subTest("a head the host load keeps out while a job runs"):
            load = "RAM 55 % used + 41 % still to come reach the limit 90 %"
            running, head = job(1, kind="test-nostack", status="active", need_gb=0), job(2, kind="deploy")
            heavy, light = job(3, task="work/b"), job(4, kind="test-nostack", task="work/c", need_gb=0)
            shares = {"j1": {"ram": 0, "cpu": 10}, "j2": {"ram": 0, "cpu": 60}, "j3": {"ram": 0, "cpu": 40}, "j4": {"ram": 0, "cpu": 40}}
            self.assertEqual(self.decide([running, head, heavy, light], loaded={"j2": load}, footprints=shares, **rules), {
                "j2": load, "j3": None, "j4": None,
            })
