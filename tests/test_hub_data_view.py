from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
import unittest

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import datapages

TEMPLATES = HUB / "templates"
STORES = ["audit", "gates", "review", "security-accepted", "aware", "flows", "people", "jobs", "register"]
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


def digest(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def probe(answers: dict, hash_: str, script: str = PAGE_PROBE) -> dict:
    done = subprocess.run(["node", "-e", script, str(TEMPLATES), json.dumps(answers), hash_], capture_output=True, text=True, timeout=60, check=True)
    data = json.loads(done.stdout)
    if "crash" in data:
        raise AssertionError(data["crash"])
    return data


class TestDataStores(HubCase):
    def fixtures(self) -> None:
        self.council.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.council / "review.sqlite3") as db:
            db.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, verdict TEXT, note TEXT)")
            db.executemany("INSERT INTO records (verdict, note) VALUES (?, ?)", [("pass", "first"), ("fail", None), ("pass", "third")])
        lines = [json.dumps({"finding": "B101", "by": "Skills"}), json.dumps({"finding": "B602"}), "[1, 2]"]
        (self.council / "security-accepted.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (self.council / "rasci.json").write_text(json.dumps({"t1": {"status": "open"}, "t2": {"status": "done"}, "broken": "not a row"}), encoding="utf-8")
        self.httpd.hub.jobs.add({"command": "true", "status": "queued"})

    def listed(self) -> dict:
        status, _, body = self.get("/api/data")
        self.assertEqual(status, 200, body)
        return {store["name"]: store for store in json.loads(body)["stores"]}

    def opened(self, name: str) -> dict:
        status, _, body = self.get(f"/api/data?db={name}")
        self.assertEqual(status, 200, body)
        return json.loads(body)["tables"]

    def paged(self, query: str) -> dict:
        status, _, body = self.get(f"/api/data?db=audit&table=audit&{query}")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def count(self, file, table: str) -> int:
        with sqlite3.connect(file) as db:
            return db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]

    def test_every_store_is_listed_in_order_and_a_missing_one_names_its_creator(self):
        self.fixtures()
        stores = self.listed()
        self.assertEqual(list(stores), STORES)
        missing = {name: store["created_by"] for name, store in stores.items() if "created_by" in store}
        self.assertEqual(missing, {"gates": "kvb-check-gate gates.py", "aware": "kvb-git-merge-fix aware.py"})
        for name in missing:
            with self.subTest(store=name):
                self.assertEqual((stores[name]["rows"], stores[name]["changed"]), (0, None))
        for name in set(STORES) - set(missing):
            with self.subTest(store=name):
                self.assertIsInstance(stores[name]["changed"], float)

    def test_row_counts_match_the_fixture(self):
        self.fixtures()
        hub = self.httpd.hub
        stores = self.listed()
        expected = {
            "review": 3, "security-accepted": 2, "register": 2, "jobs": 1,
            "audit": self.count(hub.audit.file, "audit"), "flows": datapages.sqlite_rows(hub.flows.file), "people": datapages.sqlite_rows(hub.humans.file), "gates": 0, "aware": 0,
        }
        self.assertEqual({name: store["rows"] for name, store in stores.items()}, expected)

    def test_a_store_opens_newest_first_with_its_count_keys_and_keeps_an_absent_value_absent(self):
        self.fixtures()
        records = self.opened("review")["records"]
        self.assertEqual((records["columns"], records["count"], records["matched"]), (["id", "verdict", "note"], 3, 3))
        self.assertEqual(records["rows"], [[3, "pass", "third"], [2, "fail", None], [1, "pass", "first"]])
        self.assertEqual(records["keys"], ["3", "2", "1"])
        accepted = self.opened("security-accepted")["rows"]
        self.assertEqual((accepted["columns"], accepted["count"]), (["by", "finding"], 2))
        self.assertEqual((accepted["rows"], accepted["keys"]), ([[None, "B602"], ["Skills", "B101"]], ["2", "1"]))
        register = self.opened("register")["rows"]
        self.assertEqual((register["rows"], register["keys"]), ([["t2", "done"], ["t1", "open"]], ["t2", "t1"]))
        self.assertEqual(self.opened("gates"), {})

    def test_the_review_store_without_rowid_loads_its_rows(self):
        self.council.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.council / "review.sqlite3") as db:
            db.execute("CREATE TABLE records (section TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, level TEXT, at REAL NOT NULL, PRIMARY KEY (section, key)) WITHOUT ROWID")
            db.executemany("INSERT INTO records VALUES (?, ?, ?, ?, ?)", [("stamp", "a", "1", None, 1.0), ("stamp", "b", "2", "high", 2.0), ("verdict", "a", "3", None, 3.0)])
        store = self.listed()["review"]
        self.assertNotIn("problem", store)
        self.assertEqual(store["rows"], 3)
        records = self.opened("review")["records"]
        self.assertEqual(records["keys"], ['["verdict","a"]', '["stamp","b"]', '["stamp","a"]'])
        self.assertEqual(records["rows"][0], ["verdict", "a", "3", None, 3.0])

    def test_a_store_the_tab_cannot_read_says_why_in_its_row(self):
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / "aware.sqlite3").write_bytes(b"not a database at all" * 64)
        store = self.listed()["aware"]
        self.assertNotIn("created_by", store)
        self.assertIn("not a database", store["problem"])
        self.assertEqual(self.get("/api/data?db=aware")[0], 400)

    def test_pages_differ_and_a_filter_finds_a_row_past_the_first_two_pages(self):
        audit = self.httpd.hub.audit
        audit.append("decision.created", "Skills", "decision:feedfacefeedface", {"question": "old"})
        audit.extend("bulk", "Skills", [(f"item:{number}", {"n": number}) for number in range(450)])
        total = self.count(audit.file, "audit")
        first, second = self.paged(""), self.paged("offset=200")
        self.assertEqual((first["count"], len(first["rows"]), len(second["rows"]), second["offset"]), (total, 200, 200, 200))
        self.assertFalse(set(first["keys"]) & set(second["keys"]))
        self.assertGreater(int(first["keys"][-1]), int(second["keys"][0]))
        found = self.paged("f.kind=decision.created")
        self.assertEqual([row[found["columns"].index("item")] for row in found["rows"]], ["decision:feedfacefeedface"])
        self.assertEqual(found["matched"], 1)
        searched = self.paged("q=FEEDFACE")
        self.assertEqual(searched["keys"], found["keys"])
        old = found["keys"][0]
        reached = self.paged(f"key={old}")
        self.assertEqual(reached["keys"][reached["found"]], old)
        self.assertEqual((reached["offset"], len(reached["rows"]) % 200 == 0 or len(reached["rows"]) == total), (0, True))

    def test_negative_control_a_key_no_row_holds_reaches_nothing_and_bad_queries_are_refused(self):
        self.httpd.hub.audit.append("decision.created", "Skills", "decision:feedfacefeedface", {"question": "old"})
        self.assertIsNone(self.paged("key=999999")["found"])
        for query in ("offset=-1", "f.nosuchcolumn=x", f"q={'x' * 201}"):
            with self.subTest(query=query):
                self.assertEqual(self.get(f"/api/data?db=audit&table=audit&{query}")[0], 400)
        self.assertEqual(self.get("/api/data?db=audit&table=nosuchtable")[0], 400)

    def test_an_unknown_store_is_refused(self):
        self.assertEqual(self.get("/api/data?db=../secrets")[0], 400)
        self.assertEqual(self.get("/api/data?db=review.sqlite3")[0], 400)

    def test_reading_never_writes_a_store_nor_creates_a_missing_one(self):
        self.fixtures()
        hub = self.httpd.hub
        files = [file for file, _ in hub.stores().values() if file.is_file()]
        before = {file: (digest(file), file.stat().st_mtime_ns) for file in files}
        self.listed()
        for name in STORES:
            self.get(f"/api/data?db={name}")
        self.paged("q=x&offset=200")
        self.assertEqual({file: (digest(file), file.stat().st_mtime_ns) for file in files}, before)
        self.assertFalse((self.kept / "gates.db").exists())
        self.assertFalse((self.council / "aware.sqlite3").exists())


class TestDataPaging(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE audit (seq INTEGER PRIMARY KEY, kind TEXT, note TEXT)")
        self.db.executemany("INSERT INTO audit (kind, note) VALUES (?, ?)", [("decision.created" if number == 3 else "bulk", None if number % 2 else f"n{number}") for number in range(1, 501)])

    def page(self, **wanted) -> dict:
        return datapages.sqlite_page(self.db, "audit", datapages.Wanted(**wanted), 2000)

    def test_offset_pages_newest_first_and_filters_run_over_every_row(self):
        first, third = self.page(), self.page(offset=400)
        self.assertEqual((first["keys"][0], first["keys"][-1], len(first["rows"])), ("500", "301", 200))
        self.assertEqual((third["keys"][0], third["keys"][-1], len(third["rows"])), ("100", "1", 100))
        filtered = self.page(filters={"kind": "DECISION"})
        self.assertEqual((filtered["keys"], filtered["matched"], filtered["count"]), (["3"], 1, 500))
        self.assertEqual(self.page(q="n498")["keys"], ["498"])

    def test_negative_control_an_absent_value_matches_no_search(self):
        self.assertEqual(self.page(q="none")["keys"], [])
        self.assertEqual(self.page(filters={"note": "n"})["matched"], 250)

    def test_a_key_reaches_every_page_through_its_own(self):
        reached = self.page(key="150")
        self.assertEqual((reached["offset"], len(reached["rows"]), reached["found"]), (0, 400, 350))
        self.assertIsNone(self.page(key="9999")["found"])

    def test_json_records_page_by_their_id_key_or_line(self):
        records = [{"id": "a", "status": "open"}, {"key": "b", "status": "done"}, {"status": "open"}]
        found = datapages.json_page(records, datapages.Wanted(filters={"status": "OPEN"}), 2000)
        self.assertEqual((found["columns"], found["keys"], found["matched"], found["count"]), (["id", "key", "status"], ["3", "a"], 2, 3))
        with self.assertRaises(datapages.ToolError):
            datapages.json_page(records, datapages.Wanted(filters={"nope": "x"}), 2000)

    def test_the_query_parses_offset_search_key_and_column_filters(self):
        parsed = datapages.wanted({"offset": ["200"], "q": [" x "], "key": ["4680"], "f.kind": ["decision.created"], "f.item": ["  "]})
        self.assertEqual(parsed, datapages.Wanted(200, "x", {"kind": "decision.created"}, "4680"))
        for query in ({"offset": ["-1"]}, {"offset": ["x"]}, {"key": ["k" * 201]}):
            with self.subTest(query=query), self.assertRaises(datapages.ToolError):
                datapages.wanted(query)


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


if __name__ == "__main__":
    unittest.main()
