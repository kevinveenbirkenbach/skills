from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB, QUEUE_PAGES

TEMPLATES = HUB / "templates"
QUEUE_FILES = tuple(TEMPLATES / name for name in QUEUE_PAGES)
PRIORITY_PAGE = TEMPLATES / "queue" / "priority.js"
ORDER_PAGE = TEMPLATES / "page-agent-order.js"
SETTLE = 1500
WAIT = 60000
MOVED = ["C", "A", "B", "D"]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [queuePages, orderPage, tab, rings] = process.argv.slice(1);
const QueueTab = require(tab);
const AvatarRings = require(rings);
const fakeClock = {now: 1000000, seq: 0, timers: []};
class FakeDate extends Date {
  static now() { return fakeClock.now; }
}
const signs = [];
const saves = [];
const orderSigns = [];
const flat = (children) => children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
const node = (tag, attrs, children) => {
  const {on, ...rest} = attrs || {};
  const made = {tag, attrs: rest, children, listeners: {...(on || {})}, className: "", isConnected: true, classList: {add: () => null, remove: () => null},
    get dataset() { return Object.fromEntries(Object.entries(this.attrs).filter(([key]) => key.startsWith("data-")).map(([key, value]) => [key.slice(5).replace(/-([a-z])/g, (all, letter) => letter.toUpperCase()), value])); },
    addEventListener(name, run) { this.listeners[name] = run; }, setAttribute(name, value) { this.attrs[name] = value; }, append(...kids) { this.children.push(...kids); },
    replaceChildren(...kids) { this.children = flat(kids); }, querySelectorAll(selector) { return selector === "[data-focus]" ? walk(this, []).filter((item) => item !== this && item.attrs["data-focus"]) : []; }};
  made.ownerDocument = {createElement: (name) => node(name, {}, [])};
  return made;
};
const walk = (item, found) => {
  if (item && typeof item === "object") {
    found.push(item);
    (item.children || []).forEach((child) => walk(child, found));
  }
  return found;
};
const words = (item) => (typeof item === "string" ? item : item && item.tag !== "svg" ? (item.children || []).map(words).join("") : "");
const context = {
  console, JSON, Math, Object, Array, String, Number, Boolean, Promise, Set, Map, Date: FakeDate, QueueTab, QueueClock: require(require("path").join(require("path").dirname(tab), "queueclock.js")), AvatarBadge: require(require("path").join(require("path").dirname(tab), "avatarbadge.js")), AvatarRings, signs, saves, fakeClock, orderSigns, refuses: false, walk, words, node,
  h: (tag, attrs, ...children) => node(tag, attrs, flat(children)), s: (tag, attrs, ...children) => node(tag, attrs, flat(children)),
  named: (label, hint) => ({"aria-label": label, title: hint || label}), icon: (name) => node("svg", {"data-icon": name}, []), revealed: (text) => String(text),
  counter: (value) => node("span", {class: "count"}, [String(value)]), ringedFace: (name, big, look) => AvatarRings.wrap(node("span", {class: "avatar", "data-face": name}, []), look.rings, look.named), modeRow: () => ({mode: "guarded"}),
  principalRings: (name) => ({priority: context.agentPriority(name), isolation: "sandbox"}),
  people: () => ({}), nameOf: (key) => key, openFrom: () => () => null, agentShown: () => true, go: () => null, focusKey: () => null, refocus: () => null,
  stored: (key, fallback) => fallback, keep: () => true, keyAttrs: (id, attrs) => attrs, ui: {offline: false, order: null, screen: "agents", views: {agents: "hierarchy"}},
  state: {agent_order: ["Stage", "Skills", "Docs"], queue_jobs: [], jobs: [], runner_down: false},
  SignItems: require(require("path").join(require("path").dirname(tab), "signitems.js")),
  proofFor: async (items) => {
    signs.push({at: fakeClock.now, argvs: items.map((item) => item.argv)});
    return {proof: "signed"};
  },
  signedProof: async (path, fields, label, handled, expected) => {
    orderSigns.push({path, fields, same: JSON.stringify([{kind: "board", ...fields}]) === JSON.stringify(expected)});
    return context.refuses ? null : {proof: {signs: fields.agents}};
  },
  act: async (action, label, payload) => {
    saves.push({at: fakeClock.now, agents: [...payload.agents], proven: JSON.stringify(payload.proof) === JSON.stringify({signs: payload.agents})});
    context.state.agent_order = payload.agents.filter((name) => context.state.agent_order.includes(name));
    return true;
  },
  sendJson: async () => ({ok: true, data: {jobs: ["runner-1"]}}), toast: () => null, fail: () => [], load: async () => null,
  fetch: async () => ({ok: false}),
  window: {
    listeners: {},
    addEventListener: (name, run) => {
      context.window.listeners[name] = run;
    },
    setTimeout: (run, ms) => {
      fakeClock.seq += 1;
      fakeClock.timers.push({id: fakeClock.seq, run, at: fakeClock.now + ms});
      return fakeClock.seq;
    },
    clearTimeout: (id) => {
      fakeClock.timers = fakeClock.timers.filter((timer) => timer.id !== id);
    },
    requestAnimationFrame: () => 0,
  },
};
const probe = `
fetchQueue = () => null;
queueTab.at = Infinity;
const advance = async (ms) => {
  const end = fakeClock.now + ms;
  for (;;) {
    const due = fakeClock.timers.filter((timer) => timer.at <= end).sort((a, b) => a.at - b.at)[0];
    if (!due) {
      break;
    }
    fakeClock.timers = fakeClock.timers.filter((timer) => timer !== due);
    fakeClock.now = due.at;
    await due.run();
  }
  fakeClock.now = end;
};
const box = node("section", {}, []);
orderDom.box = box;
const rows = () => walk(box, []).filter((item) => item.tag === "li");
const row = (name) => rows().find((item) => item.attrs["data-name"] === name);
const avatarOf = (name) => walk(row(name), []).find((item) => item.attrs["data-priority-agent"] === name);
const click = (name) => avatarOf(name).listeners.click({stopPropagation: () => null});
const actions = () => walk(box, []).filter((item) => (item.attrs["data-focus"] || "").startsWith("order:") && item.attrs["data-focus"] !== "order:title").map((item) => item.attrs["data-focus"]);
const savedSince = (count) => saves.slice(count).map((save) => save.agents);
const since = (from) => signs.filter((sign) => sign.at > from).map((sign) => ({after: sign.at - from, argvs: sign.argvs}));
const press = (key) => walk(box, []).filter((item) => item.attrs["data-focus"] === key).forEach((item) => item.listeners.click());
const moved = () => rows().filter((item) => item.attrs["data-moved"] === true).map((item) => item.attrs["data-name"]);
const unsaved = () => walk(box, []).filter((item) => item.tag === "ol").map((item) => item.attrs["data-unsaved"] === true);
const dropAgentOn = (dragged, name) => {
  orderDom.dragged = dragged;
  dropAgent(name);
};
const flush = async () => {
  for (let tick = 0; tick < 8; tick += 1) {
    await null;
  }
};
const navigate = async (screen) => {
  ui.screen = screen;
  (window.listeners.hashchange || (() => null))();
  await advance(0);
  ui.screen = "agents";
  drawAgentOrder();
};
(async () => {
  const out = {};
  queueTab.priority = [{agent: "Docs", mode: "flexible"}];
  drawAgentOrder();
  out.rows = rows().map((item) => {
    const avatar = walk(item, []).find((part) => part.attrs && part.attrs["data-priority-agent"]);
    return {children: item.children.length, text: words(item), first: avatar ? avatar.attrs.class : null, ring: avatar ? avatar.children[0].attrs["data-priority"] : null};
  });
  out.tips = rows().map((item) => item.children[1].attrs["data-tip"]);
  out.info = walk(box, []).filter((item) => item.attrs && item.attrs.class === "order-info").map((item) => item.attrs["data-tip"].startsWith("Orders the chair's grants"));
  out.paragraphs = walk(box, []).filter((item) => item.tag === "p").map(words);
  out.actionsBefore = actions();

  out.shown = [];
  for (const wait of [0, 500]) {
    await advance(wait);
    click("Stage");
    out.shown.push(avatarOf("Stage").attrs["data-priority"]);
  }
  const last = fakeClock.now;
  await advance(${SETTLE} - 1);
  out.beforeSettle = signs.length;
  await advance(1);
  out.twoClicks = since(last);
  await advance(100);
  const again = fakeClock.now;
  click("Stage");
  out.againShown = avatarOf("Stage").attrs["data-priority"];
  await advance(${SETTLE});
  out.afterSignature = since(again);

  const third = fakeClock.now;
  for (let index = 0; index < 3; index += 1) {
    click("Skills");
    await advance(400);
  }
  await advance(${SETTLE});
  out.fullCycle = since(third);

  const names = () => rows().map((item) => item.attrs["data-name"]);
  ui.order = null;
  orderDom.seen = null;
  state.agent_order = ["A", "B", "C"];
  drawAgentOrder();
  const dropFrom = saves.length;
  orderDom.dragged = "C";
  dropAgent("A");
  out.dropped = [...ui.order];
  out.actionsMoved = actions();
  out.movedRows = moved();
  out.unsavedMoved = unsaved();
  state.agent_order = ["A", "B", "C", "D"];
  drawAgentOrder();
  out.joined = [...ui.order];
  state.agent_order = ["A", "C", "D"];
  drawAgentOrder();
  out.left = [...ui.order];
  out.leftRows = names();
  await advance(${WAIT});
  out.savesWaiting = savedSince(dropFrom);
  out.actionsWaiting = actions();
  press("order:save");
  await flush();
  out.saves = savedSince(dropFrom);
  out.orderSigns = orderSigns.splice(0);
  out.proven = saves.slice(dropFrom).map((save) => save.proven);
  out.actionsSaved = actions();
  out.movedSaved = moved();
  out.unsavedSaved = unsaved();
  state.agent_order = ["D", "C", "A"];
  drawAgentOrder();
  out.followed = [...ui.order];

  const refusedFrom = saves.length;
  dropAgentOn("A", "D");
  refuses = true;
  press("order:save");
  await flush();
  out.refused = {asked: orderSigns.splice(0).length, saves: savedSince(refusedFrom), rows: names(), actions: actions()};
  refuses = false;

  ui.order = null;
  orderDom.seen = null;
  state.agent_order = ["A", "B", "C"];
  drawAgentOrder();
  const resetFrom = saves.length;
  orderDom.dragged = "C";
  dropAgent("A");
  out.beforeReset = names();
  press("order:reset");
  out.reset = {rows: names(), actions: actions(), moved: moved(), saves: savedSince(resetFrom)};
  orderDom.dragged = "C";
  dropAgent("A");
  await navigate("agents");
  out.stayed = {rows: names(), actions: actions()};
  await navigate("tasks");
  out.leftView = {rows: names(), actions: actions(), moved: moved(), saves: savedSince(resetFrom)};

  ui.order = null;
  orderDom.seen = null;
  state.agent_order = ["A", "B", "C", "D"];
  drawAgentOrder();
  state.agent_order = ["A", "C", "D"];
  drawAgentOrder();
  const returnFrom = saves.length;
  orderDom.dragged = "D";
  dropAgent("A");
  press("order:save");
  await flush();
  out.returnSaved = savedSince(returnFrom);
  state.agent_order = [...state.agent_order, "B"];
  drawAgentOrder();
  out.returned = names();
  ui.order = null;
  orderDom.seen = null;
  state.agent_order = ["Stage", "Unassigned"];
  drawAgentOrder();
  out.unassigned = rows().map((item) => [item.attrs["data-name"], item.attrs.class || null, item.children.length, Boolean(walk(item, []).find((part) => part.attrs["data-priority-agent"]))]);

  queueTab.data = {priority_profiles: [{name: "absolute", ring: {colour: "#d4a017", style: "solid", width: 2}}, {name: "flexible", ring: {colour: "#3b82f6", style: "dashed", width: 2}},
    {name: "Background", ring: {colour: "#888888", style: "dotted", width: 1}}]};
  queueTab.priority = [];
  ui.order = null;
  orderDom.seen = null;
  state.agent_order = ["Fresh", "Other"];
  drawAgentOrder();
  const own = fakeClock.now;
  out.ownSteps = [];
  for (let index = 0; index < 4; index += 1) {
    click("Other");
    out.ownSteps.push(avatarOf("Other").attrs["data-priority"]);
    if (index < 3) {
      click("Fresh");
    }
    await advance(400);
  }
  await advance(${SETTLE});
  out.ownCycle = since(own).map((sign) => sign.argvs);
  ui.order = null;
  orderDom.seen = null;
  state.agent_order = ["Fresh", "Other", "Third"];
  const widget = homeOrderBox();
  const widgetRows = () => walk(widget, []).filter((item) => item.tag === "li");
  const widgetActions = () => walk(widget, []).filter((item) => (item.attrs["data-focus"] || "").startsWith("order:")).map((item) => item.attrs["data-focus"]);
  out.widget = {same: homeOrderBox() === widget, rows: widgetRows().map((item) => [item.attrs["data-name"], item.attrs.draggable, typeof item.listeners.keydown]), actions: widgetActions(),
    title: walk(widget, []).some((item) => item.attrs.id === "agent-order-title")};
  orderDom.box = null;
  orderDom.dragged = "Third";
  dropAgent("Fresh");
  out.widget.dragged = {rows: widgetRows().map((item) => item.attrs["data-name"]), moved: widgetRows().filter((item) => item.attrs["data-moved"] === true).map((item) => item.attrs["data-name"]), actions: widgetActions()};
  resetAgentOrder();
  const lost = widgetRows()[0];
  lost.listeners.dragstart({dataTransfer: {setData: () => null}});
  state.agent_order = ["Third", "Fresh", "Other"];
  const homeNames = () => walk(homeOrderBox(), []).filter((item) => item.tag === "li").map((item) => item.attrs["data-name"]);
  out.widget.while = homeNames();
  lost.listeners.dragend({});
  out.widget.lost = homeNames();
  console.log(JSON.stringify(out));
})();
`;
const source = [...JSON.parse(queuePages), orderPage].map((file) => fs.readFileSync(file, "utf8")).join("\n");
vm.runInNewContext(`${source}\n${probe}`, context);
""".replace("${SETTLE}", str(SETTLE)).replace("${WAIT}", str(WAIT))


def run(queue_pages: tuple[Path, ...] = QUEUE_FILES, order_page: Path = ORDER_PAGE) -> dict:
    """Args:
        queue_pages: the queue page files to load, in bundle order.
        order_page: the page-agent-order.js to load.

    Returns:
        What PROBE prints for the templates.
    """
    done = subprocess.run(["node", "-e", PROBE, json.dumps([str(path) for path in queue_pages]), str(order_page), str(TEMPLATES / "queuetab.js"), str(TEMPLATES / "avatarrings.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def set_argv(agent: str, mode: str) -> list[str]:
    return ["priority", "set", "--agent", agent, "--mode", mode]


class TestAgentPriorityList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = run()

    def test_each_row_is_the_ringed_avatar_and_the_name_alone(self):
        self.assertEqual(self.data["rows"], [
            {"children": 2, "text": "Stage", "first": "agent-face priority-face", "ring": "normal"},
            {"children": 2, "text": "Skills", "first": "agent-face priority-face", "ring": "normal"},
            {"children": 2, "text": "Docs", "first": "agent-face priority-face", "ring": "flexible"},
        ])

    def test_the_cycle_walks_every_profile_in_order_then_normal_and_signs_only_a_final_own_profile_once(self):
        self.assertEqual(self.data["ownSteps"], ["absolute", "flexible", "Background", "normal"])
        self.assertEqual(self.data["ownCycle"], [[set_argv("Fresh", "Background")]])

    def test_the_rank_sits_in_the_name_tooltip(self):
        self.assertEqual([tip.split(" · ")[1] for tip in self.data["tips"]], ["rank 1 of 3", "rank 2 of 3", "rank 3 of 3"])

    def test_the_explanation_sits_in_the_title_info_and_no_paragraph_repeats_it(self):
        self.assertEqual(self.data["info"], [True])
        self.assertEqual(self.data["paragraphs"], [])

    def test_save_and_reset_show_only_while_the_order_is_unsaved(self):
        self.assertEqual((self.data["actionsBefore"], self.data["actionsMoved"], self.data["actionsSaved"]), ([], ["order:save", "order:reset"], []))

    def test_a_moved_order_marks_its_moved_rows_and_the_list_unsaved_until_save(self):
        self.assertEqual((self.data["movedRows"], self.data["unsavedMoved"]), (["C", "A", "B"], [True]))
        self.assertEqual((self.data["movedSaved"], self.data["unsavedSaved"]), ([], [False]))

    def test_a_moved_order_is_not_signed_however_long_it_waits(self):
        self.assertEqual((self.data["savesWaiting"], self.data["actionsWaiting"]), ([], ["order:save", "order:reset"]))

    def test_save_signs_the_moved_order_once(self):
        self.assertEqual(self.data["saves"], [MOVED])

    def test_save_asks_the_passkey_for_exactly_the_shown_order_and_hands_its_proof_over(self):
        self.assertEqual(self.data["orderSigns"], [{"path": "/api/board/sign", "fields": {"action": "order", "agents": MOVED}, "same": True}])
        self.assertEqual(self.data["proven"], [True])

    def test_a_refused_passkey_saves_nothing_and_the_order_stays_unsaved(self):
        self.assertEqual(self.data["refused"], {"asked": 1, "saves": [], "rows": ["A", "D", "C"], "actions": ["order:save", "order:reset"]})

    def test_reset_drops_the_unsaved_order_without_a_signature(self):
        self.assertEqual(self.data["beforeReset"], ["C", "A", "B"])
        self.assertEqual(self.data["reset"], {"rows": ["A", "B", "C"], "actions": [], "moved": [], "saves": []})

    def test_leaving_the_view_drops_the_unsaved_order_and_staying_keeps_it(self):
        self.assertEqual(self.data["stayed"], {"rows": ["C", "A", "B"], "actions": ["order:save", "order:reset"]})
        self.assertEqual(self.data["leftView"], {"rows": ["A", "B", "C"], "actions": [], "moved": [], "saves": []})

    def test_two_clicks_sign_once_with_the_final_mode_after_the_last_click_settles(self):
        self.assertEqual(self.data["shown"], ["absolute", "flexible"])
        self.assertEqual(self.data["beforeSettle"], 0)
        self.assertEqual(self.data["twoClicks"], [{"after": SETTLE, "argvs": [set_argv("Stage", "flexible")]}])

    def test_a_click_after_the_signature_starts_a_new_cycle_from_the_signed_mode(self):
        self.assertEqual(self.data["againShown"], "normal")
        self.assertEqual(self.data["afterSignature"], [{"after": SETTLE, "argvs": [["priority", "rm", "--agent", "Stage"]]}])

    def test_three_clicks_close_the_cycle_and_sign_nothing(self):
        self.assertEqual(self.data["fullCycle"], [])

    def test_a_dragged_order_survives_agents_joining_and_leaving(self):
        self.assertEqual(self.data["dropped"], ["C", "A", "B"])
        self.assertEqual(self.data["joined"], ["C", "A", "B", "D"])
        self.assertEqual(self.data["left"], ["C", "A", "B", "D"])
        self.assertEqual(self.data["leftRows"], ["C", "A", "D"])

    def test_an_agent_that_left_keeps_its_rank_through_a_saved_reorder_and_returns_there(self):
        self.assertEqual(self.data["returnSaved"], [["D", "A", "B", "C"]])
        self.assertEqual(self.data["returned"], ["D", "A", "B", "C"])

    def test_an_unmoved_order_follows_the_saved_one(self):
        self.assertEqual(self.data["followed"], ["D", "C", "A", "B"])

    def test_the_unassigned_row_is_a_faint_name_without_a_priority_avatar(self):
        self.assertEqual(self.data["unassigned"], [["Stage", None, 2, True], ["Unassigned", "order-unassigned", 1, False]])

    def test_a_drag_dropped_outside_every_row_lets_the_home_widget_follow_the_order(self):
        widget = self.data["widget"]
        self.assertEqual(widget["while"], ["Fresh", "Other", "Third"])
        self.assertEqual(widget["lost"], ["Third", "Fresh", "Other"])

    def test_the_home_widget_is_the_page_list_kept_in_one_box_with_drag_keys_save_and_reset(self):
        widget = self.data["widget"]
        self.assertEqual((widget["same"], widget["title"], widget["actions"]), (True, False, []))
        self.assertEqual(widget["rows"], [[name, "true", "function"] for name in ("Fresh", "Other", "Third")])
        self.assertEqual(widget["dragged"], {"rows": ["Third", "Fresh", "Other"], "moved": ["Third", "Fresh", "Other"], "actions": ["order:save", "order:reset"]})


if __name__ == "__main__":
    unittest.main()
