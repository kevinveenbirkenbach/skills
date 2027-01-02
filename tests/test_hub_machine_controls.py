from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB
from kvb_orchestrator import limiting
from test_hub_tab_flyout import DOM_STUB

TEMPLATES = HUB / "templates"
LEVELS = ("lower", "upper", "stop", "mayday")
PROFILES = {name: {metric: dict(zip(LEVELS, values, strict=True)) for metric, values in table.items()} for name, table in limiting.PROFILE_TABLE.items()}
BALANCED = PROFILES["balanced"]
CHOICES = ["default", "performance", "balance_performance", "balance_power", "power"]
MACHINE = {
    "t": 1_800_000_000, "temp_c": 72.0, "throttle_pct": 4.0, "cpu": 35.0, "load": None, "clock_mhz": 3449.0, "clock_max_mhz": 4600.0, "throughput_pct": 37.4,
    "epp": "balance_performance", "epp_choices": CHOICES, "epp_ready": True, "temp_median_c": 55.0, "temp_second_c": 72.0, "temp_max_c": 80.0, "held_nice": 1, "thermal": {"polls": 3, "bounds": {"temp_c": [40, 105], "polls": [1, 10]}, "legacy": False, "step": "full", "reason": None, "steps": {"hold": {"upper": {"median": 90, "max": 99}, "lower": {"median": 85, "max": 94}}, "light": {"upper": {"median": 82, "max": 96}, "lower": {"median": 77, "max": 91}}}},
    "bands": {metric: {"lower": BALANCED[metric]["lower"], "upper": BALANCED[metric]["upper"]} for metric in ("cpu", "ram")},
    "stops": {metric: BALANCED[metric]["stop"] for metric in ("cpu", "ram")}, "limits": BALANCED, "base": "limits-base",
}
FRESH = {**MACHINE, "base": "after", "temp_c": MACHINE["temp_c"] + 2, "bands": {**MACHINE["bands"], "cpu": {"lower": 60, "upper": 75}}}
LIMITS_VIEW = {"limits": BALANCED, "base": MACHINE["base"], "why": None, "unverified": [], "target": None, "totals": None, "profiles": PROFILES}
STEPS = ["ArrowUp", "ArrowUp"]
PATH, HELD = "hold.upper.median", 88
EPP = "power"
UPPER = min(BALANCED["cpu"]["upper"] + len(STEPS), BALANCED["cpu"]["stop"] - 1)
LOWERED = BALANCED["cpu"]["upper"] - 1
CHANGE = {"limits": {**BALANCED, "cpu": {**BALANCED["cpu"], "upper": UPPER}}, "base": MACHINE["base"], "config": {f"load_limits.thermal.{PATH}": str(HELD)}, "epp": EPP, "inotify": None}
KEPT = {"limits": None, "base": None, "config": {f"load_limits.thermal.{PATH}": str(HELD)}, "epp": EPP, "inotify": None}
TARGET = {"cpu": 84, "ram": 80.5}
PAGE_PROBE = DOM_STUB + r"""
const fs = require("fs");
const vm = require("vm");
const [dir, raw] = process.argv.slice(1);
const given = JSON.parse(raw);
const classes = (node) => String(node.attrs.class || "").split(" ").filter(Boolean);
Object.defineProperty(El.prototype, "textContent", {configurable: true, get() { return this.children.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join(""); }, set(value) { this.children = [String(value)]; }});
Object.defineProperty(El.prototype, "classList", {configurable: true, get() { const node = this; return {contains: (name) => classes(node).includes(name), toggle: (name, on) => { node.attrs.class = [...classes(node).filter((one) => one !== name), ...(on ? [name] : [])].join(" "); }}; }});
El.prototype.setPointerCapture = function capture() { this.captured = true; };
El.prototype.removeAttribute = function remove(name) { delete this.attrs[name]; };
doc.hidden = false;
const calls = {signed: [], sent: [], toasts: [], sheets: []};
const tick = async (count) => { for (let at = 0; at < count; at += 1) { await new Promise((resolve) => setImmediate(resolve)); } };
const answered = (data) => ({ok: true, json: async () => data});
const deferred = () => { let resolve = null; const promise = new Promise((done) => { resolve = done; }); return {promise, resolve: (value) => resolve(value)}; };
const context = vm.createContext({
  console, JSON, Math, Object, Array, String, Number, Boolean, Promise, Map, Set, Date,
  Nav: require(`${dir}/nav.js`), MachinePanel: require(`${dir}/machine.js`), Limits: require(`${dir}/limits.js`), SignItems: require(`${dir}/signitems.js`),
  h, s: h, icon, named, document: doc, window: {setInterval: () => 1, setTimeout: () => 0, addEventListener: () => {}},
  ui: {offline: false}, PageBar: {tools: (screen, node) => node}, SlowRequests: {section: () => null}, boxHead: (label, cls, ...kids) => h("div", {class: "box-head", "aria-label": label}, ...kids),
  RESOURCE: {left: 40, right: 8, top: 8, bottom: 20, wide: 40}, homeFetch: () => null, revealed: (text) => text, stored: (name, fallback) => fallback, keep: () => {},
  drawResources: () => {}, fail: (result) => [String(result.status)], toast: (title) => calls.toasts.push(title), fetch: async () => ({ok: false}), openSheet: (title) => calls.sheets.push(title),
  signedProof: async (path, payload, label, extra, items) => { calls.signed.push({path, payload, label, items}); return given.cancel ? null : {proof: "page-proof"}; },
  sendJson: async (path, body) => { calls.sent.push({path, body}); return {ok: true, data: path === "/api/limits" ? {...given.limits, limits: body.limits} : given.machine}; },
});
vm.runInContext(["page-machine.js", "page-machine-controls.js", "page-limits.js", "page-limits-leaf.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n"), context);
const view = vm.runInContext("machineView", context);
const limitView = vm.runInContext("limitView", context);
const band = (values) => {
  const changes = [];
  const part = context.machineBand(context.MachinePanel.BANDS[0], (next) => changes.push(next));
  part.set(values, 94);
  const node = part.root;
  const track = node.all().find((one) => classes(one).includes("mach-band"));
  track.rect = {left: 100, right: 300};
  const thumb = (edge) => track.all().find((one) => one.attrs["data-edge"] === edge);
  const now = () => [thumb("lower").attrs["aria-valuenow"], thumb("upper").attrs["aria-valuenow"]];
  return {node, track, thumb, changes, now};
};
const keyed = (edge, keys) => {
  const one = band({lower: 70, upper: 80});
  const prevented = keys.map((key) => one.thumb(edge).fire("keydown", {key}).prevented);
  return {changes: one.changes, prevented, now: one.now()};
};
const pointed = (presses) => {
  const one = band({lower: 70, upper: 80});
  for (const [name, x, edge, button] of presses) {
    one.track.fire(name, {button, clientX: 100 + x * 2, pointerId: 1, ...(edge ? {target: one.thumb(edge)} : {})});
  }
  return {changes: one.changes, now: one.now(), focused: doc.activeElement ? doc.activeElement.attrs["data-edge"] || null : null};
};
const out = {};
(async () => {
  const labelled = band({lower: 70, upper: 80});
  out.slider = {
    tracks: labelled.node.all().filter((one) => classes(one).includes("mach-band")).length,
    thumbs: labelled.node.all().filter((one) => one.attrs.role === "slider").map((one) => [one.attrs["aria-label"], one.parent === labelled.track, one.attrs.tabindex, one.attrs["aria-valuenow"], one.attrs["aria-valuemin"], one.attrs["aria-valuemax"], one.attrs["aria-valuetext"]]),
    text: labelled.node.all().find((one) => classes(one).includes("mach-value")).textContent,
  };
  out.keys = {
    step: keyed("lower", ["ArrowRight", "ArrowUp", "ArrowLeft", "ArrowDown"]),
    page: keyed("lower", ["PageUp", "PageUp"]),
    ends: keyed("upper", ["Home", "End"]),
    down: keyed("upper", ["PageDown", "PageDown"]),
    unknown: keyed("upper", ["a", "Enter"]),
  };
  doc.activeElement = null;
  out.pointer = {
    jump: pointed([["pointerdown", 50, null, 0], ["pointermove", 95, null, 0], ["pointerup", 95, null, 0], ["pointermove", 10, null, 0]]),
    held: pointed([["pointerdown", 80, "upper", 0], ["pointermove", 20, null, 0], ["pointermove", 100, null, 0], ["pointercancel", 100, null, 0]]),
    right: pointed([["pointerdown", 50, null, 2], ["pointermove", 10, null, 2]]),
  };
  const off = band(null);
  const offKey = off.thumb("upper").fire("keydown", {key: "ArrowUp"}).prevented;
  off.track.fire("pointerdown", {button: 0, clientX: 200, pointerId: 1});
  out.disabled = {changes: off.changes, prevented: offKey, thumbs: ["lower", "upper"].map((edge) => [off.thumb(edge).attrs.tabindex, off.thumb(edge).attrs["aria-disabled"]]), text: off.node.all().find((one) => classes(one).includes("mach-value")).textContent,
    range: ["lower", "upper"].map((edge) => ["aria-valuenow", "aria-valuemin", "aria-valuemax"].map((name) => Number(off.thumb(edge).attrs[name])))};

  const screen = context.machineScreen();
  view.data = given.machine;
  context.drawMachine();
  const shown = screen.all();
  const linked = (scope) => shown.find((one) => classes(one).includes("mach-steer") && one.attrs["data-steer"] === scope);
  out.resources = {
    steering: shown.filter((one) => ["input", "select", "textarea"].includes(one.tag) || one.attrs.role === "slider" || classes(one).some((name) => name.includes("save"))).map((one) => one.tag),
    link: [linked("queue").tag, linked("queue").attrs.href, linked("queue").attrs["aria-label"]],
    energy: [linked("energy").attrs.href, linked("energy").attrs["aria-label"]],
    gauges: view.dom.gauges.map((gauge) => [gauge.gauge.id, gauge.root.attrs["aria-valuetext"], gauge.value.textContent, gauge.root.attrs["aria-valuemax"]]), cores: view.dom.gauges.map((gauge) => (gauge.cores ? gauge.cores.textContent : null)),
  };
  context.drawMachineGauges(view.dom.gauges, {...given.machine, clock_max_mhz: null, throughput_pct: null});
  const lacking = (name) => view.dom.gauges.filter((gauge) => !Object.hasOwn(gauge.root.attrs, name)).map((gauge) => gauge.gauge.id);
  out.lacking = {now: lacking("aria-valuenow"), max: lacking("aria-valuemax")};
  const home = context.homeMachine();
  out.home = {href: home.attrs.href, gauges: home.children.filter((one) => one instanceof El).map((one) => one.attrs["data-gauge"])};

  const panel = context.machineControls("queue");
  panel.connected = true;
  context.drawMachine();
  const steer = view.steer;
  const parts = () => steer.controls.all();
  out.leaf = {
    panel: [panel.tag, panel.attrs["aria-label"], Object.hasOwn(panel.attrs, "data-panel")],
    controls: steer.controls.children.map((one) => one.attrs["data-control"]),
    thumbs: parts().filter((one) => one.attrs.role === "slider").map((one) => one.attrs["aria-label"]),
    inputs: parts().filter((one) => ["input", "select"].includes(one.tag)).map((one) => (one.tag === "input" ? one.attrs.type : one.tag)), steps: parts().filter((one) => one.attrs["data-path"]).map((one) => [one.attrs["data-path"], one.value, one.attrs.min, one.attrs.max, one.disabled]),
    hidden: steer.save.hidden,
  };
  const upper = () => parts().find((one) => one.attrs["data-edge"] === "upper" && one.parent.attrs["data-band"] === "cpu");
  const held = upper();
  held.focus();
  const moved = given.machine.bands.cpu.upper - 1;
  view.data = {...given.machine, temp_c: given.machine.temp_c + 1, bands: {...given.machine.bands, cpu: {...given.machine.bands.cpu, upper: moved}}};
  context.drawMachine();
  out.polled = {same: upper() === held, now: Number(held.attrs["aria-valuenow"]), moved, hidden: steer.save.hidden};
  view.data = given.machine;
  context.drawMachine();
  const cpu = parts().find((one) => one.attrs["data-control"] === "cpu");
  given.keys.forEach((key) => cpu.all().find((one) => one.attrs["data-edge"] === "upper").fire("keydown", {key}));
  const staged = steer.save.hidden;
  view.now.epp = given.epp;
  parts().find((one) => one.attrs["data-path"] === given.path).fire("input", {target: {value: String(given.held)}});
  steer.save.click();
  await tick(6);
  out.save = {staged, signed: calls.signed.splice(0), sent: calls.sent.splice(0), after: steer.save.hidden};

  const leaf = context.limitsLeaf();
  leaf.connected = true;
  limitView.data = given.limits;
  context.drawLimitTools();
  const profiles = () => limitView.dom.profiles.map(([id, label, button]) => [id, button.attrs["aria-pressed"], button.attrs["aria-label"], button.children.some((kid) => kid instanceof El && kid.tag === "svg"), Boolean(button.attrs["data-tip"])]);
  const press = async (id) => {
    limitView.dom.profiles.find(([one]) => one === id)[2].click();
    await tick(6);
    return {signed: calls.signed.splice(0), sent: calls.sent.splice(0)};
  };
  const matrix = () => {
    limitView.dom.matrix.click();
    return {sheets: calls.sheets.splice(0), cells: limitView.cells.map(({input}) => [input.attrs["data-metric"], input.attrs["data-level"], Number(input.attrs.value)])};
  };
  out.limits = {
    panel: [leaf.tag, leaf.attrs["aria-label"], Object.hasOwn(leaf.attrs, "data-panel")],
    before: profiles(),
    metrics: limitView.dom.metrics.map(({metric, box}) => [metric, box.attrs.type]),
    matrix: matrix(),
    inForce: await press(given.inForce),
    picked: await press(given.profile),
    after: profiles(),
  };
  const replaced = async (at, answer) => {
    const fetched = [];
    const toasts = [];
    const sent = [];
    limitView.data = given.limits;
    limitView.staged = {};
    context.stageLimit("cpu", "upper", given.limits.limits.cpu.upper - 1);
    context.fetch = async (path) => { fetched.push(path); return {ok: false}; };
    context.toast = (title, lines) => toasts.push(lines);
    context.signedProof = async (path, payload, label, handled) => {
      if (at !== "sign") {
        return {proof: "page-proof"};
      }
      handled(answer);
      return null;
    };
    context.sendJson = async (path, body) => { sent.push([path, body.base]); return answer; };
    await context.saveStaged();
    await tick(6);
    return {staged: Object.keys(limitView.staged), fetched: [...fetched], toasts: [...toasts], sent: [...sent]};
  };
  const stale = {ok: false, status: 409, data: {reason: given.reason}};
  out.limits.replaced = {sign: await replaced("sign", stale), save: await replaced("save", stale), refused: await replaced("save", {ok: false, status: 400, data: null})};
  const after = {...given.limits, base: given.fresh.base};
  const late = async (answer, later) => {
    const older = deferred();
    let asked = 0;
    limitView.data = given.limits;
    limitView.staged = {};
    context.stageLimit("cpu", "upper", given.limits.limits.cpu.upper - 1);
    context.fetch = () => { asked += 1; return asked === 1 ? older.promise : Promise.resolve(answered(later)); };
    const polled = context.fetchLimits();
    context.signedProof = async () => ({proof: "page-proof"});
    context.sendJson = async () => answer;
    await context.saveStaged();
    await tick(6);
    older.resolve(answered(given.limits));
    await polled;
    await tick(6);
    const landed = limitView.data.base;
    await context.fetchLimits();
    return {base: landed, asked, next: limitView.data.base};
  };
  out.limits.late = {conflict: await late(stale, after), saved: await late({ok: true, data: after}, given.limits)};
  const poll = async (stage) => {
    limitView.data = given.limits;
    limitView.staged = {};
    if (stage) {
      context.stageLimit("cpu", "upper", given.limits.limits.cpu.upper - 1);
    }
    context.fetch = async () => answered({...after, target: given.target});
    await context.fetchLimits();
    return {base: limitView.data.base, target: limitView.data.target};
  };
  out.limits.poll = {staged: await poll(true), idle: await poll(false)};

  const restart = (data) => {
    view.data = data;
    view.now = null;
    view.rebase = false;
    steer.drawn = null;
    context.drawMachine();
  };
  const frozen = async (stage) => {
    restart(given.machine);
    if (stage) {
      upper().fire("keydown", {key: "ArrowDown"});
    }
    context.fetch = async () => answered(given.fresh);
    await context.fetchMachine();
    return {base: view.data.base, temp: view.data.temp_c, upper: view.now.cpu.upper, hidden: steer.save.hidden};
  };
  out.freeze = {staged: await frozen(true), idle: await frozen(false)};
  const conflict = async (at, answer) => {
    const toasts = [];
    const older = deferred();
    let asked = 0;
    restart(given.machine);
    view.now.epp = given.epp;
    upper().fire("keydown", {key: "ArrowDown"});
    parts().find((one) => one.attrs["data-path"] === given.path).fire("input", {target: {value: String(given.held)}});
    context.toast = (title, lines) => toasts.push(lines);
    context.fetch = () => { asked += 1; return asked === 1 ? older.promise : Promise.resolve(answered(given.fresh)); };
    const polled = context.fetchMachine();
    context.signedProof = async (path, payload, label, handled) => {
      if (at !== "sign") {
        return {proof: "page-proof"};
      }
      handled(answer);
      return null;
    };
    context.sendJson = async () => answer;
    steer.save.click();
    await tick(6);
    older.resolve(answered(given.machine));
    await polled;
    await tick(6);
    const now = view.now;
    return {toasts: [...toasts], asked, base: view.data.base, upper: now.cpu.upper, held: now.steps.hold.upper.median, epp: now.epp, change: context.MachinePanel.changes(view.data, now), hidden: steer.save.hidden};
  };
  out.conflict = {sign: await conflict("sign", stale), save: await conflict("save", stale), refused: await conflict("save", {ok: false, status: 400, data: null}), saved: await conflict("save", {ok: true, data: given.fresh})};

  const kept = context.machineControls("queue");
  const energy = context.machineControls("energy");
  energy.connected = true;
  view.data = given.machine;
  view.now = null;
  view.rebase = false;
  context.drawMachine();
  const spot = view.steer;
  const picks = spot.controls.all();
  const before = spot.save.hidden;
  picks.find((one) => one.tag === "select").fire("change", {target: {value: given.epp}});
  const shownSave = !spot.save.hidden;
  context.signedProof = async (path, payload) => { calls.signed.push({path, payload}); return {proof: "page-proof"}; };
  context.sendJson = async (path, body) => { calls.sent.push({path, body}); return {ok: true, data: given.machine}; };
  spot.save.click();
  await tick(6);
  out.energy = {
    reused: kept === panel, again: context.machineControls("queue") === panel,
    panel: [energy.attrs["aria-label"], energy.attrs["data-machine-scope"]],
    controls: spot.controls.children.map((one) => one.attrs["data-control"]),
    steering: picks.filter((one) => one.attrs.role === "slider" || (one.tag === "input" && ["range", "checkbox"].includes(one.attrs.type))).length,
    before, shownSave, signed: calls.signed.splice(0).map((one) => [one.path, one.payload.epp, one.payload.limits]),
  };
  console.log(JSON.stringify(out));
})();
"""


def page(machine_view: dict, limits_view: dict, cancel: bool) -> dict:
    """Args:
        machine_view: the /api/machine answer the leaves draw.
        limits_view: the /api/limits answer the Limits leaf draws.
        cancel: whether the passkey prompt is canceled.

    Returns:
        What the page did in node: the slider probes, the Resources and Home leaves, the machine panel of Controls ›
        Queue after STEPS on the CPU upper thumb, HELD at PATH and EPP and a press on Save, the Controls › Machine leaf after an
        EPP pick and Save, and the Limits leaf after a press on the profile in force and on Max, each with the sign and
        save requests it sent.
    """
    given = {"machine": machine_view, "limits": limits_view, "cancel": cancel, "keys": STEPS, "path": PATH, "held": HELD, "epp": EPP, "inForce": "balanced", "profile": "max", "reason": limiting.STALE, "fresh": FRESH, "target": TARGET}
    done = subprocess.run(["node", "-e", PAGE_PROBE, str(TEMPLATES), json.dumps(given)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDualThumbBand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page(MACHINE, LIMITS_VIEW, False)

    def test_one_track_holds_two_thumbs_each_a_slider_of_its_own_label_bounded_by_the_other(self):
        slider = self.data["slider"]
        self.assertEqual(slider["tracks"], 1)
        self.assertEqual(slider["thumbs"], [["CPU band lower", True, "0", "70", "1", "79", "70 %"], ["CPU band upper", True, "0", "80", "71", "94", "80 %"]])
        self.assertEqual(slider["text"], "70–80 %")

    def test_the_arrows_step_one_and_page_up_stops_the_lower_thumb_one_below_the_upper(self):
        keys = self.data["keys"]
        self.assertEqual(keys["step"]["changes"], [{"lower": 71, "upper": 80}, {"lower": 72, "upper": 80}, {"lower": 71, "upper": 80}, {"lower": 70, "upper": 80}])
        self.assertEqual(keys["step"]["prevented"], [True] * 4)
        self.assertEqual((keys["page"]["changes"], keys["page"]["now"]), ([{"lower": 79, "upper": 80}], ["79", "80"]))

    def test_home_and_end_take_the_thumbs_own_bounds_and_page_down_stops_the_upper_thumb_one_above_the_lower(self):
        keys = self.data["keys"]
        self.assertEqual(keys["ends"]["changes"], [{"lower": 70, "upper": 71}, {"lower": 70, "upper": 94}])
        self.assertEqual((keys["down"]["changes"], keys["down"]["now"]), ([{"lower": 70, "upper": 71}], ["70", "71"]))

    def test_negative_control_another_key_moves_nothing_and_keeps_its_default(self):
        self.assertEqual(self.data["keys"]["unknown"], {"changes": [], "prevented": [False, False], "now": ["70", "80"]})

    def test_a_press_on_the_track_takes_the_nearer_thumb_there_and_a_drag_never_passes_the_other(self):
        jump = self.data["pointer"]["jump"]
        self.assertEqual(jump["changes"], [{"lower": 50, "upper": 80}, {"lower": 79, "upper": 80}])
        self.assertEqual((jump["now"], jump["focused"]), (["79", "80"], "lower"))

    def test_a_grabbed_thumb_moves_from_where_it_sits_and_stops_at_the_lower_thumb_and_the_ceiling(self):
        held = self.data["pointer"]["held"]
        self.assertEqual(held["changes"], [{"lower": 70, "upper": 71}, {"lower": 70, "upper": 94}])
        self.assertEqual(held["focused"], "upper")

    def test_negative_control_a_right_press_and_a_move_after_the_drop_move_nothing(self):
        self.assertEqual(self.data["pointer"]["right"]["changes"], [])
        self.assertEqual(len(self.data["pointer"]["jump"]["changes"]), 2)

    def test_negative_control_a_band_without_limits_takes_no_key_and_no_press(self):
        disabled = {key: value for key, value in self.data["disabled"].items() if key != "range"}
        self.assertEqual(disabled, {"changes": [], "prevented": False, "thumbs": [["-1", "true"], ["-1", "true"]], "text": "–"})

    def test_a_disabled_thumb_still_reports_a_value_inside_a_range_that_is_not_empty(self):
        for now, low, high in self.data["disabled"]["range"]:
            self.assertLess(low, high)
            self.assertTrue(low <= now <= high, (now, low, high))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMachineLeaves(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page(MACHINE, LIMITS_VIEW, False)
        cls.canceled = page(MACHINE, LIMITS_VIEW, True)

    def test_resources_machine_shows_the_gauges_links_band_and_steps_to_controls_queue_energy_to_controls_machine_and_no_control(self):
        resources = self.data["resources"]
        self.assertEqual(resources["steering"], [])
        self.assertEqual(resources["link"], ["a", "#tasks/queue", "Controls › Queue"])
        self.assertEqual(resources["energy"], ["#rules/machine", "Controls › Machine"])
        self.assertEqual([gauge[0] for gauge in resources["gauges"]], ["temp", "throttle", "load", "clock", "throughput"])

    def test_every_gauge_speaks_the_text_it_shows_and_the_clock_its_hosts_full_scale(self):
        gauges = {gauge[0]: gauge[1:] for gauge in self.data["resources"]["gauges"]}
        self.assertEqual([gauge_id for gauge_id, (spoken, shown, _) in gauges.items() if spoken != shown], [])
        self.assertEqual(gauges["clock"][1:], ["3.4 GHz", str(int(MACHINE["clock_max_mhz"]))])

    def test_negative_control_the_queue_panel_holds_band_steps_and_nachrangig_resources_lacks_and_no_energy_preference(self):
        leaf = self.data["leaf"]
        self.assertEqual(leaf["panel"], ["section", "Machine band", False])
        self.assertEqual(leaf["controls"], ["cpu", "ram", "thermal", "nice"])
        self.assertEqual(leaf["thumbs"], ["CPU band lower", "CPU band upper", "RAM band lower", "RAM band upper"])
        self.assertEqual(leaf["inputs"], ["number"] * len(leaf["steps"]) + ["checkbox"])
        self.assertTrue(leaf["hidden"])

    def test_controls_machine_holds_the_energy_preference_alone_and_signs_it_without_a_band(self):
        energy = self.data["energy"]
        self.assertEqual((energy["panel"], energy["controls"], energy["steering"]), (["Machine", "energy"], ["epp", "inotify"], 0))
        self.assertEqual((energy["before"], energy["shownSave"]), (True, True))
        self.assertEqual(energy["signed"], [["/api/machine/sign", EPP, None]])

    def test_a_queue_redraw_keeps_its_machine_panel_and_leaving_for_controls_machine_builds_it_anew(self):
        self.assertEqual((self.data["energy"]["reused"], self.data["energy"]["again"]), (True, False))

    def test_a_poll_while_a_thumb_has_the_focus_sets_the_new_band_in_place_on_the_same_thumb(self):
        polled = self.data["polled"]
        self.assertEqual((polled["same"], polled["hidden"]), (True, True))
        self.assertEqual(polled["now"], polled["moved"])

    def test_a_fetch_while_a_band_is_staged_takes_only_the_gauges_and_keeps_the_base_the_band_was_built_on(self):
        self.assertEqual(self.data["freeze"]["staged"], {"base": MACHINE["base"], "temp": FRESH["temp_c"], "upper": LOWERED, "hidden": False})

    def test_negative_control_a_fetch_with_nothing_staged_takes_the_new_bands_and_their_base(self):
        self.assertEqual(self.data["freeze"]["idle"], {"base": FRESH["base"], "temp": FRESH["temp_c"], "upper": FRESH["bands"]["cpu"]["upper"], "hidden": True})

    def test_a_409_at_sign_or_at_save_re_bases_the_bands_on_data_fetched_after_it_and_keeps_steps_and_preference_staged(self):
        rebased = {"toasts": [[limiting.STALE]], "asked": 2, "base": FRESH["base"], "upper": FRESH["bands"]["cpu"]["upper"], "held": HELD, "epp": EPP, "change": KEPT, "hidden": False}
        self.assertEqual(self.data["conflict"]["sign"], rebased)
        self.assertEqual(self.data["conflict"]["save"], rebased)

    def test_negative_control_another_refused_machine_save_keeps_every_staged_value_on_the_old_base(self):
        change = {**KEPT, "limits": {**BALANCED, "cpu": {**BALANCED["cpu"], "upper": LOWERED}}, "base": MACHINE["base"]}
        kept = {"toasts": [["400"]], "asked": 1, "base": MACHINE["base"], "upper": LOWERED, "held": HELD, "epp": EPP, "change": change, "hidden": False}
        self.assertEqual(self.data["conflict"]["refused"], kept)

    def test_a_poll_in_flight_across_a_machine_save_never_brings_back_the_values_before_it(self):
        saved = {"toasts": [["Saved"]], "asked": 1, "base": FRESH["base"], "upper": FRESH["bands"]["cpu"]["upper"], "held": FRESH["thermal"]["steps"]["hold"]["upper"]["median"], "epp": FRESH["epp"], "change": None, "hidden": True}
        self.assertEqual(self.data["conflict"]["saved"], saved)

    def test_a_gauge_without_a_reading_or_a_full_scale_drops_that_aria_value_instead_of_an_empty_one(self):
        self.assertEqual(self.data["lacking"], {"now": ["throughput"], "max": ["clock"]})

    def test_the_home_widget_keeps_its_three_gauges_and_opens_resources_machine(self):
        self.assertEqual(self.data["home"], {"href": "#resources/machine", "gauges": ["temp", "throttle", "load"]})

    def test_one_save_signs_every_change_once_and_sends_it_with_that_proof(self):
        save = self.data["save"]
        self.assertFalse(save["staged"])
        items = [{"kind": "limits", "limits": CHANGE["limits"]}, {"kind": "queue", "argv": ["config", "set", f"load_limits.thermal.{PATH}", str(HELD)]}]
        self.assertEqual(save["signed"], [{"path": "/api/machine/sign", "payload": CHANGE, "label": "Machine", "items": items}])
        self.assertEqual(save["sent"], [{"path": "/api/machine", "body": {**CHANGE, "proof": "page-proof"}}])
        self.assertTrue(save["after"])

    def test_negative_control_a_canceled_passkey_sends_nothing_and_keeps_save(self):
        save = self.canceled["save"]
        self.assertEqual((len(save["signed"]), save["sent"], save["after"]), (1, [], False))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLimitsLeaf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page(MACHINE, LIMITS_VIEW, False)["limits"]

    def test_the_rules_leaf_shows_a_symbol_per_profile_pressed_for_the_one_in_force_and_the_metrics(self):
        self.assertEqual(self.data["panel"], ["section", "Limits", False])
        self.assertEqual(self.data["before"], [["calm", "false", "Calm", True, True], ["balanced", "true", "Balanced", True, True], ["max", "false", "Max", True, True]])
        self.assertEqual(self.data["metrics"], [[metric, "radio"] for metric in ("cpu", "ram", "swap", "disk", "psi")])

    def test_the_matrix_button_opens_one_sheet_with_every_value_in_force(self):
        self.assertEqual(self.data["matrix"], {"sheets": ["Limits"], "cells": [[metric, level, BALANCED[metric][level]] for metric in BALANCED for level in LEVELS]})

    def test_a_profile_choice_signs_and_saves_the_whole_profile_and_marks_it_in_force(self):
        picked = self.data["picked"]
        self.assertEqual([(entry["path"], entry["payload"], entry["items"]) for entry in picked["signed"]], [("/api/limits/sign", {"limits": PROFILES["max"], "base": LIMITS_VIEW["base"]}, [{"kind": "limits", "limits": PROFILES["max"]}])])
        self.assertEqual(picked["sent"], [{"path": "/api/limits", "body": {"limits": PROFILES["max"], "base": LIMITS_VIEW["base"], "proof": "page-proof"}}])
        self.assertEqual([entry[:2] for entry in self.data["after"]], [["calm", "false"], ["balanced", "false"], ["max", "true"]])

    def test_negative_control_the_profile_in_force_saves_nothing(self):
        self.assertEqual(self.data["inForce"], {"signed": [], "sent": []})

    def test_a_save_on_replaced_limits_drops_the_staged_values_shows_the_reason_and_reloads_at_sign_and_at_save(self):
        reloaded = {"staged": [], "fetched": ["/api/limits"], "toasts": [[limiting.STALE]]}
        self.assertEqual(self.data["replaced"]["sign"], {**reloaded, "sent": []})
        self.assertEqual(self.data["replaced"]["save"], {**reloaded, "sent": [["/api/limits", LIMITS_VIEW["base"]]]})

    def test_negative_control_another_refused_save_keeps_the_staged_values_and_reloads_nothing(self):
        self.assertEqual(self.data["replaced"]["refused"], {"staged": ["cpu.upper"], "fetched": [], "toasts": [["400"]], "sent": [["/api/limits", LIMITS_VIEW["base"]]]})

    def test_a_409_while_a_poll_is_in_flight_still_ends_on_limits_fetched_after_it(self):
        self.assertEqual(self.data["late"]["conflict"], {"base": FRESH["base"], "asked": 3, "next": FRESH["base"]})

    def test_a_poll_in_flight_across_a_save_never_brings_back_the_values_before_it_and_a_later_poll_lands(self):
        self.assertEqual(self.data["late"]["saved"], {"base": FRESH["base"], "asked": 2, "next": LIMITS_VIEW["base"]})

    def test_a_poll_while_values_are_staged_brings_only_the_live_target_and_keeps_their_base(self):
        self.assertEqual(self.data["poll"]["staged"], {"base": LIMITS_VIEW["base"], "target": TARGET})

    def test_negative_control_a_poll_with_nothing_staged_takes_the_new_base(self):
        self.assertEqual(self.data["poll"]["idle"], {"base": FRESH["base"], "target": TARGET})


if __name__ == "__main__":
    unittest.main()
