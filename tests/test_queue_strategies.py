from __future__ import annotations

import json
import os
import time
import unittest

from kvb_org_queue import support as fixtures

NOW, HOUR = fixtures.NOW, fixtures.HOUR
STRATEGY = fixtures.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "strategy.py"
LADDER = fixtures.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "ladder.py"
TODAY = "jump,move,hotfix,profile,rank,agent,order"
SHIP = {"thermal": {"polls": 2, "hold": {"upper": {"max": 95}, "lower": {"max": 90}}, "light": {"upper": {"max": 85}, "lower": {"max": 80}}},
        "held_nice": 1, "legacy": {"temp_cap_c": 90, "light_span_c": 10, "hysteresis_c": 5},
        "presets": {"cool": {"thermal": {"polls": 2, "hold": {"upper": {"max": 85}, "lower": {"max": 80}}, "light": {"upper": {"max": 75}, "lower": {"max": 70}}}}}}


class TestStrategies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strategy = fixtures._load(STRATEGY)

    def test_the_five_strategies_ship_every_value_and_balanced_is_todays(self):
        presets = self.strategy.presets(SHIP)
        self.assertEqual(set(presets), {"balanced", "throughput", "fair", "hotfix", "cool"})
        for name, preset in presets.items():
            with self.subTest(strategy=name):
                self.assertEqual(set(preset), set(self.strategy.PRESET_KEYS))
        self.assertEqual(self.strategy.label({}, SHIP), "Balanced")
        self.assertEqual(presets["throughput"]["strategy.order"], "shortest")
        self.assertEqual((presets["cool"]["load_limits.thermal"], presets["fair"]["load_limits.thermal"]), (SHIP["presets"]["cool"]["thermal"], SHIP["thermal"]))
        self.assertEqual(presets["hotfix"]["strategy.backfill"], 0)

    def test_setting_one_value_after_a_strategy_reports_custom_and_picking_it_again_resets_every_value(self):
        picked = self.strategy.applied({"load_limits": {"cpu_percent": 90}}, "throughput", SHIP)
        self.assertEqual(self.strategy.label(picked, SHIP), "Throughput")
        self.assertEqual(picked["load_limits"]["cpu_percent"], 90)
        changed = {**picked, "load_limits": {**picked["load_limits"], "band_high": 91}}
        self.assertEqual(self.strategy.label(changed, SHIP), "Custom (from Throughput)")
        self.assertEqual(self.strategy.changed_keys(changed, SHIP), ["load_limits.band_high"])
        again = self.strategy.applied(changed, "throughput", SHIP)
        self.assertEqual(self.strategy.label(again, SHIP), "Throughput")
        self.assertEqual(again["load_limits"]["band_high"], 95)

    def test_every_policy_value_is_a_bounded_key_and_an_out_of_bounds_value_names_its_bound(self):
        self.assertIsNone(self.strategy.problem({"policy": {"idle_minutes": 1, "log_cap_mb": 1024}}))
        cases = {
            "policy.drain_after_minutes is a whole number from 1 to 1440": {"policy": {"drain_after_minutes": 0}},
            "policy.override_hours is a whole number from 1 to 168": {"policy": {"override_hours": 169}},
            "policy.ramp_seconds is a whole number from 10 to 3600": {"policy": {"ramp_seconds": 30.5}},
            "strategy.name is one of balanced, throughput, fair, hotfix, cool": {"strategy": {"name": "serial"}},
            "strategy.backfill is 1 (jobs start past a blocked one) or 0 (strict rank)": {"strategy": {"backfill": True}},
        }
        for reason, cfg in cases.items():
            with self.subTest(reason=reason):
                self.assertEqual(self.strategy.problem(cfg), reason)
        self.assertIn("is no policy key", self.strategy.problem({"policy": {"window": 5}}))
        self.assertEqual(self.strategy.policy({}), {name: value[0] for name, value in self.strategy.POLICY.items()})


class TestCpuMargin(unittest.TestCase):
    def test_a_learned_margin_books_ram_up_to_its_value_and_cpu_at_most_the_cpu_margin(self):
        history = fixtures._load(fixtures.HISTORY)
        self.assertEqual(history.booked_margin("ram", {"margin": 2.0}), 2.0)
        self.assertEqual(history.booked_margin("cpu", {"cpu_margin": 2.0}), history.CPU_MARGIN)
        self.assertEqual(history.booked_margin("cpu", {"cpu_margin": 1.1}), 1.1)
        self.assertEqual(history.booked_margin("cpu", {"margin": 2.0}), 1.0)


class TestStrictRank(fixtures.Passes, unittest.TestCase):
    def crowded(self) -> tuple[list[dict], dict]:
        entries = [fixtures.job(1, status="active"), fixtures.job(2, task="work/a"), fixtures.job(3, task="work/b")]
        return entries, {"j1": {"ram": 50, "cpu": 0}, "j2": {"ram": 40, "cpu": 0}, "j3": {"ram": 5, "cpu": 0}}

    def test_negative_control_with_backfill_on_a_small_job_starts_past_the_blocked_one(self):
        entries, shares = self.crowded()
        verdicts = self.decide(entries, footprints=shares)
        self.assertIsNotNone(verdicts["j2"])
        self.assertIsNone(verdicts["j3"])

    def test_strict_rank_holds_every_job_behind_the_first_blocked_one(self):
        entries, shares = self.crowded()
        verdicts = self.decide(entries, footprints=shares, backfill=False)
        self.assertEqual(verdicts["j3"], "strict rank: waits behind j2")

    def test_balanced_grants_as_today_for_the_crowded_and_ranked_cases(self):
        entries, shares = self.crowded()
        for extra in ({}, {"ranks": {"work/b": 0, "work/a": 1}}):
            with self.subTest(extra=extra):
                self.assertEqual(self.run_pass(entries, footprints=shares, **extra),
                                 self.run_pass(entries, footprints=shares, backfill=True, ladder=None, **extra))

    def test_switching_from_balanced_to_fair_grants_the_next_job_of_the_waiting_agent(self):
        entries = [fixtures.job(1, name="A"), fixtures.job(2, name="A"), fixtures.job(3, name="B")]
        self.assertEqual(list(self.decide(entries, order="fifo")), ["j1", "j2", "j3"])
        self.assertEqual(list(self.decide(entries, order="fair")), ["j1", "j3", "j2"])

    def test_the_drain_after_policy_bounds_the_backfill_wait_of_the_head(self):
        head = {"fits_since": NOW - 10 * 60}
        active = [{"minutes": 30.0, "granted": NOW}]
        small = {"minutes": 1.0}
        self.assertEqual(self.queue.backfills(small, head, active, NOW), "ends before it can fit")
        self.assertIsNone(self.queue.backfills(small, head, active, NOW, after=5 * 60))


class TestStrategyCommands(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def stored_config(self) -> dict:
        return json.loads(self.config.read_text(encoding="utf-8"))

    def test_config_set_strategy_accepts_the_five_and_refuses_an_unknown_name(self):
        for name in ("throughput", "fair", "hotfix", "cool", "balanced"):
            with self.subTest(strategy=name):
                done = self.run_queue("config", "set", "strategy", name)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.stored_config()["strategy"]["name"], name)
        before = self.config.read_bytes()
        refused = self.run_queue("config", "set", "strategy", "serial")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("strategy is one of balanced, throughput, fair, hotfix, cool", refused.stderr)
        self.assertEqual(self.config.read_bytes(), before)

    def test_list_names_the_active_strategy_and_a_changed_value_turns_it_custom(self):
        self.assertEqual(self.run_queue("config", "set", "strategy", "fair").returncode, 0)
        self.assertIn("strategy Fair;", self.run_queue("list").stdout.splitlines()[0])
        done = self.run_queue("config", "set", "load_limits.band_high", "93")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("strategy Custom (from Fair)", done.stdout)
        self.assertIn("strategy Custom (from Fair);", self.run_queue("list").stdout.splitlines()[0])
        self.assertEqual(self.run_queue("config", "set", "strategy", "fair").returncode, 0)
        self.assertEqual(self.stored_config()["load_limits"]["band_high"], 90)

    def test_a_policy_value_out_of_bounds_is_refused_with_its_bound_and_the_file_stays(self):
        before = self.config.read_bytes()
        done = self.run_queue("config", "set", "policy.idle_minutes", "2000")
        self.assertEqual(done.returncode, 2)
        self.assertIn("policy.idle_minutes is a whole number from 1 to 1440", done.stderr)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(self.run_queue("config", "set", "policy.idle_minutes", "20").returncode, 0)
        self.assertEqual(self.stored_config()["policy"]["idle_minutes"], 20)
        self.assertEqual(self.run_queue("config", "set", "strategy.backfill", "0").returncode, 0)
        self.assertEqual(self.stored_config()["strategy"]["backfill"], 0)

    def test_a_changed_value_takes_effect_on_the_next_pass_of_a_running_queue(self):
        queue = fixtures._load(fixtures.QUEUE)
        cfg = queue.config()
        self.cfg["policy"] = {"drain_after_minutes": 5}
        self.write_config()
        self.assertEqual(queue.strategies.policy(queue.fresh(cfg))["drain_after_minutes"], 5)

    def test_learned_json_carries_the_strategy_policy_profiles_ladder_and_pause(self):
        self.assertEqual(self.run_queue("config", "set", "strategy", "cool").returncode, 0)
        learned = json.loads(self.run_queue("learned", "--json").stdout)
        self.assertEqual(learned["strategy"]["label"], "Cool")
        self.assertEqual((learned["policy"]["idle_minutes"], learned["policy_bounds"]["idle_minutes"]), (30, [1, 1440]))
        self.assertEqual(learned["strategy"]["backfill"], 1)
        self.assertEqual([p["name"] for p in learned["priority_profiles"]], ["absolute", "flexible"])
        self.assertEqual(len(learned["priority_ladder"]), 12)
        self.assertEqual(learned["pause"], {"who": 1, "start_now": 0, "light": 0, "card_rows": 0})
        self.assertIsNone(learned["paused"])


class TestLadder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ladder = fixtures._load(LADDER)

    def test_the_default_is_todays_order_all_on_and_reads_as_none(self):
        self.assertEqual(self.ladder.text(self.ladder.default()), TODAY)
        self.assertIsNone(self.ladder.soft({}))
        self.assertIsNone(self.ladder.soft({"priority_ladder": self.ladder.default()}))

    def test_a_ladder_naming_a_locked_a_repeated_or_an_unknown_step_is_refused(self):
        for text, reason in (("guards,jump,move,hotfix,profile,rank,agent", "locked step guards"),
                             ("jump,jump,move,hotfix,profile,rank,agent", "exactly once"),
                             ("jump,move,hotfix,profile,rank,agent,luck", "unknown step 'luck'"),
                             ("jump move", "comma-separated")):
            with self.subTest(text=text):
                self.assertIn(reason, self.ladder.parsed(text))
        parsed = self.ladder.parsed("agent,hotfix:off,jump,move,profile,rank,order")
        self.assertEqual(parsed[1], {"step": "hotfix", "on": False})

    def test_the_shown_ladder_has_twelve_steps_with_locks_on_one_to_three_eleven_and_twelve(self):
        rows = self.ladder.shown({"priority_ladder": self.ladder.parsed("agent,hotfix,jump,move,profile,rank,order")})
        self.assertEqual(len(rows), 12)
        self.assertEqual([r["locked"] for r in rows], [True, True, True, *[False] * 7, True, True])
        self.assertEqual(rows[3]["step"], "agent")
        self.assertTrue(all(r["meaning"] for r in rows))


class TestLadderPass(fixtures.Passes, unittest.TestCase):
    def test_without_a_ladder_the_order_is_unchanged(self):
        entries = [fixtures.job(1, task="work/c"), fixtures.job(2, task="work/gone"), fixtures.job(3), fixtures.job(5, task="work/c", hotfix="fix-1")]
        default = fixtures._load(LADDER).default()
        self.assertEqual(list(self.decide(entries)), list(self.decide(entries, ladder=default)))

    def test_agent_order_above_hotfix_grants_the_higher_agent_before_a_lower_agents_hotfix(self):
        ladder = fixtures._load(LADDER).parsed("jump,move,agent,hotfix,profile,rank,order")
        entries = [fixtures.job(1, name="Low", hotfix="fix-1"), fixtures.job(2, name="High")]
        agents = {"High": 0, "Low": 1}
        self.assertEqual(list(self.decide(entries, agents=agents)), ["j1", "j2"])
        self.assertEqual(list(self.decide(entries, agents=agents, ladder=ladder)), ["j2", "j1"])

    def test_with_hotfix_switched_off_a_hotfix_job_waits_in_its_order_rule_place(self):
        ladder = fixtures._load(LADDER).parsed("jump,move,hotfix:off,profile,rank,agent,order")
        entries = [fixtures.job(1), fixtures.job(2, hotfix="fix-1")]
        self.assertEqual(list(self.decide(entries, ladder=ladder)), ["j1", "j2"])

    def test_the_deciding_step_names_why_each_job_stands_where_it_does(self):
        ladder = fixtures._load(LADDER)
        entries = [fixtures.job(1, task="work/b"), fixtures.job(2, task="work/a", hotfix="fix-1"), fixtures.job(3, task="work/a")]
        parts = self.queue.ladder_parts(entries, fixtures.BASE["ranks"], {}, None, "fifo")
        order = self.queue.ordered(entries, fixtures.BASE["ranks"], {})
        steps = ladder.deciding(order, parts, [s["step"] for s in ladder.default()])
        self.assertEqual(steps, {"j2": "hotfix", "j3": "hotfix", "j1": "rank"})


class TestLadderCommands(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    run_queue = fixtures.Commands.run_queue

    def test_config_set_priority_ladder_round_trips_and_refuses_a_locked_step(self):
        done = self.run_queue("config", "set", "priority_ladder", "agent,hotfix:off,jump,move,profile,rank,order")
        self.assertEqual(done.returncode, 0, done.stderr)
        stored = json.loads(self.config.read_text(encoding="utf-8"))["priority_ladder"]
        self.assertEqual(stored[:2], [{"step": "agent", "on": True}, {"step": "hotfix", "on": False}])
        before = self.config.read_bytes()
        for text in ("line,jump,move,hotfix,profile,rank,agent", "jump,jump,move,hotfix,profile,rank,agent", "jump,move,hotfix,profile,rank,agent,luck"):
            with self.subTest(text=text):
                self.assertEqual(self.run_queue("config", "set", "priority_ladder", text).returncode, 2)
                self.assertEqual(self.config.read_bytes(), before)

    def test_list_trace_names_the_deciding_ladder_step_per_waiting_job(self):
        queue = fixtures._load(fixtures.QUEUE)
        me = os.getpid()
        mine = queue.identity(me)
        self.write_store([{**fixtures.stored(n, "waiting", (me, mine), (None, None)), "polled": time.time(), "code": queue.CODE,
                           **({"hotfix": "fix-1", "task": "hotfix/fix-1"} if n == 2 else {})} for n in (1, 2)])
        done = self.run_queue("list", "--trace")
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = [line.split("\t") for line in done.stdout.splitlines()]
        self.assertEqual([line[:2] for line in lines], [["test-2", "hotfix"], ["test-1", "hotfix"]])
        rows = json.loads(self.run_queue("list", "--json").stdout)
        self.assertEqual({r["id"]: r["ladder_step"] for r in rows}, {"test-2": "hotfix", "test-1": "hotfix"})
