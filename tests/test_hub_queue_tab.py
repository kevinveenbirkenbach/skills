from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from _learned_support import LEARNED, QUEUE_TAB
from hub_support import signing
from kvb_orchestrator import machine

SLOPPY_PROBE = Path(__file__).with_name("fixtures") / "sloppy_functions.js"
TAB_PROBE = r"""
const Q = require(process.argv[1]);
const learned = JSON.parse(process.argv[2]);
const job = (id, status, reason, extra = {}) => ({id, kind: "test", agent: "Stage", task: "work/a", status, reason, eta_s: null, override: false, ...extra});
const reasons = ["load 82 % CPU >= 70 % band", "all 2 test slots taken", "waits in line behind gate-1", "waits behind hotfix fix-1", "disk stage warn admits only jobs that need no disk",
  "drained for gate-3", "settles: the last grant was 4 s ago, one grant per 30 s", "CPU 95 % busy reaches the limit 90 %", "granted on its next poll", "something queue.py says new", "", "package 91 °C reaches the cap 85 °C"];
console.log(JSON.stringify({
  subs: Q.SUBS.map(([id]) => id),
  kept: ["learned", "settings", "now", "nope", null, 3].map(Q.sub),
  groups: Q.groups(learned).map((group) => [group.id, group.label, Boolean(group.meaning), group.fields.map((field) => field.key), group.advanced.map((field) => field.key), group.disk]),
  meanings: Q.groups(learned).flatMap((group) => [...group.fields, ...group.advanced]).every((field) => field.meaning.length > 10 && !field.meaning.includes("\n")),
  bare: Q.groups(null).map((group) => [group.id, group.fields.length, group.advanced.length]),
  reasons: reasons.map((reason) => Q.reason(job("j", "waiting", reason))),
  running: Q.reason(job("j", "active", "load 99 % CPU >= 70 % band")),
  etas: [null, 30, 59, 60, 125].map(Q.eta),
  cards: Q.cards([job("w1", "waiting", "all 2 test slots taken"), job("a1", "active", ""), job("w2", "waiting", "", {override: true}), job("a2", "active", ""), job("x", "done", "")]).map((card) => [card.id, card.status, card.reason, card.startable]),
  none: Q.cards(null),
  summaries: Q.summaries({...learned, history: [...learned.history, {id: "r2", kind: "test", signature: "make test", end: 2, minutes: 1, exit: 2, override: false}]}),
}));
"""
LAYER_PROBE = r"""
const Q = require(process.argv[1]);
const now = 1000;
const ride = {id: "o3", scope: "test/e2e", repository: null, job: null, field: "slots", value: 3, expires: now + 7200, by: "Operator", at: now};
const learned = {table: [{kind: "test/e2e", base: "test", runs: 3, source: "subkind",
  slots: {learned: 2, override: ride, effective: 3}, ram: {learned: 12.5, override: null, effective: 12.5}, cpu: {learned: 30, override: null, effective: 30},
  history: [{id: "r1", end: 1, ram: 10, cpu: 20, weight: 1}, {id: "r2", end: 2, ram: 12, cpu: 30, weight: 1}, {id: "r3", end: 3, ram: 14, cpu: 35, weight: 2}]}],
  overrides: [{...ride, learned: 2}, {id: "o4", scope: "test", repository: null, job: "test-6401", field: "ram", value: 20, expires: null, by: "Stage", at: now, learned: 12.5}]};
const values = {cpu: {learned: 30, effective: 30, override: null}, ram: {learned: 12.5, effective: 20, override: learned.overrides[1]}, disk: {learned: 2, effective: 2, override: null},
  slots: {learned: 2, effective: 3, override: ride}};
const job = {id: "test-6401", kind: "test", status: "waiting", learning: {source: "branch", subkind: "test/e2e", values}};
const jobs = [{id: "test-1", status: "active"}, {id: "test-2", status: "waiting"}, job, {id: "test-3", status: "waiting", barrier: true}];
const rows = Q.controlRows(learned, now);
console.log(JSON.stringify({
  subs: Q.SUBS.map(([id]) => id),
  actions: Q.ACTIONS.map((action) => [action.verb, action.icon, action.label.length > 3, action.hint.length > 20]),
  batch: [Q.batchArgv("override", ["test-3", "test-6401", "test-1", "gone"], jobs, false), Q.batchArgv("barrier", ["test-3"], jobs, true), Q.batchArgv("jump", ["test-1"], jobs, false)],
  symbols: [Q.symbol(null), Q.symbol(ride)],
  tips: [Q.tooltip(null, now).startsWith("Learned"), Q.tooltip(ride, now), Q.tooltip(learned.overrides[1], now)],
  expiry: [Q.expiry(null, now), Q.expiry(now - 1, now), Q.expiry(now + 120, now), Q.expiry(now + 7200, now), Q.expiry(now + 3 * 86400, now)],
  trend: [Q.trend([1], 48, 14), Q.trend([0, 5, 10], 48, 14)],
  rows: rows.map((row) => [row.kind, row.runs, row.source, row.cells.slots.effective, row.cells.slots.symbol, row.cells.ram.symbol, row.cells.ram.trend, row.history.map((run) => run.id)]),
  none: [Q.controlRows(null, now), Q.overrideRows({}, now)],
  overrides: Q.overrideRows(learned, now),
  scope: [Q.defaultScope(job), Q.defaultScope({...job, learning: {...job.learning, source: "kind"}}), Q.defaultScope({kind: "test"})],
  sliders: Q.sliders(job).map((spec) => [spec.field, spec.max, spec.effective, spec.symbol, spec.scopes]),
  bare: Q.sliders({id: "x"}),
  argvs: Q.stagedArgvs(job, {ram: {value: 25, scope: "subkind"}, cpu: {value: 40, scope: "job"}, slots: {value: 4, scope: "job"}}, "4h"),
  forever: Q.stagedArgvs(job, {disk: {value: 3, scope: "kind"}}, "permanent"),
  cores: ((cored) => ({sliders: Q.sliders(cored).slice(4).map((spec) => [spec.field, spec.min, spec.max, spec.step, spec.effective, spec.scopes]), text: [Q.coresText(cored), Q.coresText({...cored, learning: {...cored.learning, cores: {granted: null, online: 20}}}), Q.coresText({id: "x"})],
    argvs: Q.stagedArgvs(cored, {cores_min: {value: 8, scope: "job"}, cores_max: {value: 18, scope: "subkind"}}, "1h")}))({...job, learning: {...job.learning, cores: {granted: 6, online: 20},
    values: {...values, cores_min: {learned: 12, effective: 12, override: null}, cores_max: {learned: 16, effective: 16, override: null}}}}),
  barrierReason: Q.reason({status: "waiting", reason: "held by barrier test-3"}),
  list: Q.listValues(job).map((value) => [value.field, value.effective, Q.symbol(value.override)]),
  listNone: Q.listValues({id: "x"}),
}));
"""


class TestQueueTab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        two = {**LEARNED, "kinds": {**LEARNED["kinds"], "gate": {**LEARNED["kinds"]["test"], "runs": 3}}}
        done = subprocess.run(["node", "-e", TAB_PROBE, str(QUEUE_TAB), json.dumps(two)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_now_is_the_default_sub_tab_and_a_kept_one_survives_only_when_it_names_a_sub_tab(self):
        self.assertEqual(self.data["subs"], ["now", "settings"])
        self.assertEqual(self.data["kept"], ["now", "settings", "now", "now", "now", "now"])

    def test_the_settings_group_as_load_band_slots_and_disk_with_the_rare_ones_under_advanced(self):
        self.assertEqual(self.data["groups"], [
            ["band", "Load band", True, ["load_limits.band_low", "load_limits.band_high", "budget_percent.cpu", "budget_percent.ram"], ["load_limits.cpu_percent", "load_limits.mem_percent", "load_limits.sample_seconds", "load_limits.light_nice", "load_limits.core_ceiling", "load_limits.core_floor", "load_limits.held_nice", "load_limits.cpu_overbook_percent"], []],
            ["order", "Order", True, ["strategy.backfill"], [], []],
            ["times", "Times and logs", True, [], ["policy.drain_after_minutes", "policy.idle_minutes", "policy.ramp_seconds", "policy.admit_seconds", "policy.log_cap_mb", "policy.log_age_hours", "policy.override_hours", "policy.warn_minutes"], []],
            ["pause", "Pause", True, ["pause.who", "pause.start_now", "pause.light", "pause.card_rows"], [], []],
            ["slots", "Slots", True, ["slot_limits.gate", "slot_limits.test"], ["ram_cap_percent.gate", "ram_cap_percent.test"], []],
            ["disk", "Disk", True, [], [], [{"kind": "test", "signature": "make test", "need_gb": 2}]],
        ])
        self.assertTrue(self.data["meanings"])
        self.assertEqual(self.data["bare"], [["band", 4, 8],["order", 1, 0], ["times", 0, 8], ["pause", 4, 0], ["slots", 0, 0], ["disk", 0, 0]])

    def test_every_grouped_key_is_one_the_signed_contract_takes_and_every_fixed_key_shows_once(self):
        keys = [key for group in self.data["groups"] for key in [*group[3], *group[4]]]
        self.assertEqual(len(keys), len(set(keys)))
        for key in keys:
            with self.subTest(key=key):
                self.assertEqual(signing.queue_argv(["config", "set", key, "1"]), ["config", "set", key, "1"])
        fixed = {f"{section}.{name}" for section, names in signing.QUEUE_SETTINGS.items() if names for name in names}
        self.assertEqual(fixed, {key for key in [*keys, *machine.HEAT_KEYS] if not key.startswith(("slot_limits.", "ram_cap_percent."))})

    def test_a_waiting_job_names_its_reason_in_plain_words_and_keeps_an_unknown_one(self):
        self.assertEqual(self.data["reasons"], [
            "The machine is busy: its load sits above the band", "Every slot of its kind is taken", "Waits its turn behind gate-1", "A hotfix goes first: fix-1", "Not enough free disk",
            "Held while gate-3 drains the machine", "Waits a moment after the last grant", "The live load is too high right now", "Starts at its next poll", "something queue.py says new", "Waits for its grant",
            "🌡️ CPU at 91 °C, cap 85 °C",
        ])
        self.assertEqual(self.data["running"], "Runs now")
        self.assertEqual(self.data["etas"], ["–", "under 1 min", "under 1 min", "1 min", "2 min"])

    def test_the_cards_run_first_then_wait_in_grant_order_and_only_an_unsigned_waiting_one_can_start(self):
        self.assertEqual(self.data["cards"], [
            ["a1", "active", "Runs now", False], ["a2", "active", "Runs now", False],
            ["w1", "waiting", "Every slot of its kind is taken", True], ["w2", "waiting", "Waits for its grant", False],
        ])
        self.assertEqual(self.data["none"], [])

    def test_each_learned_fold_has_its_summary_line(self):
        self.assertEqual(self.data["summaries"], {"kinds": "2 kinds · 10 runs learned", "signatures": "1 signatures · the slowest takes 4 min", "history": "2 runs · 1 failed · 1 started by override"})


class TestQueueScriptsRunStrict(unittest.TestCase):
    def test_no_function_of_the_queue_page_runs_sloppy_where_a_mistyped_name_becomes_a_global(self):
        scripts = sorted(QUEUE_TAB.parent.glob("queue*.js"))
        done = subprocess.run(["node", str(SLOPPY_PROBE), *map(str, scripts)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {script.name: [] for script in scripts})


class TestQueueTabLayers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", LAYER_PROBE, str(QUEUE_TAB)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_the_three_operator_actions_are_icons_with_a_tooltip_and_a_batch_keeps_grant_order(self):
        self.assertEqual(self.data["actions"], [["jump", "bi-chevron-bar-up", True, True], ["override", "bi-lightning-charge", True, True], ["barrier", "bi-sign-stop", True, True]])
        self.assertEqual(self.data["batch"], [["override", "test-6401", "test-3"], ["barrier", "test-3", "--lift"], None])
        for argv in self.data["batch"][:2]:
            self.assertEqual(signing.queue_argv(argv), argv)

    def test_a_value_says_whether_it_is_learned_or_overridden_with_scope_author_and_expiry(self):
        self.assertEqual(self.data["symbols"], ["learned", "override"])
        self.assertEqual(self.data["tips"], [True, "Override of test/e2e, set by Operator, ends in 2 h", "Override of job test-6401, set by Stage, permanent"])
        self.assertEqual(self.data["expiry"], ["permanent", "expired", "ends in 2 min", "ends in 2 h", "ends in 3 d"])
        self.assertEqual(self.data["barrierReason"], "held by barrier test-3")
        self.assertEqual(self.data["list"], [["cpu", 30, "learned"], ["ram", 20, "override"]])
        self.assertEqual(self.data["listNone"], [])

    def test_the_controls_table_has_one_row_per_kind_and_subkind_with_trend_and_history_newest_first(self):
        self.assertEqual(self.data["subs"], ["now", "settings"])
        self.assertEqual(self.data["rows"], [["test/e2e", 3, "subkind", 3, "override", "learned", [10, 12, 14], ["r3", "r2", "r1"]]])
        self.assertEqual(self.data["trend"], ["", "0,14 24,7 48,0"])
        self.assertEqual(self.data["none"], [[], []])

    def test_the_overrides_section_lists_scope_value_learned_expiry_and_author(self):
        self.assertEqual(self.data["overrides"], [
            {"id": "o3", "scope": "test/e2e", "field": "slots", "value": 3, "learned": 2, "expiry": "ends in 2 h", "by": "Operator"},
            {"id": "o4", "scope": "test · job test-6401", "field": "ram", "value": 20, "learned": 12.5, "expiry": "permanent", "by": "Stage"},
        ])

    def test_the_card_sliders_preselect_the_source_layer_and_stage_one_signed_batch_with_one_duration(self):
        self.assertEqual(self.data["scope"], ["subkind", "kind", "kind"])
        self.assertEqual(self.data["sliders"], [
            ["cpu", 100, 30, "learned", ["kind", "subkind", "job"]], ["ram", 100, 20, "override", ["kind", "subkind", "job"]],
            ["disk", 10, 2, "learned", ["kind", "subkind", "job"]], ["slots", 12, 3, "override", ["kind", "subkind"]],
        ])
        self.assertEqual(self.data["bare"], [])
        self.assertEqual(self.data["argvs"], [
            ["overrides", "set", "test/e2e", "--ram", "25", "--hours", "4"],
            ["overrides", "set", "test", "--job", "test-6401", "--cpu", "40", "--hours", "4"],
            ["overrides", "set", "test", "--slots", "4", "--hours", "4"],
        ])
        self.assertEqual(self.data["forever"], [["overrides", "set", "test", "--disk", "3", "--permanent"]])
        for argv in [*self.data["argvs"], *self.data["forever"]]:
            self.assertEqual(signing.queue_argv(argv), argv)

    def test_the_cores_row_names_granted_of_online_and_its_min_and_max_sliders_sign_like_the_other_rows(self):
        cores = self.data["cores"]
        self.assertEqual(cores["sliders"], [["cores_min", 1, 20, 1, 12, ["kind", "subkind", "job"]], ["cores_max", 1, 20, 1, 16, ["kind", "subkind", "job"]]])
        self.assertEqual(cores["text"], ["Cores 6 of 20", "Cores – of 20", "Cores –"])
        self.assertEqual(cores["argvs"], [["overrides", "set", "test", "--job", "test-6401", "--cores-min", "8", "--hours", "1"],
                                          ["overrides", "set", "test/e2e", "--cores-max", "18", "--hours", "1"]])
        for argv in cores["argvs"]:
            self.assertEqual(signing.queue_argv(argv), argv)

    def test_negative_control_a_zero_core_floor_is_refused_before_it_queues(self):
        self.assertRaises(signing.Refused, signing.queue_argv, ["overrides", "set", "test", "--cores-min", "0", "--hours", "1"])


if __name__ == "__main__":
    unittest.main()
