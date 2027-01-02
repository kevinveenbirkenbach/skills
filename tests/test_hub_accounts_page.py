"""Exercise requirements 111 and 118 on the page script: inline cells, the Active column, the order, the column sort and the calendar."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
FILES = ("page-accounts.js", "page-account-cells.js", "page-account-note.js","page-account-use.js", "page-account-calendar.js", "page-account-bar.js")
PROBE = r"""
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const dir = process.argv[1];
const load = (name) => require(path.join(dir, name));
const stop = process.argv[2];
const code = process.argv.slice(3).map((name) => fs.readFileSync(path.join(dir, name), "utf8")).join("\n");
const attributes = new Set();
const doc = {activeElement: null};
class El {
  constructor(tag) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {}, childNodes: [], parent: null, listeners: {}, styles: {}, disabled: false, isConnected: true, own: null});
    this.style = {setProperty: (key, value) => { this.styles[key] = value; }, getPropertyValue: (key) => this.styles[key] || ""};
  }
  get value() {
    if (this.own !== null) {
      return this.own;
    }
    if (this.tagName === "SELECT") {
      const options = this.children;
      return (options.find((option) => option.hasAttribute("selected")) || options[0]).getAttribute("value");
    }
    return this.getAttribute("value") || "";
  }
  set value(text) { this.own = String(text); }
  setAttribute(key, value) { this.attrs[key] = String(value); attributes.add(key); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  hasAttribute(key) { return Object.hasOwn(this.attrs, key); }
  removeAttribute(key) { delete this.attrs[key]; }
  get title() { return this.attrs.title || ""; }
  set title(text) { this.attrs.title = String(text); }
  get textContent() { return this.childNodes.map((child) => (child instanceof El ? child.textContent : String(child))).join(""); }
  set textContent(text) { this.childNodes = [String(text)]; }
  get children() { return this.childNodes.filter((child) => child instanceof El); }
  addEventListener(name, run) { (this.listeners[name] = this.listeners[name] || []).push(run); }
  append(...items) {
    for (const item of items.flat(Infinity)) {
      if (item === null || item === undefined || item === false) {
        continue;
      }
      if (item instanceof El) {
        item.parent = this;
      }
      this.childNodes.push(item instanceof El ? item : String(item));
    }
  }
  prepend(...items) { this.append(...items); }
  replaceChildren(...items) { this.childNodes = []; this.append(...items); }
  contains(node) {
    for (let at = node; at; at = at.parent) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }
  closest(selector) {
    for (let at = this; at; at = at.parent) {
      if (matches(at, selector)) {
        return at;
      }
    }
    return null;
  }
  all() { return [this, ...this.children.flatMap((child) => child.all())]; }
  querySelectorAll(selector) { return this.all().slice(1).filter((node) => matchesPath(node, selector.trim().split(/\s+/), this)); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  focus() { doc.activeElement = this; }
  getBoundingClientRect() { return {left: 0, top: 0, width: 100, height: 10}; }
}
function matches(node, compound) {
  const found = /^([a-z]+)?((?:\.[\w-]+|\[[\w-]+(?:="[^"]*")?\])*)$/.exec(compound);
  if (!found || (found[1] && node.tagName !== found[1].toUpperCase())) {
    return false;
  }
  const parts = found[2].match(/\.[\w-]+|\[[\w-]+(?:="[^"]*")?\]/g) || [];
  return parts.every((part) => {
    if (part[0] === ".") {
      return (node.getAttribute("class") || "").split(" ").includes(part.slice(1));
    }
    const [, key, value] = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(part);
    return node.hasAttribute(key) && (value === undefined || node.getAttribute(key) === value);
  });
}
function matchesPath(node, parts, root) {
  if (!matches(node, parts[parts.length - 1])) {
    return false;
  }
  let at = node.parent;
  for (let index = parts.length - 2; index >= 0; index -= 1) {
    while (at && at !== root && !matches(at, parts[index])) {
      at = at.parent;
    }
    if (!at || at === root) {
      return false;
    }
    at = at.parent;
  }
  return true;
}
function fire(target, type, extra) {
  let stopped = false;
  const event = {type, target, key: "", button: 0, relatedTarget: null, defaultPrevented: false, ...extra, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { stopped = true; }};
  for (let at = target; at && !stopped; at = at.parent) {
    for (const run of at.listeners[type] || []) {
      run(event);
    }
  }
  return event;
}
const h = (tag, attrs, ...children) => {
  const node = new El(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "on") {
      Object.entries(value).forEach(([name, run]) => node.addEventListener(name, run));
    } else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  node.append(children);
  return node;
};
const icon = (name) => h("svg", {class: "bi", "data-icon": name});
const DAY = 86400000;
const NOW = Date.now();
const dateOf = (ms) => {
  const at = new Date(ms);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}-${String(at.getDate()).padStart(2, "0")}`;
};
const resetIn = (days) => ({day: (new Date(NOW).getDay() + days) % 7, time: "12:00"});
const stored = (id, email, days, extra) => ({id: id.repeat(16), provider: "Anthropic", email, reset: resetIn(days), resubscribe: "", autorenew: true, limit: 1000, note: "", created: "2026-11-01T00:00:00Z", ...extra});
const hour = Math.floor(NOW / 1000) - 60;
const server = {
  accounts: [stored("a", "late@example.org", 1, {resubscribe: dateOf(NOW - 3 * DAY), autorenew: false}), stored("b", "full@example.org", 2, {}), stored("c", "cur@example.org", 5, {}), stored("d", "soon@example.org", 1, {note: "seat"})],
  active: "cur@example.org", calibrations: {}, estimates: {},
  use: Object.fromEntries([["a", 1], ["b", 99.5], ["c", 10], ["d", 1]].map(([id, share]) => [id.repeat(16), {kind: "estimated", share, at: hour, resets: null, forecast: null, models: []}])),
  reader: {account: "", checked: hour, error: "", until: 0},
  usage: {"late@example.org": {total: 10, hours: [[hour, 10]]}, "full@example.org": {total: 995, hours: [[hour, 995]]}, "cur@example.org": {total: 100, hours: [[hour, 100]]}, "soon@example.org": {total: 10, hours: [[hour, 10]]}},
};
const posts = [];
const sections = [];
let refuse = null;
let gate = null;
const settle = async () => {
  for (let round = 0; round < 8; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const context = {
  Resources: load("resources.js"), UsageBar: load("usagebar.js"), AccountState: load("accountstate.js"), AccountUse: load("accountuse.js"), AccountCalendar: load("accountcalendar.js"), Shortcuts: load("shortcuts.js"),
  Funnel: {section: (widget, spec) => sections.push([widget, spec]) && (() => null), flipped: () => new Set(), hideColumns: () => null}, drawHome: () => null,
  h, s: h, icon, document: doc, ui: {offline: false}, Intl, Date, JSON, Math, Number, String, Boolean, Object, Array, Map, Set, Promise,
  settings: {forecast: false, accounts: {show: "used", chip: false, view: "table", span: "month"}},
  absolute: {format: (date) => `at ${date.getTime()}`},
  named: (label, hint) => ({title: hint || label, "aria-label": label}), MASK: "••••",
  iconBtn: (name, label, cls, run, hint) => h("button", {type: "button", class: `${cls} icon-only`, title: hint || label, "aria-label": label, on: {click: run}}, icon(name)),
  btn: (label, cls, run) => h("button", {type: "button", class: cls, on: {click: run}}, label),
  ago: (ts) => `since ${ts - hour}`, nowSeconds: () => NOW / 1000, when: (ts) => h("time", {"data-ts": ts}, `at ${ts}`), toast: () => null, fail: (result) => [`${result.status} ${result.text}`], window: {setTimeout: (run, delay) => (delay === 0 ? setImmediate(run) : 0), clearTimeout: () => null, addEventListener: () => null, removeEventListener: () => null},
  saveSettings: async (next) => { context.settings = next; posts.push(["settings", next.accounts]); return true; },
  sendJson: async (url, payload) => {
    posts.push([url, payload]);
    if (refuse) {
      return {ok: false, status: 400, text: refuse, data: null};
    }
    if (url === "/api/accounts" && Object.keys(payload.account).sort().join() !== context.AccountState.KEYS.slice().sort().join()) {
      return {ok: false, status: 400, text: "account: every field is required", data: null};
    }
    if (url === "/api/accounts") {
      const id = payload.id || "e".repeat(16);
      const saved = {...payload.account, id, created: "2026-11-02T00:00:00Z"};
      server.accounts = payload.id ? server.accounts.map((item) => (item.id === id ? saved : item)) : [...server.accounts, saved];
      server.use[id] = server.use[id] || {kind: "none", share: null, at: null, resets: null, forecast: null, models: []};
      return {ok: true, status: 200, text: "", data: saved};
    }
    return {ok: true, status: 200, text: "", data: {}};
  },
  fetch: async () => {
    const answer = JSON.stringify(server);
    await gate;
    return {ok: true, json: async () => JSON.parse(answer)};
  },
};
vm.runInNewContext(`${code}\nexported = {accountsPanel, drawAccountChip, accountsView, drawAccounts, addAccountRow, fetchAccounts};`, context);
const page = context.exported;
const read = (body) => ({
  heads: body.querySelectorAll("th").map((cell) => cell.textContent),
  order: body.querySelectorAll("tbody tr").map((row) => row.getAttribute("data-account")),
  states: body.querySelectorAll("tbody tr[data-state]").map((row) => {
    const cell = row.querySelector(".acc-state");
    return [row.getAttribute("data-account"), cell.getAttribute("data-state"), cell.textContent, cell.getAttribute("title"), row.getAttribute("class")];
  }),
  pencils: body.all().filter((node) => /^Edit /.test(node.getAttribute("aria-label") || "")).length,
});
const cellOf = (body, id, field) => body.querySelector(`tr[data-account="${id.repeat(16)}"] [data-cell="${field}"]`);
(async () => {
  const out = {};
  const {panel, body} = page.accountsPanel();
  await page.fetchAccounts();
  await settle();
  out.table = read(body);
  const head = (key) => body.querySelector(`[data-sort="${key}"]`);
  const sorted = [];
  for (let round = 0; round < 3; round += 1) {
    head("email").listeners.click[0]();
    sorted.push([read(body).order, (body.querySelector("th[aria-sort]") || {getAttribute: () => null}).getAttribute("aria-sort")]);
  }
  out.sorted = sorted;
  const provider = cellOf(body, "d", "provider");
  fire(provider, "click", {});
  const input = provider.querySelector("input");
  out.editing = {editing: provider.hasAttribute("data-editing"), value: input.value, held: page.accountsView.held.size, focused: doc.activeElement === input};
  input.value = "Other";
  const enter = fire(input, "keydown", {key: "Enter"});
  await settle();
  out.saved = {post: posts.filter(([url]) => url === "/api/accounts").slice(-1)[0], prevented: enter.defaultPrevented, held: page.accountsView.held.size, shown: cellOf(body, "d", "provider").textContent};
  if (stop === "saved") {
    console.log(JSON.stringify(out));
    return;
  }
  let open = null;
  gate = new Promise((resolve) => {
    open = resolve;
  });
  const underway = page.fetchAccounts();
  server.accounts = server.accounts.map((item) => (item.id === "b".repeat(16) ? {...item, note: "saved meanwhile"} : item));
  page.fetchAccounts();
  open();
  gate = null;
  await underway;
  await settle();
  out.meanwhile = cellOf(body, "b", "note").textContent;
  const note = cellOf(body, "d", "note");
  fire(note, "keydown", {key: "Enter"});
  const field = note.querySelector("input");
  field.value = "changed";
  const before = posts.length;
  fire(field, "keydown", {key: "Escape"});
  await settle();
  out.escaped = {posts: posts.length - before, shown: cellOf(body, "d", "note").textContent, held: page.accountsView.held.size};
  const limit = cellOf(body, "d", "limit");
  fire(limit, "click", {});
  limit.querySelector("input").value = "1.5";
  fire(limit.querySelector("input"), "keydown", {key: "Enter"});
  await settle();
  out.invalid = {error: limit.querySelector(".acc-cell-error").textContent, flagged: limit.hasAttribute("data-error"), posts: posts.length - before};
  fire(limit.querySelector("input"), "keydown", {key: "Escape"});
  await settle();
  refuse = "email must be an address like name@example.org";
  const email = cellOf(body, "d", "email");
  fire(email, "click", {});
  email.querySelector("input").value = "broken";
  const unmoved = posts.length;
  fire(email.querySelector("input"), "focusout", {relatedTarget: null});
  await settle();
  out.moved = {posts: posts.length - unmoved, editing: email.hasAttribute("data-editing")};
  doc.activeElement = null;
  fire(email.querySelector("input"), "focusout", {relatedTarget: null});
  await settle();
  out.refused = {error: email.querySelector(".acc-cell-error").textContent, editing: email.hasAttribute("data-editing")};
  fire(email.querySelector("input"), "keydown", {key: "Escape"});
  refuse = null;
  await settle();
  const late = cellOf(body, "a", "resubscribe");
  fire(late, "click", {});
  late.querySelector("input").value = dateOf(NOW + 30 * DAY);
  fire(late.querySelector("input"), "keydown", {key: "Enter"});
  await settle();
  out.reactivated = read(body);
  page.addAccountRow();
  const draft = body.querySelector("tr[data-draft]");
  out.draft = {first: body.querySelector("tbody tr") === draft, editing: draft.querySelector('[data-cell="provider"]').hasAttribute("data-editing")};
  const draftInput = draft.querySelector('[data-cell="provider"] input');
  draftInput.value = "Anthropic";
  fire(draftInput, "keydown", {key: "Enter"});
  await settle();
  const keptDraft = page.accountsView.draft;
  const emailCell = body.querySelector('tr[data-draft] [data-cell="email"]');
  fire(emailCell, "click", {});
  emailCell.querySelector("input").value = "new@example.org";
  fire(emailCell.querySelector("input"), "keydown", {key: "Enter"});
  await settle();
  out.added = {kept: keptDraft && keptDraft.provider, post: posts.filter(([url]) => url === "/api/accounts").slice(-1)[0], draft: page.accountsView.draft, rows: read(body).order.length};
  page.accountsView.data.accounts = page.accountsView.data.accounts.map((item) => (item.id === "a".repeat(16) ? {...item, resubscribe: dateOf(NOW - 3 * DAY), autorenew: false} : item));
  panel.querySelector('[data-acc-view="calendar"]').listeners.click[0]();
  await settle();
  out.viewSaved = posts.filter(([url]) => url === "settings").map(([, accounts]) => accounts.view);
  const spanSpec = () => sections.find(([, spec]) => spec.id === "span")[1];
  const calendar = () => ({
    rows: body.querySelectorAll(".cal-row[data-cal-account]").map((row) => [row.getAttribute("data-cal-account"), row.getAttribute("class")]),
    spans: spanSpec().items().map((item) => [item.id.replace("span-", ""), String(item.on)]),
    badge: spanSpec().items().filter((item) => !item.switch && item.on !== item.fallback).length,
    head: body.querySelectorAll("[data-cal-span], .cal-head, .cal-range").length,
    segments: body.querySelectorAll(".cal-seg").map((node) => [node.getAttribute("data-kind"), Boolean(node.styles["--x"]), Boolean(node.styles["--w"]), node.styles["--seg"] || null, node.getAttribute("title")]),
    marks: [...new Set(body.querySelectorAll(".cal-mark").map((node) => node.getAttribute("data-mark")))],
    today: body.querySelectorAll(".cal-today").length,
    views: panel.querySelectorAll("[data-acc-view]").map((node) => [node.getAttribute("data-acc-view"), node.getAttribute("aria-pressed")]),
  });
  out.calendar = calendar();
  out.widgets = sections.filter(([, spec]) => spec.id === "span").map(([widget]) => widget);
  spanSpec().onChange("span-year", true);
  await settle();
  out.year = calendar();
  out.style = attributes.has("style");
  const chip = h("button", {});
  page.accountsView.chip = chip;
  context.settings.accounts = {...context.settings.accounts, chip: true, view: "table"};
  page.accountsView.data.use["c".repeat(16)] = {kind: "hand", share: 12, at: hour, resets: null, forecast: null, models: [{name: "Same", share: 3, resets: hour + DAY, at: hour}, {name: "Older", share: 4, resets: hour + DAY, at: hour - 3600}]};
  page.drawAccountChip();
  page.drawAccounts();
  out.chip = [chip.title, chip.getAttribute("aria-label")];
  out.models = body.querySelectorAll('tr[data-account="cccccccccccccccc"] .acc-model').map((node) => node.textContent);
  console.log(JSON.stringify(out));
})().catch((error) => {
  console.error(error.stack);
  process.exit(1);
});
"""


def run_probe(templates: Path, stop: str = "end") -> dict:
    """Args:
        templates: the folder of the page scripts and modules, perhaps a mutated copy.
        stop: "saved" ends the probe after the first cell save, "end" runs every step.
    """
    done = subprocess.run(["node", "-e", PROBE, str(templates), stop, *FILES], capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "TZ": "Europe/Berlin"})
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAccountsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = run_probe(TEMPLATES)

    def test_the_table_shows_the_active_column_first_and_no_pencil(self):
        heads = self.found["table"]["heads"]
        self.assertEqual(heads[:3], ["Active", "Provider", "Email"])
        self.assertIn("Limit", heads)
        self.assertIn("Note", heads)
        self.assertEqual(heads[heads.index("Total") + 1], "Used")
        self.assertEqual(self.found["table"]["pencils"], 0)

    def test_the_default_order_puts_the_current_account_first_and_the_inactive_one_greyed_last(self):
        self.assertEqual(self.found["table"]["order"], ["c" * 16, "d" * 16, "b" * 16, "a" * 16])
        states = {row[0][0]: row[1:] for row in self.found["table"]["states"]}
        self.assertEqual([states[key][:2] for key in "cdba"], [["active", "✓"], ["active", "✓"], ["exhausted", "⏳"], ["inactive", "✗"]])
        self.assertTrue(states["a"][2].startswith("Inactive: the resubscribe date"), states["a"][2])
        self.assertTrue(states["b"][2].startswith("Exhausted: 100 % used"), states["b"][2])
        self.assertIn("acc-inactive", states["a"][3])
        self.assertIn("acc-active", states["c"][3])

    def test_a_column_head_sorts_ascending_descending_then_back_to_the_default(self):
        (asc, asc_sort), (desc, desc_sort), (default, default_sort) = self.found["sorted"]
        self.assertEqual(asc, ["c" * 16, "b" * 16, "a" * 16, "d" * 16])
        self.assertEqual(desc, list(reversed(asc)))
        self.assertEqual(default, self.found["table"]["order"])
        self.assertEqual((asc_sort, desc_sort, default_sort), ("ascending", "descending", None))

    def test_enter_in_a_cell_saves_only_that_field_and_holds_the_redraw_while_editing(self):
        self.assertEqual(self.found["editing"], {"editing": True, "value": "Anthropic", "held": 1, "focused": True})
        url, payload = self.found["saved"]["post"]
        self.assertEqual((url, payload["id"]), ("/api/accounts", "d" * 16))
        self.assertEqual(payload["account"]["provider"], "Other")
        self.assertEqual({key: value for key, value in payload["account"].items() if key != "provider"}, {
            "email": "soon@example.org", "reset": payload["account"]["reset"], "resubscribe": "", "autorenew": True, "limit": 1000, "note": "seat",
        })
        self.assertEqual(set(payload["account"]), {"provider", "email", "reset", "resubscribe", "autorenew", "limit", "note"})
        self.assertEqual((self.found["saved"]["prevented"], self.found["saved"]["held"], self.found["saved"]["shown"]), (True, 0, "Other"))

    def test_a_change_saved_while_an_older_read_is_underway_is_read_again_and_shown(self):
        self.assertEqual(self.found["meanwhile"], "saved meanwhile")

    def test_esc_restores_the_old_value_without_a_save(self):
        self.assertEqual(self.found["escaped"], {"posts": 0, "shown": "seat", "held": 0})

    def test_an_invalid_or_refused_value_shows_its_error_at_the_cell(self):
        self.assertEqual(self.found["invalid"], {"error": "limit must be empty or a whole number of tokens", "flagged": True, "posts": 0})
        self.assertEqual(self.found["refused"], {"error": "email must be an address like name@example.org", "editing": True})

    def test_a_focusout_whose_focus_comes_back_into_the_cell_keeps_editing_without_a_save(self):
        self.assertEqual(self.found["moved"], {"posts": 0, "editing": True})

    def test_a_resubscribe_date_set_into_the_future_reactivates_the_account_and_moves_it_up(self):
        order = self.found["reactivated"]["order"]
        self.assertLess(order.index("a" * 16), order.index("b" * 16))
        states = {row[0][0]: row[1] for row in self.found["reactivated"]["states"]}
        self.assertEqual(states["a"], "active")

    def test_plus_adds_an_empty_row_in_place_that_is_stored_once_provider_and_email_are_set(self):
        self.assertEqual(self.found["draft"], {"first": True, "editing": True})
        added = self.found["added"]
        self.assertEqual(added["kept"], "Anthropic")
        url, payload = added["post"]
        self.assertEqual((url, payload["id"], payload["account"]["provider"], payload["account"]["email"]), ("/api/accounts", "", "Anthropic", "new@example.org"))
        self.assertIsNone(added["draft"])
        self.assertEqual(added["rows"], 5)

    def test_the_calendar_hides_inactive_accounts_and_marks_the_current_row(self):
        calendar = self.found["calendar"]
        ids = [row[0][0] for row in calendar["rows"]]
        self.assertEqual((ids[0], ids[-1], sorted(ids)), ("c", "b", ["b", "c", "d", "e"]))
        self.assertEqual([row[1] for row in calendar["rows"]], ["cal-row cal-current"] + ["cal-row"] * 3)
        self.assertEqual(calendar["views"], [["table", "false"], ["calendar", "true"]])
        self.assertEqual(self.found["viewSaved"], ["calendar"])
        self.assertEqual((calendar["spans"], calendar["badge"], calendar["head"]), ([["month", "true"], ["quarter", "false"], ["year", "false"]], 0, 0))
        self.assertIn("reset", calendar["marks"])
        self.assertEqual(calendar["today"], len(calendar["rows"]))

    def test_a_segment_of_the_calendar_is_tinted_only_with_a_known_share(self):
        calendar = self.found["calendar"]
        self.assertTrue(all(x and w for _, x, w, _, _ in calendar["segments"]), calendar["segments"])
        tints = {segment[4]: segment[3] for segment in calendar["segments"] if segment[0] == "current"}
        unknown = [name for name in tints if "used share unknown" in name]
        self.assertEqual([tints.pop(name) for name in unknown], [None])
        self.assertTrue(tints)
        self.assertEqual({str(tint).partition("(")[0] for tint in tints.values()}, {"oklch"})

    def test_a_segment_to_come_has_no_tint_and_every_segment_names_its_time_and_its_pace(self):
        segments = self.found["calendar"]["segments"]
        self.assertEqual({segment[3] for segment in segments if segment[0] == "future"}, {None})
        self.assertTrue(all(" – " in segment[4] and "pace" in segment[4] for segment in segments))

    def test_the_span_pick_in_the_funnel_is_kept_in_the_hub_settings_counts_one_and_widens_the_calendar(self):
        self.assertEqual(self.found["widgets"], ["resources-accounts"])
        self.assertEqual((self.found["year"]["spans"], self.found["year"]["badge"], self.found["year"]["head"]), ([["month", "false"], ["quarter", "false"], ["year", "true"]], 1, 0))
        self.assertGreater(len(self.found["year"]["segments"]), len(self.found["calendar"]["segments"]))

    def test_the_chip_and_the_meter_of_one_model_name_the_age_of_their_value(self):
        self.assertEqual([" by hand since 0" in text for text in self.found["chip"]], [True, True])
        self.assertEqual(self.found["models"][0], "Same3 %")
        self.assertRegex(self.found["models"][1], r"^Older4 %, read at \d+$")

    def test_no_element_gets_an_inline_style_attribute(self):
        self.assertFalse(self.found["style"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAccountsPageNegativeControl(unittest.TestCase):
    def mutated(self, name: str, before: str, after: str) -> dict:
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder)
            for path in TEMPLATES.glob("*.js"):
                (copy / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            text = (copy / name).read_text(encoding="utf-8")
            self.assertIn(before, text)
            (copy / name).write_text(text.replace(before, after, 1), encoding="utf-8")
            return run_probe(copy, "saved")

    def test_a_save_that_sends_only_the_changed_field_or_a_redraw_that_ignores_the_sort_is_caught(self):
        partial = self.mutated("page-account-cells.js", "account: AccountState.withField(latest, field, value)}", "account: {[field]: value}}")
        self.assertEqual(set(partial["saved"]["post"][1]["account"]), {"provider"})
        unsorted = self.mutated("page-accounts.js", "...(sort ? AccountState.sortRows(stored, ACCOUNT_SORTS[sort.key], sort.dir) : stored)", "...stored")
        self.assertEqual(unsorted["sorted"][0][0], unsorted["table"]["order"])


if __name__ == "__main__":
    unittest.main()
