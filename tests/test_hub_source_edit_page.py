"""Exercise requirements 151 to 153 in the page: SourceEdit's field sets, the diff of one Save, the drop plan per source and column, the link plan, and the task popup, New and a drop of page-sources.js against a stubbed DOM; every item the page builds passes the host's own check."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB, runner

TEMPLATES = HUB / "templates"
NOW = 1_800_000_000
REPO = "infinito-nexus/core"
PROBE = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const E = require(`${input.dir}/sourceedit.js`);
const O = require(`${input.dir}/openproject.js`);
const out = {};
const pr = {task: "infinito-nexus/core#301", source: "github", kind: "pr", repo: "infinito-nexus/core", number: 301, title: "Pin", labels: ["dependencies"], state: "OPEN", draft: true, url: "u"};
const issue = {...pr, task: "infinito-nexus/core#400", kind: "issue", number: 400, draft: false};
const statuses = [{id: 1, name: "New", default: true, position: 1}, {id: 7, name: "In progress", position: 2}, {id: 11, name: "In review", position: 3}, {id: 12, name: "Closed", closed: true, position: 4}, {id: 13, name: "Rejected", closed: true, position: 5}];
const columns = O.mapping(statuses, {});
const wp = O.rowOf({id: 123, subject: "Loop", status: {id: 7, name: "In progress"}, project: {id: 1, name: "Hub"}, url: "https://op.example.org/work_packages/123", lock_version: 3, fields: {customField3: ["High"], status: ["In progress"]}}, columns);
const collector = {...wp, collector: true, own_column: "running", column: "draft", members: [{task: pr.task}]};
const agent = {task: "work/feature", source: "agent", kind: "task", title: "F"};
const schema = {customField3: {name: "Risk", type: "CustomOption", custom: true, values: ["High", "Low"]}, customField4: {name: "Points", type: "Integer", custom: true, values: []}, status: {name: "Status", custom: false, values: []}};
out.githubFields = E.fieldsOf(pr, schema).map((field) => [field.key, field.type]);
out.opFields = E.fieldsOf(wp, schema).map((field) => [field.key, field.type]);
const start = E.valuesOf(pr, {version: "2026-11-29T09:00:00Z", values: {body: "B", assignees: [], milestone: null}}, E.fieldsOf(pr, schema));
out.start = start;
out.waiting = E.valuesOf(pr, null, E.fieldsOf(pr, schema)).full;
const changes = E.diff(start.values, {...start.values, title: "Pin it", labels: ["dependencies", "ux"]});
out.save = E.editItem(pr, start.version, changes);
out.unchanged = E.diff(start.values, {...start.values});
out.opStart = E.valuesOf(wp, {version: "3", values: {description: "D"}}, E.fieldsOf(wp, schema)).values;
const context = {columns, statuses, words: {review: "Review", done: "Done", running: "Running", changes: "Changes requested"}, now: input.now, undo: 5};
out.drops = {
  prReview: E.dropPlan(pr, "review", context), prDraft: E.dropPlan({...pr, draft: false}, "draft", context), prDone: E.dropPlan(pr, "done", context), prChanges: E.dropPlan(pr, "changes", context),
  issueDone: E.dropPlan(issue, "done", {...context, undo: 0}), issueRunning: E.dropPlan(issue, "running", context),
  wpReview: E.dropPlan(wp, "review", context), wpDone: E.dropPlan(wp, "done", context), wpSame: E.dropPlan(wp, "running", context),
  collector: E.dropPlan(collector, "review", context), agent: E.dropPlan(agent, "review", context), unmapped: E.dropPlan(wp, "review", {...context, columns: {}}),
};
out.links = {
  prWp: E.linkPlan(pr, wp, false), wpPr: E.linkPlan(wp, pr, true), issuePr: E.linkPlan(issue, pr, false), agentPr: E.linkPlan(agent, pr, false), wpAgent: E.linkPlan(wp, agent, true),
  prPr: E.linkPlan(pr, {...pr, number: 302}, false), agentAgent: E.linkPlan(agent, {...agent, task: "work/other"}, false),
};
out.create = [E.createItem("github", {repo: "infinito-nexus/core"}, {title: "T", body: "", labels: []}), E.createItem("openproject", {project: 1}, {subject: "S", description: "D"})];
out.comment = E.commentItem(wp, "reply");
out.allow = [E.needsAllow(out.drops.issueDone.item), E.needsAllow(out.drops.prReview.item), E.needsAllow(out.links.wpPr.item), E.needsAllow(E.item("delete", "openproject", E.targetOf(wp), "", {}, null))];
out.conflict = [E.conflictOf('conflict: {"key": "k", "base": "1", "now": "2", "fields": [{"field": "title", "yours": "a", "theirs": "b"}]}'), E.conflictOf("saved x"), E.conflictOf("conflict: nope")];
const labels = ["good, first", 'say "hi"', "plain"];
out.list = [E.listText(labels), E.listOf(E.listText(labels)), E.listOf(' a ,, "b, c" , a, "open'), E.listOf("")];
const [text, names, title] = [{label: "Body", type: "textarea"}, {label: "Labels", type: "list"}, {label: "Title", type: "text"}];
out.arrived = {
  body: E.arrived(text, "", "mine", "theirs", "theirs"), bodyMoved: E.arrived(text, "old", "mine", "new", "new"), names: E.arrived(names, [], ["a"], ["a", "b, c"], ""), sameNames: E.arrived(names, [], ["a", "b"], ["b"], "b"),
  moved: E.arrived(title, "Old", "Mine", "New", "New"), emptied: E.arrived(title, "Old", "Mine", null, ""), unmoved: E.arrived(title, "Old", "Mine", "Old", "Old"), agreed: E.arrived(title, "Old", "New", "New", "New"),
};
out.lines = [E.lineOf(out.save), E.lineOf(out.links.wpPr.item)];
console.log(JSON.stringify(out));
"""
PAGE = r"""
const vm = require("vm");
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const make = (tag, attrs, children) => {
  const kids = children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
  const node = {tag, attrs: attrs || {}, children: kids, listeners: (attrs && attrs.on) || {}, checked: Boolean(attrs && attrs.checked)};
  node.replaceWith = (fresh) => { node.fresh = fresh; };
  node.replaceChildren = (...fresh) => { node.children = fresh; };
  node.setRangeText = (text, from, to) => { node.value = node.value.slice(0, from) + text + node.value.slice(to); };
  const picked = tag === "select" ? kids.find((child) => child.attrs && child.attrs.selected) || kids[0] : null;
  node.value = tag === "textarea" ? kids.map(textOf).join("") : tag === "select" ? (picked ? picked.attrs.value : "") : attrs && attrs.value !== undefined ? attrs.value : "";
  return node;
};
const walk = (node) => (node && typeof node === "object" ? [node, ...node.children.flatMap(walk)] : []);
const log = {signed: [], sent: [], toasts: [], popups: [], clocks: [], tasks: [], wanted: []};
const pr = {task: "infinito-nexus/core#301", source: "github", kind: "pr", repo: "infinito-nexus/core", number: 301, title: "Pin", labels: ["dependencies"], state: "OPEN", draft: true, url: "u"};
const agent = {task: "work/feature", source: "agent", kind: "task", title: "F", ended: false};
const conflict = 'conflict: {"key": "github:infinito-nexus/core#301", "base": "1", "now": "2", "fields": [{"field": "title", "yours": "Mine", "theirs": "Theirs"}]}';
const view = {jobs: {"github:infinito-nexus/core#301": [{id: "j0", action: "edit", status: "refused", code: null, output: conflict}]}, details: {"github:infinito-nexus/core#301": {key: "github:infinito-nexus/core#301", version: "2026-11-29T09:00:00Z", values: {body: "Body", assignees: [], milestone: null}, comments: [{author: "alice", body: "first", created: "c"}]}}};
const context = {
  console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, Promise,
  h: (tag, attrs, ...children) => make(tag, attrs, children), icon: (name) => make("svg", {"data-icon": name}, []), named: (label, hint) => ({title: hint || label, "aria-label": label}),
  pill: (text, tone) => make("span", {class: "pill", "data-tone": tone}, [text]), revealed: String, unsent: (now, sent) => now.slice(sent.length), fadeSwap: () => null, ui: {offline: false},
  SignItems: require(`${input.dir}/signitems.js`), SourceEdit: require(`${input.dir}/sourceedit.js`), OpenProjectInbox: require(`${input.dir}/openproject.js`), FullText: {tip: (node, text) => { node.tip = text; }}, Kanban: require(`${input.dir}/kanban.js`),
  opView: {data: {statuses: [], schema: {}, versions: [], users: [], host: {projects: [1]}, discovered: {projects: [{id: 1, name: "Hub"}]}}}, opOverrides: () => ({}), settings: {undo: input.undo},
  nowSeconds: () => input.now, githubView: {data: {prs: [{repo: "infinito-nexus/core"}], issues: []}}, state: {tasks: [agent]}, kanban: {dragging: null}, KANBAN_DRAG: "x",
  micFramed: () => false, boardOthers: () => [pr], fail: (result) => [String(result.status)],
  proofFor: async (items, label) => { log.signed.push({items, label}); return {proof: {payload: {}, assertion: {}}}; },
  sendJson: async (path, payload) => { log.sent.push([path, payload]); if (path === "/api/sources/want") { log.wanted.push(payload.keys); } return {ok: true, status: 202, data: {jobs: ["abc"], status: "queued", due: payload.items && payload.items[0].not_before}}; },
  send: async () => ({ok: true}), fetch: async () => ({ok: true, json: async () => view}),
  toast: (title, lines, good) => log.toasts.push([title, lines, good]), undoClock: (id, label, due) => log.clocks.push([id, due]),
  openPopup: (label, body) => log.popups.push([label, body]), closePopup: () => null, popupHead: (...parts) => make("div", {}, parts),
  changeTasks: async (changes) => { log.tasks.push(changes); return true; }, window: {setInterval: () => 0, clearInterval: () => null}, document: {querySelectorAll: () => []},
};
vm.createContext(context);
vm.runInContext(input.source + "\nglobalThis.probe = {srcSelect, srcNew, dropSrc, srcView, srcNewButton};", context);
const P = context.probe;
const find = (root, name, value) => walk(root).find((node) => node.attrs[name] === value);
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
(async () => {
  const out = {};
  P.srcView.data = view;
  P.srcSelect(pr, null);
  await tick();
  const popup = log.popups[0][1][1];
  out.fields = walk(popup).filter((node) => node.attrs["data-source-field"]).map((node) => node.attrs["data-source-field"]);
  out.history = walk(popup).filter((node) => node.attrs["data-history"]).map((node) => node.attrs["data-history"]);
  out.thread = walk(popup).filter((node) => node.tag === "li").length;
  out.conflict = walk(popup).filter((node) => node.attrs["data-conflict"]).map((node) => walk(node).filter((cell) => cell.tag === "code").map(textOf));
  find(popup, "data-source-field", "title").value = "Pin it";
  find(popup, "data-source-field", "labels").value = "dependencies, ux";
  await find(popup, "data-src-action", "save").listeners.click();
  out.save = log.signed.map((entry) => entry.items);
  out.savedTo = log.sent.filter(([path]) => path === "/api/sources/actions").map(([path, payload]) => [path, payload.items.length]);
  out.wanted = log.wanted;
  const reply = walk(popup).find((node) => node.attrs["data-history"] === "comment");
  reply.value = "thanks";
  await find(popup, "data-src-action", "reply").listeners.click();
  out.reply = log.signed[1].items[0].changes;
  const picker = find(popup, "data-src-link", pr.task);
  picker.value = "work/feature";
  await find(popup, "data-src-action", "link").listeners.click();
  out.taskLink = log.tasks;
  log.signed.length = 0;
  await P.dropSrc(pr, "done");
  out.refused = [log.signed.length, log.toasts[log.toasts.length - 1]];
  await P.dropSrc(pr, "review");
  out.drop = [log.signed[0].items[0], log.clocks];
  log.signed.length = 0;
  P.srcNew();
  const fresh = log.popups[log.popups.length - 1][1][1];
  find(fresh, "data-src-new", "title").value = "New issue";
  await find(fresh, "data-src-action", "create").listeners.click();
  out.create = log.signed[0].items[0];
  out.newButton = [P.srcNewButton().attrs.id, P.srcNewButton().attrs.title];
  const wp = {task: "OP#123", source: "openproject", kind: "work_package", id: 123, project: {id: 1, name: "Hub"}, title: "Loop", status_id: 7, start: null, due: null, url: "u", op: {customField3: ["Critical"]}};
  const details = {version: "3", values: {subject: "Loop", description: null, status: 7, start: "", due: "", version: 17, assignee: 9, customField3: "Critical", customField4: null, customField5: null, customField6: null, customField7: "Long"}, comments: []};
  const custom = (name, type, values) => ({name, type, custom: true, values});
  context.opView.data.schema = {customField3: custom("Risk", "CustomOption", ["High"]), customField4: custom("Points", "Integer", []), customField5: custom("Ready", "Boolean", []), customField6: custom("Owner", "User", []), customField7: custom("Notes", "Formattable", []), customField8: custom("Elsewhere", "Date", [])};
  view.details[context.SourceEdit.rowKey(wp)] = details;
  log.signed.length = 0;
  P.srcSelect(wp, null);
  await tick();
  const packed = log.popups[log.popups.length - 1][1][1];
  find(packed, "data-source-field", "subject").value = "Loop closed";
  await find(packed, "data-src-action", "save").listeners.click();
  out.kept = log.signed[0].items[0].changes;
  find(packed, "data-source-field", "customField3").value = "";
  await find(packed, "data-src-action", "save").listeners.click();
  out.cleared = log.signed[1].items[0].changes;
  delete view.details[context.SourceEdit.rowKey(wp)];
  P.srcSelect(wp, null);
  view.details[context.SourceEdit.rowKey(wp)] = details;
  await tick();
  const late = log.popups[log.popups.length - 1][1][1];
  find(late, "data-source-field", "subject").fresh.value = "Loop again";
  await find(late, "data-src-action", "save").listeners.click();
  out.late = log.signed[2].items[0].changes;
  const field = (popup, key) => find(popup, "data-source-field", key);
  const saved = async (popup) => {
    log.signed.length = 0;
    await find(popup, "data-src-action", "save").listeners.click();
    return log.signed.length ? log.signed[0].items[0].changes : null;
  };
  const opened = async (row, read, typing) => {
    const key = context.SourceEdit.rowKey(row);
    const kept = view.details[key];
    delete view.details[key];
    P.srcSelect(row, null);
    const popup = log.popups[log.popups.length - 1][1][1];
    typing(popup);
    view.details[key] = read;
    await tick();
    view.details[key] = kept;
    return popup;
  };
  P.srcSelect(wp, null);
  await tick();
  const whole = log.popups[log.popups.length - 1][1][1];
  out.shown = [field(whole, "customField7").tag, field(whole, "customField7").value, field(whole, "customField5").tag, walk(field(whole, "customField5")).filter((node) => node.tag === "option").map((node) => node.attrs.value)];
  field(whole, "customField5").value = "false";
  field(whole, "customField7").value = "Longer";
  out.whole = await saved(whole);
  const set = await opened(wp, {...details, values: {...details.values, customField5: true}}, () => null);
  out.set = [field(set, "customField5").fresh.attrs.type, await saved(set)];
  const words = {version: "v", values: {title: "Pin", body: "Theirs", labels: ["good, first"], assignees: ["bob"], milestone: null}, comments: []};
  const early = await opened(pr, words, (popup) => {
    field(popup, "body").value = "Mine";
    field(popup, "assignees").value = "ada";
    field(popup, "milestone").value = "v2";
  });
  const text = "Start of a long text. ".repeat(40);
  const cut = await opened({...wp, op: {...wp.op, customField7: [text.slice(0, 300)]}}, {...details, values: {...details.values, customField7: text}}, (popup) => {
    out.unread = field(popup, "customField7").value;
    field(popup, "customField7").value = "Mine";
  });
  out.cut = (await saved(cut)).customField7 === `${text}\n\nMine`;
  out.early = [await saved(early), textOf(walk(early).find((node) => node.attrs.class === "muted src-wait")), field(early, "labels").fresh.value];
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error.stack); process.exit(1); });
"""


def node(script: str, payload: dict) -> dict:
    done = subprocess.run(["node", "-e", script], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestSourceEditModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PROBE, {"dir": str(TEMPLATES), "now": NOW})

    def test_the_field_set_follows_the_source_custom_fields_from_the_schema(self):
        self.assertEqual(self.data["githubFields"], [["title", "text"], ["body", "textarea"], ["state", "state"], ["labels", "list"], ["assignees", "list"], ["milestone", "text"]])
        self.assertEqual(self.data["opFields"], [["subject", "text"], ["description", "textarea"], ["status", "status"], ["start", "date"], ["due", "date"], ["version", "version"], ["assignee", "user"], ["customField3", "select"], ["customField4", "number"]])
        self.assertEqual(self.data["opStart"]["customField3"], "High")
        self.assertEqual(self.data["opStart"]["status"], 7)

    def test_one_save_is_one_item_with_every_changed_field(self):
        save = self.data["save"]
        self.assertEqual((save["action"], save["base"], save["changes"]), ("edit", "2026-11-29T09:00:00Z", {"title": "Pin it", "labels": ["dependencies", "ux"]}))
        self.assertEqual(self.data["unchanged"], {})
        self.assertFalse(self.data["waiting"])
        self.assertTrue(self.data["start"]["full"])

    def test_a_column_maps_to_a_status_per_source_and_one_way_columns_refuse(self):
        drops = self.data["drops"]
        self.assertEqual((drops["prReview"]["item"]["changes"], drops["prReview"]["item"]["not_before"]), ({"draft": False}, NOW + 5))
        self.assertEqual(drops["prDraft"]["item"]["changes"], {"draft": True})
        self.assertIn("Done means merged or closed", drops["prDone"]["reason"])
        self.assertIsNone(drops["prDone"]["item"])
        self.assertIn("no write path", drops["prChanges"]["reason"])
        self.assertEqual((drops["issueDone"]["item"]["changes"], drops["issueDone"]["item"]["not_before"], drops["issueDone"]["allow"]), ({"state": "closed"}, None, True))
        self.assertIn("no write path", drops["issueRunning"]["reason"])
        self.assertEqual(drops["wpReview"]["item"]["changes"], {"status": 11})
        self.assertEqual(drops["wpDone"]["item"]["changes"], {"status": 12})
        self.assertIn("already", drops["wpSame"]["reason"])
        self.assertIn("no write path", drops["agent"]["reason"])

    def test_a_collector_drop_moves_only_its_work_package(self):
        found = self.data["drops"]["collector"]["item"]
        self.assertEqual((found["source"], found["target"], found["changes"]), ("openproject", {"id": 123, "project": 1}, {"status": 11}))

    def test_negative_control_without_the_mapping_a_work_package_drop_is_refused(self):
        self.assertIsNone(self.data["drops"]["unmapped"]["item"])
        self.assertIn("No OpenProject status maps to Review", self.data["drops"]["unmapped"]["reason"])

    def test_the_link_plan_per_pair(self):
        links = self.data["links"]
        self.assertEqual((links["prWp"]["item"]["target"]["number"], links["prWp"]["item"]["changes"]), (301, {"other": {"id": 123, "project": 1}}))
        self.assertEqual((links["wpPr"]["item"]["action"], links["wpPr"]["item"]["source"]), ("unlink", "github"))
        self.assertEqual((links["issuePr"]["item"]["target"]["number"], links["issuePr"]["item"]["changes"]["other"]["number"]), (301, 400))
        self.assertEqual(links["agentPr"], {"task": {"task": "work/feature", "argv": ["set", "work/feature", "--ref", f"github:{REPO}#301"]}})
        self.assertEqual(links["wpAgent"]["task"]["argv"], ["set", "work/feature", "--drop-ref", "openproject:123"])
        self.assertIn("reason", links["prPr"])
        self.assertIn("reason", links["agentAgent"])

    def test_allow_conflict_and_lines(self):
        self.assertEqual(self.data["allow"], [True, False, True, True])
        self.assertEqual(self.data["conflict"][0]["fields"], [{"field": "title", "yours": "a", "theirs": "b"}])
        self.assertEqual(self.data["conflict"][1:], [None, None])
        self.assertEqual(self.data["lines"], [f"Save {REPO}#301: title, labels", "Unlink infinito-nexus/core#301 with OP#123 (host Allow)"])

    def test_a_name_with_a_comma_or_a_quote_stays_one_entry_of_a_list(self):
        text, back, typed, empty = self.data["list"]
        self.assertEqual(text, '"good, first", "say ""hi""", plain')
        self.assertEqual(back, ["good, first", 'say "hi"', "plain"])
        self.assertEqual((typed, empty), (["a", "b, c", '"open'], []))

    def test_what_was_typed_before_the_details_came_stays_and_the_source_is_named_or_put_before_it(self):
        arrived = self.data["arrived"]
        self.assertEqual({name: found["ahead"] for name, found in arrived.items() if found["ahead"]}, {"body": "theirs\n\n", "names": '"b, c", '})
        self.assertEqual({name: found["said"] for name, found in arrived.items() if found["said"]}, {
            "body": "Body: the text of the source stands before yours now.", "bodyMoved": "Body has another text at the source by now; Save writes yours.",
            "names": "Labels: the source's entries stand before yours now.", "moved": "Title at the source: New; Save writes yours.", "emptied": "Title at the source: none; Save writes yours."})

    def test_every_item_the_page_builds_passes_the_host_check_and_a_task_ref_the_register_argv(self):
        built = [self.data["save"], *[plan["item"] for plan in self.data["drops"].values() if plan["item"]], *[plan["item"] for plan in self.data["links"].values() if "item" in plan], *self.data["create"], self.data["comment"]]
        for one in built:
            with self.subTest(action=one["action"], target=one["target"]):
                self.assertIsNone(runner.source_items.problem(one))
        for plan in (self.data["links"]["agentPr"], self.data["links"]["wpAgent"]):
            self.assertEqual(runner.signing.task_argv("work/feature", plan["task"]["argv"]), plan["task"]["argv"])


class TestSourcePopup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PAGE, {"dir": str(TEMPLATES), "now": NOW, "undo": 5, "source": (TEMPLATES / "page-sources.js").read_text(encoding="utf-8")})

    def test_the_popup_edits_every_field_and_one_save_signs_title_and_label_together(self):
        self.assertEqual(self.data["fields"], ["title", "body", "state", "labels", "assignees", "milestone"])
        self.assertEqual(len(self.data["save"]), 1)
        self.assertEqual([(one["action"], one["changes"]) for one in self.data["save"][0]], [("edit", {"title": "Pin it", "labels": ["dependencies", "ux"]})])
        self.assertEqual(self.data["savedTo"], [["/api/sources/actions", 1]])
        self.assertEqual(self.data["wanted"][0], [f"github:{REPO}#301"])

    def test_a_save_sends_no_field_nobody_touched_also_when_the_details_come_late(self):
        self.assertEqual(self.data["kept"], {"subject": "Loop closed"})
        self.assertEqual(self.data["cleared"], {"subject": "Loop closed", "customField3": None})
        self.assertEqual(self.data["late"], {"subject": "Loop again"})

    def test_a_long_text_shows_its_text_and_a_yes_or_no_never_set_takes_a_no(self):
        self.assertEqual(self.data["shown"], ["textarea", "Long", "select", ["", "true", "false"]])
        self.assertEqual(self.data["whole"], {"customField5": False, "customField7": "Longer"})
        self.assertEqual(self.data["set"], ["checkbox", None])

    def test_text_typed_before_the_details_arrive_is_saved_and_loses_nothing_of_the_source(self):
        changes, said, labels = self.data["early"]
        self.assertEqual(changes, {"body": "Theirs\n\nMine", "assignees": ["bob", "ada"], "milestone": "v2"})
        self.assertEqual(said, "Body: the text of the source stands before yours now. Assignees: the source's entries stand before yours now.")
        self.assertEqual(labels, '"good, first"')
        self.assertEqual((self.data["unread"], self.data["cut"]), ("", True))

    def test_a_source_changed_since_the_popup_opened_shows_both_versions(self):
        self.assertEqual(self.data["conflict"], [["Mine", "Theirs"]])

    def test_the_thread_shows_and_a_reply_with_history_and_cloud_lands_in_it(self):
        self.assertEqual(self.data["thread"], 1)
        self.assertIn("comment", self.data["history"])
        self.assertEqual(self.data["reply"], {"body": "thanks"})

    def test_a_task_link_is_a_register_change(self):
        self.assertEqual(self.data["taskLink"], [[{"task": "work/feature", "argv": ["set", "work/feature", "--ref", f"github:{REPO}#301"]}]])

    def test_a_drop_on_a_one_way_column_is_refused_with_its_reason_and_another_runs_after_the_undo_window(self):
        signed, toast = self.data["refused"]
        self.assertEqual(signed, 0)
        self.assertEqual(toast[0], f"{REPO}#301: not moved")
        self.assertIn("Done means merged or closed", toast[1][0])
        moved, clocks = self.data["drop"]
        self.assertEqual((moved["changes"], moved["not_before"]), ({"draft": False}, NOW + 5))
        self.assertEqual(clocks, [["source:abc", NOW + 5]])

    def test_new_creates_an_issue_in_the_picked_repository(self):
        created = self.data["create"]
        self.assertEqual((created["action"], created["target"], created["changes"]), ("create", {"repo": REPO, "number": 0, "type": "issue"}, {"title": "New issue"}))
        self.assertEqual(self.data["newButton"][0], "task-new")


if __name__ == "__main__":
    unittest.main()
