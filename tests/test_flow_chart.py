from __future__ import annotations

import unittest

from hub_support import HUB
from test_hub_queue_priority import node

FLOW_TIME = HUB / "templates" / "flowtime.js"
FLOW_CHART = HUB / "templates" / "page-flowchart.js"
PROBE = r"""
const fs = require("fs");
const [model, source] = process.argv.slice(1);
const FlowTime = require(model);
const tree = (tag, attrs, children) => ({tag, attrs, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false),
  append(...more) { this.children.push(...more); }, replaceChildren(...more) { this.children = more.flat(Infinity); }});
const s = (tag, attrs, ...children) => tree(tag, attrs, children);
const BURN = {width: 900, height: 340, left: 52, right: 24, top: 20, bottom: 40};
const burnAxis = (svg, from, to, top) => ({x: (t) => t - from, y: (value) => top - value});
const kept = {"burn.mode": "flowtime"};
const stored = (key, fallback) => (key in kept ? kept[key] : fallback);
const keep = (key, value) => {
  kept[key] = value;
  return true;
};
const fetched = [];
const records = [
  {kind: "queue", id: "q1", title: "make test", entered: 100, started: 160, done: 400, wait: 60, work: 240, flow: 300},
  {kind: "decision", id: "d1", title: "Pick", entered: 200, started: null, done: 380, wait: null, work: null, flow: 180},
  {kind: "row", id: "r1", title: "push", entered: 300, started: null, done: null, wait: null, work: null, flow: null},
];
const data = {since: 0, until: 1000, records, summary: {all: {flow: {n: 2, p50: 180, p85: 300, p95: 300}, efficiency: 0.8, n: 2}},
  bands: [{t: 0, queued: 1, running: 0, done: 0}, {t: 500, queued: 1, running: 1, done: 2}]};
const getJson = async (url) => {
  fetched.push(url);
  return {ok: true, status: 200, text: "", data};
};
const counts = {draws: 0};
const build = new Function("FlowTime", "s", "h", "fixed", "burnAxis", "BURN", "stored", "keep", "getJson", "drawTasks", "state", "taskView", "lineHolders",
  `${fs.readFileSync(source, "utf8")}\nreturn {flowChart, flowMode, pickBurnMode, pickFlowKind, burnModeControl, flowKindControl, flowChartView, waitsHead, slowestFirst, agentFlow};`);
const api = build(FlowTime, s, s, (value) => value.toFixed(1), burnAxis, BURN, stored, keep, getJson, () => { counts.draws += 1; },
  {since: 0, until: 1000}, {scope: "line:work/hub"}, () => ({"work/hub": "Flow"}));
const walk = (item, found = []) => {
  if (item && item.tag) {
    found.push(item);
    item.children.forEach((child) => walk(child, found));
  }
  return found;
};
const text = (item) => item.children.filter((child) => typeof child === "string").join("");
(async () => {
  const first = api.flowChart();
  const loading = text(first.children[0]);
  await new Promise((resolve) => setTimeout(resolve, 0));
  const dots = walk(first).filter((item) => item.tag === "circle");
  const lines = walk(first).filter((item) => item.attrs.class === "flow-line").map((item) => item.attrs["data-line"]);
  const restored = [api.flowMode(), api.flowChartView.mode];
  api.pickBurnMode("flow");
  const bands = walk(api.flowChart()).filter((item) => item.attrs.class === "flow-band").map((item) => item.attrs["data-band"]);
  api.pickBurnMode("burnup");
  const burnup = [api.flowChartView.mode, api.flowMode()];
  api.pickBurnMode("nope");
  const fallback = [api.flowChartView.mode, api.flowMode()];
  api.pickFlowKind("queue", false);
  const modes = walk(api.burnModeControl()).filter((item) => item.tag === "button").map((item) => [item.attrs["data-burn-mode"], item.attrs["aria-pressed"]]);
  const boxes = walk(api.flowKindControl()).filter((item) => item.tag === "input").map((item) => [item.attrs["data-flow-kind"], item.attrs.checked]);
  const chartFetches = [...fetched];
  const holder = {textContent: ""};
  await api.agentFlow("Main 2.0", holder);
  const head = api.waitsHead();
  const headBefore = text(head);
  api.waitsHead();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const tiles = {
    profile: holder.textContent, head: [headBefore, head.textContent], later: text(api.waitsHead()), fetched: fetched.slice(chartFetches.length),
    order: api.slowestFirst([{id: "new", ts: 300}, {id: "old", ts: 100}, {id: "mid", ts: 200}]).map((item) => item.id),
  };
  console.log(JSON.stringify({
    loading, fetched: chartFetches, restored, tiles, lines, bands, burnup, fallback, modes, boxes, kept, draws: counts.draws,
    dots: dots.map((item) => [item.attrs["data-kind"], item.attrs["--dot"], text(item.children[0])]),
    model: {
      modes: [FlowTime.mode("flow"), FlowTime.mode(7)],
      kinds: [FlowTime.kindsOf(["pr", "queue", "nope"]), FlowTime.kindsOf([]).join() === FlowTime.KINDS.map((kind) => kind.id).join()],
      agents: [FlowTime.scopeAgent("agent:Main 2.0", {}), FlowTime.scopeAgent("line:a/b", {"a/b": "Stage"}), FlowTime.scopeAgent("line:x/y", {}), FlowTime.scopeAgent("all", {})],
      stacked: FlowTime.stacked(data.bands),
    },
  }));
})();
"""


class TestFlowChart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PROBE, str(FLOW_TIME), str(FLOW_CHART))

    def test_the_mode_survives_a_reload_and_an_unknown_one_falls_back_to_the_burndown_and_burnup_view(self):
        self.assertEqual(self.data["restored"], [True, "flowtime"])
        self.assertEqual(self.data["fallback"], ["burn", False])
        self.assertEqual(self.data["kept"]["burn.mode"], "burn")
        self.assertEqual(self.data["burnup"], ["burn", False])
        self.assertEqual(self.data["model"]["modes"], ["flow", "burn"])

    def test_the_scope_and_the_time_window_shape_the_flow_query(self):
        self.assertEqual(self.data["loading"], "Loading flow records…")
        self.assertEqual(self.data["fetched"], ["/api/flow?from=0&to=1000&agent=Flow"])
        self.assertEqual(self.data["model"]["agents"], ["Main 2.0", "Stage", "", ""])

    def test_flow_time_draws_one_dot_per_finished_item_with_its_wait_and_work(self):
        self.assertEqual(self.data["dots"], [
            ["decision", "var(--bad)", "Pick: 3 min (wait – | work –)"],
            ["queue", "var(--accent)", "make test: 5 min (wait 1 min | work 4 min)"],
        ])
        self.assertEqual(self.data["lines"], ["p50", "p85", "p95"])

    def test_flow_draws_queued_running_and_done_as_stacked_bands(self):
        self.assertEqual(self.data["bands"], ["queued", "running", "done"])
        self.assertEqual(self.data["model"]["stacked"], [{"t": 0, "done": 0, "running": 0, "queued": 1}, {"t": 500, "done": 2, "running": 3, "queued": 4}])

    def test_the_kind_filter_is_stored_and_never_left_empty(self):
        self.assertEqual(self.data["model"]["kinds"], [["queue", "pr"], True])
        self.assertNotIn("queue", self.data["kept"]["burn.flowKinds"])
        self.assertIn(["queue", False], self.data["boxes"])
        self.assertEqual(self.data["modes"], [["burn", "true"], ["flow", "false"], ["flowtime", "false"]])
        self.assertEqual(self.data["draws"], 4)

    def test_the_waits_on_you_tile_heads_with_answer_times_and_lists_the_slowest_first(self):
        tiles = self.data["tiles"]
        answered = "You answer in p50 3 min · p85 5 min (2 answered)"
        self.assertEqual(tiles["head"], ["No answered rows or cards in the window yet", answered])
        self.assertEqual(tiles["later"], answered)
        self.assertEqual(tiles["fetched"], ["/api/flow?agent=Main%202.0", "/api/flow?kinds=row%2Cdecision%2Ccommit"])
        self.assertEqual(tiles["order"], ["old", "mid", "new"])

    def test_an_agent_profile_shows_its_median_flow_time_and_efficiency(self):
        self.assertEqual(self.data["tiles"]["profile"], "Median flow time 3 min · flow efficiency 80 % (2 finished)")


if __name__ == "__main__":
    unittest.main()
