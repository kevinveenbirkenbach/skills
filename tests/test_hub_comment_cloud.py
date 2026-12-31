"""Exercise requirement 132: one answer store feeds a weighted cloud and the 131 history of every comment field."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
FILES = ["shortcuts.js", "mentions.js", "rejectsheet.js", "page-composer.js", "page-slash.js", "page-mention.js", "page-context.js", "page-cloud.js", "page-reject.js"]
PICKED = {"page-mic.js": ("micFrame",), "page-dialog.js": ("holdDraft", "draftWords"), "page-match.js": ("lineWhere", "rejectCard", "draftField"), "page-diff.js": ("markLines",)}
PROBE = r"""
const vm = require("vm");
const sources = JSON.parse(require("fs").readFileSync(0, "utf8"));
const clouds = [];
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tag, attrs: {}, dataset: {}, children: [], listeners: {}, style: {}, parent: null, value: "", title: "", textContent: "", disabled: false, hidden: false, selectionStart: 0, selectionEnd: 0, id: ""});
    Object.entries(attrs || {}).forEach(([key, value]) => {
      if (key === "on" || value === null || value === undefined || value === false) {
        return;
      }
      if (["value", "title", "hidden"].includes(key)) {
        this[key] = value;
      }
      this.attrs[key] = String(value);
    });
  }
  get tagName() { return this.tag.toUpperCase(); }
  adopt(nodes) { nodes.forEach((node) => { if (node instanceof El) { node.parent = this; } }); return nodes; }
  addEventListener(kind, run) { (this.listeners[kind] = this.listeners[kind] || []).push(run); }
  removeEventListener() {}
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  hasAttribute(key) { return Object.hasOwn(this.attrs, key); }
  removeAttribute(key) { delete this.attrs[key]; }
  replaceChildren(...nodes) { this.children = this.adopt(nodes.flat(Infinity).filter((node) => node !== null && node !== undefined)); }
  append(...nodes) { this.children.push(...this.adopt(nodes.flat(Infinity).filter((node) => node !== null && node !== undefined && node !== false))); }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((node) => node !== this); this.parent = null; } }
  focus() { context.document.activeElement = this; }
  closest() { return null; }
  matches() { return false; }
  getBoundingClientRect() { return {left: 10, right: 310, top: 300, bottom: 360, width: 300, height: 60}; }
  scrollIntoView() {}
  setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  dispatchEvent(event) { (this.listeners[event.type] || []).forEach((run) => run(event)); return true; }
  get classList() { return {add: (name) => { this.attrs.class = `${this.attrs.class || ""} ${name}`.trim(); }, contains: (name) => (this.attrs.class || "").split(" ").includes(name)}; }
  fire(kind, extra) {
    const event = {type: kind, key: "", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, isComposing: false, repeat: false, button: 0, defaultPrevented: false, target: this, ...extra};
    event.preventDefault = () => { event.defaultPrevented = true; };
    event.stopPropagation = () => null;
    event.stopImmediatePropagation = () => null;
    (this.listeners[kind] || []).forEach((run) => run(event));
    return event;
  }
}
const textOf = (node) => (node instanceof El ? node.children.map(textOf).join("") : String(node));
const walk = (node) => (node instanceof El ? [node, ...node.children.flatMap(walk)] : []);
const h = (tag, attrs, ...children) => {
  const node = new El(tag, attrs || {});
  node.append(children);
  Object.entries((attrs && attrs.on) || {}).forEach(([kind, run]) => node.addEventListener(kind, run));
  if ((node.attrs.class || "").split(" ").includes("answer-cloud")) {
    clouds.push(node);
  }
  return node;
};
const clock = {now: 2_000_000_000_000};
class FakeDate extends Date {
  static now() { return clock.now; }
}
const DAY = 86400;
const log = {sent: [], decided: [], sheets: [], marks: [], drawn: 0};
const memory = new Map();
const storage = {getItem: (key) => (memory.has(key) ? memory.get(key) : null), setItem: (key, value) => { memory.set(key, value); }};
const window = {innerWidth: 1366, innerHeight: 800, setTimeout: () => 0, clearTimeout: () => null, setInterval: () => 0, clearInterval: () => null, addEventListener: () => null, removeEventListener: () => null, localStorage: storage};
const people = {"s-main": {name: "Main 2.0", now: "Main 2.0", names: ["Main 2.0"]}};
const context = {
  El, h, window, console, JSON, Math, Date: FakeDate, Object, Array, String, Number, Boolean, Map, Set, WeakMap, WeakSet, RegExp, Promise, Error,
  document: {body: new El("body"), activeElement: null, querySelectorAll: (selector) => (selector === ".answer-cloud" ? clouds : [])},
  CSS: {supports: () => true}, Event: class { constructor(type) { this.type = type; } }, fetch: () => new Promise(() => null),
  TO_ONE: [["post", "Post"], ["call", "Call"]], TO_ALL: [["newsletter", "Newsletter"], ["broadcast", "Broadcast"], ["mayday", "Mayday"]],
  HumanAgents: {recipients: () => [], isPerson: () => false}, humanPeople: () => [], CLASSES: {post: "Post", call: "Call", broadcast: "Broadcast"}, STORE: {sent: "kvb-orchestrator.radio-sent", answers: "kvb-orchestrator.answers", forgotten: "kvb-orchestrator.answers-forgotten", comments: "kvb-orchestrator.match-comments"},
  HUMAN: "Operator", PRESENCE: {}, revealed: String, calledNow: (name) => name, titleOf: (row) => row.title, people: () => people, nameOf: (key) => people[key].now,
  state: {speech: {seconds: 30}, silence: null, messages: [], presence: {}, tasks: [], reasons: [], claims: []}, ui: {agent: null},
  icon: (name) => h("svg", {icon: name}), named: (label, hint) => ({title: hint || label, "aria-label": label}), caret: () => h("svg", {}), iconBtn: () => h("button", {}),
  actionOf: () => ["clear-mayday", "Cancel mayday", "Lift it?", "Cancel mayday: hint"], micGap: () => "", voiceReplay: () => h("audio", {}),
  when: (ts) => h("time", {}, `at ${ts}`), toast: () => null, fieldMarkFollow: () => null, fieldMarkBind: () => null, Panels: {HOSTS: "[data-pin]"},
  micButton: () => h("button", {type: "button", class: "mic"}), attachWire: () => null, attachRow: () => h("div", {class: "attach-row"}),
  attachPicker: () => [h("input", {type: "file", class: "mic-attach-file"}), h("button", {type: "button", class: "mic-attach"})],
  refusedHere: () => false, droppable: () => false, pickOnly: () => false, lapsedCard: () => false, decisionOf: () => undefined, feedbackOf: () => "", FEEDBACK_LIMIT: 2000, OTHER_LIMIT: 1000,
  Answers: {pair: () => null}, btn: (label, cls, run) => h("button", {class: cls, on: {click: run}}, label), vanish: () => null,
  matchView: {drafts: new Map(), typing: null}, marksOf: () => log.marks, saveDraftMark: (marks, draft, comment) => marks.push(comment), drawMatch: () => { log.drawn += 1; },
  hideFeedback: () => null, openLineDraft: () => null, lineSpanOf: (picked) => `${picked.path}:${picked.from}`, setLineMarks: () => null, savedLineMarks: (marks) => marks, lineMarksOf: () => [], LineKinds: {kindOf: () => "blocker"}, lineKindSwitch: () => null,
  LINE_NOTES_GO: "Deny or Grant sends the comments", REVIEW_FILE: "details", person: () => h("span", {}), settings: {feedback: {}}, MATCH_KINDS: {ask: ["Ask"], commit: ["Commit"]},
};
context.openSheet = (title, body) => log.sheets.push({title, body: body.flat(Infinity)});
context.closeSheet = () => null;
context.sheetDraft = () => () => null;
context.composerDraft = () => null;
context.decide = (card, verdict, feedback) => log.decided.push([verdict, feedback]);
vm.createContext(context);
vm.runInContext(`${sources.join("\n")}
radioSend = async (message) => {
  log.sent.push(message);
  return true;
};
globalThis.probe = {answerWeight, answerRecord, answerTrim, answerValid, answerRead, answerKeep, answerHeaviest, answerShort, answerCloud, answerBook, answerJoined, answerForgotten, answerBeyond, ctxFound, ctxAnswerItems, micFrame, slash, slashBind, rejectCard, draftField, markLines, Shortcuts};`, Object.assign(context, {log}));
const P = context.probe;
const now = () => clock.now / 1000;
const row = (text, count, age) => ({text, count, last: now() - age});
const chips = (cloud) => cloud.children.map((chip) => ({text: textOf(chip), step: chip.attrs["data-step"], title: chip.title, answer: chip.attrs["data-answer"]}));
const list = () => (P.slash.box ? {label: P.slash.box.attrs["aria-label"], kind: P.slash.kind, rows: P.slash.box.children.map((option) => option.children.map(textOf)[0])} : null);
const reset = (rows) => {
  memory.clear();
  P.answerBook.kept.clear();
  memory.set("kvb-orchestrator.answers", JSON.stringify(rows));
};
const framed = (field) => {
  const frame = P.micFrame(field, []);
  P.slashBind(field);
  field.focus();
  return frame.children.find((node) => node.attrs.class === "mic-foot");
};
const key = (field, name, extra) => field.fire("keydown", {key: name, ...extra}).defaultPrevented;
const drive = (field) => {
  const foot = framed(field);
  const out = {foot: foot.children.map((node) => node.attrs.class), recall: (foot.children.find((node) => node.attrs.class === "answer-recall") || {}).title || ""};
  field.value = "";
  out.up1 = [key(field, "ArrowUp"), field.value];
  out.up2 = [key(field, "ArrowUp"), field.value];
  out.down = [key(field, "ArrowDown"), field.value];
  field.value = "typed";
  field.setSelectionRange(2, 2);
  out.typed = [key(field, "ArrowUp"), field.value];
  field.value = "";
  out.ctrlR = key(field, "r", {ctrlKey: true});
  out.list = list();
  out.enter = [key(field, "Enter"), field.value, list()];
  field.value = "";
  const button = foot.children.find((node) => node.attrs.class === "answer-recall");
  if (button) {
    button.fire("click");
  }
  out.clicked = list();
  key(field, "Escape");
  return out;
};
(async () => {
  const out = {};
  out.halfLife = P.answerWeight(row("a", 4, 14 * DAY), now());
  out.decay = [P.answerWeight(row("old", 5, 60 * DAY), now()), P.answerWeight(row("new", 2, 0), now())];
  let rows = [];
  ["fix the gate", "rebase first", "fix the gate", "split it", "fix the gate"].forEach((text) => {
    rows = P.answerRecord(rows, text, now());
  });
  out.thrice = rows.map((entry) => [entry.text, entry.count]);
  out.thriceSteps = P.answerHeaviest(rows, now()).map(({row: entry, step}) => [entry.text, step]);
  out.steps = P.answerHeaviest([row("one", 1, 0), row("four", 4, 0), row("two", 2, 0), row("three", 3, 0)], now()).map(({row: entry, step}) => [entry.text, step]);
  out.even = P.answerHeaviest([row("x", 2, 0), row("y", 2, 0)], now()).map(({step}) => step);
  out.top = P.answerHeaviest(Array.from({length: 35}, (_, n) => row(`t${n}`, n + 1, 0)), now()).map(({row: entry}) => entry.text);

  const full = [row("heavy", 10, 30 * DAY), ...Array.from({length: 199}, (_, n) => row(`once ${n}`, 1, (n + 1) * DAY))];
  const grown = P.answerRecord(full, "brand new", now());
  out.bound = [grown.length, grown.some((entry) => entry.text === "heavy"), grown.some((entry) => entry.text === "once 198"), grown[0].text];
  const busy = Array.from({length: 200}, (_, n) => row(`busy ${n}`, 5, 0));
  const fresh = P.answerRecord(busy, "first time", now());
  out.freshStays = [fresh.length, fresh[0].text, fresh[0].count];
  out.valid = P.answerValid([row("a", 2, 3), {text: "a", count: 1, last: now()}, {text: " ", count: 1, last: 1}, {text: "b", count: 0, last: 1}, {text: "c", count: 1}, null, "junk", row("d", 1.7, 9)], now()).map((entry) => [entry.text, entry.count]);
  out.validJunk = [P.answerValid(null, now()), P.answerValid({rows: []}, now())];

  memory.clear();
  memory.set("kvb-orchestrator.match-comments", JSON.stringify(["newest", "second", "newest", " ", 7, "third", "fourth", "fifth", "sixth"]));
  out.carried = P.answerRead("comment").map((entry) => [entry.text, entry.count]);
  P.answerKeep("comment", "second");
  out.carriedKept = JSON.parse(memory.get("kvb-orchestrator.answers")).map((entry) => [entry.text, entry.count]);
  P.answerKeep("comment", "   ");
  out.blankKept = JSON.parse(memory.get("kvb-orchestrator.answers")).length;

  const long = "a".repeat(70);
  reset([row("fix the gate", 3, 0), row("rebase first", 1, DAY), row(long, 1, 2 * DAY), row("ask @s-main first", 1, 3 * DAY)]);
  const field = h("textarea", {"data-history": "comment", "data-skills": ""});
  const cloud = P.answerCloud(field, []);
  out.cloud = chips(cloud);
  out.short = [P.answerShort(long).length, P.answerShort(long).endsWith("…"), P.answerShort("short")];
  cloud.children[0].fire("click");
  out.fill = field.value;
  cloud.children[1].fire("click");
  out.append = field.value;
  field.value = "  ";
  cloud.children[1].fire("click");
  out.blankFill = field.value;
  field.value = "";
  cloud.children[3].fire("click");
  out.mention = field.value;
  out.clickSent = [log.sent.length, log.decided.length];

  const chip = cloud.children[1];
  out.found = P.ctxFound(chip).map((seen) => [seen.kind, seen.id]);
  const items = P.ctxAnswerItems(chip, chip.attrs["data-answer"]);
  out.items = items.map((item) => item.label);
  items[0].run();
  out.forgotCloud = chips(cloud).map((entry) => entry.answer);
  out.forgotStore = JSON.parse(memory.get("kvb-orchestrator.answers")).map((entry) => entry.text);
  const after = h("textarea", {"data-history": "comment", "data-skills": ""});
  framed(after);
  key(after, "r", {ctrlKey: true});
  out.forgotHistory = (list() || {rows: []}).rows;
  key(after, "Escape");

  reset([row("newest answer", 1, 0), row("older answer", 4, DAY), row("oldest answer", 1, 2 * DAY)]);
  out.plain = drive(h("textarea", {"data-skills": ""}));
  P.rejectCard({id: "ask:1", kind: "ask", title: "make deploy", agent: "Skills", repo: "skills"});
  const sheet = log.sheets[log.sheets.length - 1].body;
  const reject = sheet.find((node) => node instanceof El && node.tag === "textarea");
  out.rejectCloud = sheet.some((node) => node instanceof El && (node.attrs.class || "").includes("answer-cloud"));
  out.reject = drive(reject);
  reject.value = "newest answer";
  sheet.flatMap(walk).find((node) => (node.attrs.class || "").includes("match-feedback-reject")).fire("click");
  out.rejectKept = JSON.parse(memory.get("kvb-orchestrator.answers")).map((entry) => [entry.text, entry.count]);
  out.rejectDecided = log.decided.slice();

  reset([row("newest answer", 1, 0), row("older answer", 4, DAY), row("oldest answer", 1, 2 * DAY)]);
  const card = {id: "review:1", hash: "h1", repo: "skills"};
  const lineRow = P.draftField(card, {key: "k1", path: "src/a.py", line: 4, mark: null, text: "", start: 0, end: 0, picks: []}, 3);
  const lineField = walk(lineRow).find((node) => node.tag === "textarea");
  out.lineCloud = walk(lineRow).some((node) => (node.attrs.class || "").includes("answer-cloud"));
  out.line = drive(lineField);
  const fileRow = P.draftField(card, {key: "k2", path: "src/a.py", line: 0, mark: null, text: "", start: 0, end: 0, picks: []}, 3);
  out.file = drive(walk(fileRow).find((node) => node.tag === "textarea"));
  lineField.value = "older answer";
  walk(lineRow).find((node) => (node.attrs.class || "").includes("match-save")).fire("click");
  out.lineKept = JSON.parse(memory.get("kvb-orchestrator.answers")).map((entry) => [entry.text, entry.count]);

  reset([row("newest answer", 1, 0), row("older answer", 4, DAY), row("oldest answer", 1, 2 * DAY)]);
  P.markLines({ref: "review:1", to: "Skills", path: "src/b.py", from: 2, until: 3, anchor: null, inline: false, mark: null});
  const diffSheet = log.sheets[log.sheets.length - 1].body;
  out.diff = drive(diffSheet.find((node) => node instanceof El && node.tag === "textarea"));
  out.sentAtAll = log.sent.length;

  const lastSheet = () => log.sheets[log.sheets.length - 1].body;
  const confirmReject = (body) => body.flatMap(walk).find((node) => (node.attrs.class || "").includes("match-feedback-reject")).fire("click");
  const storedTexts = () => JSON.parse(memory.get("kvb-orchestrator.answers")).map((entry) => [entry.text, entry.count]);
  reset([row("local answer", 2, DAY)]);
  context.state.reasons = [{text: "local answer", t: now() - 10}, {text: "other browser", t: now() - 3 * DAY}, {text: " ", t: now()}, {text: "no time"}, "junk"];
  out.joined = P.answerJoined(P.answerRead("comment"), context.state.reasons, []).map((entry) => [entry.text, entry.count, Math.round(now() - entry.last)]);
  out.joinedJunk = P.answerJoined([], null, []).length;
  P.rejectCard({id: "ask:2", kind: "ask", title: "make gate", agent: "Skills", repo: "skills"});
  const serverSheet = lastSheet();
  const serverField = serverSheet.find((node) => node instanceof El && node.tag === "textarea");
  framed(serverField);
  key(serverField, "r", {ctrlKey: true});
  out.serverList = (list() || {rows: []}).rows;
  out.serverStoreBefore = storedTexts();
  key(serverField, "ArrowDown");
  key(serverField, "Enter");
  out.serverPicked = serverField.value;
  confirmReject(serverSheet);
  out.serverStoreAfter = storedTexts();

  reset([row("fix the gate first", 3, 0), row("fix the docs", 1, 0), row("fix the lint", 2, 0), row("fix the tests", 1, DAY), row("rebase onto main", 5, 0)]);
  context.state.reasons = [{text: "fix the server reason", t: now() - 10}];
  P.rejectCard({id: "ask:3", kind: "ask", title: "make lint", agent: "Skills", repo: "skills"});
  const hintSheet = lastSheet();
  const hintField = hintSheet.find((node) => node instanceof El && node.tag === "textarea");
  const hintLine = hintSheet.find((node) => node instanceof El && (node.attrs.class || "").split(" ").includes("answer-hints"));
  const hinted = () => ({hidden: hintLine.hidden, answers: hintLine.children.map((hint) => hint.attrs["data-answer"])});
  const typeHint = (words) => {
    hintField.value = words;
    hintField.fire("input");
    return hinted();
  };
  out.hintsIdle = hinted();
  out.hints = typeHint("fix");
  out.hintsServer = typeHint("server");
  out.hintsLast = typeHint("src/a.py: keep this line\nfix the l");
  hintLine.children.slice(0, 1).forEach((hint) => hint.fire("click"));
  out.swapped = hintField.value;
  out.hintsNone = typeHint("zzz");
  out.hintsDone = typeHint("fix the lint");
  out.hintSent = [log.sent.length];
  context.state.reasons = [];

  reset([row("local answer", 2, DAY)]);
  const polled = [{text: "local answer", t: now() - 10}, {text: "server only", t: now() - DAY}, {text: "other server", t: now() - DAY}];
  const forgetCloud = P.answerCloud(h("textarea", {"data-history": "comment"}), polled);
  const serverChip = forgetCloud.children.find((chip) => chip.attrs["data-answer"] === "server only") || forgetCloud.children[0];
  P.ctxAnswerItems(serverChip, "server only")[0].run();
  out.forgetServerNow = chips(forgetCloud).map((entry) => entry.answer);
  out.forgetServerPoll = chips(P.answerCloud(h("textarea", {"data-history": "comment"}), polled)).map((entry) => entry.answer);
  const localChip = forgetCloud.children.find((chip) => chip.attrs["data-answer"] === "local answer");
  P.ctxAnswerItems(localChip, "local answer")[0].run();
  out.forgetLocalPoll = chips(P.answerCloud(h("textarea", {"data-history": "comment"}), polled)).map((entry) => entry.answer);
  out.forgottenKept = JSON.parse(memory.get("kvb-orchestrator.answers-forgotten"));
  memory.set("kvb-orchestrator.answers-forgotten", JSON.stringify(Array.from({length: 250}, (_, n) => `gone ${n}`)));
  P.ctxAnswerItems(localChip, "one more")[0].run();
  const bounded = JSON.parse(memory.get("kvb-orchestrator.answers-forgotten"));
  out.forgottenBound = [bounded.length, bounded[0], bounded.includes("gone 198"), bounded.includes("gone 199")];
  memory.set("kvb-orchestrator.answers-forgotten", JSON.stringify({junk: true}));
  out.forgottenJunk = P.answerForgotten();
  context.state.reasons = [];

  context.feedbackOf = () => "src/a.py:4: rename it\nsrc/b.py: split the file";
  reset([]);
  P.rejectCard({id: "review:2", kind: "review", title: "feat: x", agent: "Skills", repo: "skills"});
  confirmReject(lastSheet());
  out.prefillUnchanged = memory.get("kvb-orchestrator.answers");
  P.rejectCard({id: "review:2", kind: "review", title: "feat: x", agent: "Skills", repo: "skills"});
  const added = lastSheet().find((node) => node instanceof El && node.tag === "textarea");
  added.value = `please rebase first\n${added.value}\nand keep the tests`;
  confirmReject(lastSheet());
  out.prefillAdded = storedTexts();
  out.prefillSent = log.decided[log.decided.length - 1];
  out.beyond = [P.answerBeyond("", "plain"), P.answerBeyond("a\nb", "a\nb"), P.answerBeyond("a\nb", "a\nb changed"), P.answerBeyond("a", "a\na")];
  context.feedbackOf = () => "";
  console.log(JSON.stringify(out));
})().catch((error) => {
  console.error(error && error.stack || error);
  process.exit(1);
});
"""
STATE_HELPERS = re.compile(r"^  function (?:stored|keep)\(.*?^  }$", re.MULTILINE | re.DOTALL)


def picked(text: str, name: str) -> str:
    """Args:
        text: a page file.
        name: a top-level function or const of it.

    Returns:
        Its declaration, a const as var so the probe can load it next to the whole files.
    """
    found = re.search(rf"^  const {name} = [^\n]*;$", text, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", text, re.MULTILINE | re.DOTALL)
    if found is None:
        raise AssertionError(f"{name} not found")
    return found.group(0).replace(f"const {name} = ", f"var {name} = ")


def sources(changes: dict[str, tuple[str, str]]) -> list[str]:
    """Args:
        changes: file name to (old, new), one replacement each, for the negative controls.

    Returns:
        page-state.js's stored() and keep(), the whole FILES, then the PICKED functions of their files.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    helpers = "\n".join(STATE_HELPERS.findall((TEMPLATES / "page-state.js").read_text(encoding="utf-8")))
    return [helpers, *(read(name) for name in FILES), *(picked(read(name), part) for name, parts in PICKED.items() for part in parts)]


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: as for sources().

    Returns:
        What PROBE found driving the answer store, the cloud and every comment field.
    """
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(sources(changes)), capture_output=True, text=True, timeout=120, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


HISTORY = ["newest answer", "older answer", "oldest answer"]
FIELDS = ("reject", "line", "file", "diff")


class TestStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_weight_halves_every_14_days(self):
        self.assertAlmostEqual(self.data["halfLife"], 2.0)

    def test_five_uses_60_days_ago_weigh_less_than_two_uses_today(self):
        old, new = self.data["decay"]
        self.assertLess(old, new)

    def test_three_sends_count_three_and_make_the_largest_chip(self):
        self.assertEqual(dict(self.data["thrice"]), {"fix the gate": 3, "rebase first": 1, "split it": 1})
        self.assertEqual(self.data["thriceSteps"][0], ["fix the gate", 4])
        self.assertEqual({step for _, step in self.data["thriceSteps"][1:]}, {1})

    def test_the_store_keeps_200_and_drops_the_lightest_first(self):
        self.assertEqual(self.data["bound"], [200, True, False, "brand new"])

    def test_the_answer_just_used_stays_even_when_it_is_the_lightest(self):
        self.assertEqual(self.data["freshStays"], [200, "first time", 1])

    def test_a_tampered_store_reads_as_its_valid_answers_merged_by_text(self):
        self.assertEqual(dict(self.data["valid"]), {"a": 3, "d": 1})
        self.assertEqual(self.data["validJunk"], [[], []])

    def test_the_five_comments_kept_before_carry_over_with_a_count_of_one(self):
        self.assertEqual(self.data["carried"], [["newest", 1], ["second", 1], ["third", 1], ["fourth", 1], ["fifth", 1]])
        self.assertEqual(dict(self.data["carriedKept"]), {"newest": 1, "second": 2, "third": 1, "fourth": 1, "fifth": 1})
        self.assertEqual(self.data["blankKept"], 5)

    def test_negative_control_without_the_decay_old_heavy_answers_outweigh(self):
        found = probed({"page-cloud.js": ("0.5 ** (Math.max(0, now - row.last) / ANSWER_HALF_LIFE)", "1")})
        old, new = found["decay"]
        self.assertGreater(old, new)

    def test_negative_control_without_the_fresh_guard_a_new_answer_is_dropped_at_once(self):
        found = probed({"page-cloud.js": (".slice(0, fresh ? ANSWER_LIMIT - 1 : ANSWER_LIMIT);\n    return [...(fresh ? [fresh] : []), ...rest]", ".slice(0, ANSWER_LIMIT);\n    return [...rest]")})
        self.assertNotEqual(found["freshStays"][1], "first time")

    def test_negative_control_without_the_carry_over_the_old_comments_are_lost(self):
        found = probed({"page-cloud.js": ("kind === HISTORY_COMMENT ? answerCarry(stored(STORE.comments, []), now) : []", "[]")})
        self.assertEqual(found["carried"], [])


class TestCloud(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_cloud_shows_the_30_heaviest_in_four_sizes_heaviest_first(self):
        self.assertEqual(self.data["steps"], [["four", 4], ["three", 3], ["two", 2], ["one", 1]])
        self.assertEqual(self.data["even"], [1, 1])
        self.assertEqual(self.data["top"], [f"t{n}" for n in range(34, 4, -1)])

    def test_a_long_chip_ends_in_an_ellipsis_and_its_tooltip_holds_the_whole_text(self):
        self.assertEqual(self.data["short"], [60, True, "short"])
        long = next(chip for chip in self.data["cloud"] if chip["answer"].startswith("aaa"))
        self.assertEqual((len(long["text"]), long["text"][-1], long["title"]), (60, "…", "a" * 70))

    def test_a_chip_fills_an_empty_field_then_appends_on_a_new_line_and_sends_nothing(self):
        self.assertEqual(self.data["fill"], "fix the gate")
        self.assertEqual(self.data["append"], "fix the gate\nrebase first")
        self.assertEqual(self.data["blankFill"], "rebase first")
        self.assertEqual(self.data["clickSent"], [0, 0])

    def test_a_chip_shows_and_fills_the_agents_by_name(self):
        mention = next(chip for chip in self.data["cloud"] if chip["answer"] == "ask @s-main first")
        self.assertEqual((mention["text"], self.data["mention"]), ("ask @Main 2.0 first", "ask @Main 2.0 first"))

    def test_forget_removes_the_answer_from_the_cloud_the_store_and_the_history(self):
        self.assertIn(["answer", "rebase first"], self.data["found"])
        self.assertEqual(self.data["items"], ["Forget"])
        for where in ("forgotCloud", "forgotStore", "forgotHistory"):
            self.assertNotIn("rebase first", self.data[where], where)
            self.assertIn("fix the gate", self.data[where], where)

    def test_negative_control_a_chip_that_always_replaces_loses_the_text(self):
        found = probed({"page-cloud.js": ("append && field.value.trim() ?", "false ?")})
        self.assertEqual(found["append"], "rebase first")

    def test_negative_control_a_forget_that_keeps_the_answer_leaves_it_in_the_cloud(self):
        found = probed({"page-cloud.js": ("answerBook.kept.set(kind, answerRead(kind).filter((row) => row.text !== text));", "answerBook.kept.set(kind, answerRead(kind));")})
        self.assertIn("rebase first", found["forgotCloud"])


class TestHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_every_comment_field_gets_the_clock_between_the_paperclip_and_the_mic(self):
        for name in FIELDS:
            self.assertEqual(self.data[name]["foot"], ["spacer", "mic-attach-file", "mic-attach", "answer-recall", "mic"], name)
            self.assertTrue(self.data[name]["recall"].startswith("Earlier answers: "), name)
            self.assertTrue(self.data[name]["recall"].endswith(" · Ctrl+R"), name)

    def test_up_in_an_empty_field_recalls_the_newest_answer_then_older_ones(self):
        for name in FIELDS:
            self.assertEqual(self.data[name]["up1"], [True, HISTORY[0]], name)
            self.assertEqual(self.data[name]["up2"], [True, HISTORY[1]], name)
            self.assertEqual(self.data[name]["down"], [True, HISTORY[0]], name)
            self.assertEqual(self.data[name]["typed"], [False, "typed"], name)

    def test_ctrl_r_and_the_clock_open_the_answers_newest_first_and_enter_fills_the_field(self):
        for name in FIELDS:
            self.assertTrue(self.data[name]["ctrlR"], name)
            self.assertEqual(self.data[name]["list"], {"label": "Earlier answers", "kind": "answers", "rows": HISTORY}, name)
            self.assertEqual(self.data[name]["enter"], [True, HISTORY[0], None], name)
            self.assertEqual(self.data[name]["clicked"]["rows"], HISTORY, name)

    def test_a_field_without_data_answers_gets_no_history(self):
        plain = self.data["plain"]
        self.assertNotIn("answer-recall", plain["foot"])
        self.assertEqual((plain["up1"], plain["ctrlR"], plain["list"]), ([False, ""], False, None))

    def test_the_line_comment_shows_the_cloud_and_the_quiet_reject_dialog_none(self):
        self.assertFalse(self.data["rejectCloud"])
        self.assertTrue(self.data["lineCloud"])

    def test_a_reject_and_a_saved_comment_count_their_answer_and_nothing_is_sent(self):
        self.assertEqual(dict(self.data["rejectKept"])["newest answer"], 2)
        self.assertEqual(self.data["rejectDecided"], [["reject", "newest answer"]])
        self.assertEqual(dict(self.data["lineKept"])["older answer"], 5)
        self.assertEqual(self.data["sentAtAll"], 0)

    def test_negative_control_a_reject_field_without_data_answers_has_no_history(self):
        found = probed({"page-reject.js": ('"data-skills": card.repo || "", "data-history": "comment"', '"data-skills": card.repo || ""')})
        self.assertNotIn("answer-recall", found["reject"]["foot"])
        self.assertEqual(found["reject"]["up1"], [False, ""])

    def test_negative_control_without_the_comment_search_key_ctrl_r_opens_nothing(self):
        found = probed({"shortcuts.js": ('{id: "comment-search", page: "comment", keys: ["Ctrl+r"]', '{id: "comment-search", page: "comment", keys: ["Ctrl+e"]')})
        self.assertFalse(found["line"]["ctrlR"])
        self.assertIsNone(found["line"]["list"])

    def test_negative_control_a_pick_routed_to_the_composer_breaks_the_comment_field(self):
        with self.assertRaises(AssertionError):
            probed({"page-slash.js": ("answerFill(field, row);", "composerRecall(composer.parts.get(field), row);")})


BEYOND = 'answerKeep("comment", answerBeyond(how.prefill, picked.text));'


class TestServerReasons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_a_server_reason_missing_here_joins_with_a_count_of_one_at_its_server_time(self):
        self.assertEqual(self.data["joined"], [["local answer", 2, 86400], ["other browser", 1, 3 * 86400]])
        self.assertEqual(self.data["joinedJunk"], 0)

    def test_the_reject_fields_clock_lists_the_server_reasons_without_writing_them_to_the_store(self):
        self.assertEqual(self.data["serverList"], ["local answer", "other browser"])
        self.assertEqual(self.data["serverStoreBefore"], [["local answer", 2]])

    def test_a_used_server_reason_enters_the_store_once(self):
        self.assertEqual(self.data["serverPicked"], "other browser")
        self.assertEqual(dict(self.data["serverStoreAfter"]), {"local answer": 2, "other browser": 1})

    def test_negative_control_without_the_join_the_other_browsers_reason_is_missing(self):
        found = probed({"page-cloud.js": ("return [...rows, ...joined.values()];", "return rows;")})
        self.assertEqual(found["serverList"], ["local answer"])


class TestRejectSuggestions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_line_stays_hidden_until_typing_matches(self):
        self.assertEqual(self.data["hintsIdle"], {"hidden": True, "answers": []})
        self.assertEqual(self.data["hintsNone"], {"hidden": True, "answers": []})
        self.assertEqual(self.data["hintsDone"], {"hidden": True, "answers": []})

    def test_typing_shows_at_most_three_matches_heaviest_first_server_reasons_included(self):
        self.assertEqual(self.data["hints"], {"hidden": False, "answers": ["fix the gate first", "fix the lint", "fix the docs"]})
        self.assertEqual(self.data["hintsServer"], {"hidden": False, "answers": ["fix the server reason"]})

    def test_the_last_line_is_matched_and_a_pick_replaces_only_it_and_sends_nothing(self):
        self.assertEqual(self.data["hintsLast"], {"hidden": False, "answers": ["fix the lint"]})
        self.assertEqual(self.data["swapped"], "src/a.py: keep this line\nfix the lint")
        self.assertEqual(self.data["hintSent"], [0])

    def test_negative_control_without_the_cap_more_than_three_matches_show(self):
        found = probed({"page-cloud.js": (".sort(answerHeavier(now)).slice(0, ANSWER_HINTS)", ".sort(answerHeavier(now))")})
        self.assertEqual(len(found["hints"]["answers"]), 5)


FORGOTTEN_JOIN = "const known = new Set([...rows.map((row) => row.text), ...forgotten]);"


class TestForgottenServerReasons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_a_forgotten_server_reason_leaves_the_cloud_at_once_and_stays_gone_on_the_next_poll(self):
        self.assertNotIn("server only", self.data["forgetServerNow"])
        self.assertEqual(self.data["forgetServerPoll"], ["local answer", "other server"])

    def test_forgetting_a_stored_answer_also_keeps_its_server_twin_away(self):
        self.assertEqual(self.data["forgetLocalPoll"], ["other server"])
        self.assertEqual(self.data["forgottenKept"], ["local answer", "server only"])

    def test_the_forgotten_set_keeps_the_latest_200_and_reads_junk_as_empty(self):
        self.assertEqual(self.data["forgottenBound"], [200, "one more", True, False])
        self.assertEqual(self.data["forgottenJunk"], [])

    def test_negative_control_without_the_forgotten_filter_the_poll_brings_the_reason_back(self):
        found = probed({"page-cloud.js": (FORGOTTEN_JOIN, "const known = new Set(rows.map((row) => row.text));")})
        self.assertIn("server only", found["forgetServerPoll"])
        self.assertIn("local answer", found["forgetLocalPoll"])


class TestRejectPrefill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_an_unchanged_prefill_stores_nothing(self):
        self.assertEqual(self.data["prefillUnchanged"], "[]")

    def test_only_the_added_lines_are_stored_while_the_whole_text_is_sent(self):
        self.assertEqual(self.data["prefillAdded"], [["please rebase first\nand keep the tests", 1]])
        self.assertEqual(self.data["prefillSent"], ["reject", "please rebase first\nsrc/a.py:4: rename it\nsrc/b.py: split the file\nand keep the tests"])

    def test_each_prefill_line_is_matched_once_and_an_edited_line_counts_as_added(self):
        self.assertEqual(self.data["beyond"], ["plain", "", "b changed", "a"])

    def test_negative_control_storing_the_whole_field_keeps_the_composite(self):
        found = probed({"page-reject.js": (BEYOND, 'answerKeep("comment", picked.text);')})
        self.assertEqual([row["text"] for row in json.loads(found["prefillUnchanged"])], ["src/a.py:4: rename it\nsrc/b.py: split the file"])


if __name__ == "__main__":
    unittest.main()
