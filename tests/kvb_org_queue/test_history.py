from __future__ import annotations

import argparse
import tempfile
import unittest
from pathlib import Path

from kvb_org_queue.support import HISTORY, NOW, QUEUE, _load, everywhere, history_row


class TestHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = _load(HISTORY)

    def learn(self, rows: list[dict]) -> tuple[dict, dict]:
        return self.history.learn(rows, NOW, {"load_limits": {"mem_percent": 80, "cpu_percent": 90},
                                              "light_kinds": ["test-nostack"]})

    def test_signature_names_a_command_apart_from_paths_options_and_variables(self):
        cases = {
            ("make", "-C", "/repo", "-j4", "VAR=1", "compose-deploy", "apps=x"): "make compose-deploy",
            ("/usr/bin/make", "-j", "8", "-f", "Other.mk", "test"): "make test",
            ("make", "-k"): "make",
            ("python3", "/s/kvb-check-gate/scripts/gate.py", "run", "--repo", ".", "--target", "test"): "gate.py run",
            ("/usr/bin/python3.14", "-u", "x.py", "--flag", "sub"): "x.py sub",
            ("python3", "-m", "unittest", "tests.test_queue"): "unittest tests.test_queue",
            ("python3", "-c", "print(1)"): "python3 -c",
            ("bash", "scripts/install.sh"): "install.sh",
            ("python3", "/s/security.py", "--repo", "/w/.worktrees/fix/a", "--base", "HEAD"): "security.py",
            ("docker", "compose", "up", "-d"): "docker compose",
            ("/bin/true",): "true",
        }
        for argv, expected in cases.items():
            with self.subTest(argv=argv):
                self.assertEqual(self.history.signature(list(argv)), expected)

    def test_learn_waits_for_min_runs_inside_the_30_day_window(self):
        four = [history_row(n) for n in range(4)]
        signatures, kinds = self.learn(four)
        self.assertEqual((signatures["test", "make test"]["runs"], signatures["test", "make test"]["need_gb"]), (4, None))
        self.assertEqual((kinds["test"]["runs"], kinds["test"]["limit"]), (4, None))
        stale = history_row(4, end=NOW - self.history.WINDOW_SECONDS - 1)
        self.assertIsNone(self.learn([*four, stale])[0]["test", "make test"]["need_gb"])
        signatures, kinds = self.learn([*four, history_row(4, end=NOW - self.history.WINDOW_SECONDS)])
        self.assertEqual((signatures["test", "make test"]["need_gb"], signatures["test", "make test"]["minutes"]), (2, 10))
        self.assertEqual(kinds["test"]["limit"], 2)

    def test_learn_needs_the_p90_disk_plus_one_gb_and_takes_the_median_minutes(self):
        runs = zip((4, 1, 10, 3, 2), (5, 9, 7, 1, 30))
        rows = [history_row(n, disk_gb=gb, minutes=m) for n, (gb, m) in enumerate(runs)]
        stats = self.learn(rows)[0]["test", "make test"]
        self.assertAlmostEqual(stats["disk_gb"], 7.6)
        self.assertEqual((stats["need_gb"], stats["minutes"]), (9, 7))

    def test_a_signature_learns_per_kind_once_the_kind_has_its_own_runs_and_over_every_kind_until_then(self):
        heavy = [history_row(n, mem_max=60, cpu_max=95, disk_gb=9) for n in range(5)]
        light = [history_row(n + 5, kind="test-nostack", mem_max=21, cpu_max=12, disk_gb=0) for n in range(5)]
        signatures, kinds = self.learn([*heavy, *light])
        footprint, need, tests = self.history.footprint, self.history.need_gb, ("make test",)
        self.assertEqual(footprint("test-nostack", tests, signatures, kinds), {"ram": 1, "cpu": 2})
        self.assertEqual(footprint("test", tests, signatures, kinds), {"ram": 40, "cpu": 85})
        self.assertEqual((need(signatures, kinds, "test-nostack", tests), need(signatures, kinds, "test", tests)), (1, 10))
        self.assertEqual(need(signatures, kinds, "deploy", tests), 10)
        self.assertIsNone(need(signatures, kinds, "test", ("make lint",)))
        other = [history_row(n + 10, kind="test-nostack", signature="true", mem_max=20, cpu_max=10) for n in range(5)]
        signatures, kinds = self.learn([*heavy, *light[:4], *other])
        self.assertEqual(footprint("test-nostack", tests, signatures, kinds), {"ram": 40, "cpu": 85})

    def test_a_shape_below_min_runs_books_the_largest_of_its_kind_and_every_alias_so_it_never_under_reserves(self):
        heavy = [history_row(n, mem_max=60, cpu_max=95) for n in range(2)]
        light = [history_row(n + 2, kind="test-nostack", mem_max=21, cpu_max=12) for n in range(5)]
        lint = [history_row(n + 7, signature="make lint", mem_max=50, cpu_max=60) for n in range(5)]
        signatures, kinds = self.learn([*heavy, *light, *lint])
        self.assertEqual(self.history.footprint("test", ("make test",), signatures, kinds), {"ram": 40, "cpu": 50})
        heavy = [history_row(n, mem_max=60, cpu_max=95) for n in range(5)]
        tiny = [history_row(n + 5, kind="test-nostack", signature="true", mem_max=21, cpu_max=11) for n in range(5)]
        signatures, kinds = self.learn([*heavy, *light[:2], *tiny])
        self.assertEqual(self.history.footprint("test-nostack", ("make test",), signatures, kinds), {"ram": 40, "cpu": 85})

    def test_a_new_signature_without_runs_learns_from_the_rows_older_queues_wrote_under_its_old_signature(self):
        old, new = "core: pytest no:cacheprovider", "core: pytest files=1"
        legacy = [history_row(n, kind="test-nostack", signature=old, mem_max=35, cpu_max=70, disk_gb=4) for n in range(5)]
        tiny = [history_row(n + 5, kind="test-nostack", signature="true", mem_max=21, cpu_max=11, disk_gb=0) for n in range(5)]
        signatures, kinds = self.learn([*legacy, *tiny])
        footprint, need = self.history.footprint, self.history.need_gb
        self.assertEqual(footprint("test-nostack", (new, old), signatures, kinds), {"ram": 15, "cpu": 60})
        self.assertEqual(need(signatures, kinds, "test-nostack", (new, old)), 5)
        self.assertEqual(footprint("test-nostack", (new,), signatures, kinds)["ram"], kinds["test-nostack"]["ram_share"])
        fresh = [history_row(n + 10, kind="test-nostack", signature=new, legacy_signature=old, mem_max=21, cpu_max=12,
                             disk_gb=0) for n in range(5)]
        signatures, kinds = self.learn([*legacy, *tiny, *fresh])
        self.assertEqual(footprint("test-nostack", (new, old), signatures, kinds), {"ram": 1, "cpu": 2})
        self.assertEqual(need(signatures, kinds, "test-nostack", (new, old)), 1)
        self.assertEqual(signatures[self.history.ANY_KIND, old]["runs"], 5)

    def test_a_heavy_kind_never_books_less_than_the_queue_before_the_per_kind_learning_and_a_light_one_may(self):
        gate, plain, suite = "w: gate.py hold", "core: pytest no:cacheprovider", "core: pytest paths=1"
        shared = [history_row(n, signature=gate, mem_max=40, cpu_max=30, disk_gb=2) for n in range(5)]
        shared += [history_row(n + 5, kind="quality-high", signature=gate, mem_max=80, cpu_max=70, disk_gb=9)
                   for n in range(5)]
        diluted = [history_row(n, signature=plain, mem_max=50, cpu_max=40, disk_gb=6) for n in range(5)]
        diluted += [history_row(n + 5, signature="core: make lint", mem_max=25, cpu_max=15, disk_gb=0) for n in range(50)]
        diluted += [history_row(n + 55, kind="test-nostack", signature="core: pytest files=1", legacy_signature=plain,
                                mem_max=21, cpu_max=11, disk_gb=0) for n in range(60)]
        booked_at_7c0872e = [
            (shared, "test", (gate,), {"ram": 60, "cpu": 40}, 10),
            (shared, "quality-high", (gate,), {"ram": 60, "cpu": 40}, 10),
            (diluted, "test", (suite, plain), {"ram": 30, "cpu": 30}, 7),
        ]
        for rows, kind, aliases, old, old_need in booked_at_7c0872e:
            with self.subTest(kind=kind, aliases=aliases):
                signatures, kinds = self.learn(rows)
                for booked in (self.history.footprint, self.history.ceiling):
                    new = booked(kind, aliases, signatures, kinds)
                    self.assertTrue(all(new[resource] >= old[resource] for resource in old), (booked.__name__, new))
                self.assertGreaterEqual(self.history.need_gb(signatures, kinds, kind, aliases), old_need)
        signatures, kinds = self.learn(diluted)
        light = ("core: pytest files=1", plain)
        self.assertEqual(self.history.footprint("test-nostack", light, signatures, kinds), {"ram": 1, "cpu": 1})
        self.assertEqual(self.history.need_gb(signatures, kinds, "test-nostack", light), 1)
        xdist = "core: pytest paths=1 workers=auto"
        signatures, kinds = self.learn([history_row(n, signature=xdist, disk_gb=25) for n in range(5)])
        self.assertEqual(self.history.need_gb(signatures, kinds, "test", (xdist, "core: pytest auto")), 26)
        self.assertEqual(self.history.need_gb(signatures, kinds, "test", (suite, plain)), 26)

    def test_a_new_operator_row_books_what_its_kind_took_and_every_other_kind_its_seed(self):
        rows = [history_row(n, kind=kind, signature=f"rows: bash x{n}.sh", disk_gb=gb) for kind in ("operator", "docker") for n, gb in enumerate((0, 0, 0.1, 0.2, 12))]
        signatures, kinds = self.learn(rows)
        self.assertIsNone(self.history.need_gb(signatures, kinds, "operator", ("rows: bash new.sh", "rows: bash new.sh")))
        rowed = self.history.hubrows.learned_gb
        self.assertEqual([rowed(kind, kinds) for kind in ("operator", "docker", "deploy")], [kinds["operator"]["need_gb"], None, None])
        self.assertGreater(rowed("operator", kinds), 1)
        self.assertIsNone(rowed("operator", self.learn(rows[:4])[1]))
        queue = _load(QUEUE)
        for asked, known, booked in ((None, rows, kinds["operator"]["need_gb"]), (None, rows[:4], 10), (40, rows, 40)):
            with self.subTest(asked=asked, known=len(known)), everywhere(queue, "learned", return_value=self.learn(known)):
                hold = argparse.Namespace(need_gb=asked, kind="operator", max_gb=None, seed_gb=None)
                self.assertEqual(queue.hold_need(hold, {"slot_need_gb": {"operator": 10}}, ("rows: bash new.sh", "rows: bash new.sh")), booked)

    def test_a_command_without_its_own_history_books_its_tool_pooled_over_every_repository_not_the_seed(self):
        rows = [history_row(n, signature=f"repo{n}: pytest files={n}", disk_gb=0.2) for n in range(5)]
        rows += [history_row(n + 5, signature=f"repo{n}: make test", disk_gb=0.2) for n in range(5)]
        signatures, kinds = self.learn(rows)
        need = self.history.need_gb
        self.assertEqual(need(signatures, kinds, "test", ("fresh: pytest paths=1", "fresh: pytest")), 2)
        self.assertIsNone(need(signatures, kinds, "test", ("fresh: make test", "fresh: make test")))
        self.assertIsNone(need(signatures, kinds, "test", ("fresh: unittest discover", "fresh: unittest")))
        self.assertIsNone(need(self.learn(rows[:4])[0], kinds, "test", ("fresh: pytest", "fresh: pytest")))

    def test_a_neighbours_cpu_spike_in_one_row_does_not_lift_the_learned_cpu_share(self):
        rows = [*(history_row(n, cpu_before=10, cpu_max=12) for n in range(4)), history_row(4, cpu_before=10, cpu_max=90)]
        signatures, kinds = self.learn(rows)
        self.assertEqual((signatures["test", "make test"]["cpu_share"], kinds["test"]["cpu_share"]), (2, 2))
        self.assertEqual(kinds["test"]["ram_share"], 10)
        ram = [history_row(n, mem_before=20, mem_max=20 + share) for n, share in enumerate((5, 5, 10, 15, 15))]
        self.assertAlmostEqual(self.learn(ram)[0]["test", "make test"]["ram_share"], 15)

    def test_learn_fits_the_slot_limit_between_the_median_load_and_the_load_limits(self):
        loads = ((10, 5), (20, 5), (20, 10), (30, 15), (40, 15))
        rows = [history_row(n, mem_before=before, mem_max=before + share) for n, (before, share) in enumerate(loads)]
        kind = self.learn(rows)[1]["test"]
        self.assertEqual((kind["ram_share"], kind["cpu_share"], kind["limit"]), (15, 30, 2))
        idle_cpu = [{**row, "cpu_max": row["cpu_before"]} for row in rows]
        self.assertEqual(self.learn(idle_cpu)[1]["test"]["limit"], 4)
        idle = [{**row, "mem_max": row["mem_before"]} for row in idle_cpu]
        self.assertEqual(self.learn(idle)[1]["test"]["limit"], 60)
        crowded = [history_row(n, mem_before=90, mem_max=95) for n in range(5)]
        self.assertEqual(self.learn(crowded)[1]["test"]["limit"], 1)

    def test_a_light_command_of_a_heavy_kind_and_an_unlearned_one_are_not_booked_at_the_heaviest_share(self):
        light, heavy = {"runs": 5, "ram_share": 3.3, "cpu_share": 4}, {"runs": 5, "ram_share": 42.6, "cpu_share": 93.5}
        signatures = {
            ("test", "skills: make test"): light, (self.history.ANY_KIND, "skills: make test"): light,
            ("test", "gate.py hold"): heavy, (self.history.ANY_KIND, "gate.py hold"): heavy,
        }
        kinds = {"test": {"ram_share": 35.2, "cpu_share": 83.6, "light": False},
                 "test-nostack": {"ram_share": 5.6, "cpu_share": 73.8, "light": True}}
        footprint = self.history.footprint
        self.assertEqual(footprint("test", ("skills: make test",), signatures, kinds), {"ram": 3.3, "cpu": 4})
        self.assertEqual(footprint("test-nostack", ("core: docker build",), signatures, kinds), {"ram": 5.6, "cpu": 73.8})

    def test_footprint_takes_the_learned_signature_else_the_kind_at_least_the_minimum_and_none_for_a_new_kind(self):
        small = [history_row(n, signature="make test", mem_max=25, cpu_max=20) for n in range(5)]
        big = [
            history_row(n + 5, kind="quality-high", signature="make verify-test", mem_max=80, cpu_max=90)
            for n in range(5)
        ]
        idle = [history_row(n + 10, kind="idle", signature="true", mem_max=20, cpu_max=5) for n in range(5)]
        signatures, kinds = self.learn([*small, *big, *idle])
        footprint = self.history.footprint
        self.assertEqual(footprint("test", ("make test",), signatures, kinds), {"ram": 5, "cpu": 10})
        self.assertEqual(footprint("quality-high", ("make verify-test",), signatures, kinds), {"ram": 60, "cpu": 80})
        self.assertEqual(footprint("test", ("make verify-test",), signatures, kinds), {"ram": 60, "cpu": 80})
        self.assertEqual(footprint("test", ("make unseen",), signatures, kinds), {"ram": 5, "cpu": 10})
        self.assertEqual(footprint("idle", ("true",), signatures, kinds), {"ram": 1, "cpu": 1})
        self.assertIsNone(footprint("gui-dind", ("make test-up",), signatures, kinds))
        signatures, kinds = self.learn(small[:4])
        self.assertIsNone(footprint("test", ("make test",), signatures, kinds))

    def test_the_ram_cap_lowers_what_footprint_and_ceiling_book_and_leaves_the_learned_shares_raw(self):
        small = [history_row(n, signature="make test", mem_max=25, cpu_max=20) for n in range(5)]
        big = [history_row(n + 5, kind="quality-high", signature="make verify-test", mem_max=80, cpu_max=90) for n in range(5)]
        cfg = {"load_limits": {"mem_percent": 80, "cpu_percent": 90}, "ram_cap_percent": {"quality-high": 30, "test": 90}}
        signatures, kinds = self.history.learn([*small, *big], NOW, cfg)
        for booked in (self.history.footprint, self.history.ceiling):
            with self.subTest(booked=booked.__name__):
                self.assertEqual(booked("quality-high", ("make verify-test",), signatures, kinds), {"ram": 30, "cpu": 80})
                self.assertEqual(booked("test", ("make test",), signatures, kinds), {"ram": 5, "cpu": 10})
        self.assertEqual((kinds["quality-high"]["ram_share"], signatures["quality-high", "make verify-test"]["ram_share"]), (60, 60))
        self.assertEqual((kinds["quality-high"]["ram_cap"], kinds["test"]["ram_cap"]), (30, 90))
        signatures, kinds = self.learn([*small, *big])
        self.assertIsNone(kinds["quality-high"]["ram_cap"])
        self.assertEqual(self.history.footprint("quality-high", ("make verify-test",), signatures, kinds), {"ram": 60, "cpu": 80})

    def test_slot_limits_take_the_learned_limit_else_the_seed_and_a_smaller_cap(self):
        kinds = {"deploy": {"limit": 3}, "build": {"limit": None}}
        self.assertEqual(self.history.slot_limits(kinds, {"deploy": 2, "swarm": 0, "test": 9}, ["test", "gate"]), {
            "build": (1, "seed"), "deploy": (2, "capped by config"), "gate": (1, "seed"),
            "swarm": (0, "capped by config"), "test": (1, "seed"),
        })
        self.assertEqual(self.history.slot_limits(kinds, {"deploy": 5}, [])["deploy"], (3, "learned"))

    def test_row_keeps_the_extremes_and_floors_the_disk_taken_at_zero(self):
        samples = [
            {"free_gb": 50, "mem": 20, "cpu": 5}, {"free_gb": 47.5, "mem": 60, "cpu": 90},
            {"free_gb": 49, "mem": 30, "cpu": 1},
        ]
        row = self.history.row({"id": "j"}, NOW, NOW + 90, 3, samples, 2)
        self.assertEqual(row, {
            "id": "j", "start": NOW, "end": NOW + 90, "minutes": 1.5, "exit": 3, "free_before_gb": 50,
            "min_free_gb": 47.5, "disk_gb": 2.5, "mem_before": 20, "mem_max": 60, "cpu_before": 5, "cpu_max": 90,
            "concurrent": 2,
        })
        grown = self.history.row({"id": "j"}, NOW, NOW, 0, [samples[0], {**samples[0], "free_gb": 55}], 0)
        self.assertEqual(grown["disk_gb"], 0)

    def test_read_merges_the_files_by_id_and_skips_broken_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "a.jsonl", Path(tmp) / "b.jsonl"
            first.write_text('{"id": "x", "v": 1}\n{broken\n[1]\n', encoding="utf-8")
            second.write_text('{"id": "x", "v": 2}\n{"id": "y"}\n', encoding="utf-8")
            rows = self.history.read([first, second, Path(tmp) / "missing.jsonl"])
        self.assertEqual(rows, [{"id": "x", "v": 1}, {"id": "y"}])

    def test_eta_adds_the_remaining_and_the_waiting_median_minutes(self):
        signatures = self.learn([history_row(n) for n in range(5)])[0]
        eta = self.history.eta
        tests = ("test", ("make test",))
        self.assertEqual(eta(signatures, [(tests, NOW - 240)], [tests], NOW), 16)
        self.assertEqual(eta(signatures, [(tests, NOW - 900)], [], NOW), 0)
        self.assertEqual(eta(signatures, [], [], NOW), 0)
        self.assertIsNone(eta(signatures, [], [tests, ("test", ("true",))], NOW))
        self.assertEqual(eta(signatures, [], [("deploy", ("make test",))], NOW), 10)
