from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PAGE_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const DataGrid = require(`${dir}/datagrid.js`);
const DataLinks = require(`${dir}/datalinks.js`);
class Text {
  constructor(data) {
    this.data = String(data);
  }
  get textContent() {
    return this.data;
  }
}
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, children: [], handlers: {}, hidden: false, value: "", dataset: {}, style: {}, classList: {add: () => null, remove: () => null}});
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
    if (key === "value") {
      this.value = String(value);
    }
    if (key === "hidden") {
      this.hidden = true;
    }
  }
  addEventListener(name, run) {
    (this.handlers[name] = this.handlers[name] || []).push(run);
  }
  append(...nodes) {
    this.children.push(...nodes.map((node) => (node instanceof El || node instanceof Text ? node : new Text(node))));
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }
  set textContent(text) {
    this.children = [new Text(text)];
  }
  get textContent() {
    return this.children.map((child) => child.textContent).join("");
  }
  every() {
    return [this, ...this.children.filter((child) => child instanceof El).flatMap((child) => child.every())];
  }
  querySelector(selector) {
    const [, key, value] = /^\[([a-z-]+)="([^"]*)"\]$/.exec(selector);
    return this.every().find((node) => node.attrs[key] === value) || null;
  }
  querySelectorAll() {
    return [];
  }
  scrollIntoView() {}
  focus() {}
  fire(name, value, key = "Enter") {
    if (value !== undefined) {
      this.value = value;
    }
    for (const run of this.handlers[name] || []) {
      run({target: this, key, preventDefault: () => null, stopPropagation: () => null});
    }
  }
}
const h = (tag, attrs, ...kids) => {
  const node = new El(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "on") {
      Object.entries(value).forEach(([name, run]) => node.addEventListener(name, run));
    } else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(key, value === true ? "" : value);
    }
  }
  node.append(...kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
  return node;
};
const [answers, hash] = [JSON.parse(process.argv[2]), process.argv[3]];
const asked = [];
const timers = [];
const bar = [];
const flips = new Set();
const sections = [];
const fronted = [];
const context = vm.createContext({
  DataGrid, DataLinks, h, Object, String, Number, Math, Set, JSON, encodeURIComponent, URLSearchParams, pagedRows: (key, rows) => ({shown: rows, pager: null}),
  icon: (glyph) => h("svg", {"data-icon": glyph}), revealed: (text) => String(text), revealedLines: (text) => String(text), when: (ts) => h("time", {"data-ts": ts}, "an hour ago"),
  boxHead: (label, cls, ...kids) => h("div", {class: cls, "aria-label": label}, ...kids),
  PageBar: {tools: (page, node) => {
    bar.push([page, node]);
    return null;
  }},
  Funnel: {PATH: "funnel.widgets", section: (widget, spec) => sections.push([widget, spec]), flipped: () => flips, button: (widgets, label) => h("details", {"data-funnel": widgets()[0], "aria-label": label})},
  ViewStore: {on: () => null},
  state: {inbox: [{kind: "decision", id: "d1"}, {kind: "review", id: "r1"}], queue_jobs: []},
  people: () => ({s1: {name: "Skills", now: "Skills", names: ["Skills"]}}), agentKey: (who) => (who === "Skills" ? "s1" : who),
  ringedFace: (key) => h("span", {"data-face": key}), AvatarBadge: {CHIP: 25}, openAgent: () => null, toFront: (key) => fronted.push(key), setWindow: () => null, go: () => null,
  stampOf: (ts) => new Date(ts * 1000), nowSeconds: () => 1700000100,
  document: {getElementById: () => null, querySelector: () => null}, keepFocus: (box, swap) => swap(),
  window: {setTimeout: (run) => timers.push(run), clearTimeout: () => null, setInterval: () => 0, clearInterval: () => null, addEventListener: () => null, location: {hash}},
  getJson: async (url) => {
    asked.push(url);
    return url in answers ? {ok: true, data: answers[url], text: ""} : {ok: false, data: null, text: `no ${url}`};
  },
});
vm.runInContext(`${fs.readFileSync(`${dir}/page-data.js`, "utf8")}\nthis.dataScreen = dataScreen;\nthis.dataView = dataView;\nthis.declared = {keys: DATA_KEYS, tables: DATA_TABLE_KEYS};`, context);
const settle = async () => {
  for (let round = 0; round < 10; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const tick = async () => {
  timers.splice(0).forEach((run) => run());
  await settle();
};"""
PAGE_PROBE = PAGE_HARNESS + r"""const MIN_OPEN = 80;
const BOX = 400;
const layout = (cols, width) => {
  const fixed = cols.filter((col) => col.style.width).map((col) => parseFloat(col.style.width));
  const open = cols.length - fixed.length;
  const share = open ? (width - fixed.reduce((sum, each) => sum + each, 0)) / open : 0;
  const widths = cols.map((col) => (col.style.width ? parseFloat(col.style.width) : share));
  return {widths, total: widths.reduce((sum, each) => sum + each, 0), fits: widths.reduce((sum, each) => sum + each, 0) <= width && widths.every((each, at) => cols[at].style.width || each >= MIN_OPEN)};
};
(async () => {
  const screen = context.dataScreen();
  await tick();
  const page = () => [screen, bar.at(-1)[1]];
  const text = () => page().map((node) => node.textContent).join("\n");
  const find = (key) => page().flatMap((node) => node.every()).filter((node) => key in node.attrs);
  const rows = () => find("data-row").map((row) => row.attrs["data-key"]);
  const links = () => find("data-target").map((node) => [node.tag, node.attrs["data-target"], node.attrs.href || null, node.textContent]);
  const cols = () => find("data-column").filter((node) => node.tag === "col");
  const opened = () => find("data-column").filter((node) => node.tag === "th" && node.attrs.class !== "data-fold").map((node) => node.attrs["data-column"]);
  const drawer = () => find("class").find((node) => node.attrs.class === "data-drawer");
  const fields = () => find("data-drawer-field").map((node) => [node.attrs["data-drawer-field"], node.textContent]);
  const pres = () => find("aria-label").filter((node) => node.tag === "pre").map((node) => node.attrs["aria-label"]);
  const out = {
    bar: bar.at(-1)[0], label: screen.attrs["aria-label"], switches: sections.map(([widget, spec]) => [widget, spec.items().map((item) => [item.id, item.switch, item.fallback])]),
    stores: find("data-store").map((node) => [node.attrs["data-store"], node.attrs["aria-current"], node.children.at(2).textContent]),
    head: find("scope").map((node) => node.textContent),
    rows: rows(), links: links(), nulls: [text().includes("null")], count: find("aria-live")[0].textContent,
  };
  if (hash) {
    out.drawer = [drawer().hidden, drawer().attrs["aria-label"], fields().map(([name]) => name)];
    out.expanded = find("aria-expanded").filter((node) => node.attrs["aria-expanded"] === "true" && "data-key" in node.attrs).map((node) => node.attrs["data-key"]);
    out.asked = asked;
    const landed = () => find("data-row").filter((row) => row.attrs.class.split(" ").includes("data-landed")).map((row) => row.attrs["data-key"]);
    sections[0][1].onChange();
    out.landed = [landed()];
    find("data-row")[0].fire("click");
    out.landed.push(landed());
    console.log(JSON.stringify(out));
    return;
  }
  out.grid = {
    open: opened(), folded: find("class").filter((node) => node.attrs.class === "data-fold").map((node) => [node.attrs["data-column"], node.children[0].tag, node.children[0].attrs["aria-expanded"], node.textContent]),
    cells: find("data-row")[0].children.map((cell) => [cell.attrs.class, cell.children.length > 0]), filterRows: find("scope").filter((node) => node.children.some((child) => child.tag === "input")).length,
    layout: layout(cols(), BOX), drawer: drawer().hidden,
  };
  out.times = find("data-ts").filter((node) => node.tag === "button").map((node) => node.textContent);
  const header = (column) => find("data-column").find((node) => node.tag === "th" && node.attrs["data-column"] === column).children[0];
  header("note").fire("click");
  out.widened = [opened(), header("note").attrs["aria-expanded"], layout(cols(), BOX).fits];
  header("note").fire("click");
  out.refolded = [opened(), header("note").attrs["aria-expanded"]];
  ["seq", "actor", "note"].forEach((column) => header(column).fire("click"));
  out.allOpen = [opened(), layout(cols(), BOX)];
  ["seq", "actor", "note"].forEach((column) => header(column).fire("click"));
  find("data-row")[1].fire("click");
  out.drawerOpen = [drawer().hidden, drawer().attrs["aria-label"], fields(), pres(), find("data-row").map((row) => row.attrs["aria-expanded"])];
  const json = find("aria-label").filter((node) => node.tag === "pre").map((node) => JSON.parse(node.textContent));
  find("data-row")[1].fire("click");
  out.drawerClosed = [drawer().hidden, fields(), pres()];
  find("data-row")[0].fire("keydown");
  out.json = [json, find("aria-label").filter((node) => node.tag === "pre").map((node) => JSON.parse(node.textContent))];
  out.drawerLinks = links().filter((link) => link[1] === "agent");
  out.nulls.push(text().includes("null"));
  find("data-target").find((node) => node.attrs["data-target"] === "decision").fire("click");
  out.fronted = fronted;
  find("class").find((node) => node.attrs["aria-label"] === "Close the row").fire("click");
  out.closedByButton = drawer().hidden;
  flips.add("raw-time");
  flips.add("item-chips");
  sections[0][1].onChange();
  out.rawTimes = find("data-ts").filter((node) => node.tag === "button").length;
  out.chips = find("data-field").map((node) => [node.attrs["data-field"], node.textContent]);
  flips.clear();
  sections[0][1].onChange();
  const search = find("aria-label").find((node) => node.attrs["aria-label"] === "Search the rows");
  search.fire("input", "beta");
  await tick();
  out.searched = rows();
  search.fire("input", "");
  await tick();
  find("aria-label").find((node) => node.attrs["aria-label"] === "Filter kind").fire("input", "ALP");
  await tick();
  out.filtered = rows();
  out.filteredCount = find("aria-live")[0].textContent;
  find("data-store").find((node) => node.attrs["data-store"] === "gates").fire("click");
  await settle();
  out.missing = find("class").filter((node) => node.attrs.class.includes("data-note")).map((node) => [node.hidden, node.textContent]);
  out.nulls.push(text().includes("null"));
  out.asked = asked;
  console.log(JSON.stringify(out));
})().catch((error) => console.log(JSON.stringify({crash: String(error.stack)})));
"""
COLUMNS = ["seq", "ts", "kind", "actor", "item", "note"]
ROWS = [
    [3, 1700000040, "beta", "Skills", "decision:d1", None],
    [2, 1699990000, "alpha", "operator", "decision:gone", '{"k": [1, 2]}'],
    [1, 1699980000, "gamma", "hub", '{"id": "r1", "kind": "review", "verb": "approve", "status": "done"}', None],
]


def page_of(rows: list[list], keys: list[str], count: int = 3) -> dict:
    return {"columns": COLUMNS, "count": count, "matched": len(rows), "offset": 0, "keys": keys, "rows": rows, "found": None}


ANSWERS = {
    "/api/data": {"stores": [
        {"name": "audit", "file": "audit.db", "rows": 3, "changed": 1700000000.0},
        {"name": "gates", "file": "gates.db", "rows": 0, "changed": None, "created_by": "kvb-check-gate gates.py"},
    ]},
    "/api/data?db=audit": {"db": "audit", "tables": {"audit": page_of(ROWS, ["3", "2", "1"])}},
    "/api/data?db=audit&table=audit&q=beta": {"db": "audit", "table": "audit", **page_of(ROWS[:1], ["3"])},
    "/api/data?db=audit&table=audit": {"db": "audit", "table": "audit", **page_of(ROWS, ["3", "2", "1"])},
    "/api/data?db=audit&table=audit&f.kind=ALP": {"db": "audit", "table": "audit", **page_of(ROWS[1:2], ["2"])},
    "/api/data?db=gates": {"db": "gates", "tables": {}},
}
LINKED = {
    "/api/data": ANSWERS["/api/data"],
    "/api/data?db=audit": ANSWERS["/api/data?db=audit"],
    "/api/data?db=audit&table=audit&key=2": {"db": "audit", "table": "audit", **page_of(ROWS, ["3", "2", "1"]), "found": 1},
}


def probe(answers: dict, hash_: str, script: str = PAGE_PROBE) -> dict:
    done = subprocess.run(["node", "-e", script, str(TEMPLATES), json.dumps(answers), hash_], capture_output=True, text=True, timeout=60, check=True)
    data = json.loads(done.stdout)
    if "crash" in data:
        raise AssertionError(data["crash"])
    return data


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDataPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe(ANSWERS, "")
        cls.linked = probe(LINKED, "#data/audit/audit/2")

    def test_the_tab_lists_each_store_with_rows_and_change_or_its_creator_and_opens_the_first_present_one(self):
        self.assertEqual((self.data["bar"], self.data["label"]), ("data", "Data"))
        self.assertEqual(self.data["stores"], [["audit", "true", "3 rows · an hour ago"], ["gates", "false", "missing: kvb-check-gate gates.py creates it"]])
        self.assertEqual(self.data["asked"][:2], ["/api/data", "/api/data?db=audit"])
        self.assertEqual(self.data["head"], COLUMNS)
        self.assertEqual(self.data["count"], "3 of 3 rows")

    def test_the_grid_shows_three_key_columns_and_folds_every_other_one_to_a_label(self):
        grid = self.data["grid"]
        self.assertEqual(grid["open"], ["ts", "kind", "item"])
        self.assertEqual(grid["folded"], [["seq", "button", "false", "seq"], ["actor", "button", "false", "actor"], ["note", "button", "false", "note"]])
        self.assertEqual(grid["cells"], [["data-cell data-folded", False], ["data-cell", True], ["data-cell", True], ["data-cell data-folded", False], ["data-cell", True], ["data-cell data-folded", False]])
        self.assertEqual(grid["filterRows"], 0)
        self.assertTrue(grid["drawer"])

    def test_the_key_time_column_shows_readable_local_time_by_default(self):
        self.assertEqual(self.data["times"][0], "1 min ago")
        self.assertEqual(len(self.data["times"]), 3)
        for shown in self.data["times"][1:]:
            self.assertRegex(shown, r"^(\d{4}-\d{2}-\d{2} )?\d{2}:\d{2}:\d{2}$")

    def test_no_column_runs_past_the_container_by_default(self):
        layout = self.data["grid"]["layout"]
        self.assertTrue(layout["fits"], layout)
        self.assertLessEqual(layout["total"], 400)
        self.assertEqual([width for width in layout["widths"] if width == 24], [24, 24, 24])

    def test_a_click_on_a_folded_label_widens_its_column_and_a_second_click_folds_it(self):
        self.assertEqual(self.data["widened"], [["ts", "kind", "item", "note"], "true", True])
        self.assertEqual(self.data["refolded"], [["ts", "kind", "item"], "false"])

    def test_negative_control_the_width_check_fails_once_every_column_is_open_in_the_same_box(self):
        names, layout = self.data["allOpen"]
        self.assertEqual(names, ["seq", "ts", "kind", "actor", "item", "note"])
        self.assertFalse(layout["fits"], layout)

    def test_a_row_click_opens_a_drawer_with_every_field_and_a_second_click_closes_it(self):
        hidden, label, fields, pres, expanded = self.data["drawerOpen"]
        self.assertEqual((hidden, label), (False, "Row 2"))
        self.assertEqual([name for name, _ in fields], COLUMNS)
        shown = dict(fields)
        self.assertEqual((shown["seq"], shown["kind"], shown["actor"]), ("2", "alpha", "operator"))
        self.assertNotEqual(shown["ts"], "1699990000")
        self.assertEqual(json.loads(shown["note"]), {"k": [1, 2]})
        self.assertEqual(pres, ["Row 2 as JSON"])
        self.assertEqual(expanded, ["false", "true", "false"])
        self.assertEqual(self.data["drawerClosed"], [True, [], []])
        self.assertTrue(self.data["closedByButton"])

    def test_the_drawer_json_keeps_absent_values_out_and_another_row_replaces_the_open_one(self):
        clicked, other = self.data["json"]
        self.assertEqual(clicked, [{"seq": 2, "ts": 1699990000, "kind": "alpha", "actor": "operator", "item": "decision:gone", "note": {"k": [1, 2]}}])
        self.assertEqual([row["seq"] for row in other], [3])

    def test_search_and_a_column_filter_run_on_the_server(self):
        self.assertEqual(self.data["rows"], ["3", "2", "1"])
        self.assertEqual(self.data["searched"], ["3"])
        self.assertEqual(self.data["filtered"], ["2"])
        self.assertEqual(self.data["filteredCount"], "1 of 3 rows (1 match)")
        self.assertIn("/api/data?db=audit&table=audit&q=beta", self.data["asked"])
        self.assertIn("/api/data?db=audit&table=audit&f.kind=ALP", self.data["asked"])

    def test_ids_link_to_their_view_a_gone_one_stays_plain_and_an_agent_actor_links_with_its_face(self):
        links = self.data["links"]
        self.assertIn(["a", "decision", "#tasks/match", "decision:d1"], links)
        self.assertIn(["span", "decision", None, "decision:gone"], links)
        self.assertIn(["a", "card", "#tasks/match", "r1"], links)
        self.assertEqual([link for link in links if link[1] == "agent"], [])
        self.assertEqual(self.data["drawerLinks"], [["a", "agent", "#agents", "Skills"]])
        self.assertEqual([link for link in links if link[3] in ("operator", "hub")], [])
        self.assertEqual(self.data["fronted"], ["decision:d1"])

    def test_both_view_switches_are_off_by_default_raw_time_shows_epoch_and_chips_the_short_form(self):
        self.assertEqual(self.data["switches"], [["data", [["raw-time", True, False], ["item-chips", True, False]]]])
        self.assertEqual(self.data["rawTimes"], 0)
        self.assertEqual(self.data["chips"], [["id", "r1"], ["status", "done"]])

    def test_a_missing_store_says_which_tool_creates_it(self):
        self.assertEqual(self.data["missing"], [[False, "gates does not exist yet: kvb-check-gate gates.py creates it."]])

    def test_no_state_of_the_page_shows_the_text_null(self):
        self.assertEqual(self.data["nulls"], [False, False, False])

    def test_a_deep_link_opens_the_store_reaches_the_row_and_opens_it_in_the_drawer(self):
        self.assertEqual(self.linked["asked"], ["/api/data", "/api/data?db=audit", "/api/data?db=audit&table=audit&key=2"])
        self.assertEqual(self.linked["drawer"], [False, "Row 2", COLUMNS])
        self.assertEqual(self.linked["expanded"], ["2"])

    def test_a_deep_linked_row_keeps_its_mark_when_the_rows_are_drawn_again_until_another_one_is_opened(self):
        self.assertEqual(self.linked["landed"], [["2"], []])


if __name__ == "__main__":
    unittest.main()
