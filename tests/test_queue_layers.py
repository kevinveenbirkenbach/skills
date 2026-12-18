from __future__ import annotations

import json
import os
import sys
import time
import unittest

from kvb_org_queue import support as fixtures

LIMITS = {"load_limits": {"mem_percent": 90, "cpu_percent": 90}}


def row(seq: int, ram: float, cpu: float, **fields: object) -> dict:
    return fixtures.history_row(seq, tree_ram=ram, tree_cpu=cpu, tree_rss_max=1, tree_cpu_s=1.0, **fields)


def record(scope: str, field: str, value: float, **fields: object) -> dict:
    return {"id": f"o-{scope}-{field}", "scope": scope, "repository": None, "job": None, "field": field, "value": value,
            "expires": None, "by": "Operator", "at": fixtures.NOW, **fields}


class TestLayeredFootprint(fixtures.Passes, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.history = fixtures._load(fixtures.HISTORY)

    def learned(self) -> tuple[dict, dict]:
        unit = [row(n, 40.0, 30.0, signature="repo: make test", subkind="test/unit", repository="repo", branch="main") for n in range(5)]
        lint = [row(n + 5, 2.0, 3.0, signature="repo: make lint", subkind="test/lint", repository="repo", branch="main") for n in range(3)]
        return self.history.learn([*unit, *lint], fixtures.NOW, LIMITS)

    def lint_job(self, **fields: object) -> dict:
        return fixtures.job(1, cmd="make lint", aliases=["repo: make lint"], subkind="test/lint", repository="repo", branch="main", **fields)

    def test_a_lint_job_books_what_its_own_layer_learned_not_the_kind_share(self):
        signatures, kinds = self.learned()
        self.assertEqual(self.queue.footprint(self.lint_job(), signatures, kinds), {"ram": 2.0, "cpu": 3.0})
        self.assertEqual(self.queue.layer_of(self.lint_job(), kinds)["layer"], "branch")

    def test_negative_control_the_kind_share_alone_books_the_lint_job_at_the_unit_runs_share(self):
        signatures, kinds = self.learned()
        self.assertEqual(self.history.footprint("test", ("repo: make lint",), signatures, kinds), {"ram": 40.0, "cpu": 30.0})

    def test_a_job_without_a_layer_of_its_own_falls_back_to_the_fibonacci_weighted_kind_layer(self):
        signatures, kinds = self.learned()
        plain = {k: v for k, v in self.lint_job().items() if k not in ("subkind", "repository", "branch")}
        stray = {**plain, "aliases": ["elsewhere: make lint"]}
        self.assertEqual(self.queue.layer_of(stray, kinds)["layer"], "kind")
        weights = [1, 1, 2, 3, 5, 8, 13, 21]
        expected = {"ram": round(sum(w * v for w, v in zip(weights, [40.0] * 5 + [2.0] * 3, strict=True)) / sum(weights), 2),
                    "cpu": round(sum(w * v for w, v in zip(weights, [30.0] * 5 + [3.0] * 3, strict=True)) / sum(weights), 2)}
        self.assertEqual(self.queue.footprint(stray, signatures, kinds), expected)

    def test_an_override_beats_every_layer_and_learning_shows_beneath_it(self):
        signatures, kinds = self.learned()
        steered = self.queue.steered(kinds, [record("test/lint", "ram", 25.0)], LIMITS["load_limits"])
        self.assertEqual(self.queue.footprint(self.lint_job(), signatures, steered), {"ram": 25.0, "cpu": 3.0})
        cfg = {**LIMITS, "budget_percent": {"ram": 75, "cpu": 100}, "slot_limits": {"test": 6}}
        learning = self.queue.learning_of(cfg, self.lint_job(), signatures, steered)
        self.assertEqual(learning["source"], "branch")
        self.assertEqual((learning["values"]["ram"]["learned"], learning["values"]["ram"]["effective"]), (2.0, 25.0))
        self.assertEqual(learning["values"]["ram"]["override"]["scope"], "test/lint")
        self.assertIsNone(learning["values"]["cpu"]["override"])
        self.assertEqual(learning["values"]["slots"]["effective"], 6)

    def test_a_job_only_override_is_the_most_specific_and_ends_with_the_job(self):
        signatures, kinds = self.learned()
        records = [record("test/lint", "ram", 25.0), record("test", "ram", 9.0, id="o-job", job="j1")]
        live = self.queue.live_overrides(records, fixtures.NOW, {"j1"})
        self.assertEqual(self.queue.footprint(self.lint_job(), signatures, self.queue.steered(kinds, live, LIMITS["load_limits"]))["ram"], 9.0)
        gone = self.queue.live_overrides(records, fixtures.NOW, {"j2"})
        self.assertEqual([r["id"] for r in gone], ["o-test/lint-ram"])

    def test_a_timed_override_expires_and_a_permanent_one_stays(self):
        timed = record("test/e2e", "slots", 3, expires=fixtures.NOW + 2 * fixtures.HOUR)
        permanent = record("test/e2e", "cpu", 20.0)
        records = [timed, permanent]
        self.assertEqual(len(self.queue.live_overrides(records, fixtures.NOW + fixtures.HOUR, set())), 2)
        self.assertEqual(self.queue.live_overrides(records, fixtures.NOW + 2 * fixtures.HOUR + 1, set()), [permanent])

    def test_a_slot_override_of_a_subkind_caps_only_that_subkind(self):
        kinds = self.queue.steered({}, [record("test/e2e", "slots", 3)], LIMITS["load_limits"])
        caps = self.queue.slot_caps({"slot_limits": {"test": 6}}, kinds)
        self.assertEqual(caps, {**self.queue.slot_caps({"slot_limits": {"test": 6}}, {}), "test/e2e": 3})
        e2e = [fixtures.job(n, status="active", subkind="test/e2e") for n in range(1, 4)]
        waiting = [fixtures.job(4, subkind="test/e2e"), fixtures.job(5, subkind="test/unit", task="work/b")]
        verdicts = self.decide([*e2e, *waiting], slot_limits=caps)
        self.assertEqual(verdicts, {"j4": "all 3 test/e2e slots taken", "j5": None})
        self.assertEqual(self.decide([*e2e, *waiting], slot_limits={"test": 6}), {"j4": None, "j5": None})

    def test_a_disk_override_replaces_the_need_of_a_waiting_job_only(self):
        kinds = self.queue.steered({}, [record("test", "disk", 40.0)], LIMITS["load_limits"])
        job = fixtures.job(1, need_gb=2, aliases=["repo: make test"])
        self.assertEqual(self.queue.disk_need(job, kinds), 40.0)
        self.assertEqual(self.queue.disk_need({**job, "status": "active"}, kinds), 2)

    def test_the_control_table_has_one_row_per_kind_and_subkind_with_learned_override_effective_and_source(self):
        _signatures, kinds = self.learned()
        cfg = {**LIMITS, "budget_percent": {"ram": 75, "cpu": 100}, "slot_need_gb": {"test": 1}, "slot_limits": {"test": 6}}
        steered = self.queue.steered(kinds, [record("test/lint", "slots", 2, expires=fixtures.NOW + 3600)], LIMITS["load_limits"])
        table = {r["kind"]: r for r in self.queue.control_rows(cfg, steered)}
        self.assertEqual(sorted(table), ["test", "test/lint", "test/unit"])
        lint = table["test/lint"]
        self.assertEqual((lint["source"], lint["runs"], lint["ram"]["learned"], lint["ram"]["effective"]), ("subkind", 3, 2.0, 2.0))
        self.assertEqual((lint["slots"]["override"]["value"], lint["slots"]["effective"]), (2, 2))
        self.assertEqual([entry["weight"] for entry in lint["history"]], [1, 1, 2])
        self.assertEqual((table["test"]["slots"]["effective"], table["test"]["source"]), (6, "kind"))


class TestLayerCommands(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    write_history = fixtures.Commands.write_history
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def store(self) -> dict:
        return json.loads((self.root / "queue.json").read_text(encoding="utf-8"))

    def test_an_explicit_subkind_wins_over_detection_and_lands_in_the_history_row(self):
        for kind, command, expected in (("test/integration", ["true"], "test/integration"), ("test", ["true", "pytest", "tests/e2e/x.py"], "test/e2e")):
            with self.subTest(kind=kind):
                done = self.run_queue("hold", "--kind", kind, "--task", "work/a", "--session", "s1", "--", *command)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = [json.loads(line) for line in self.history_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["kind"], r["subkind"]) for r in rows], [("test", "test/integration"), ("test", "test/e2e")])
        bad = self.run_queue("hold", "--kind", "test/Bad!", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual(bad.returncode, 2, bad.stderr)

    def test_two_real_holds_of_different_subkinds_learn_separate_values(self):
        signature = f"{self.base.name}: true"
        seeded = [fixtures.history_row(n, signature=signature, subkind=sub, repository=self.base.name, end=time.time() - 60 + n,
                                       tree_ram=ram, tree_cpu=1.0, tree_rss_max=1, tree_cpu_s=1.0)
                  for n, (sub, ram) in enumerate([("test/e2e", 0.4), ("test/e2e", 0.4), ("test/unit", 0.1), ("test/unit", 0.1)])]
        self.write_history(self.history_file, seeded)
        for kind in ("test/e2e", "test/unit"):
            done = self.run_queue("hold", "--kind", kind, "--task", "work/a", "--session", "s1", "--need-gb", "0", "--", "true")
            self.assertEqual(done.returncode, 0, done.stderr)
        learned = self.run_queue("learned", "--json")
        self.assertEqual(learned.returncode, 0, learned.stderr)
        table = {r["kind"]: r for r in json.loads(learned.stdout)["table"]}
        self.assertEqual((table["test/e2e"]["runs"], table["test/unit"]["runs"]), (3, 3))
        self.assertGreater(table["test/e2e"]["ram"]["learned"], table["test/unit"]["ram"]["learned"])

    def test_list_json_names_the_source_layer_of_every_value(self):
        now = time.time()
        rows = [fixtures.history_row(n, signature=f"repo: {command}", subkind="test/unit", repository="repo", branch=branch, end=now - 100 + n,
                                     tree_ram=ram, tree_cpu=2.0, tree_rss_max=1, tree_cpu_s=1.0)
                for n, (branch, command, ram) in enumerate([("feat", "true", 4.0)] * 3 + [("thin", "other", 40.0)] * 2)]
        self.write_history(self.history_file, rows)
        me = os.getpid()
        mine = fixtures._load(fixtures.QUEUE).identity(me)
        base = {"subkind": "test/unit", "repository": "repo", "polled": now}
        self.write_store([{**fixtures.stored(1, "waiting", (me, mine), (None, None)), **base, "aliases": ["repo: true"], "branch": "feat"},
                          {**fixtures.stored(2, "waiting", (me, mine), (None, None)), **base, "aliases": ["repo: other"], "branch": "thin"}])
        listing = self.run_queue("list", "--json")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        sources = {r["id"]: (r["learning"]["source"], r["learning"]["values"]["ram"]["learned"]) for r in json.loads(listing.stdout)}
        self.assertEqual(sources["test-1"], ("branch", 4.0))
        self.assertEqual(sources["test-2"][0], "repository")

    def test_overrides_set_with_its_duration_reset_one_and_reset_all(self):
        me = os.getpid()
        self.write_store([fixtures.stored(1, "waiting", (me, None), (None, None))])
        done = self.run_queue("overrides", "set", "test/e2e", "--slots", "3", "--hours", "2")
        self.assertEqual(done.returncode, 0, done.stderr)
        [slots] = self.store()["overrides"]
        self.assertEqual((slots["scope"], slots["field"], slots["value"], slots["by"]), ("test/e2e", "slots", 3, "Operator"))
        self.assertAlmostEqual(slots["expires"] - slots["at"], 7200)
        self.assertEqual(self.run_queue("overrides", "set", "test", "--ram", "30", "--cpu", "40", "--permanent").returncode, 0)
        self.assertEqual(self.run_queue("overrides", "set", "test", "--ram", "20", "--job", "test-1").returncode, 0)
        records = self.store()["overrides"]
        self.assertEqual(sorted((r["scope"], r["field"], r["job"] or "", r["expires"] is None) for r in records), [
            ("test", "cpu", "", True), ("test", "ram", "", True), ("test", "ram", "test-1", False), ("test/e2e", "slots", "", False)])
        learned = json.loads(self.run_queue("learned", "--json").stdout)
        self.assertEqual(len(learned["overrides"]), 4)
        self.assertEqual(self.run_queue("overrides", "reset", slots["id"]).returncode, 0)
        self.assertEqual(len(self.store()["overrides"]), 3)
        self.assertEqual(self.run_queue("overrides", "reset", "--all").returncode, 0)
        self.assertEqual(self.store()["overrides"], [])

    def test_overrides_refuse_what_does_not_fit_and_change_nothing(self):
        self.write_store([])
        before = (self.root / "queue.json").read_bytes()
        cases = {
            "unknown kind": ["set", "gui/e2e", "--ram", "5"], "no value": ["set", "test"], "ram above 100": ["set", "test", "--ram", "101"],
            "slots per job": ["set", "test", "--slots", "2", "--job", "test-1"], "too long": ["set", "test", "--cpu", "5", "--hours", "200"],
            "both": ["set", "test", "--cpu", "5", "--hours", "2", "--permanent"], "missing job": ["set", "test", "--ram", "5", "--job", "test-9"],
            "unknown id": ["reset", "o9"], "nothing": ["reset"],
        }
        for name, argv in cases.items():
            with self.subTest(name=name):
                done = self.run_queue("overrides", *argv)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertEqual((self.root / "queue.json").read_bytes(), before)


if __name__ == "__main__":
    sys.exit(unittest.main())
