from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
NOW = 1_800_000_000
PLAN = {
    "items": [
        {"id": "a" * 16, "area": "cache", "name": "uv", "risk": "low", "owner": "kvb-cleanup", "breaks": "the uv cache", "size_bytes": 2048, "signed": False, "fingerprint": "a" * 64, "operator": False, "earliest": None},
        {"id": "b" * 16, "area": "pkgmgr", "name": "worktree:/r/.worktrees/done", "risk": "medium", "owner": "kvb-pkgmgr-gc", "breaks": "merged and clean", "size_bytes": 1024, "signed": True, "fingerprint": "b" * 64, "operator": False, "earliest": None},
        {"id": "c" * 16, "area": "sudo", "name": "journal", "risk": "medium", "owner": "kvb-cleanup", "breaks": "old journal", "size_bytes": None, "signed": True, "fingerprint": "c" * 64, "operator": True, "earliest": None},
        {"id": "d" * 16, "risk": "high"},
        {"provider": "caches", "kind": "cache", "name": "npm", "risk": "low", "size_bytes": 512, "owner": "Skills", "breaks": "downloads again", "sudo": False, "reason": "unused for 30 days"},
    ],
    "warnings": [], "missing": False, "planning": False, "requested": NOW - 600, "pending": [],
}
PROBE = """
const fs = require("fs");
const vm = require("vm");
const [file, plan, now] = [process.argv[1], JSON.parse(process.argv[2]), Number(process.argv[3])];
class El {
  constructor(tag, attrs, kids) {
    Object.assign(this, {tag, attrs, kids, on: {}, isConnected: true, disabled: false, hidden: false, checked: Boolean(attrs.checked), dataset: {}, props: {}, textContent: ""});
    this.style = {setProperty: (name, value) => { this.props[name] = value; }};
  }
  get cls() { return String(this.attrs.class || "").split(/\\s+/); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  text() { return this.kids.length ? this.kids.map((kid) => (kid instanceof El ? kid.text() : String(kid))).join("") : this.textContent; }
  find(cls) { return this.all().filter((node) => node.cls.includes(cls)); }
  addEventListener(name, run) { this.on[name] = run; }
  setAttribute(key, value) { this.attrs[key] = value; }
  replaceChildren(...kids) { this.kids = kids.map((kid) => (kid instanceof El ? kid : String(kid))); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const posts = [];
const reads = [];
const timers = [];
const answers = [];
let sheet = null;
const answer = () => new Promise((resolve) => answers.push(resolve));
const context = vm.createContext({
  h, icon: () => h("svg", {}), named: (label, hint) => ({title: hint || label, "aria-label": label}), pill: (words) => h("span", {class: "pill"}, words),
  btn: (label) => h("button", {}, label), dash: (value) => (value === "" || value === "-" || value === null || value === undefined ? "–" : value),
  bytesText: (value) => `${value} B`, nowSeconds: () => now, document: {getElementById: () => null}, when: (ts) => h("time", {"data-ts": ts}, `${now - ts} s ago`),
  sendJson: (path, body) => { posts.push(path); return answer(); }, getJson: (path) => { reads.push(path); return answer(); },
  openSheet: (title, body) => { sheet = h("div", {class: "sheet"}, body); }, closeSheet: () => null, onSheetLeave: () => null,
  toast: () => null, fail: () => [], proofFor: async () => null, followJob: () => null, showJob: () => ({}),
  window: {setTimeout: (run, ms) => { timers.push(ms); return timers.length; }, clearTimeout: () => null, setInterval: () => null},
});
vm.runInContext(`${fs.readFileSync(file, "utf8")}
globalThis.probe = {openMaster, fetchMaster, master, masterAdapt, masterGroups, masterToggle, masterShare};`, context);
const {probe} = context;
const flush = () => new Promise((resolve) => setImmediate(resolve));
const list = () => probe.master.dom.list;
const rows = () => list().find("master-item").map((row) => ({
  id: row.attrs["data-id"], risk: row.attrs["data-risk"],
  cells: row.kids.map((cell) => cell.cls[0]),
  tick: row.all().some((node) => node.tag === "input" && node.attrs.type === "checkbox"),
  icons: row.find("master-risk-icon").map((node) => [node.attrs["data-risk"], node.attrs.role, node.attrs["aria-label"], node.attrs.title]),
  dots: row.find("master-dot").length,
  sudo: row.find("master-sudo").map((node) => [node.attrs.role, node.attrs["aria-label"], node.attrs.title]),
  name: row.find("master-name")[0].text(), state: row.find("master-state")[0].text(), size: row.find("master-size")[0].text(),
}));
const planners = () => list().find("master-planner").map((node) => [node.attrs["data-owner"], node.attrs["aria-label"], node.find("wait-spin").length]);
const status = () => list().find("master-planning").map((node) => [node.attrs.role, node.attrs["aria-label"]]);
const heads = () => list().find("master-riskhead").map((node) => ({risk: node.attrs["data-risk"], label: node.attrs["aria-label"], title: node.attrs.title, pressed: node.attrs["aria-pressed"], disabled: Boolean(node.attrs.disabled)}));
const head = (risk) => list().find("master-riskhead").find((node) => node.attrs["data-risk"] === risk);
const groups = () => Object.fromEntries(list().find("master-owner").map((group) => [group.attrs["data-owner"], {
  open: group.dataset.open, expanded: group.find("master-owner-toggle")[0].attrs["aria-expanded"],
  hidden: group.find("master-item").map((row) => Boolean(row.hidden)), icons: group.find("master-owner-toggle")[0].kids.filter((kid) => kid.tag === "svg").length,
}]));
const toggle = (owner) => list().find("master-owner").find((group) => group.attrs["data-owner"] === owner).find("master-owner-toggle")[0];
const box = (id) => list().find("master-item").find((row) => row.attrs["data-id"] === id).all().find((node) => node.tag === "input");
const footer = () => ({share: probe.master.dom.fill.props["--master-share"], number: probe.master.dom.total.textContent, now: probe.master.dom.bar.attrs["aria-valuenow"],
  ticks: [...probe.master.ticks].sort(), pressed: Object.fromEntries(heads().map((found) => [found.risk, found.pressed]))});
const state = () => ({footer: footer(), groups: groups()});
(async () => {
  probe.openMaster();
  const opened = {posts: [...posts], reads: [...reads]};
  answers.shift()({ok: true, status: 200, text: "", data: {items: [], warnings: [], missing: true, planning: false, requested: null, pending: []}});
  await flush();
  sheet.all().find((node) => node.attrs["aria-label"] === "Plan").on.click();
  const before = {opened, posts: [...posts], text: list().text(), spin: list().find("wait-spin").length, planners: planners(), status: status(),
    alert: list().all().filter((node) => node.attrs.role === "alert").length, ages: list().find("master-age").length};
  answers.shift()({ok: true, status: 202, text: "", data: {items: [], warnings: [], missing: true, planning: true, requested: now - 125, pending: ["pkgmgr"]}});
  await flush();
  const waiting = {text: list().text(), spin: list().find("wait-spin").length, planners: planners(), timers: [...timers]};
  probe.openMaster();
  answers.shift()({ok: true, status: 202, text: "", data: plan});
  await flush();
  const links = sheet.find("master-links")[0];
  const actions = sheet.find("master-actions")[0];
  const shown = {
    text: list().text(), sheet: sheet.text(), spin: list().find("wait-spin").length,
    owners: list().find("master-owner").map((group) => [group.attrs["data-owner"], group.find("master-owner-head")[0].text()]),
    rows: rows(), heads: heads(), state: state(),
    links: links.kids.map((kid) => ({tag: kid.tag, text: kid.text(), label: kid.attrs["aria-label"], title: kid.attrs.title, cls: kid.cls, icons: kid.kids.filter((icon) => icon.tag === "svg").length})),
    beside: actions.kids.map((kid) => kid.cls.find((name) => name.startsWith("master-")) || kid.text()),
    apply: probe.master.dom.apply.disabled,
  };
  const ids = (risk) => rows().filter((row) => row.risk === risk).map((row) => row.id);
  head("medium").on.click();
  const unticked = state();
  head("medium").on.click();
  const reticked = state();
  const one = box(ids("medium")[0]);
  one.checked = false;
  one.on.change();
  const mixed = state();
  head("medium").on.click();
  const completed = state();
  head("high").on.click();
  const high = state();
  toggle("").on.click();
  const folded = state();
  toggle("").on.click();
  const unfolded = state();
  for (const id of [...probe.master.ticks]) {
    const found = box(id);
    found.checked = false;
    found.on.change();
  }
  const untouched = probe.master.dom.apply.disabled;
  const highBox = box(ids("high")[0]);
  highBox.checked = true;
  highBox.on.change();
  const ticked = probe.master.dom.apply.disabled;
  probe.openMaster();
  answers.shift()({ok: false, status: 500, text: "boom", data: null});
  await flush();
  const failed = list().text();
  const control = new El("div", {}, []);
  control.replaceChildren(null, h("p", {}, "x"));
  const items = probe.masterAdapt(plan).items;
  const tick = (ticks, risk) => [...probe.masterToggle(items, new Set(ticks), risk)].sort();
  const rule = {
    allLow: tick(["a".repeat(16), "cache:npm", "b".repeat(16)], "low"), someLow: tick(["a".repeat(16)], "low"),
    noHigh: tick(["b".repeat(16)], "high"), allHigh: tick(["d".repeat(16)], "high"),
    emptyClass: [...probe.masterToggle(items.filter((item) => item.risk !== "high"), new Set(["a".repeat(16)]), "high")],
  };
  const share = [[0, 0], [1, 4], [2560, 3584], [5, 4], [-1, 4]].map(([part, whole]) => probe.masterShare(part, whole));
  const ages = () => list().find("master-age").map((node) => ({title: node.attrs["data-tip"], times: node.all().filter((kid) => kid.tag === "time").map((kid) => kid.attrs["data-ts"]), text: node.text()}));
  const stored = {...plan, generated_at: now - 10800, requested: null};
  const postsBefore = posts.length;
  probe.openMaster();
  answers.shift()({ok: true, status: 200, text: "", data: stored});
  await flush();
  const aged = {ages: ages(), posts: posts.slice(postsBefore)};
  sheet.all().find((node) => node.attrs["aria-label"] === "Plan").on.click();
  answers.shift()({ok: true, status: 202, text: "", data: {...stored, planning: true, requested: now}});
  await flush();
  const asked = {ages: ages(), posts: posts.slice(postsBefore)};
  probe.fetchMaster(false);
  answers.shift()({ok: true, status: 200, text: "", data: {...stored, generated_at: now - 5}});
  await flush();
  const fresh = {ages: ages(), posts: posts.slice(postsBefore)};
  answers.splice(0);
  probe.openMaster();
  sheet.all().find((node) => node.attrs["aria-label"] === "Plan").on.click();
  const [late, planned] = answers.splice(0);
  const unplanned = {items: [], warnings: [], generated_at: null, missing: true, requested: null, planning: false, pending: []};
  planned({ok: true, status: 202, text: "", data: {...unplanned, requested: now, planning: true}});
  await flush();
  late({ok: true, status: 200, text: "", data: unplanned});
  await flush();
  const overtaken = {planning: list().find("master-planning").length, empty: list().find("master-empty").length};
  probe.fetchMaster(false);
  answers.shift()({ok: true, status: 200, text: "", data: stored});
  await flush();
  const queueItem = {id: "q".repeat(16), area: "queue", name: "dead jobs", risk: "low", owner: "kvb-org-queue-cleanup", breaks: "queue jobs no living process holds", earliest: now + 900};
  const queue = {
    states: probe.masterAdapt({items: [queueItem, {...queueItem, earliest: null}]}).items.map((item) => item.state),
    missing: probe.masterAdapt({...stored, missing: true}).generated,
  };
  console.log(JSON.stringify({before, waiting, shown, unticked, reticked, mixed, completed, high, folded, unfolded, untouched, ticked, failed, control: control.text(), reads, rule, share, aged, asked, fresh, overtaken, queue,
    ids: {low: ids("low"), medium: ids("medium"), high: ids("high")},
    groups: probe.masterGroups(items).map((group) => group.owner)}));
})().catch((error) => { console.error(error.stack); process.exit(1); });
"""


def probe() -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "page-master.js"), json.dumps(PLAN), str(NOW)], capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "TZ": "UTC"})
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMasterSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = probe()

    def test_opening_only_reads_the_stored_plan_and_runs_no_skill(self):
        self.assertEqual(self.found["before"]["opened"], {"posts": [], "reads": ["/api/master"]})

    def test_the_plan_button_requests_a_plan_and_shows_the_host_spinning_instead_of_a_red_warning(self):
        before = self.found["before"]
        self.assertEqual(before["posts"], ["/api/master/plan"])
        self.assertEqual(before["status"], [["status", "Planning"]])
        self.assertEqual(before["planners"], [["", "The host plans", 1]])
        self.assertEqual((before["spin"], before["alert"]), (1, 0))
        self.assertNotIn("not planned", before["text"])

    def test_while_an_owner_plans_its_icon_carries_a_spinner_and_the_sheet_reads_again(self):
        waiting = self.found["waiting"]
        self.assertEqual(waiting["planners"], [["kvb-pkgmgr-gc", "kvb-pkgmgr-gc plans", 1]])
        self.assertEqual(waiting["spin"], 1)
        self.assertIn("2 min", waiting["text"])
        self.assertNotIn("Nothing to clean up", waiting["text"])
        self.assertEqual(waiting["timers"], [5000])

    def test_the_planning_line_reads_no_sentence(self):
        for key in ("before", "waiting"):
            with self.subTest(key=key):
                self.assertNotIn("planning", self.found[key]["text"].lower())
                self.assertNotIn("waiting for", self.found[key]["text"])

    def test_items_group_by_owner_with_icon_count_and_size(self):
        self.assertEqual(self.found["shown"]["owners"], [
            ["kvb-cleanup", "kvb-cleanup · 2 items · 2048 B"],
            ["kvb-pkgmgr-gc", "kvb-pkgmgr-gc · 1 item · 1024 B"],
            ["Skills", "Skills · 1 item · 512 B"],
            ["", "– · 1 item · –"],
        ])
        self.assertEqual(self.found["groups"], ["kvb-cleanup", "kvb-pkgmgr-gc", "Skills", ""])
        self.assertEqual({owner: group["icons"] for owner, group in self.found["shown"]["state"]["groups"].items()}, {"kvb-cleanup": 2, "kvb-pkgmgr-gc": 2, "Skills": 2, "": 2})

    def test_each_row_shows_tick_risk_icon_name_state_and_size(self):
        rows = {row["name"]: row for row in self.found["shown"]["rows"]}
        self.assertEqual({tuple(row["cells"]) for row in rows.values()}, {("master-tick", "master-risk", "master-name", "master-state", "master-size")})
        self.assertTrue(all(row["tick"] for row in rows.values()))
        self.assertEqual((rows["cache: uv"]["state"], rows["cache: uv"]["size"]), ("the uv cache", "2048 B"))
        self.assertIn("worktree:/r/.worktrees/done", rows)
        self.assertEqual((rows["cache: npm"]["state"], rows["cache: npm"]["risk"]), ("unused for 30 days", "low"))

    def test_every_risk_cell_is_a_named_image_and_no_dot_remains(self):
        labels = {"low": "Low risk", "medium": "Medium risk", "high": "High risk"}
        for row in self.found["shown"]["rows"]:
            with self.subTest(row=row["id"]):
                [(risk, role, label, title)] = row["icons"]
                self.assertEqual((risk, role, label), (row["risk"], "img", labels[row["risk"]]))
                self.assertTrue(title.startswith(f"{label} ("), title)
                self.assertEqual(row["dots"], 0)

    def test_a_sudo_item_shows_the_terminal_icon_and_its_state_starts_without_cli_only(self):
        rows = {row["name"]: row for row in self.found["shown"]["rows"]}
        self.assertEqual(rows["sudo: journal"]["sudo"], [["img", "runs in your terminal (sudo)", "runs in your terminal (sudo)"]])
        self.assertEqual(rows["sudo: journal"]["state"], "old journal")
        self.assertEqual([row["name"] for row in rows.values() if row["sudo"]], ["sudo: journal"])
        self.assertNotIn("CLI ONLY", self.found["shown"]["text"])

    def test_the_sheet_holds_no_legend_sentence_and_the_risk_head_names_each_class_and_its_preset(self):
        self.assertNotIn("start ticked", self.found["shown"]["sheet"])
        self.assertNotIn("Blue and orange", self.found["shown"]["sheet"])
        heads = {found["risk"]: found for found in self.found["shown"]["heads"]}
        self.assertEqual(list(heads), ["low", "medium", "high"])
        for risk, colour, preset in (("low", "blue", "starts ticked"), ("medium", "orange", "starts ticked"), ("high", "red", "starts unticked")):
            with self.subTest(risk=risk):
                self.assertIn(f"{risk.capitalize()} risk ({colour}), {preset}:", heads[risk]["title"])
                self.assertEqual(heads[risk]["label"], f"{risk.capitalize()} risk: tick or untick all")
                self.assertFalse(heads[risk]["disabled"])
        self.assertEqual(self.found["shown"]["state"]["footer"]["pressed"], {"low": "true", "medium": "true", "high": "false"})

    def test_the_head_toggle_unticks_a_wholly_ticked_class_and_ticks_it_otherwise_and_the_footer_follows(self):
        medium = self.found["ids"]["medium"]
        start, unticked, reticked = self.found["shown"]["state"]["footer"], self.found["unticked"]["footer"], self.found["reticked"]["footer"]
        self.assertTrue(set(medium) <= set(start["ticks"]))
        self.assertFalse(set(medium) & set(unticked["ticks"]))
        self.assertEqual(set(start["ticks"]) - set(medium), set(unticked["ticks"]))
        self.assertEqual((unticked["number"], unticked["share"], unticked["pressed"]["medium"]), ("2560 B", "71.4%", "false"))
        self.assertEqual((reticked["ticks"], reticked["number"], reticked["share"]), (start["ticks"], "3584 B", "100%"))
        self.assertEqual(self.found["mixed"]["footer"]["pressed"]["medium"], "mixed")
        self.assertEqual(self.found["completed"]["footer"]["ticks"], start["ticks"])
        self.assertEqual(self.found["high"]["footer"]["ticks"], sorted([*start["ticks"], *self.found["ids"]["high"]]))

    def test_the_tick_rule_per_class_leaves_the_other_classes_alone(self):
        rule = self.found["rule"]
        self.assertEqual(rule["allLow"], ["b" * 16])
        self.assertEqual(rule["someLow"], sorted(["a" * 16, "cache:npm"]))
        self.assertEqual(rule["noHigh"], sorted(["b" * 16, "d" * 16]))
        self.assertEqual(rule["allHigh"], [])
        self.assertEqual(rule["emptyClass"], ["a" * 16])

    def test_the_bar_is_the_ticked_size_over_the_total_size(self):
        self.assertEqual(self.found["share"], [0, 0.25, 2560 / 3584, 1, 0])
        self.assertEqual(self.found["shown"]["state"]["footer"]["now"], "100")
        self.assertEqual(self.found["unticked"]["footer"]["now"], "71")

    def test_owner_groups_open_while_they_hold_a_tick_and_collapse_and_expand_by_their_head(self):
        groups = self.found["shown"]["state"]["groups"]
        self.assertEqual({owner: (group["open"], group["expanded"]) for owner, group in groups.items()},
                         {"kvb-cleanup": ("true", "true"), "kvb-pkgmgr-gc": ("true", "true"), "Skills": ("true", "true"), "": ("false", "false")})
        self.assertEqual(groups[""]["hidden"], [True])
        self.assertEqual(self.found["unticked"]["groups"]["kvb-pkgmgr-gc"]["open"], "false")
        self.assertEqual(self.found["high"]["groups"][""]["open"], "true")
        self.assertEqual((self.found["folded"]["groups"][""]["expanded"], self.found["folded"]["groups"][""]["hidden"]), ("false", [True]))
        self.assertEqual((self.found["unfolded"]["groups"][""]["expanded"], self.found["unfolded"]["groups"][""]["hidden"]), ("true", [False]))
        self.assertEqual(self.found["folded"]["footer"]["ticks"], self.found["high"]["footer"]["ticks"])

    def test_an_item_with_missing_fields_renders_dashes_and_no_row_says_null(self):
        bare = next(row for row in self.found["shown"]["rows"] if row["id"] == "d" * 16)
        self.assertEqual((bare["name"], bare["state"], bare["size"], bare["risk"]), ("–", "–", "–", "high"))
        for key in ("before", "waiting", "shown"):
            with self.subTest(key=key):
                self.assertNotIn("null", self.found[key]["text"])
                self.assertNotIn("undefined", self.found[key]["text"])
        self.assertNotIn("null", self.found["failed"])
        self.assertIn("The plan did not load: 500 boom", self.found["failed"])

    def test_negative_control_the_fake_dom_turns_a_null_child_into_text_as_the_browser_does(self):
        self.assertEqual(self.found["control"], "nullx")

    def test_the_two_related_sheets_are_icon_buttons_beside_apply_named_by_tooltip_and_label(self):
        self.assertEqual([(link["tag"], link["text"], link["icons"], "icon-only" in link["cls"]) for link in self.found["shown"]["links"]], [("a", "", 1, True), ("a", "", 1, True)])
        self.assertEqual([link["label"] for link in self.found["shown"]["links"]], ["Branch delete sheet", "Queue cleanup schedule"])
        self.assertTrue(all(link["title"].startswith(link["label"]) for link in self.found["shown"]["links"]))
        beside = self.found["shown"]["beside"]
        self.assertEqual(beside[:2], ["master-bar", "master-total"])
        self.assertEqual(beside[-4:], ["master-links", "", "Cancel", "Apply"])

    def test_apply_is_disabled_while_nothing_is_ticked(self):
        self.assertFalse(self.found["shown"]["apply"])
        self.assertTrue(self.found["untouched"])
        self.assertFalse(self.found["ticked"])

    def test_opening_shows_the_stored_plans_age_and_runs_nothing(self):
        aged = self.found["aged"]
        self.assertEqual(aged["posts"], [])
        self.assertEqual([(age["times"], age["text"]) for age in aged["ages"]], [([NOW - 10800], "10800 s ago")])
        self.assertTrue(aged["ages"][0]["title"], aged)

    def test_without_a_stored_plan_the_sheet_shows_no_age(self):
        self.assertEqual((self.found["before"]["ages"], self.found["queue"]["missing"]), (0, None))

    def test_plan_keeps_the_old_age_while_the_host_plans_and_a_new_plan_resets_it(self):
        asked, fresh = self.found["asked"], self.found["fresh"]
        self.assertEqual((asked["posts"], [age["times"] for age in asked["ages"]]), (["/api/master/plan"], [[NOW - 10800]]))
        self.assertEqual((fresh["posts"], [age["times"] for age in fresh["ages"]]), (["/api/master/plan"], [[NOW - 5]]))

    def test_a_read_older_than_the_answer_to_the_plan_button_leaves_the_sheet_planning(self):
        self.assertEqual(self.found["overtaken"], {"planning": 1, "empty": 0})

    def test_a_queue_item_states_its_earliest_delete_time_and_an_item_without_one_does_not(self):
        timed, plain = self.found["queue"]["states"]
        self.assertRegex(timed, r"^from 0?8:15:00(\s?[AP]M)? · queue jobs no living process holds$")
        self.assertEqual(plain, "queue jobs no living process holds")


AGE_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
class Node {
  constructor(tag) { Object.assign(this, {tag, attrs: {}, children: []}); }
  setAttribute(key, value) { this.attrs[key] = value; }
  addEventListener() {}
  append(child) { this.children.push(child); }
}
const now = Number(process.argv[2]);
const context = vm.createContext({Node, document: {currentScript: null, createElement: (tag) => new Node(tag), createElementNS: (ns, tag) => new Node(tag)}, window: {matchMedia: () => ({matches: false})}});
vm.runInContext(`${["page-constants.js", "page-dom.js"].map((name) => fs.readFileSync(`${process.argv[1]}/${name}`, "utf8")).join("\n")}
Date.now = () => ${now} * 1000;
globalThis.probe = {when};`, context);
console.log(JSON.stringify(JSON.parse(process.argv[3]).map((age) => {
  const node = context.probe.when(now - age);
  return [node.tag, node.attrs["data-ts"], node.children.join("")];
})));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPlanAge(unittest.TestCase):
    def test_the_real_age_text_reads_just_now_minutes_and_hours_at_a_fixed_clock(self):
        done = subprocess.run(["node", "-e", AGE_PROBE, str(TEMPLATES), str(NOW), json.dumps([10, 300, 10800])], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        self.assertEqual(json.loads(done.stdout), [
            ["time", str(NOW - 10), "just now"],
            ["time", str(NOW - 300), "5 minutes ago"],
            ["time", str(NOW - 10800), "3 hours ago"],
        ])


if __name__ == "__main__":
    unittest.main()
