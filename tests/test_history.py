from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-org-queue" / "scripts"
NOW = 1_800_000_000.0
LIMITS = {"load_limits": {"cpu_percent": 95, "mem_percent": 85}}


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(f"{path.stem}_learning_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(seq: int, **fields: object) -> dict:
    return {
        "id": f"r{seq}", "kind": "test", "signature": "repo: make test", "workdir": "/w", "start": NOW - 600 + seq, "end": NOW + seq,
        "minutes": 10.0, "exit": 0, "free_before_gb": 50.0, "min_free_gb": 49.0, "disk_gb": 1.0, "mem_before": 70.0,
        "mem_max": 82.0, "cpu_before": 10.0, "cpu_max": 30.0, "concurrent": 0, **fields,
    }


def measured(seq: int, ram: float, cpu: float, booked: dict | None) -> dict:
    return run(seq, tree_ram=ram, tree_cpu=cpu, tree_rss_max=1, tree_cpu_s=1.0, **({} if booked is None else {"predicted": booked}))


class TestLearning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = _load(SCRIPTS / "history.py")
        cls.aimd = _load(SCRIPTS / "aimd.py")

    def kind(self, rows: list[dict]) -> dict:
        return self.history.learn(rows, NOW, LIMITS)[1]["test"]

    def test_a_kind_learns_from_its_jobs_own_trees_not_from_the_host_wide_delta(self):
        stats = self.kind([measured(n, 6.0, 4.0, None) for n in range(5)])
        self.assertEqual((stats["ram_share"], stats["cpu_share"]), (6.0, 4.0))

    def test_negative_control_rows_without_a_tree_share_learn_the_host_wide_delta(self):
        stats = self.kind([run(n) for n in range(5)])
        self.assertEqual((stats["ram_share"], stats["cpu_share"]), (12.0, 20.0))

    def test_a_share_that_is_no_finite_number_falls_back_to_the_host_wide_delta(self):
        for value in (True, float("nan"), "6"):
            with self.subTest(value=repr(value)):
                self.assertEqual(self.history.used(run(0, tree_ram=value), "mem"), 12.0)

    def test_runs_that_used_half_their_booking_add_one_slot_each_up_to_the_config_cap(self):
        half = {"ram": 12.0, "cpu": 8.0}
        rows = [measured(0, 6.0, 4.0, None), measured(1, 6.0, 4.0, None), *(measured(n, 6.0, 4.0, half) for n in range(2, 5))]
        stats = self.kind(rows)
        self.assertEqual(stats["limit"], 2 + 3)
        self.assertEqual(self.history.slot_limits({"test": stats}, {"test": 6}, []), {"test": (5, "learned")})
        more = self.kind([*rows, *(measured(n, 6.0, 4.0, half) for n in range(5, 9))])
        self.assertEqual(self.history.slot_limits({"test": more}, {"test": 6}, []), {"test": (6, "capped by config")})
        self.assertEqual(self.history.footprint("test", ("repo: make test",), *self.history.learn(rows, NOW, LIMITS)), {"ram": 6.0, "cpu": 4.0})

    def test_negative_control_without_bookings_the_limit_stays_at_the_downward_fit(self):
        self.assertEqual(self.kind([measured(n, 6.0, 4.0, None) for n in range(5)])["limit"], 2)

    def test_a_run_above_its_booking_drops_the_limit_to_the_fit_and_raises_the_margin(self):
        half = {"ram": 12.0, "cpu": 8.0}
        rows = [*(measured(n, 6.0, 4.0, half) for n in range(5)), measured(5, 18.0, 4.0, half)]
        self.assertEqual(self.history.under(rows), 0)
        self.assertEqual(self.kind(rows)["limit"], 1)
        self.assertEqual((self.history.margin(rows, "ram"), self.history.margin(rows, "cpu")), (1.5, 1.0))

    def test_the_subkind_table_names_e2e_lint_and_unit_runs_and_leaves_other_kinds_alone(self):
        cases = {
            ("test", "pytest tests/e2e/x.py"): "test/e2e",
            ("test", "env PYTHONPATH=. bash -c 'python3 -m pytest tests/e2e/test_tab.py -q'"): "test/e2e",
            ("test", "make lint"): "test/lint",
            ("test", "make -C /w lint-quality"): "test/lint",
            ("test", "ruff check ."): "test/lint",
            ("test", "python3 -m pytest tests/test_queue.py -q"): "test/unit",
            ("test", "make test"): "test/unit",
            ("deploy", "make compose-deploy"): None,
        }
        for (kind, command), expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(self.history.subkind(kind, command), expected)

    def test_a_layer_counts_from_three_runs_and_the_most_specific_one_wins(self):
        def row(seq: int, branch: str, ram: float) -> dict:
            return measured(seq, ram, 4.0, None) | {"subkind": "test/unit", "repository": "skills", "branch": branch}

        rows = [*(row(n, "feat", 5.0) for n in range(3)), *(row(n + 3, "other", 50.0) for n in range(2)), run(9)]
        layers = self.history.learn(rows, NOW, LIMITS)[1]["test"]["layers"]
        own = self.history.layer_for(layers, "test", "test/unit", "skills", "feat")
        self.assertEqual((own["layer"], own["ram_share"]), ("branch", 5.0))
        fallback = self.history.layer_for(layers, "test", "test/unit", "skills", "other")
        self.assertEqual((fallback["layer"], fallback["runs"]), ("repository", 5))
        self.assertGreater(fallback["ram_share"], 5.0)
        self.assertEqual(self.history.layer_for(layers, "test", "test/e2e", "core", "main")["layer"], "kind")
        self.assertIsNone(self.history.layer_for([], "test", "test/unit", "skills", "feat"))

    def test_the_window_keeps_the_last_n_runs_weighted_by_fibonacci_newest_highest(self):
        self.assertEqual(self.history.fibonacci(10), [1, 1, 2, 3, 5, 8, 13, 21, 34, 55])
        rows = [measured(n, float(n), 1.0, None) for n in range(11)]
        [kind] = [s for s in self.history.layer_stats(rows, {**LIMITS, "learn_window": {"test": 10}}) if s["layer"] == "kind"]
        weights = self.history.fibonacci(10)
        self.assertEqual([entry["ram"] for entry in kind["history"]], [float(n) for n in range(1, 11)])
        self.assertEqual([entry["weight"] for entry in kind["history"]], weights)
        self.assertAlmostEqual(kind["ram_share"], round(sum(w * v for w, v in zip(weights, range(1, 11), strict=True)) / sum(weights), 2))
        self.assertEqual(kind["runs"], 10)
        [short] = [s for s in self.history.layer_stats(rows, {**LIMITS, "learn_window": {"test": 3}}) if s["layer"] == "kind"]
        self.assertEqual([entry["ram"] for entry in short["history"]], [8.0, 9.0, 10.0])

    def test_negative_control_the_kind_share_alone_books_a_lint_job_at_the_unit_runs_share(self):
        unit = [measured(n, 40.0, 30.0, None) | {"subkind": "test/unit", "signature": "repo: make test"} for n in range(5)]
        lint = [measured(n + 5, 2.0, 3.0, None) | {"subkind": "test/lint", "signature": "repo: make lint"} for n in range(3)]
        signatures, kinds = self.history.learn([*unit, *lint], NOW, LIMITS)
        old = self.history.footprint("test", ("repo: make lint",), signatures, kinds)
        self.assertEqual(old, {"ram": 40.0, "cpu": 30.0})
        layer = self.history.layer_for(kinds["test"]["layers"], "test", "test/lint", "repo", None)
        new = self.history.footprint("test", ("repo: make lint",), signatures, self.history.layered(kinds, "test", layer))
        self.assertEqual((layer["layer"], new), ("repository", {"ram": 2.0, "cpu": 3.0}))

    def test_the_target_steps_up_one_step_per_run_and_never_past_high(self):
        band = {"low": {"ram": 70, "cpu": 80}, "high": {"ram": 80, "cpu": 90}}
        state = {"ram": 72.0, "cpu": 89.0, "samples": [[1.0, 2.0, 3.0]], "stepped": 5.0}
        self.assertEqual(self.aimd.raised(state, band), {**state, "ram": 74.0, "cpu": 90})
        self.assertEqual(self.aimd.target(self.aimd.raised({}, band), band), band["high"])


if __name__ == "__main__":
    unittest.main()
