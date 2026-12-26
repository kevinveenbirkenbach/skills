from __future__ import annotations

import json
import shutil
import subprocess
import time
import unittest

from hub_case import HubCase
from hub_support import HUB, iso
from kvb_orchestrator.agentlife import Signs, lived, newest

DAY = 86400
PROBE = r"""
const L = require(process.argv[1]);
const now = 10 * 86400;
const nodes = [
  {id: "Operator", kind: "operator", label: "Operator", names: ["Operator"], seen: null, subagent: false, parent: null},
  {id: "s-chair", kind: "chair", label: "Chair", names: ["Chair"], seen: null, subagent: false, parent: null},
  {id: "s-fresh", kind: "session", label: "Fresh", names: ["Fresh"], seen: now - 3600, subagent: false, parent: null},
  {id: "s-stale", kind: "session", label: "Stale", names: ["Stale"], seen: now - 3 * 86400, subagent: false, parent: null},
  {id: "s-mute", kind: "session", label: "Mute", names: ["Mute"], seen: null, subagent: false, parent: null},
  {id: "sub @ s-fresh", kind: "subagent", label: "sub", names: [], seen: now - 60, subagent: true, parent: "s-fresh"},
];
const hours48 = L.valid({follow: false, span: 48 * 3600, subagents: false});
const cut = L.plan(nodes, hours48, 7 * 86400, now);
const wide = L.plan(nodes, L.valid({follow: false, span: 30 * 86400, subagents: true}), 7 * 86400, now);
const follow = L.valid(null);
const counts = [["Fresh", 2], ["sub", 3], ["Stale", 4], ["Nobody", 1]];
console.log(JSON.stringify({
  hidden: [...cut.hidden], silent: cut.silent, folded: cut.folded,
  shown: ["Fresh", "Stale", "s-stale", "sub", "Operator", "Chair", "Unknown"].map((key) => L.shown(cut, key)),
  rows: ["sub", "Stale", "Fresh"].map((key) => L.rowShown(cut, key)),
  wideHidden: [...wide.hidden],
  follow, followSix: L.lifetime(follow, 6 * 86400), followAll: L.lifetime(follow, 0), kept: L.lifetime(hours48, 86400),
  invalid: [L.valid({follow: false}), L.valid({follow: false, span: -5}), L.valid({follow: false, span: 1.5})],
  folded_counts: [...L.fold(cut, counts)], open_counts: [...L.fold(wide, counts)],
  label: L.silentLabel(cut, "48 h"), none: L.silentLabel(L.plan(nodes, L.valid({follow: false, span: 0}), 0, now), "all"),
}));
"""
MENU_PROBE = r"""
const vm = require("vm");
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: [], listeners: {}, checked: false, disabled: false, value: ""});
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
  }
  getAttribute(key) {
    return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null;
  }
  addEventListener(name, run) {
    (this.listeners[name] ||= []).push(run);
  }
  get textContent() {
    return this.kids.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join("");
  }
  all() {
    return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]);
  }
  fire(name) {
    (this.listeners[name] || []).forEach((run) => run({target: this}));
  }
}
const PROPS = new Set(["checked", "disabled", "value"]);
function h(tag, attrs, ...children) {
  const node = new El(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "on") {
      Object.entries(value).forEach(([name, run]) => node.addEventListener(name, run));
    } else if (PROPS.has(key)) {
      node[key] = value;
    } else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(key, value === true ? "" : value);
    }
  }
  node.kids.push(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}
const now = 10 * 86400;
const nodes = [
  {id: "Operator", kind: "operator", label: "Operator", names: [], seen: null, subagent: false, parent: null},
  {id: "s-fresh", kind: "session", label: "Fresh", names: [], seen: now - 3600, subagent: false, parent: null},
  {id: "s-stale", kind: "session", label: "Stale", names: [], seen: now - 3 * 86400, subagent: false, parent: null},
  {id: "s-mute", kind: "session", label: "Mute", names: [], seen: null, subagent: false, parent: null},
];
const sandbox = {
  h, out: {}, named: (label, hint) => ({title: hint || label, "aria-label": label}), stored: () => ({follow: false, span: 86400, subagents: false}), keep: () => null,
  state: {graph: {nodes}, now}, ui: {preset: 0}, PRESETS: [[86400, "1 d"]], spanName: (seconds) => `${seconds / 86400} d`,
  render: () => null, drawStream: () => null, drawQueueJobs: () => null, drawLog: () => null, Funnel: {paint: () => null},
};
vm.runInNewContext(`${process.argv[1]}
${process.argv[2]}
  const silentOf = () => lifeRow().all().find((node) => node.getAttribute("class") === "agent-life-silent");
  const look = () => {
    const row = silentOf();
    const toggle = row.all().find((node) => node.getAttribute("data-life-pick") === "silent");
    const all = row.all().find((node) => node.getAttribute("class") === "btn small ghost agent-life-all");
    return {label: row.kids[0].textContent, on: toggle.checked, showAll: [all.textContent, all.disabled], active: lifeActive()};
  };
  out.lines = ["match", "queue", "stream", "radio", "agents", "order", "hierarchy"].map((area) => lifeLine(area));
  out.before = look();
  const toggle = silentOf().all().find((node) => node.getAttribute("data-life-pick") === "silent");
  toggle.checked = false;
  toggle.fire("change");
  out.off = look();
  setSilence(true);
  out.on = look();
  silentOf().all().find((node) => node.getAttribute("class") === "btn small ghost agent-life-all").fire("click");
  out.all = look();
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def menu_probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: a snippet of page-agentlife.js to replace once, for a negative control; empty for the template as it is.
        new: its replacement.

    Returns:
        What MENU_PROBE found over the silence entry of the filter menu and lifeLine().
    """
    page = (HUB / "templates" / "page-agentlife.js").read_text(encoding="utf-8")
    if old:
        if old not in page:
            raise AssertionError(f"page-agentlife.js lost {old!r}")
        page = page.replace(old, new, 1)
    lib = (HUB / "templates" / "agentlife.js").read_text(encoding="utf-8")
    done = subprocess.run(["node", "-e", MENU_PROBE, lib, page], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class StubDirectory:
    def key(self, name: str, ts: float) -> str:
        return f"~{name}"


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLifetimeModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(HUB / "templates" / "agentlife.js")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr)
        cls.found = json.loads(done.stdout)

    def test_48_h_hides_an_agent_silent_for_3_days_and_one_never_seen_but_keeps_the_fresh_the_operator_and_the_chair(self):
        self.assertEqual(dict(self.found["hidden"]), {"s-stale": "silent", "s-mute": "silent", "sub @ s-fresh": "subagent"})
        self.assertEqual((self.found["silent"], self.found["folded"]), (2, 1))
        self.assertEqual(self.found["shown"], [True, False, False, False, True, True, True])

    def test_with_30_d_and_subagents_on_nothing_but_the_never_seen_agent_hides(self):
        self.assertEqual(dict(self.found["wideHidden"]), {"s-mute": "silent"})

    def test_follow_takes_the_window_and_a_picked_span_keeps_its_own(self):
        self.assertEqual(self.found["follow"], {"follow": True, "span": None, "subagents": False})
        self.assertEqual(self.found["followSix"], 6 * DAY)
        self.assertIsNone(self.found["followAll"])
        self.assertEqual(self.found["kept"], 48 * 3600)

    def test_a_choice_without_a_whole_positive_span_follows_the_window(self):
        for choice in self.found["invalid"]:
            self.assertEqual(choice, {"follow": True, "span": None, "subagents": False})

    def test_a_folded_subagent_counts_for_its_parent_and_no_total_shrinks(self):
        folded = dict(self.found["folded_counts"])
        self.assertEqual(folded, {"s-fresh": 5, "s-stale": 4, "Nobody": 1})
        self.assertEqual(sum(folded.values()), sum(dict(self.found["open_counts"]).values()))
        self.assertEqual(dict(self.found["open_counts"]), {"s-fresh": 2, "sub @ s-fresh": 3, "s-stale": 4, "Nobody": 1})

    def test_a_folded_subagents_rows_stay_with_its_parent_and_a_silent_agents_rows_go(self):
        self.assertEqual(self.found["rows"], [True, False, True])

    def test_the_menu_entry_names_the_span_and_the_silent_count(self):
        self.assertEqual(self.found["label"], "Silent > 48 h: 2 hidden")
        self.assertEqual(self.found["none"], "Silent > all: 0 hidden")


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLifeInFilterMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = menu_probed()

    def test_life_line_renders_nothing_in_any_area(self):
        self.assertEqual(self.found["lines"], [None] * 7)

    def test_negative_control_a_life_line_that_draws_is_caught(self):
        found = menu_probed("const lifeLine = () => null;", 'const lifeLine = (area) => h("p", {class: "agent-life-line", "data-life": area}, "2 agents hidden");')
        self.assertNotEqual(found["lines"], [None] * 7)

    def test_the_menu_lists_silent_beyond_the_span_with_its_toggle_and_show_all(self):
        self.assertEqual(self.found["before"], {"label": "Silent > 1 d: 2 hidden", "on": True, "showAll": ["Show all", False], "active": 1})

    def test_the_toggle_lifts_the_silence_cut_and_takes_it_off_the_badge(self):
        self.assertEqual(self.found["off"], {"label": "Silent > 1 d: 0 hidden", "on": False, "showAll": ["Show all", False], "active": 0})
        self.assertEqual(self.found["on"], self.found["before"])

    def test_show_all_shows_every_agent_until_the_choice_changes(self):
        self.assertEqual(self.found["all"], {"label": "Silent > 1 d: 0 hidden", "on": False, "showAll": ["Show all", True], "active": 0})


class TestNewestSign(unittest.TestCase):
    def test_the_newest_of_every_kind_of_sign_wins_and_a_sign_without_time_counts_not(self):
        signs = Signs(
            beats={"Beat": 100.0},
            news=[{"from": "Radio", "ts": 300.0}, {"from": "Radio", "ts": 200.0}, {"from": "Radio", "ts": "late"}],
            asks=[{"session": "s-ask", "created_ts": 400.0}],
            decisions=[{"agent": "Decider", "created_ts": 500.0}],
            reviews=[{"agent": "Carder", "created": iso(600.0)}, {"agent": "Other", "agent_session": "s-card", "created": iso(650.0)}],
            queue=[({"name": "Queued", "session": ""}, 700.0), ({"name": "Held", "session": "s-held"}, 750.0)],
            changes=[{"agent": "Worker", "ts": 800.0}],
        )
        self.assertEqual(newest(signs, StubDirectory()), {
            "~Beat": 100.0, "~Radio": 300.0, "s-ask": 400.0, "~Decider": 500.0, "~Carder": 600.0, "s-card": 650.0, "~Queued": 700.0, "s-held": 750.0, "~Worker": 800.0,
        })

    def test_lived_marks_subagents_and_reads_their_worker_names_signs(self):
        nodes = [{"id": "s1", "kind": "session", "label": "Main", "parent": None}, {"id": "sub @ s1", "kind": "subagent", "label": "sub", "parent": "s1"}, {"id": "s2", "kind": "session", "label": "Mute", "parent": None}]
        found = {node["id"]: node for node in lived(nodes, {"s1": 5.0, "~sub": 7.0}, StubDirectory(), 10.0)}
        self.assertEqual((found["s1"]["seen"], found["s1"]["subagent"]), (5.0, False))
        self.assertEqual((found["sub @ s1"]["seen"], found["sub @ s1"]["subagent"], found["sub @ s1"]["parent"]), (7.0, True, "s1"))
        self.assertEqual((found["s2"]["seen"], found["s2"]["subagent"]), (None, False))

    def test_a_subagent_without_signs_of_its_own_lives_as_long_as_its_parent_session(self):
        nodes = [{"id": "s1", "kind": "session", "label": "Main", "parent": None}, {"id": "sub @ s1", "kind": "subagent", "label": "sub", "parent": "s1"}, {"id": "sub @ s2", "kind": "subagent", "label": "other", "parent": "s2"}]
        found = {node["id"]: node["seen"] for node in lived(nodes, {"s1": 5.0}, StubDirectory(), 10.0)}
        self.assertEqual(found, {"s1": 5.0, "sub @ s1": 5.0, "sub @ s2": None})


class TestAgentLifeData(HubCase):
    def test_every_agent_node_carries_its_newest_sign_of_life_and_a_subagent_its_parent(self):
        now = time.time()
        claim = {"office": "work/old", "session": "s-old", "runtime": "claude", "name": "Old", "since": iso(now - 5 * DAY), "beat": now - 3 * DAY, "work": "x"}
        news = [{"ts": now - 3600, "from": "Radio", "to": ["Skills"], "text": "still here"}, {"ts": now - 7200, "from": "Skills", "to": [], "text": "hello"}]
        tasks = {"work/sub": {"title": "explore", "status": "running", "worker": "subagent-explore", "roles": {"Skills": "A"}}}
        self.write_council({"work/old/claim.json": claim, "news.jsonl": self.jsonl(news), "rasci.json": tasks})
        status, _, body = self.get(f"/api/state?from={int(now - 7 * DAY)}")
        self.assertEqual(status, 200, body)
        nodes = {node["label"]: node for node in json.loads(body)["graph"]["nodes"]}
        for node in nodes.values():
            self.assertIn("seen", node)
            self.assertIn("subagent", node)
        self.assertAlmostEqual(nodes["Radio"]["seen"], now - 3600, places=2)
        self.assertAlmostEqual(nodes["Skills"]["seen"], now - 7200, places=2)
        self.assertAlmostEqual(nodes["Old"]["seen"], now - 3 * DAY, places=2)
        self.assertFalse(nodes["Radio"]["subagent"])
        sub = nodes["subagent-explore"]
        self.assertEqual((sub["subagent"], sub["parent"]), (True, nodes["Skills"]["id"]))


if __name__ == "__main__":
    unittest.main()
