from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB, QUEUE_PAGES, signing
from kvb_orchestrator import queue_order
from kvb_orchestrator.queuelist.rows import queue_job
from test_hub_queue_controls import LEARNED
from test_hub_queue_overlay import calls, fake_queue

TEMPLATES = HUB / "templates"
QUEUE_TAB = TEMPLATES / "queuetab.js"
RULES = [{"agent": "Skills", "mode": "flexible"}, {"agent": "Main 2.0", "mode": "absolute"}, {"kind": "test", "subkind": "e2e", "mode": "absolute"}, {"kind": "gate", "mode": "normal"}]
PRIORITY_QUEUE = """import json
import pathlib
import sys

here = pathlib.Path(__file__)
with here.with_suffix(".calls").open("a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
shown = {("learned", "--json"): "rows.json", ("priority", "list", "--json"): "rules.json"}.get(tuple(sys.argv[1:]))
if shown is None:
    sys.exit(2)
sys.stdout.write(here.with_name(shown).read_text(encoding="utf-8"))
"""
TAB_PROBE = r"""
const Q = require(process.argv[1]);
const rules = JSON.parse(process.argv[2]);
const job = (id, priority, extra = {}) => ({id, kind: "test", agent: "Stage", status: "waiting", ...(priority ? {priority} : {}), ...extra});
const free = {cpu_percent: 40, ram_bytes: 8e9, disk_bytes: 1e11};
const flexible = [job("a", {mode: "flexible", rule: "agent=Skills"}, {free, needs: {cpu_percent: 10, ram_bytes: 2e9}}), job("b", null, {free})];
console.log(JSON.stringify({
  badges: [job("a", {mode: "absolute", rule: "kind=test/e2e"}), job("b", {mode: "flexible", rule: "job"}), job("c", {mode: "normal", rule: null}), job("d", null), job("e", {mode: "flexible", rule: null})].map(Q.priorityBadge),
  rules: Q.priorityRules([...rules, {mode: "absolute"}, {agent: "X", mode: "urgent"}, null]).map((rule) => [rule.label, rule.mode]),
  agents: ["Skills", "Main 2.0", "Stage"].map((name) => Q.agentMode(rules, name)),
  switches: [Q.agentArgv(rules, "Stage", "absolute"), Q.agentArgv(rules, "Skills", "normal"), Q.agentArgv(rules, "Skills", "flexible"), Q.agentArgv(rules, "Stage", "normal"), Q.agentArgv(rules, "Main 2.0", "flexible")],
  sets: [Q.priorityArgv({kind: "gate", subkind: "test/e2e"}, "absolute"), Q.priorityArgv({kind: "test", subkind: "e2e"}, "flexible"), Q.priorityArgv({}, "absolute"), Q.priorityArgv({kind: "test"}, "urgent"), Q.priorityRmArgv({kind: "gate"}), Q.priorityRmArgv({})],
  starts: [Q.startArgv(["q-1"], "flexible"), Q.startArgv(["q-1", "q-2"], "absolute"), Q.startArgv(["q-1"], undefined), Q.startArgv([], "absolute")],
  ids: [Q.startIds(["override", "q-1", "q-2", "--mode", "absolute"]), Q.startIds(["override", "q-1"])],
  pickers: Q.priorityPickers({kinds: {test: {}, gate: {}}, table: [{kind: "test"}, {kind: "test/e2e"}, {kind: "deploy/swarm"}]}, ["Stage", "Skills"], rules),
  room: [Q.priorityRoom(flexible, {load_limits: {band_high: 90}}), Q.priorityRoom([job("a", {mode: "absolute", rule: "job"}, {free}), ...flexible], {load_limits: {band_high: 90}}),
    Q.priorityRoom([job("b", null, {free})], null), Q.priorityRoom([job("a", {mode: "flexible", rule: "job"})], null)],
  reason: [Q.reason(job("w", null, {reason: "waits behind absolute deploy-7 (agent=Main 2.0)"})), Q.reason(job("w", null, {reason: "waits behind hotfix fix-1"}))],
  profiles: (() => {
    const learned = {priority_profiles: [{name: "absolute", ring: {colour: "#d4a017", style: "solid", width: 2}}, {name: "flexible", ring: {colour: "#3b82f6", style: "dashed", width: 2}},
      {name: "Background", ring: {colour: "#888888", style: "dotted", width: 1}}, {name: "Odd", ring: {colour: "red", style: "wavy", width: 1}}]};
    const modes = Q.profileCycle(learned);
    const own = [{agent: "Bg", mode: "Background"}];
    return {cycle: modes, bare: Q.profileCycle(null), looks: ["Background", "absolute", "normal", "Odd", "Nope"].map((mode) => Q.profileLook(learned, mode)),
      rules: [Q.priorityRules(own).length, Q.priorityRules(own, modes).length], agent: [Q.agentMode(own, "Bg"), Q.agentMode(own, "Bg", modes)],
      argv: [Q.agentArgv([], "Bg", "Background"), Q.agentArgv([], "Bg", "Background", modes)]};
  })(),
}));
"""
PAGE_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, tab] = [process.argv[1], process.argv[2]];
const QueueTab = require(tab);
const signs = [];
const flat = (children) => children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
const node = (tag, attrs, children) => {
  const {on, ...rest} = attrs || {};
  return {tag, attrs: rest, children, listeners: on || {}, disabled: Boolean(rest.disabled), replaceChildren(...kids) { this.children = kids; }, setAttribute(name, value) { this.attrs[name] = value; }};
};
const context = {
  console, JSON, Math, Object, Array, String, Number, Boolean, Promise, Set, Map, Date, QueueTab, QueueClock: require(`${dir}/queueclock.js`), signs,
  h: (tag, attrs, ...children) => node(tag, attrs, flat(children)), s: (tag, attrs, ...children) => node(tag, attrs, flat(children)),
  named: (label, hint) => ({"aria-label": label, title: hint || label}), icon: (name) => node("svg", {"data-icon": name}, []), revealed: (text) => String(text),
  stored: (key, fallback) => fallback, keep: () => true, keyAttrs: (id, attrs) => attrs, ui: {offline: false},
  state: {agent_order: ["Stage", "Skills"], queue_jobs: [{id: "q-1", status: "waiting", override: false}, {id: "q-2", status: "waiting", override: false}], jobs: [], runner_down: false},
  SignItems: {items: {queue: (argv) => ({kind: "queue", argv})}},
  proofFor: async (items) => {
    signs.push(items.map((item) => item.argv));
    return {proof: "signed"};
  },
  sendJson: async () => ({ok: true, data: {jobs: ["runner-1"]}}), toast: () => null, fail: () => [], load: async () => null, drawAgentOrder: () => null,
  fetch: async () => ({ok: false}), window: {setTimeout: () => 0, clearTimeout: () => null, requestAnimationFrame: () => 0},
};
const probe = `
const walk = (item, found) => {
  if (item && typeof item === "object") {
    found.push(item);
    (item.children || []).forEach((child) => walk(child, found));
  }
  return found;
};
const find = (root, test) => walk(root, []).find(test);
const event = {stopPropagation: () => null, currentTarget: {closest: () => null}};
(async () => {
  const out = {};
  const split = startNow({id: "q-1", status: "waiting", override: false}, START_NOW);
  out.split = [split.attrs.class, walk(split, []).filter((item) => item.attrs && (item.attrs["data-start"] || item.attrs["data-start-absolute"])).map((item) => item.tag)];
  await find(split, (item) => item.attrs["data-start"] === "q-1").listeners.click(event);
  await find(split, (item) => item.attrs["data-start-absolute"] === "q-1").listeners.click(event);
  const card = queueActionButton(QueueTab.ACTIONS.find((action) => action.verb === "override"), () => ["q-2"], false);
  await find(card, (item) => item.attrs["data-start-absolute"] === "q-2").listeners.click(event);
  queueTab.priority = JSON.parse(rules);
  const section = prioritySection();
  out.rows = walk(section, []).filter((item) => item.attrs && item.attrs["data-rule-scope"]).map((item) => [item.attrs["data-rule-scope"], item.attrs["data-mode"]]);
  out.pickers = walk(section, []).filter((item) => item.attrs && item.attrs["data-priority-pick"]).map((item) => [item.attrs["data-priority-pick"], item.children.slice(1).map((option) => option.attrs.value)]);
  await find(section, (item) => item.attrs["data-rule-remove"] === "kind=gate").listeners.click(event);
  queueTab.draft = {agent: "", kind: "deploy", subkind: "", mode: "absolute"};
  await find(section, (item) => item.attrs && Object.hasOwn(item.attrs, "data-priority-add")).listeners.click(event);
  const badge = priorityBadge({id: "q-1", priority: {mode: "absolute", rule: "agent=Skills"}});
  out.badge = [badge.attrs["data-priority"], badge.attrs.title, badge.children];
  out.none = priorityBadge({id: "q-2", priority: {mode: "normal", rule: null}});
  out.signs = signs;
  console.log(JSON.stringify(out));
})();
`;
const source = JSON.parse(process.argv[4]).map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n");
context.rules = process.argv[3];
vm.runInNewContext(`${source}\n${probe}`, context);
"""


def node(probe: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", probe, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def change(argv: list[str]) -> dict:
    return {"kind": "queue", "argv": argv}


class TestPriorityArgv(unittest.TestCase):
    def test_priority_set_rm_and_a_start_mode_pass_the_signed_contract(self):
        for argv in (["priority", "set", "--agent", "Main 2.0", "--mode", "absolute"], ["priority", "set", "--kind", "test", "--subkind", "e2e", "--mode", "flexible"],
                     ["priority", "set", "--subkind", "e2e", "--agent", "Skills", "--kind", "test", "--mode", "normal"], ["priority", "rm", "--agent", "Skills"], ["priority", "rm", "--kind", "gate"],
                     ["override", "test-1", "--mode", "absolute"], ["override", "test-1", "test-2", "--mode", "flexible"], ["override", "test-1"]):
            with self.subTest(argv=argv):
                self.assertEqual(signing.queue_argv(argv), argv)

    def test_an_invalid_mode_or_scope_is_refused(self):
        cases = {
            "malformed mode": ["priority", "set", "--agent", "Skills", "--mode", "ur!gent"], "set without mode": ["priority", "set", "--agent", "Skills"],
            "rm with mode": ["priority", "rm", "--agent", "Skills", "--mode", "normal"], "no scope": ["priority", "set", "--mode", "absolute"],
            "twice": ["priority", "set", "--kind", "test", "--kind", "gate", "--mode", "absolute"], "dash agent": ["priority", "set", "--agent", "-x", "--mode", "absolute"],
            "unknown scope": ["priority", "set", "--repo", "skills", "--mode", "absolute"], "upper kind": ["priority", "set", "--kind", "Test", "--mode", "absolute"],
            "subkind alone": ["priority", "set", "--subkind", "e2e", "--mode", "absolute"], "slash subkind": ["priority", "set", "--kind", "test", "--subkind", "test/e2e", "--mode", "absolute"],
            "dangling": ["priority", "set", "--kind"], "list": ["priority", "list", "--json"], "bare": ["priority"],
            "normal start": ["override", "test-1", "--mode", "normal"], "mode first": ["override", "--mode", "absolute", "test-1"], "mode only": ["override", "--mode", "absolute"],
            "jump mode": ["jump", "test-1", "--mode", "absolute"],
        }
        for name, argv in cases.items():
            with self.subTest(name=name):
                self.assertRaises(signing.Refused, signing.queue_argv, argv)


class TestPriorityRows(unittest.TestCase):
    def test_a_row_carries_its_priority_and_a_malformed_one_none(self):
        self.assertEqual(queue_job({"id": "q-1", "priority": {"mode": "absolute", "rule": "agent=Skills"}})["priority"], {"mode": "absolute", "rule": "agent=Skills"})
        self.assertEqual(queue_job({"id": "q-1", "priority": {"mode": "flexible", "rule": None}})["priority"], {"mode": "flexible", "rule": None})
        background = {"mode": "Background", "rule": "agent=Bg", "ring": {"colour": "#888888", "style": "dotted", "width": 1}}
        self.assertEqual(queue_job({"id": "q-1", "priority": background})["priority"], background)
        for raw in ({"mode": "-urgent"}, {"mode": "ur!gent"}, "absolute", None):
            with self.subTest(raw=raw):
                self.assertNotIn("priority", queue_job({"id": "q-1", "priority": raw}))

    def test_the_rules_read_as_a_list_or_under_rules_and_malformed_ones_drop(self):
        expected = [{"agent": "Skills", "kind": None, "subkind": None, "mode": "flexible"}, {"agent": None, "kind": "test", "subkind": "e2e", "mode": "absolute"}]
        raw = [RULES[0], RULES[2], {"mode": "absolute"}, {"agent": "X", "mode": "ur!gent"}, "x"]
        self.assertEqual(queue_order.rules_of(json.dumps(raw)), expected)
        self.assertEqual(queue_order.rules_of(json.dumps({"rules": raw})), expected)
        for output in (None, "", "not json", '{"rules": 5}'):
            with self.subTest(output=output):
                self.assertIsNone(queue_order.rules_of(output))


class TestPriorityModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(TAB_PROBE, str(QUEUE_TAB), json.dumps(RULES))

    def test_the_badge_is_a_lock_for_absolute_and_a_shuffle_for_flexible_naming_the_deciding_rule(self):
        self.assertEqual(self.data["badges"], [
            {"mode": "absolute", "text": "🔒", "title": "Absolute priority, decided by the rule kind=test/e2e"},
            {"mode": "flexible", "text": "🔀", "title": "Flexible priority, decided by its own Start now"},
            None, None,
            {"mode": "flexible", "text": "🔀", "title": "Flexible priority, decided by no rule named"},
        ])

    def test_the_rules_list_every_valid_rule_with_its_scopes(self):
        self.assertEqual(self.data["rules"], [["agent=Skills", "flexible"], ["agent=Main 2.0", "absolute"], ["kind=test · subkind=e2e", "absolute"], ["kind=gate", "normal"]])
        self.assertEqual(self.data["pickers"], {"agents": ["Stage", "Skills", "Main 2.0"], "kinds": ["gate", "test"], "subkinds": ["deploy/swarm", "test/e2e"]})

    def test_the_agent_switch_writes_its_own_rule_and_normal_removes_it(self):
        self.assertEqual(self.data["agents"], ["flexible", "absolute", "normal"])
        self.assertEqual(self.data["switches"], [["priority", "set", "--agent", "Stage", "--mode", "absolute"], ["priority", "rm", "--agent", "Skills"], None, None,
                                                 ["priority", "set", "--agent", "Main 2.0", "--mode", "flexible"]])
        self.assertEqual(self.data["sets"], [["priority", "set", "--kind", "test", "--subkind", "e2e", "--mode", "absolute"], ["priority", "set", "--kind", "test", "--subkind", "e2e", "--mode", "flexible"], None, None, ["priority", "rm", "--kind", "gate"], None])
        for argv in [*filter(None, self.data["switches"]), *filter(None, self.data["sets"])]:
            self.assertEqual(signing.queue_argv(argv), argv)

    def test_start_now_starts_flexible_and_only_its_arrow_absolute(self):
        self.assertEqual(self.data["starts"], [["override", "q-1", "--mode", "flexible"], ["override", "q-1", "q-2", "--mode", "absolute"], ["override", "q-1", "--mode", "flexible"], None])
        self.assertEqual(self.data["ids"], [["q-1", "q-2"], ["q-1"]])

    def test_the_gauge_shows_the_room_flexible_leaves_and_none_under_absolute(self):
        flexible, held, normal, unknown = self.data["room"]
        self.assertEqual({key: flexible[key] for key in ("cpu", "ram", "share", "held", "flexible")}, {"cpu": 20, "ram": 6e9, "share": 22, "held": False, "flexible": 1})
        self.assertEqual(flexible["text"], "Flexible priority leaves 20 % CPU and 6 GB RAM to the other jobs")
        self.assertEqual((held["cpu"], held["ram"], held["held"], held["absolute"]), (0, 0, True, 1))
        self.assertIsNone(normal)
        self.assertEqual((unknown["cpu"], unknown["ram"], unknown["share"]), (None, None, None))

    def test_the_avatar_cycle_lists_every_profile_then_normal_and_falls_back_to_the_presets(self):
        found = self.data["profiles"]
        self.assertEqual(found["cycle"], ["absolute", "flexible", "Background", "Odd", "normal"])
        self.assertEqual(found["bare"], ["absolute", "flexible", "normal"])
        self.assertEqual(found["looks"], [{"colour": "#888888", "style": "dotted"}, {"colour": "#d4a017", "style": "solid"}, None, None, None])

    def test_an_own_profile_rule_counts_only_once_the_profile_is_known(self):
        found = self.data["profiles"]
        self.assertEqual(found["rules"], [0, 1])
        self.assertEqual(found["agent"], ["normal", "Background"])
        self.assertEqual(found["argv"], [None, ["priority", "set", "--agent", "Bg", "--mode", "Background"]])
        self.assertEqual(signing.queue_argv(found["argv"][1]), found["argv"][1])

    def test_a_job_held_by_an_absolute_one_names_it_and_its_rule(self):
        self.assertEqual(self.data["reason"], ["Absolute priority goes first: deploy-7 (agent=Main 2.0)", "A hotfix goes first: fix-1"])


class TestPriorityPage(unittest.TestCase):
    def run_page(self, tab: Path) -> dict:
        return node(PAGE_PROBE, str(TEMPLATES), str(tab), json.dumps(RULES), json.dumps(QUEUE_PAGES))

    def test_the_split_button_and_the_rules_section_sign_the_right_argvs(self):
        data = self.run_page(QUEUE_TAB)
        self.assertEqual(data["split"], ["queue-split", ["button", "button"]])
        self.assertEqual(data["rows"], [["agent=Skills", "flexible"], ["agent=Main 2.0", "absolute"], ["kind=test · subkind=e2e", "absolute"], ["kind=gate", "normal"]])
        self.assertEqual(data["pickers"], [["agent", ["Stage", "Skills", "Main 2.0"]], ["kind", ["gate", "test"]], ["subkind", ["test/e2e"]]])
        self.assertEqual(data["badge"], ["absolute", "Absolute priority, decided by the rule agent=Skills", ["🔒"]])
        self.assertIsNone(data["none"])
        self.assertEqual(data["signs"], [
            [["override", "q-1", "--mode", "flexible"]], [["override", "q-1", "--mode", "absolute"]], [["override", "q-2", "--mode", "absolute"]],
            [["priority", "rm", "--kind", "gate"]], [["priority", "set", "--kind", "deploy", "--mode", "absolute"]],
        ])

    def test_negative_control_an_arrow_that_ignores_the_mode_starts_flexible(self):
        source = QUEUE_TAB.read_text(encoding="utf-8")
        mutated = source.replace('mode === "absolute" ? "absolute" : "flexible"', '"flexible"')
        self.assertNotEqual(mutated, source)
        with tempfile.TemporaryDirectory() as folder:
            tab = Path(folder) / "queuetab.js"
            tab.write_text(mutated, encoding="utf-8")
            for needed in ("queuesettings.js", "queueshares.js"):
                shutil.copy(TEMPLATES / needed, folder)
            signs = self.run_page(tab)["signs"]
        self.assertEqual(signs[1:3], [[["override", "q-1", "--mode", "flexible"]], [["override", "q-2", "--mode", "flexible"]]])


class TestHubPriority(HubCase):
    def test_rule_writes_take_one_signature_and_become_runner_jobs(self):
        items = [change(["priority", "set", "--agent", "Skills", "--mode", "absolute"]), change(["priority", "rm", "--kind", "gate"]), change(["override", "test-1", "--mode", "absolute"])]
        proof = self.signed(items, self.pin())
        status, _, body = self.post_json("/api/queue", {"items": items, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        self.assertEqual(sorted((job["kind"], job["argv"], job["command"]) for job in self.runner_jobs()), sorted(("queue", item["argv"], "queue.py " + " ".join(item["argv"])) for item in items))

    def test_the_hub_refuses_an_invalid_mode_before_it_queues(self):
        for argv in (["priority", "set", "--agent", "Skills", "--mode", "urgent/now"], ["override", "test-1", "--mode", "normal"]):
            with self.subTest(argv=argv):
                status, _, body = self.post_json("/api/sign", {"items": [change(argv)]}, self.guard(self.host))
                self.assertEqual(status, 400, body)
        self.assertEqual(self.runner_jobs(), [])

    def test_the_queue_view_serves_the_rules_read_only(self):
        script = fake_queue(self.state.parent / "priority-skills", PRIORITY_QUEUE, LEARNED)
        (script.parent / "rules.json").write_text(json.dumps(RULES), encoding="utf-8")
        self.httpd.hub.queue_order.script = script
        status, _, body = self.get("/api/queue")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["priority"], queue_order.rules_of(json.dumps(RULES)))
        self.assertEqual(len(json.loads(body)["priority"]), 4)
        self.assertEqual(calls(script), ["learned --json", "priority list --json"])

    def test_the_page_ships_the_three_switch_places_the_badge_and_the_split_button(self):
        html = self.loaded()
        for marker in ("prioritySwitch(name)", "prioritySection()", "setAgentPriority(name)","priorityBadge(job)", "startArrow([job.id], words, job.override, start)", "QueueTab.priorityRoom(jobs, queueTab.data)"):
            with self.subTest(marker=marker):
                self.assertIn(marker, html)


if __name__ == "__main__":
    unittest.main()
