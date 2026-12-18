from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, QUEUE_PAGES, REPO_ROOT, RUNNER_ONCE, runner, signing
from kvb_orchestrator import queue_order
from test_hub_queue_overlay import calls, fake_queue

QUEUE = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
LEARNED = {
    "kinds": {"test": {"runs": 7, "ram_share": 12.5, "cpu_share": 30.0, "limit": 2, "light": False, "ram_cap": None, "slot_limit": 2, "slot_source": "learned"}},
    "signatures": [{"kind": "test", "signature": "make test", "runs": 7, "minutes": 4.0, "longest": 6.0, "disk_gb": 1.0, "ram_share": 12.5, "cpu_share": 30.0, "need_gb": 2}],
    "budget_percent": {"ram": 75, "cpu": 100}, "ram_cap_percent": {}, "load_limits": {"cpu_percent": 90, "mem_percent": 85, "sample_seconds": 5}, "slot_limits": {},
    "history": [{"id": "r1", "kind": "test", "signature": "make test", "end": 1.0, "minutes": 4.0, "exit": 0, "override": True}],
}
LEARNED_QUEUE = """import json
import pathlib
import sys

here = pathlib.Path(__file__)
with here.with_suffix(".calls").open("a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:] != ["learned", "--json"]:
    sys.exit(2)
sys.stdout.write(here.with_name("rows.json").read_text(encoding="utf-8"))
"""


QUEUE_TAB = HUB / "templates" / "queuetab.js"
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


QUEUE_FILES = tuple(HUB / "templates" / name for name in QUEUE_PAGES)
START_BLOCKS = ("showAsked", "askOverride", "actRefused", "startArrow", "startNow", "queueAct", "queueActionButton", "repaintQueue")
GREEN = 'const look = action.verb === "override" ? "primary" : "ghost";'
WIDGET = "if (queueTab.home && queueTab.home.isConnected) {"
START_PROBE = r"""
const vm = require("vm");
const calls = [];
class Node {
  constructor(tag, attrs, children) { Object.assign(this, {tag, attrs, children}); }
  setAttribute(name, value) { this.attrs[name] = value; }
  replaceChildren(...nodes) { this.children = nodes; }
}
const h = (tag, attrs, ...children) => new Node(tag, attrs || {}, children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
const sandbox = {
  QueueTab: require(process.argv[2]), h, icon: (name) => h("i", {class: name}), named: (label, hint) => ({"aria-label": label, title: hint || label}),
  START_NOW: {label: "Start now", asked: "Start asked"}, state: {queue_jobs: []}, queueTab: {asked: {}, selected: new Set(), dom: null, home: null}, passkey: true,
  askedOf: () => null,
  proveQueue: async (argvs, label) => { calls.push(["prove", argvs, label]); return sandbox.passkey ? {items: argvs.map((argv) => ({kind: "queue", argv})), proof: {}} : null; },
  sendQueue: async (signed, label) => { calls.push(["send", label]); return {ok: true, data: {jobs: []}}; },
  signQueue: async (argvs, label) => { calls.push(["sign", argvs, label]); return true; },
  load: async () => { calls.push(["load"]); }, toast: (title, lines, good) => calls.push(["toast", title, ...lines, good]),
  drawQueueJobs: () => calls.push(["jobs"]), drawHome: () => calls.push(["home"]),
};
vm.runInNewContext(process.argv[1], sandbox);
const fn = (name) => vm.runInNewContext(name, sandbox);
const nodes = (node, test) => (node instanceof Node ? [...(test(node) ? [node] : []), ...node.children.flatMap((child) => nodes(child, test))] : []);
const item = (split) => nodes(split, (node) => node.attrs.role === "menuitem")[0];
const flush = async () => {
  for (let round = 0; round < 20; round += 1) {
    await new Promise((done) => setImmediate(done));
  }
};
const click = async (node) => {
  calls.length = 0;
  node.attrs.on.click({stopPropagation: () => null, currentTarget: {closest: () => null}});
  await flush();
  return [...calls];
};
const job = (id, extra = {}) => ({id, status: "waiting", override: false, ...extra});
const start = sandbox.QueueTab.ACTIONS.find((action) => action.verb === "override");
const split = (id) => fn("queueActionButton")(start, () => [id], false);
(async () => {
  const out = {};
  sandbox.state.queue_jobs = [job("t-1"), job("t-2", {override: true}), job("t-3", {status: "active"})];
  const one = split("t-1");
  const [main, menu] = one.children;
  out.look = {main: main.attrs.class.split(" "), arrow: nodes(menu, (node) => node.tag === "summary")[0].attrs.class.split(" "), disabled: [main.attrs.disabled || null, main.attrs["aria-disabled"] || null]};
  out.flexible = await click(main);
  out.absolute = await click(item(menu));
  const signed = split("t-2");
  out.signedLook = [signed.children[0].attrs.disabled || null, signed.children[0].attrs["aria-disabled"], item(signed).attrs["aria-disabled"]];
  out.signed = await click(signed.children[0]);
  out.signedArrow = await click(item(signed));
  out.gone = await click(split("t-3").children[0]);
  out.vanished = await click(split("t-9").children[0]);
  sandbox.passkey = false;
  out.canceled = await click(split("t-1").children[0]);
  sandbox.passkey = true;
  sandbox.queueTab.home = {isConnected: true};
  out.widget = await click(split("t-1").children[0]);
  out.widgetGone = await click(split("t-3").children[0]);
  sandbox.queueTab.home = {isConnected: false};
  out.widgetClosed = await click(split("t-3").children[0]);
  sandbox.queueTab.home = null;
  const sheet = fn("startNow")(sandbox.state.queue_jobs[0], sandbox.START_NOW);
  out.sheet = await click(sheet.children[0]);
  out.sheetAsked = sheet.children[0].attrs["data-asked"];
  out.sheetSigned = await click(fn("startNow")(sandbox.state.queue_jobs[1], sandbox.START_NOW).children[0]);
  console.log(JSON.stringify(out));
})();
"""


def start_blocks(source: str) -> str:
    """Args:
        source: the queue page files joined, as they stand or mutated for a negative control.

    Returns:
        Its START_BLOCKS functions, joined.
    """
    parts = []
    for name in START_BLOCKS:
        found = re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {', '.join(QUEUE_PAGES)}")
        parts.append(found.group(0))
    return "\n".join(parts)


def start_probe(source: str) -> dict:
    """Args:
        source: the queue page files joined, as the probe runs them.

    Returns:
        What START_PROBE printed for it.
    """
    done = subprocess.run(["node", "-e", START_PROBE, start_blocks(source), str(QUEUE_TAB)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def override(entry_id: str) -> dict:
    return {"kind": "queue", "argv": ["override", entry_id]}


def setting(key: str, value: str) -> dict:
    return {"kind": "queue", "argv": ["config", "set", key, value]}


class TestQueueArgv(unittest.TestCase):
    def test_exactly_override_move_operator_cancel_and_config_set_of_a_known_key_pass(self):
        for argv in (["override", "quality-high-1997"], ["move", "test-4", "--before", "test-2"], ["cancel", "deploy-7", "--operator", "--reason", "frees the slot for a hotfix; rerun after #3169"],
                     ["cancel", "deploy-7", "--operator", "--reason", "x" * 300], ["config", "set", "budget_percent.cpu", "180"], ["config", "set", "slot_limits.gui-dind", "2"],
                     ["config", "set", "ram_cap_percent.test", "35.5"], ["config", "set", "load_limits.sample_seconds", "5"],
                     ["config", "set", "load_limits.band_low", "60"], ["config", "set", "load_limits.band_high", "85"]):
            with self.subTest(argv=argv):
                self.assertEqual(signing.queue_argv(argv), argv)
                self.assertEqual(signing.queue_item(argv), {"kind": "queue", "argv": argv})

    def test_every_other_argv_is_refused(self):
        cases = {
            "not a list": "override x-1", "no texts": ["override", 1], "hold": ["hold", "--kind", "test", "--task", "t", "--", "rm", "-rf", "/"],
            "cancel": ["cancel", "test-1"], "list": ["list", "--json"], "extra": ["override", "test-1", "--session", "x"], "bare id": ["override", "test"],
            "option id": ["override", "--help"], "unknown key": ["config", "set", "cpu_cap_percent.test", "50"], "section only": ["config", "set", "budget_percent", "50"],
            "foreign section": ["config", "set", "thresholds_gb.stop", "1"], "load kinds": ["config", "set", "load_limits.kinds", "1"], "pattern kind": ["config", "set", "slot_limits.*", "1"],
            "exponent": ["config", "set", "budget_percent.cpu", "1e3"], "negative": ["config", "set", "budget_percent.cpu", "-5"], "nan": ["config", "set", "budget_percent.cpu", "NaN"],
            "config get": ["config", "get", "budget_percent.cpu", "1"], "missing value": ["config", "set", "budget_percent.cpu"],
            "cancel without reason": ["cancel", "test-1", "--operator"], "cancel reason flag only": ["cancel", "test-1", "--operator", "--reason"],
            "cancel empty reason": ["cancel", "test-1", "--operator", "--reason", ""], "cancel long reason": ["cancel", "test-1", "--operator", "--reason", "x" * 301],
            "cancel option reason": ["cancel", "test-1", "--operator", "--reason", "--session"], "cancel space reason": ["cancel", "test-1", "--operator", "--reason", " x"],
            "cancel trailing space": ["cancel", "test-1", "--operator", "--reason", "x "], "cancel newline": ["cancel", "test-1", "--operator", "--reason", "a\nb"],
            "cancel bidi": ["cancel", "test-1", "--operator", "--reason", "a\N{RIGHT-TO-LEFT OVERRIDE}b"], "cancel isolate": ["cancel", "test-1", "--operator", "--reason", "a\N{FIRST STRONG ISOLATE}b"],
            "cancel line separator": ["cancel", "test-1", "--operator", "--reason", "a\N{LINE SEPARATOR}b"], "cancel c1": ["cancel", "test-1", "--operator", "--reason", "a\x85b"],
            "cancel flags swapped": ["cancel", "test-1", "--reason", "x", "--operator"], "cancel session": ["cancel", "test-1", "--operator", "--reason", "x", "--session", "s1"],
            "cancel bare id": ["cancel", "test", "--operator", "--reason", "x"], "cancel own session": ["cancel", "test-1", "--session", "s1"],
            "move same id": ["move", "test-1", "--before", "test-1"], "move without before": ["move", "test-1", "test-2"], "move after": ["move", "test-1", "--after", "test-2"],
            "move option id": ["move", "--help", "--before", "test-2"], "move extra": ["move", "test-1", "--before", "test-2", "--session", "x"],
            "no ids": ["jump"], "twice": ["override", "test-1", "test-1"], "lift elsewhere": ["barrier", "--lift", "test-1"], "lift jump": ["jump", "test-1", "--lift"],
            "unknown verb": ["unpin", "test-1"], "too many": ["jump", *(f"test-{n}" for n in range(33))],
            "set no value": ["overrides", "set", "test"], "set bad scope": ["overrides", "set", "Test/e2e", "--ram", "5"], "set twice": ["overrides", "set", "test", "--ram", "5", "--ram", "6"],
            "set unknown option": ["overrides", "set", "test", "--swap", "5"], "set permanent and hours": ["overrides", "set", "test", "--ram", "5", "--hours", "2", "--permanent"],
            "set fraction slots": ["overrides", "set", "test", "--slots", "2.5"], "set missing value": ["overrides", "set", "test", "--ram"],
            "reset nothing": ["overrides", "reset"], "reset queue id": ["overrides", "reset", "test-1"], "reset all and id": ["overrides", "reset", "--all", "o1"],
            "move without target": ["move", "test-3"], "move bare id": ["move", "test", "--before", "test-1"], "move two": ["move", "test-3", "test-4", "--before", "test-1"],
        }
        for name, argv in cases.items():
            with self.subTest(name=name):
                self.assertRaises(signing.Refused, signing.queue_argv, argv)

    def test_the_operator_verbs_take_several_ids_and_the_overrides_their_grammar(self):
        for argv in (["override", "test-1", "deploy-2"], ["jump", "test-3", "test-1"], ["barrier", "test-5"], ["barrier", "test-5", "test-6", "--lift"],
                     ["overrides", "set", "test/e2e", "--slots", "3", "--hours", "2"], ["overrides", "set", "test", "--repo", "skills", "--ram", "30.5", "--permanent"],
                     ["overrides", "set", "test", "--job", "test-6401", "--cpu", "20", "--disk", "4", "--hours", "24"],
                     ["overrides", "reset", "o1", "o12"], ["overrides", "reset", "--all"], ["move", "test-3", "--before", "test-1"]):
            with self.subTest(argv=argv):
                self.assertEqual(signing.queue_argv(argv), argv)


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
            ["band", "Load band", True, ["load_limits.band_low", "load_limits.band_high", "budget_percent.cpu", "budget_percent.ram"], ["load_limits.cpu_percent", "load_limits.mem_percent", "load_limits.sample_seconds", "load_limits.light_nice", "load_limits.core_ceiling", "load_limits.core_floor", "load_limits.temp_cap_c", "load_limits.held_nice", "load_limits.light_span_c", "load_limits.cpu_overbook_percent"], []],
            ["order", "Order", True, ["strategy.backfill"], [], []],
            ["times", "Times and logs", True, [], ["policy.drain_after_minutes", "policy.idle_minutes", "policy.ramp_seconds", "policy.admit_seconds", "policy.log_cap_mb", "policy.log_age_hours", "policy.override_hours"], []],
            ["pause", "Pause", True, ["pause.who", "pause.start_now", "pause.light", "pause.card_rows"], [], []],
            ["slots", "Slots", True, ["slot_limits.gate", "slot_limits.test"], ["ram_cap_percent.gate", "ram_cap_percent.test"], []],
            ["disk", "Disk", True, [], [], [{"kind": "test", "signature": "make test", "need_gb": 2}]],
        ])
        self.assertTrue(self.data["meanings"])
        self.assertEqual(self.data["bare"], [["band", 4, 10], ["order", 1, 0], ["times", 0, 7], ["pause", 4, 0], ["slots", 0, 0], ["disk", 0, 0]])

    def test_every_grouped_key_is_one_the_signed_contract_takes_and_every_fixed_key_shows_once(self):
        keys = [key for group in self.data["groups"] for key in [*group[3], *group[4]]]
        self.assertEqual(len(keys), len(set(keys)))
        for key in keys:
            with self.subTest(key=key):
                self.assertEqual(signing.queue_argv(["config", "set", key, "1"]), ["config", "set", key, "1"])
        fixed = {f"{section}.{name}" for section, names in signing.QUEUE_SETTINGS.items() if names for name in names}
        self.assertEqual(fixed, {key for key in keys if not key.startswith(("slot_limits.", "ram_cap_percent."))})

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


class TestStartNowButtons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = "\n".join(path.read_text(encoding="utf-8") for path in QUEUE_FILES)
        cls.data = start_probe(cls.source)

    def test_the_green_main_part_of_a_card_starts_its_job_flexible_and_the_arrow_absolute(self):
        look = self.data["look"]
        self.assertIn("primary", look["main"])
        self.assertIn("primary", look["arrow"])
        self.assertEqual(look["disabled"], [None, None])
        self.assertEqual(self.data["flexible"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"], ["send", "Start now t-1"], ["jobs"], ["load"], ["jobs"]])
        self.assertEqual(self.data["absolute"][0], ["prove", [["override", "t-1", "--mode", "absolute"]], "Start now, absolute t-1"])
        for argv in (["override", "t-1", "--mode", "flexible"], ["override", "t-1", "--mode", "absolute"]):
            self.assertEqual(signing.queue_argv(argv), argv)

    def test_the_main_part_of_the_detail_sheet_starts_flexible_and_takes_the_asked_look(self):
        self.assertEqual(self.data["sheet"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"], ["send", "Start now t-1"], ["jobs"], ["load"]])
        self.assertEqual(self.data["sheetAsked"], "")

    def test_a_signed_job_looks_disabled_and_a_click_only_toasts_that_it_is_signed(self):
        signed = ["toast", "Start now t-2: not sent", "t-2 already holds a signed Start now: it starts once the live guard and the disk allow; nothing was sent", False]
        self.assertEqual(self.data["signedLook"], [None, "true", "true"])
        self.assertEqual(self.data["signed"], [signed, ["jobs"]])
        self.assertEqual(self.data["signedArrow"], [["toast", "Start now, absolute t-2: not sent", signed[2], False], ["jobs"]])
        self.assertEqual(self.data["sheetSigned"], [signed, ["jobs"]])

    def test_a_job_that_no_longer_waits_toasts_why_and_opens_no_passkey(self):
        for name, job in (("gone", "t-3"), ("vanished", "t-9")):
            with self.subTest(job=job):
                self.assertEqual(self.data[name], [["toast", f"Start now {job}: not sent", f"{job} no longer waits in the queue: it started, finished or left; nothing was sent", False], ["jobs"]])

    def test_a_canceled_passkey_sends_nothing_and_still_repaints(self):
        self.assertEqual(self.data["canceled"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"]])

    def test_the_pinned_home_tile_repaints_after_every_request_and_refusal(self):
        self.assertEqual(self.data["widget"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"], ["home"], ["send", "Start now t-1"], ["jobs"], ["home"], ["load"], ["jobs"], ["home"]])
        self.assertEqual(self.data["widgetGone"][1:], [["jobs"], ["home"]])
        self.assertEqual(self.data["widgetClosed"][1:], [["jobs"]])

    def test_negative_control_a_ghost_main_part_or_no_home_repaint_fails(self):
        self.assertIn(GREEN, self.source)
        self.assertIn(WIDGET, self.source)
        ghost = start_probe(self.source.replace(GREEN, 'const look = "ghost";'))
        self.assertNotIn("primary", ghost["look"]["main"])
        deaf = start_probe(self.source.replace(WIDGET, "if (false) {"))
        self.assertNotIn(["home"], deaf["widget"])
        self.assertNotEqual(deaf["widget"], self.data["widget"])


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


class TestQueueRowLayers(unittest.TestCase):
    def test_a_row_carries_its_pins_needs_and_learning_bounded_and_an_older_row_none_of_them(self):
        ride = {"id": "o1", "scope": "test/e2e", "repository": None, "job": None, "field": "ram", "value": 20, "expires": None, "by": "Operator", "at": 1}
        raw = {"id": "test-1", "status": "waiting", "jump": True, "barrier": False, "needs": {"cpu_percent": 30.0, "ram_bytes": 1024, "disk_bytes": -5},
               "learning": {"source": "branch", "subkind": "test/e2e", "values": {"ram": {"learned": 12.5, "effective": 20, "override": ride}, "cpu": "x"}}}
        job = queue_order.queue_job(raw)
        self.assertTrue(job["jump"])
        self.assertNotIn("barrier", job)
        self.assertEqual(job["needs"], {"cpu_percent": 30.0, "ram_bytes": 1024.0, "disk_bytes": None})
        self.assertEqual(job["learning"]["source"], "branch")
        self.assertEqual(job["learning"]["values"]["ram"], {"learned": 12.5, "effective": 20.0, "override": {
            "id": "o1", "scope": "test/e2e", "repository": None, "job": None, "field": "ram", "by": "Operator", "value": 20.0, "expires": None}})
        self.assertEqual(job["learning"]["values"]["cpu"], {"learned": None, "effective": None, "override": None})
        self.assertIsNone(queue_order.queue_job({**raw, "learning": {"source": "nowhere", "values": {}}})["learning"]["source"])
        older = queue_order.queue_job({"id": "test-2", "status": "waiting"})
        self.assertFalse({"jump", "barrier", "learning", "needs"} & set(older))

    def test_a_row_serves_its_core_span_and_its_granted_of_online_cores_bounded(self):
        ride = {"id": "o2", "scope": "quality-high", "repository": None, "job": "quality-high-7", "field": "cores_max", "value": 18, "expires": None, "by": "Operator", "at": 1}
        values = {"cores_min": {"learned": 12, "effective": 12, "override": None}, "cores_max": {"learned": 16, "effective": 18, "override": ride}}
        learning = queue_order.queue_job({"id": "quality-high-7", "learning": {"values": values, "cores": {"granted": 14, "online": "x"}}})["learning"]
        self.assertEqual([learning["values"]["cores_min"], learning["values"]["cores_max"]["effective"], learning["values"]["cores_max"]["override"]["field"], learning["cores"]],
                         [{"learned": 12.0, "effective": 12.0, "override": None}, 18.0, "cores_max", {"granted": 14.0, "online": None}])

    def test_learned_keeps_the_table_and_the_overrides_of_a_queue_that_prints_them(self):
        data = {**LEARNED, "table": [{"kind": "test"}], "overrides": [], "unknown": 1}
        self.assertEqual(queue_order.learned_of(json.dumps(data)), {**LEARNED, "table": [{"kind": "test"}], "overrides": []})
        self.assertEqual(queue_order.learned_of(json.dumps({**LEARNED, "table": "x"})), LEARNED)


class TestHubQueue(HubCase):
    def test_two_staged_settings_take_one_signature_and_become_one_runner_job_each(self):
        items = [setting("budget_percent.cpu", "180"), setting("slot_limits.test", "2")]
        payload = self.prepare(items)["payload"]
        self.assertEqual(sorted(payload["items"]), sorted(signing.item_hash(signing.queue_item(item["argv"])) for item in items))
        proof = self.pin().proof(payload, self.origin)
        self.assertEqual(self.post_json("/api/queue", {"items": items, "proof": None}, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json("/api/queue", {"items": items, "proof": proof}, {"Host": self.host})[0], 403)
        status, _, body = self.post_json("/api/queue", {"items": items, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        self.assertEqual(len(json.loads(body)["jobs"]), 2)
        jobs = self.runner_jobs()
        self.assertEqual(sorted((job["kind"], job["argv"], job["command"]) for job in jobs), sorted(("queue", item["argv"], "queue.py " + " ".join(item["argv"])) for item in items))

    def test_the_hub_refuses_a_malformed_or_forged_queue_change_before_it_queues(self):
        for name, items in (("hold", [{"kind": "queue", "argv": ["hold", "--", "true"]}]), ("unknown key", [setting("cpu_cap_percent.test", "5")]), ("twice", [override("test-1"), override("test-1")]), ("extra key", [{**override("test-1"), "id": "x"}])):
            with self.subTest(name=name):
                status, _, body = self.post_json("/api/sign", {"items": items}, self.guard(self.host))
                self.assertEqual(status, 400, body)
        proof = self.signed([override("test-1")], self.pin())
        status, _, body = self.post_json("/api/queue", {"items": [override("test-2")], "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual(self.runner_jobs(), [])

    def test_the_queue_route_serves_learned_json_read_only_and_none_without_it(self):
        script = fake_queue(self.state.parent / "fake-skills", LEARNED_QUEUE, LEARNED)
        self.httpd.hub.queue_order.script = script
        status, _, body = self.get("/api/queue")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body), {"learned": LEARNED, "priority": None})
        self.assertEqual(calls(script), ["learned --json", "priority list --json"])
        broken = fake_queue(self.state.parent / "broken-skills", LEARNED_QUEUE, {**LEARNED, "kinds": []})
        self.httpd.hub.queue_order.script = broken
        self.assertEqual(json.loads(self.get("/api/queue")[2]), {"learned": None, "priority": None})

    def test_a_learned_view_over_the_list_limit_still_reaches_the_hub(self):
        big = {**LEARNED, "history": LEARNED["history"] * 12000}
        self.assertGreater(len(json.dumps(big)), queue_order.ORDER_LIMIT)
        script = fake_queue(self.state.parent / "big-skills", LEARNED_QUEUE, big)
        self.httpd.hub.queue_order.script = script
        status, _, body = self.get("/api/queue")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["learned"]["load_limits"], LEARNED["load_limits"])


class TestRunnerQueue(HubCase):
    def setUp(self):
        super().setUp()
        self.home = self.outside / "home"
        self.config = self.home / ".claude" / "agents-council" / "config.json"
        self.config.parent.mkdir(parents=True)
        shipped = json.loads((REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json").read_text(encoding="utf-8"))
        self.config.write_text(json.dumps(shipped), encoding="utf-8")
        self.council.mkdir(exist_ok=True)
        me = os.getpid()
        entry = {"id": "test-1", "seq": 1, "kind": "test", "task": "work/a", "need_gb": 0, "hotfix": None, "workdir": "/w1", "session": "s1", "name": "s1",
                 "pid": me, "pid_start": None, "child": None, "child_start": None, "status": "waiting", "enqueued": time.time(), "granted": None, "cmd": "true"}
        (self.council / "queue.json").write_text(json.dumps({"seq": 1, "entries": [entry]}), encoding="utf-8")

    def run_queue_runner(self, flags: list[str]) -> None:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state)]
        command = [sys.executable, str(RUNNER_ONCE), str(self.masking), "--port", str(self.port), "--interval", "0.1", *trust, *flags, "--once"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "HOME": str(self.home)})
        self.assertEqual(done.returncode, 0, done.stderr)

    def queue(self, items: list[dict]) -> None:
        proof = self.signed(items, self.pin())
        status, _, body = self.post_json("/api/queue", {"items": items, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 202, body)

    def finished(self) -> list[tuple[str, int | None]]:
        return [(job["status"], job["code"]) for job in sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])]

    def flags(self) -> list[str]:
        return ["--queue", str(QUEUE), "--council", str(self.council), "--rasci", str(REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py")]

    def test_the_runner_overrides_the_signed_job_and_sets_both_signed_settings_by_argv(self):
        self.queue([override("test-1"), setting("budget_percent.cpu", "180"), setting("load_limits.cpu_percent", "95")])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("done", 0)] * 3)
        entry = json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["entries"][0]
        self.assertIn("ts", entry["override"])
        cfg = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual((cfg["budget_percent"]["cpu"], cfg["load_limits"]["cpu_percent"]), (180, 95))

    def test_the_runner_cancels_a_waiting_job_of_any_session_by_the_signed_reason_and_calls_its_agent(self):
        self.queue([{"kind": "queue", "argv": ["cancel", "test-1", "--operator", "--reason", "frees the slot"]}])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("done", 0)])
        self.assertEqual(json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["entries"], [])
        rows = [json.loads(line) for line in (self.council / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["class"], row["to"], row["text"]) for row in rows], [("call", ["s1"], "Operator cancelled queue job test-1 (true): frees the slot")])

    def test_a_value_queue_py_refuses_fails_the_job_and_leaves_the_config(self):
        before = self.config.read_bytes()
        self.queue([setting("load_limits.mem_percent", "101")])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("failed", 2)])
        self.assertEqual(self.config.read_bytes(), before)

    def test_without_queue_the_runner_refuses_and_writes_nothing(self):
        before = (self.council / "queue.json").read_bytes()
        self.queue([override("test-1")])
        self.run_queue_runner([])
        self.assertEqual([(job["status"], job["output"]) for job in self.httpd.hub.jobs.listed()], [("refused", runner.UNQUEUED)])
        self.assertEqual((self.council / "queue.json").read_bytes(), before)

    def test_the_runner_refuses_an_argv_that_differs_from_the_signed_one(self):
        self.queue([override("test-1")])
        job = self.httpd.hub.jobs.listed()[0]
        self.httpd.hub.jobs.change(job["id"], {"argv": ["override", "test-2"]})
        self.run_queue_runner(self.flags())
        refused = self.httpd.hub.jobs.listed()[0]
        self.assertEqual(refused["status"], "refused")
        self.assertIn("does not list this item", refused["output"])

    def test_the_runner_pauses_by_the_signed_argv_and_sets_a_signed_pause_setting(self):
        self.queue([{"kind": "queue", "argv": ["pause"]}, setting("pause.who", "2")])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("done", 0)] * 2)
        held = json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["pause"]
        self.assertEqual((held["by"], "until" in held), ("Operator", False))
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8"))["pause"]["who"], 2)

    def test_the_runner_refuses_a_pause_tampered_into_a_resume_and_the_store_stays(self):
        self.queue([{"kind": "queue", "argv": ["pause"]}])
        job = self.httpd.hub.jobs.listed()[0]
        self.httpd.hub.jobs.change(job["id"], {"argv": ["resume"]})
        before = (self.council / "queue.json").read_bytes()
        self.run_queue_runner(self.flags())
        refused = self.httpd.hub.jobs.listed()[0]
        self.assertEqual(refused["status"], "refused")
        self.assertIn("does not list this item", refused["output"])
        self.assertEqual((self.council / "queue.json").read_bytes(), before)

    def test_an_unsigned_pause_is_refused_before_the_runner_gets_a_job(self):
        status = self.post_json("/api/queue", {"items": [{"kind": "queue", "argv": ["pause"]}], "proof": None}, self.guard(self.host))[0]
        self.assertEqual(status, 400)
        self.assertEqual(self.httpd.hub.jobs.listed(), [])

    def test_queue_refusal_checks_the_argv_shape_before_any_signature(self):
        reason = runner.queue_refusal({"argv": ["hold", "--", "true"], "proof": None}, mock.Mock(), time.time())
        self.assertIn("queue.py override|jump|barrier <id>..., move <id> --before <id>, cancel <id> --operator --reason <text>, overrides set|reset, priority set|rm or config set", reason)
        with self.assertRaises(signing.Refused):
            runner.queue({"argv": ["cancel", "test-1"]}, runner.Scripts(register=None, gates=None, queue=Path("/x/queue.py"), schedules=None, radio=None), print)


if __name__ == "__main__":
    unittest.main()
