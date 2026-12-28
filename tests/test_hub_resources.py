from __future__ import annotations

import itertools
import json
import subprocess
import time
import unittest

from _resource_probe_support import (
    BEHIND,
    ESCALATED,
    FIXTURE,
    MISMATCH,
    MODULE,
    QH,
    RAM,
    T,
)
from hub_case import HubCase
from hub_support import HUB, NAV, PLAN, QUEUE_PAGES

PAGE = HUB / "templates" / "page-resources.js"
STYLE = HUB / "templates" / "style-resources.css"
PAGE_PROBE = """
const fs = require("fs");
const vm = require("vm");
const Resources = require(process.argv[1]);
const Plan = require(process.argv[2]);
const Limits = require(require("path").join(require("path").dirname(process.argv[1]), "limits.js"));
const Shortcuts = require(require("path").join(require("path").dirname(process.argv[1]), "shortcuts.js"));
const AccountState = require(require("path").join(require("path").dirname(process.argv[1]), "accountstate.js"));
const AccountCalendar = require(require("path").join(require("path").dirname(process.argv[1]), "accountcalendar.js"));
const QueueTab = require(require("path").join(require("path").dirname(process.argv[1]), "queuetab.js"));
const SignItems = require(require("path").join(require("path").dirname(process.argv[1]), "signitems.js"));
const code = process.argv.slice(3, -1).map((path) => fs.readFileSync(path, "utf8")).join("\\n");
const T = Number(process.argv[process.argv.length - 1]);
@FIXTURE@
const make = (tag, attrs, children) => {
  const node = {tag, attrs: {}, children: [], textContent: "", isConnected: true, listeners: {},
    set className(value) { this.attrs.class = value; }, set type(value) { this.attrs.type = value; },
    setAttribute(key, value) { this.attrs[key] = String(value); }, getAttribute(key) { return this.attrs[key]; },
    addEventListener(name, run) { this.listeners[name] = run; },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; }, querySelector() { return null; },
    getBoundingClientRect() { return {width: 800, height: 120}; }};
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "on") {
      Object.assign(node.listeners, value);
    } else if (value !== null && value !== undefined && value !== false) {
      node.attrs[key] = String(value);
    }
  }
  node.hidden = Object.hasOwn(node.attrs, "hidden");
  node.children = children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
  return node;
};
const h = (tag, attrs, ...children) => make(tag, attrs, children);
const icon = (name) => make("svg", {class: "bi", "data-icon": name}, []);
const view = {resources: {hidden: [], tokens: "interval", panels: ["hardware", "tokens", "accounts"], combinedHidden: [], overview: true, current: "hardware"}, burn: {overlays: []}, home: {pins: []}};
const served = JSON.parse(JSON.stringify(view));
const fetched = [];
const sheets = [];
const tasks = [
  {task: "a", kind: "task", status: "done", start: T - 300, end: T + 600, points: 0},
  {task: "b", kind: "task", status: "running", start: T + 1000, end: null, points: 0},
  {task: "c", kind: "task", status: "done", start: T + 2000, end: T + 3000, points: 0},
  {task: "q", kind: "queue", status: "done", start: T - 500, end: T - 400, points: 0},
];
const opened = [];
const proofs = [null, {proof: "signed"}];
const context = {
  Funnel: {section: () => () => null, flipped: () => new Set(), hideColumns: () => null}, drawHome: () => null,
  Resources, Plan, Limits, Shortcuts, AccountState, AccountCalendar, QueueTab, QueueClock: require(require("path").join(require("path").dirname(process.argv[1]), "queueclock.js")), SignItems, h, s: h, icon, DAY: 86400, ui: {preset: 86400, from: null, to: null, asOf: null, offline: false},
  agentLink: (name) => make("button", {class: "agent-link", "data-link": name, on: {click: () => opened.push(["agent", name])}}, [name]),
  taskSheet: (id) => opened.push(["task", id]),
  proofFor: async (items, label) => {
    opened.push(["passkey", label, items]);
    return proofs.shift();
  },
  sendJson: async (url, body) => {
    opened.push(["send", url, body]);
    return {ok: true, data: {jobs: ["runner-1"], status: "queued"}};
  },
  toast: () => null, fail: () => [], load: async () => opened.push(["load"]),
  state: {tasks, now: T + 6000, queue_jobs: [{id: "quality-high-1002", status: "waiting", override: false}, {id: "deploy-1003", status: "active", override: false}]}, settings: {estimation: "none", forecast: false, accounts: {show: "used", chip: false, view: "table", span: "month"}}, setTimeout, clearTimeout,
  named: (label, hint) => ({title: hint || label, "aria-label": label}),
  iconBtn: (name, label, cls, run, hint) => make("button", {title: hint, "aria-label": label}, [icon(name)]), caret: () => icon("bi-caret-down-fill"),
  boxHead: (label, cls, ...children) => make("div", {class: "box-head", "aria-label": label}, children),
  PageBar: {tools: (page, node) => node, hidden: (page, node) => node},
  fixed: (value) => value.toFixed(1), dash: (value) => (value === null ? "–" : value), absolute: {format: () => "d"}, clock: {format: () => "c"}, stampOf: (t) => new Date(t * 1000),
  revealed: (text) => String(text), counter: (value) => make("span", {class: "count"}, [String(value)]), openSheet: (title, body, wide) => sheets.push({title, body, wide}),
  stored: (key, fallback) => fallback, keep: () => true,
  metricCard: () => ({card: make("section", {class: "res-metric", hidden: true}, []), button: make("button", {class: "res-metric-open"}, [])}), drawMetricCard: () => null,
  window: {setTimeout: (run, ms) => (ms ? 0 : run()), clearTimeout: () => null, setInterval: () => 1, addEventListener: () => null},
  document: {
    hidden: false, activeElement: null, createElement: (tag) => make(tag, {}, []), getElementById: (name) => (name === "view" ? {textContent: JSON.stringify(view)} : null),
    querySelectorAll: (selector) => (selector === ".legend-chip" ? walk(context.screen, []).filter((node) => has(node, "legend-chip")) : []),
  },
  windowQuery: () => "from=1", nowSeconds: () => 0,
  fetch: async (url, options) => {
    if (url === "/api/limits") {
      return {ok: true, json: async () => ({limits: null, why: null, target: null, profiles: {}, metrics: Limits.METRICS, levels: Limits.LEVELS})};
    }
    if (url === "/api/accounts") {
      fetched.push(url);
      return {ok: true, json: async () => ({accounts: [], active: null, usage: {}})};
    }
    if (url !== "/api/view") {
      fetched.push(url);
      return {ok: true, json: async () => ({since: T - 600, until: T + 6000, samples, tokens})};
    }
    const changes = JSON.parse(options.body).set;
    fetched.push([options.method, url, changes]);
    for (const [path, value] of Object.entries(changes)) {
      const [section, key] = path.split(".");
      served[section][key] = value;
    }
    return {ok: true, json: async () => JSON.parse(JSON.stringify(served))};
  },
};
vm.runInNewContext(`${code}\\nscreen = resourcesScreen();\\nstore = ViewStore;`, context);
const walk = (node, found) => {
  if (node && typeof node === "object") {
    found.push(node);
    node.children.forEach((child) => walk(child, found));
  }
  return found;
};
const has = (node, name) => (node.attrs.class || "").split(" ").includes(name);
const settle = async () => {
  for (let round = 0; round < 5; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const read = () => {
  const all = walk(context.screen, []);
  const charts = all.filter((node) => has(node, "res-chart"));
  const marks = (kind) => all.filter((node) => has(node, "res-mark") && has(node, kind)).map((node) => [Number(node.attrs["data-from"]), Number(node.attrs["data-to"])]);
  return {
    count: all.find((node) => node.attrs["aria-label"] === "Samples").textContent,
    panels: all.filter((node) => has(node, "res-panel")).map((node) => [node.attrs["data-panel"], node.hidden]),
    charts: charts.map((chart) => [chart.attrs["data-chart"], chart.attrs["data-from"], chart.attrs["data-to"]]),
    bands: charts.map((chart) => walk(chart, []).filter((node) => has(node, "band")).map((node) => node.attrs["data-zone"])),
    lines: [...new Set(all.filter((node) => has(node, "res-line")).map((node) => `${node.attrs["data-series"]}|${node.attrs["data-kind"]}`))],
    ids: [...new Set(all.filter((node) => has(node, "res-line")).map((node) => node.attrs["data-id"]))],
    waits: marks("wait"),
    blocked: marks("blocked"),
    hung: marks("hung"),
    asleep: marks("asleep"),
    unknown: marks("unknown"),
    words: all.filter((node) => has(node, "res-mark") && has(node, "unknown")).map((node) => node.children[0].children.join("")),
    queueWords: all.filter((node) => has(node, "res-mark") && ["wait", "blocked", "hung"].some((kind) => has(node, kind))).map((node) => node.children[0].children.join("")),
    clickable: all.filter((node) => has(node, "res-mark") && node.listeners.click).map((node) => node.attrs.class),
    lanes: [...new Set(all.filter((node) => node.tag === "use" && has(node, "res-icon")).map((node) => [node.attrs.class, node.attrs.href, Number(node.attrs.y)].join("|")))],
    bars: all.filter((node) => has(node, "res-bar")).map((node) => [node.attrs["data-agent"], Number(node.attrs["data-t"]), has(node, "faint")]),
    sums: all.filter((node) => has(node, "res-sum")).map((node) => [node.attrs["data-agent"], JSON.parse(node.attrs["data-points"])]),
    burn: all.filter((node) => node.tag === "path" && has(node, "res-burn")).map((node) => [node.attrs["data-series"], Number(node.attrs["data-last"]), Number(node.attrs["data-top"])]),
    right: all.filter((node) => node.attrs["data-axis"] === "right").map((node) => node.children.join("")),
    chips: all.filter((node) => has(node, "legend-chip")).map((node) => [node.attrs["data-chip"], node.attrs["data-path"], node.attrs["aria-pressed"], node.textContent]),
    switches: all.filter((node) => has(node, "res-switch")).map((node) => [node.attrs["data-switch"], node.attrs["aria-pressed"]]),
    picks: all.filter((node) => node.attrs["data-pick"]).map((node) => [node.attrs["data-pick"], Boolean(node.checked), Boolean(node.disabled)]),
    accounts: textOf(all.find((node) => has(node, "acc-body"))),
    titles: all.filter((node) => has(node, "res-title")).map((node) => [node.attrs.title, node.attrs["aria-label"], node.children[0].attrs["data-icon"]]),
  };
};
const press = (selector) => walk(context.screen, []).find(selector).listeners.click();
const pick = (kind, on) => {
  const box = walk(context.screen, []).find((node) => node.attrs["data-pick"] === kind);
  box.checked = on;
  box.listeners.change();
};
const textOf = (node) => node.children.map((child) => (typeof child === "object" ? textOf(child) : String(child))).join("");
const sheetOf = ({title, body, wide}) => {
  const nodes = body.flatMap((node) => walk(node, []));
  return {
    title, wide,
    heads: nodes.filter((node) => node.attrs["data-head"]).map((node) => [node.attrs["data-head"], Number(node.attrs["data-from"]), Number(node.attrs["data-to"]), textOf(node.children[1])]),
    hung: nodes.filter((node) => node.attrs["data-hung"]).map((node) => node.attrs["data-hung"]),
    counts: nodes.filter((node) => has(node, "count")).map(textOf),
    owners: nodes.filter((node) => has(node, "res-owner")).map((node) => {
      const parts = walk(node, []);
      const task = parts.find((part) => has(part, "res-task"));
      const skip = parts.find((part) => part.attrs["data-start"]);
      return [node.attrs["data-agent"], task.tag, textOf(task), skip ? [skip.attrs["data-start"], textOf(skip), skip.attrs["aria-label"]] : null];
    }),
  };
};
(async () => {
  await settle();
  const normal = read();
  const bar = walk(context.screen, []).find((node) => has(node, "toolbar"));
  const kinds = ["res-switcher", "res-panels-menu", "res-view-menu", "res-limits-menu"];
  const hardware = walk(context.screen, []).find((node) => has(node, "res-hardware"));
  normal.readOnly = {
    toolbar: bar.children.map((node) => kinds.find((name) => has(node, name))).filter(Boolean),
    limitsMenu: walk(context.screen, []).filter((node) => has(node, "res-limits-menu") || has(node, "limit-metric") || has(node, "limit-tools") || node.attrs.id === "limits-open").length,
    sliders: walk(hardware, []).filter((node) => node.attrs.role === "slider" || ["input", "select", "textarea"].includes(node.tag)).length,
    chips: walk(hardware, []).filter((node) => has(node, "legend-chip")).map((node) => [node.attrs["data-chip"], node.attrs.title]),
    plot: walk(hardware, []).filter((node) => has(node, "res-plot")).map((node) => [Object.hasOwn(node.attrs, "data-limits-menu"), Boolean(node.listeners.contextmenu)]),
  };
  press((node) => has(node, "res-mark") && has(node, "blocked"));
  press((node) => has(node, "res-mark") && has(node, "hung"));
  press((node) => has(node, "res-mark") && has(node, "hung") && node.attrs["data-from"] === String(T + 5000));
  normal.sheets = sheets.map(sheetOf);
  const first = sheets[0].body.flatMap((node) => walk(node, []));
  const skip = first.find((node) => node.attrs["data-start"]);
  const event = {stopPropagation: () => opened.push(["stopped"])};
  await skip.listeners.click(event);
  const canceled = [...opened];
  await skip.listeners.click(event);
  first.find((node) => node.attrs["data-link"] === "Stage").listeners.click();
  first.find((node) => has(node, "res-task") && node.tag === "button").listeners.click();
  normal.skip = {canceled, opened: [...opened]};
  press((node) => node.attrs["data-chip"] === "host:CPU");
  press((node) => node.attrs["data-chip"] === "agent:Stage");
  const hidden = read();
  press((node) => node.attrs["data-switch"] === "tokens");
  const accumulated = read();
  pick("combined", true);
  pick("hardware", false);
  pick("tokens", false);
  const combined = read();
  press((node) => node.attrs["data-chip"] === "burn:scope" && node.attrs["data-path"] === "resources.combinedHidden");
  press((node) => node.attrs["data-chip"] === "util:0000_3a_01_3a_00.0" && node.attrs["data-path"] === "resources.combinedHidden");
  const deselected = read();
  pick("accounts", false);
  const last = read();
  await new Promise((resolve) => setTimeout(resolve, 400));
  await settle();
  const kept = {fetched: [...fetched], stored: context.store.get("resources")};
  const label = () => walk(context.screen, []).find((node) => has(node, "res-step-label")).textContent;
  const shown = () => read().panels.filter(([, hidden]) => !hidden).map(([panel]) => panel);
  const step = (name) => press((node) => node.attrs["data-step"] === name);
  pick("hardware", true);
  pick("accounts", true);
  const overview = {panels: shown(), label: label()};
  press((node) => has(node, "res-overview"));
  const single = [{panels: shown(), label: label()}];
  for (const name of ["next", "next", "back"]) {
    step(name);
    single.push({panels: shown(), label: label()});
  }
  const keys = [context.resourceStepKey("ArrowRight"), label(), context.resourceStepKey("ArrowUp"), label()];
  pick("hardware", false);
  const unpicked = {panels: shown(), label: label(), current: context.store.get("resources.current")};
  console.log(JSON.stringify({...kept, normal, hidden, accumulated, combined, deselected, last, switcher: {overview, single, keys, unpicked}}));
})();
""".replace("@FIXTURE@", FIXTURE)
LINES = ["/|disk", "/mnt|disk", "CPU|host", "RAM|host", "Swap|host", "0000:01:00.0|util", "0000:01:00.0|vram"]
GPU_ID = "0000_3a_01_3a_00.0"
HARDWARE_CHIPS = [["disk:/", "/ 25 %"], ["disk:/mnt", "/mnt 25 %"], ["host:CPU", "CPU 10 %"], ["host:RAM", "RAM 10 %"], ["host:Swap", "Swap 0 %"], [f"util:{GPU_ID}", "0000:01:00.0 10 %"], [f"vram:{GPU_ID}", "0000:01:00.0 VRAM 10 %"]]
AGENT_CHIPS = [["agent:Stage", "Stage 510"], ["agent:Skills", "Skills 375"]]


def chips(entries: list[list[str]], path: str, hidden: set[str]) -> list[list[str]]:
    return [[chip, path, "false" if chip in hidden else "true", label] for chip, label in entries]


class TestResourcesPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sources = [str(HUB / "templates" / name) for name in ("view-store.js", "legend-chips.js", "github.js", "page-github.js", "page-resources.js", "thermaltrack.js", *QUEUE_PAGES, "page-limits.js", "page-limits-leaf.js", "page-accounts.js", "page-account-cells.js", "page-account-calendar.js", "page-usage.js", "page-account-bar.js")]
        done = subprocess.run(["node", "-e", PAGE_PROBE, str(MODULE), str(PLAN), *sources, str(T)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)

    def test_normal_mode_draws_exactly_a_hardware_and_a_tokens_chart_on_one_time_axis(self):
        found = self.found["normal"]
        self.assertEqual(found["count"], "8")
        self.assertEqual(found["panels"], [["resources-hardware", False], ["resources-tokens", False], ["resources-combined", True], ["resources-thermal", True], ["resources-accounts", False], ["resources-usage", True], ["resources-github", True]])
        self.assertEqual(found["picks"], [["hardware", True, False], ["tokens", True, False], ["combined", False, False], ["thermal", False, False], ["accounts", True, False], ["usage", False, False], ["github", False, False]])
        self.assertIn("No account yet", found["accounts"])
        axis = [str(T - 600), str(T + 6000)]
        self.assertEqual(found["charts"], [["hardware", *axis], ["tokens", *axis]])
        self.assertEqual(found["bands"], [["idle", "saturated"], []])
        self.assertEqual(found["lines"], LINES)
        self.assertEqual(found["waits"], [[T + 60, T + 180], [T + 240, T + 300], [T + 5000, T + 5060]])
        self.assertEqual(found["asleep"], [[T, T + 120], [T + 5000, T + 5120]])
        self.assertEqual((found["unknown"], found["words"]), ([[T + 300, T + 360]], [f"0000:01:00.0 unknown: {MISMATCH}"]))
        self.assertEqual(found["bars"], [["Stage", T, False], ["Skills", T, False], ["Stage", T + 3600, False]])
        self.assertEqual(found["chips"], chips(HARDWARE_CHIPS + AGENT_CHIPS, "resources.hidden", set()))
        self.assertEqual(found["switches"], [["tokens", "false"]])
        names = [("Hardware: disks, CPU, RAM, swap, GPU, VRAM, CPU temperature, clock and throughput", "bi-cpu"), ("Tokens per agent", "bi-coin"), ("Hardware, tokens and burnup", "bi-layers"), ("Thermal track: package and core temperatures, the queue's step limits, its step and the fan stage, with their starts over the range", "bi-thermometer-half"), ("Accounts", "bi-person-badge"), ("Usage", "bi-pie-chart"), ("GitHub", "bi-github")]
        self.assertEqual(found["titles"], [[name, name, icon] for name, icon in names])

    def test_blocked_and_hung_marks_sit_in_lanes_of_their_own_and_name_head_wait_reason_and_ids(self):
        found = self.found["normal"]
        self.assertEqual((found["blocked"], found["hung"]), ([[T + 240, T + 360], [T + 5060, T + 5120]], [[T + 300, T + 360], [T + 5000, T + 5060]]))
        idle = "jobs waited while CPU and RAM stayed under 50 %"
        self.assertEqual(found["queueWords"], [
            f"Idle waiting: 3 {idle}", f"Idle waiting: 1 {idle}", f"Idle waiting: 1 {idle}",
            f"{QH} waited 11 min: {RAM}", f"deploy-1003 waited 20 min: {BEHIND}", "suspect hung: test-1001", "suspect hung: test-1001",
        ])
        self.assertEqual(found["clickable"], ["res-mark blocked"] * 2 + ["res-mark hung"] * 2)
        self.assertEqual(found["lanes"], [
            "res-icon wait|#bi-hourglass-split|8", "res-icon blocked|#bi-sign-stop|21", "res-icon hung|#bi-pause-circle|34", "res-icon asleep|#bi-moon|8", "res-icon unknown|#bi-question-circle|8",
        ])

    def test_a_click_on_a_blocked_or_hung_mark_opens_a_sheet_of_each_head_reason_with_its_first_and_last_time_and_the_hung_ids(self):
        blocked, hung, alone = self.found["normal"]["sheets"]
        skip = [QH, "Skip queue", f"Skip queue: {QH}"]
        stage, docs = ["Stage", "button", "a"], ["Docs", "code", "work/gone", None]
        self.assertEqual(blocked, {"title": f"{QH} waited 11 min", "wide": False, "heads": [[QH, T + 240, T + 240, ESCALATED], [QH, T + 300, T + 300, RAM]], "hung": ["test-1001"], "counts": ["2", "1"], "owners": [[*stage, None], [*stage, skip], docs]})
        self.assertEqual(hung, {"title": "Suspect hung: test-1001", "wide": False, "heads": [[QH, T + 300, T + 300, RAM]], "hung": ["test-1001"], "counts": ["1", "1"], "owners": [[*stage, skip], docs]})
        self.assertEqual(alone, {"title": "Suspect hung: test-1001", "wide": False, "heads": [], "hung": ["test-1001"], "counts": ["0", "1"], "owners": [["", "span", "no task named", None]]})

    def test_skip_queue_is_the_start_now_override_a_canceled_passkey_sends_nothing_and_agent_and_task_open_their_popups(self):
        items = [{"kind": "queue", "argv": ["override", QH, "--mode", "flexible"]}]
        asked = [["stopped"], ["passkey", f"Skip queue {QH}", items]]
        skip = self.found["normal"]["skip"]
        self.assertEqual(skip["canceled"], asked)
        self.assertEqual(skip["opened"], [*asked, *asked, ["send", "/api/queue", {"items": items, "proof": "signed"}], ["load"], ["agent", "Stage"], ["task", "a"]])

    def test_hiding_a_chip_removes_its_line_or_its_agent_and_stores_the_list(self):
        found = self.found["hidden"]
        self.assertEqual(found["lines"], [line for line in LINES if line != "CPU|host"])
        self.assertEqual(found["bars"], [["Skills", T, False]])
        self.assertEqual(found["chips"], chips(HARDWARE_CHIPS + AGENT_CHIPS, "resources.hidden", {"host:CPU", "agent:Stage"}))

    def test_the_accumulated_switch_draws_running_sums_of_the_shown_agents_instead_of_bars(self):
        found = self.found["accumulated"]
        self.assertEqual((found["bars"], found["sums"]), ([], [["Skills", [0, 375]]]))
        self.assertEqual(found["switches"], [["tokens", "true"]])

    def test_the_panels_menu_shows_the_combined_chart_with_every_series_switched_on_instead_of_both(self):
        found = self.found["combined"]
        self.assertEqual(found["panels"], [["resources-hardware", True], ["resources-tokens", True], ["resources-combined", False], ["resources-thermal", True], ["resources-accounts", False], ["resources-usage", True], ["resources-github", True]])
        self.assertEqual(found["charts"], [["combined", str(T - 600), str(T + 6000)]])
        self.assertEqual(found["lines"], LINES)
        self.assertEqual(found["sums"], [["Stage", [0, 10, 510]], ["Skills", [0, 375, 375]]])
        self.assertEqual(found["right"], ["0", "510"])
        (done, done_last, done_top), (scope, scope_last, scope_top) = found["burn"]
        self.assertEqual((done, scope, done_top, scope_top, scope_last), ("done", "scope", 3, 3, 100))
        self.assertAlmostEqual(done_last, 200 / 3)
        burn = [["burn:done", "Done 67 %"], ["burn:scope", "Scope 100 %"]]
        self.assertEqual(found["chips"], chips(HARDWARE_CHIPS + AGENT_CHIPS + burn, "resources.combinedHidden", set()))
        self.assertEqual(found["picks"], [["hardware", False, False], ["tokens", False, False], ["combined", True, False], ["thermal", False, False], ["accounts", True, False], ["usage", False, False], ["github", False, False]])

    def test_the_last_checked_panel_cannot_be_switched_off(self):
        found = self.found["last"]
        self.assertEqual(found["panels"], [["resources-hardware", True], ["resources-tokens", True], ["resources-combined", False], ["resources-thermal", True], ["resources-accounts", True], ["resources-usage", True], ["resources-github", True]])
        self.assertEqual(found["picks"], [["hardware", False, False], ["tokens", False, False], ["combined", True, True], ["thermal", False, False], ["accounts", False, False], ["usage", False, False], ["github", False, False]])

    def test_each_combined_series_is_deselectable_and_every_switch_is_stored_in_one_patch(self):
        found = self.found["deselected"]
        self.assertEqual([series for series, _, _ in found["burn"]], ["done"])
        self.assertEqual(found["lines"], [line for line in LINES if line != "0000:01:00.0|util"])
        stored = {"hidden": ["host:CPU", "agent:Stage"], "tokens": "accumulated", "panels": ["combined"], "combinedHidden": ["burn:scope", f"util:{GPU_ID}"], "overview": True, "current": "combined"}
        self.assertEqual(self.found["stored"], stored)
        changes = {f"resources.{key}": value for key, value in stored.items() if key != "overview"}
        self.assertEqual(self.found["fetched"], ["/api/resources?from=1", "/api/accounts", ["PATCH", "/api/view", changes]])

    def test_resources_shows_no_limits_menu_nor_slider_and_the_chips_name_what_they_measure(self):
        found = self.found["normal"]["readOnly"]
        self.assertEqual(found["toolbar"], ["res-switcher", "res-panels-menu", "res-view-menu"])
        self.assertEqual((found["limitsMenu"], found["sliders"]), (0, 0))
        chips = dict(found["chips"])
        named = ("disk:/", "disk:/mnt", "host:CPU", "host:RAM", "host:Swap")
        measured = {chip: chips[chip].split(". ", 1)[1].split(": ", 1) for chip in named}
        self.assertEqual({chip: name for chip, (name, _) in measured.items()}, {"disk:/": "Disk", "disk:/mnt": "Disk", "host:CPU": "CPU", "host:RAM": "RAM", "host:Swap": "Swap"})
        self.assertTrue(chips["host:CPU"].startswith("CPU 10 %: shown, press to hide. CPU: "), chips["host:CPU"])
        meanings = {name: meaning for name, meaning in measured.values()}
        self.assertTrue(all(meanings.values()), meanings)
        self.assertEqual(len(set(meanings.values())), len(meanings), meanings)
        self.assertNotIn(". ", chips[f"util:{GPU_ID}"])
        self.assertEqual(found["plot"], [[False, False]])

    def test_overview_off_shows_one_picked_panel_the_buttons_and_arrows_step_with_wrap_and_an_unpick_moves_on(self):
        switcher = self.found["switcher"]
        self.assertEqual(switcher["overview"], {"panels": ["resources-hardware", "resources-combined", "resources-accounts"], "label": "Combined 2/3"})
        self.assertEqual(switcher["single"], [
            {"panels": ["resources-combined"], "label": "Combined 2/3"},
            {"panels": ["resources-accounts"], "label": "Accounts 3/3"},
            {"panels": ["resources-hardware"], "label": "Hardware 1/3"},
            {"panels": ["resources-accounts"], "label": "Accounts 3/3"},
        ])
        self.assertEqual(switcher["keys"], [True, "Hardware 1/3", False, "Hardware 1/3"])
        self.assertEqual(switcher["unpicked"], {"panels": ["resources-combined"], "label": "Combined 1/2", "current": "combined"})


AXIS_PROBE = """
const fs = require("fs");
const vm = require("vm");
const s = (tag, attrs, ...children) => ({tag, attrs, children: children.flat(), append(...more) { this.children.push(...more); }});
const Resources = require(require("path").join(require("path").dirname(process.argv[1]), "resources.js"));
const context = {s, h: s, DAY: 86400, Resources, fixed: (value) => value.toFixed(1), stampOf: (t) => t, absolute: {format: () => "14 Nov 2026, 10:00"}, clock: {format: () => "10:00"}};
vm.runInNewContext(`${fs.readFileSync(process.argv[1], "utf8")}\\nglobalThis.frame = resourceFrame;`, context);
const labels = (width, days) => context.frame({kind: "tokens", label: "Tokens"}, {from: 0, to: days * 86400}, {width, height: 120}, false).svg.children
  .filter((node) => node.tag === "text").map((node) => [Number(node.attrs.x), node.attrs["text-anchor"], node.children.join("")]);
console.log(JSON.stringify([[1600, 2], [390, 2], [340, 2], [150, 2], [340, 0.5]].map(([width, days]) => labels(width, days))));
"""
GLYPH = 6.2


class TestResourcesAxis(unittest.TestCase):
    def test_time_labels_never_overlap_and_a_plot_too_narrow_for_two_keeps_the_last(self):
        done = subprocess.run(["node", "-e", AXIS_PROBE, str(PAGE)], capture_output=True, text=True, timeout=60, check=True)
        found = json.loads(done.stdout)
        self.assertEqual([len(labels) for labels in found], [5, 2, 2, 1, 5])
        self.assertEqual(found[3][0][1:], ["end", "14 Nov 2026, 10:00"])
        for labels in found:
            spans = sorted((x - {"start": 0, "middle": 0.5, "end": 1}[anchor] * len(words) * GLYPH, x + {"start": 1, "middle": 0.5, "end": 0}[anchor] * len(words) * GLYPH) for x, anchor, words in labels)
            with self.subTest(labels=labels):
                self.assertTrue(all(left[1] <= right[0] for left, right in itertools.pairwise(spans)), spans)


class TestHubResources(HubCase):
    def write(self, name: str, rows: list[dict], tail: str = "") -> None:
        folder = self.kept / "resources"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text(self.jsonl(rows) + tail, encoding="utf-8")

    def fetch(self, query: str) -> tuple[int, bytes]:
        status, _, body = self.get(f"/api/resources?{query}")
        return status, body

    def test_the_view_reads_only_the_sampler_files_within_the_window(self):
        samples = [{"t": T + step, "cpu": step / 60, "ram": 1, "swap": 0, "load": 0, "disks": [], "gpus": [], "queue": {"waiting": 0, "active": 0}} for step in (0, 60, 120, 180)]
        tokens = [{"t": T - 3600, "agent": "Skills", "model": "opus", "input": 1, "output": 0, "cache_read": 0, "cache_write": 0}, {"t": T + 3600, "agent": "Skills", "model": "opus", "input": 2, "output": 0, "cache_read": 0, "cache_write": 0}]
        self.write("samples.jsonl", samples, "{broken\n[1]\n")
        self.write("tokens.jsonl", tokens)
        status, body = self.fetch(f"from={T + 60}&to={T + 120}")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body), {"since": T + 60, "until": T + 120, "samples": samples[1:3], "tokens": [], "thermal": {"span": samples[2]["t"] - samples[1]["t"], "steps": {}, "fan": {}}})
        status, body = self.fetch(f"from={T - 1800}&to={T + 3600}")
        self.assertEqual(json.loads(body)["tokens"], tokens)
        self.assertEqual(json.loads(body)["samples"], samples)

    def test_missing_files_answer_empty_rows_and_a_reversed_window_is_refused(self):
        status, body = self.fetch("")
        self.assertEqual(status, 200, body)
        found = json.loads(body)
        self.assertEqual((found["samples"], found["tokens"]), ([], []))
        self.assertAlmostEqual(found["until"] - found["since"], 86400)
        self.assertLess(abs(found["until"] - time.time()), 30)
        self.assertEqual(self.fetch(f"from={T + 10}&to={T}")[0], 400)
        self.assertEqual(self.fetch("from=x")[0], 400)

    def test_the_page_carries_the_resources_tab_module_view_and_icons(self):
        html = self.loaded()
        self.assertIn(MODULE.read_text(encoding="utf-8").strip(), html)
        self.assertIn(PAGE.read_text(encoding="utf-8").strip(), html)
        self.assertIn(STYLE.read_text(encoding="utf-8").strip(), html)
        for name in ("speedometer2", "cpu", "coin", "layers", "graph-up-arrow", "hourglass-split", "sign-stop", "pause-circle", "moon", "question-circle"):
            with self.subTest(icon=name):
                self.assertIn(f'<symbol id="bi-{name}"', html)
        done = subprocess.run(["node", "-e", "const N = require(process.argv[1]); console.log(JSON.stringify([N.TABS.find(([key]) => key === 'resources'), N.ICONS.resources, N.route('#resources')]));", str(NAV)], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), [["resources", "Resources"], "bi-speedometer2", {"screen": "resources", "view": "overview", "redirect": "#resources/overview"}])


if __name__ == "__main__":
    unittest.main()
