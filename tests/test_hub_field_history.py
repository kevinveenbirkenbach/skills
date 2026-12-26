"""Exercise requirement 141: every text field of the hub declares a field kind for its history, roomy ones show the cloud."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB, template_files

TEMPLATES = HUB / "templates"
JS_FIELD = re.compile(r'\bh\(\s*"(input|textarea)"\s*,\s*\{')
HTML_FIELD = re.compile(r"<(input|textarea)\b([^>]*)>", re.IGNORECASE)
NOT_TEXT = {"checkbox", "radio", "range", "number", "date", "time", "datetime-local", "month", "week", "color", "file", "hidden", "submit", "button", "reset", "image"}
JS_TYPE = re.compile(r'(?:^|[{,]\s*)type:\s*"([a-z-]+)"')
JS_KIND = re.compile(r'"data-history":\s*(?:"([^"]*)"|`([^`]*)`)')
JS_OPT_OUT = re.compile(r'"data-no-history":\s*"([^"]*)"')
HTML_TYPE = re.compile(r'\btype="([a-z-]+)"')
HTML_KIND = re.compile(r'\bdata-history="([^"]*)"')
HTML_OPT_OUT = re.compile(r'\bdata-no-history="([^"]*)"')
NAMED = re.compile(r'"aria-label":\s*(?:"([^"]*)"|`([^`]*)`)|placeholder:\s*(?:"([^"]*)"|`([^`]*)`)')
KIND_WORD = re.compile(r"[a-z][a-z0-9-]*")
HOW = ('declare it in the same attribute object: "data-history": "<kind>" (req 141: history and cloud share one store per kind, '
       'reuse a kind for the same purpose, a new one otherwise) or "data-no-history": "<reason>" (password, numeric, search with its own bookmarks)')


def attrs_from(text: str, start: int) -> str:
    """Args:
        text: a template.
        start: the index of the "{" that opens an h() attribute object.

    Returns:
        The object up to its matching "}", string literals skipped.
    """
    depth, at, quote = 0, start, ""
    while at < len(text):
        char = text[at]
        if quote:
            if char == "\\":
                at += 1
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:at + 1]
        at += 1
    raise AssertionError(f"unclosed attribute object at {start}")


def shown(attrs: str) -> str:
    found = NAMED.search(attrs)
    return next((group for group in found.groups() if group), "") if found else ""


def inventory(files: dict[str, str]) -> list[dict]:
    """Args:
        files: template name to its text.

    Returns:
        One row per textarea and text input the templates build: file, line, tag, type ("" for none or a dynamic one),
        kind and opt-out (None when absent) and the name it shows; inputs of a NOT_TEXT type are left out.
    """
    rows = []
    for name, text in sorted(files.items()):
        for found in JS_FIELD.finditer(text):
            attrs = attrs_from(text, found.end() - 1)
            typed = JS_TYPE.search(attrs)
            kind = JS_KIND.search(attrs)
            opt_out = JS_OPT_OUT.search(attrs)
            rows.append({"file": name, "line": text.count("\n", 0, found.start()) + 1, "tag": found.group(1), "type": typed.group(1) if typed else "",
                         "kind": next(group for group in kind.groups() if group is not None) if kind else None, "opt_out": opt_out.group(1) if opt_out else None, "name": shown(attrs)})
        for found in HTML_FIELD.finditer(text):
            attrs = found.group(2)
            typed, kind, opt_out = HTML_TYPE.search(attrs), HTML_KIND.search(attrs), HTML_OPT_OUT.search(attrs)
            rows.append({"file": name, "line": text.count("\n", 0, found.start()) + 1, "tag": found.group(1).lower(), "type": typed.group(1) if typed else "",
                         "kind": kind.group(1) if kind else None, "opt_out": opt_out.group(1) if opt_out else None, "name": ""})
    return [row for row in rows if row["tag"] == "textarea" or row["type"] not in NOT_TEXT]


def problems(rows: list[dict]) -> list[str]:
    """Returns:
        One line per field without a valid declaration, naming its file, line and shown name and how to declare it.
    """
    lines = []
    for row in rows:
        where = f'{row["file"]}:{row["line"]}: {row["tag"]} "{row["name"] or "unnamed"}"'
        if row["kind"] is None and row["opt_out"] is None:
            lines.append(f"{where} has no field kind; {HOW}")
        elif row["kind"] is not None and row["opt_out"] is not None:
            lines.append(f"{where} declares a kind and an opt-out; keep one")
        elif row["opt_out"] is not None and not row["opt_out"].strip():
            lines.append(f"{where} opts out without a reason; {HOW}")
        elif row["kind"] is not None and "${" not in row["kind"] and not KIND_WORD.fullmatch(row["kind"]):
            lines.append(f'{where} has the kind "{row["kind"]}"; a kind is lower-case words joined by "-"')
    return lines


def templates(changes: dict[str, tuple[str, str]]) -> dict[str, str]:
    """Args:
        changes: file name to (old, new), one replacement each, for the negative controls; old "" appends new.
    """
    files = {name: path.read_text(encoding="utf-8") for name, path in template_files(TEMPLATES, ".js", ".j2")}
    for name, (old, new) in changes.items():
        if old and old not in files[name]:
            raise AssertionError(f"{name} lost {old!r}")
        files[name] = files[name].replace(old, new, 1) if old else files[name] + new
    return files


class TestInventory(unittest.TestCase):
    def test_every_textarea_and_text_input_declares_a_field_kind_or_an_opt_out_with_a_reason(self):
        rows = inventory(templates({}))
        self.assertGreater(len(rows), 30)
        self.assertEqual(problems(rows), [], "\n".join(problems(rows)))

    def test_the_palette_the_credential_the_numeric_queue_cell_and_the_bookmarked_task_search_opt_out(self):
        outs = {(row["file"], row["opt_out"]) for row in inventory(templates({})) if row["opt_out"] is not None}
        self.assertLessEqual({("page-palette.js", "command palette: the arrows move its own result list"), ("page-passkey.js", "read-only credential to copy"),
                              ("queue/settings.js", "numeric"), ("page-tasks.js", "search with its own bookmarks")}, outs)

    def test_reject_reasons_and_search_queries_never_share_a_kind(self):
        kinds = {(row["file"], row["name"]): row["kind"] for row in inventory(templates({}))}
        self.assertEqual(kinds[("page-reject.js", "")], "comment")
        searches = {kind for (name, _), kind in kinds.items() if name in {"page-stream.js", "page-radiolog.js", "page-prune.js", "page-artifacts.js", "page-keyboard.js", "page-popup.js"}}
        self.assertNotIn("comment", searches)
        self.assertEqual(len(searches), 6)

    def test_checkboxes_radios_numbers_and_dates_are_no_text_fields(self):
        rows = inventory(templates({}))
        self.assertFalse([row for row in rows if row["type"] in NOT_TEXT])
        self.assertTrue(any(row["file"] == "page-account-cells.js" and row["kind"] == "account-${field}" for row in rows))

    def test_negative_control_a_field_stripped_of_its_kind_is_named_with_the_fix(self):
        found = problems(inventory(templates({"page-stream.js": ('"data-history": "stream-search", ', "")})))
        self.assertEqual(len(found), 1, found)
        self.assertRegex(found[0], r'^page-stream\.js:\d+: input "Search … agent:Name kind:radio since:2h \(/\)" has no field kind; declare it')
        self.assertIn('"data-history": "<kind>"', found[0])

    def test_negative_control_a_new_field_of_another_lane_fails_until_it_declares_its_kind(self):
        added = '\n  const roomField = () => h("input", {class: "field", type: "text", "aria-label": "Matrix room"});\n'
        found = problems(inventory(templates({"page-reject.js": ("", added)})))
        self.assertEqual([line.split(";")[0].split(": ", 1)[1] for line in found], ['input "Matrix room" has no field kind'])
        declared = added.replace('"aria-label": "Matrix room"', '"aria-label": "Matrix room", "data-history": "matrix-room"')
        self.assertEqual(problems(inventory(templates({"page-reject.js": ("", declared)}))), [])

    def test_negative_control_an_empty_reason_or_a_bad_kind_is_caught(self):
        self.assertTrue(problems(inventory(templates({"queue/settings.js": ('"data-no-history": "numeric"', '"data-no-history": " "')}))))
        self.assertTrue(problems(inventory(templates({"page-stream.js": ('"data-history": "stream-search"', '"data-history": "Stream Search"')}))))
        self.assertTrue(problems(inventory(templates({"index.html.j2": ("", '\n<input type="text" aria-label="Static">\n')}))))


FILES = ["shortcuts.js", "mentions.js", "page-composer.js", "page-slash.js", "page-mention.js", "page-cloud.js"]
PICKED = {"page-mic.js": ("micFrame",)}
STATE_HELPERS = re.compile(r"^  function (?:stored|keep)\(.*?^  }$", re.MULTILINE | re.DOTALL)
PROBE = r"""
const vm = require("vm");
const sources = JSON.parse(require("fs").readFileSync(0, "utf8"));
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tag, attrs: {}, dataset: {}, children: [], listeners: {}, style: {}, parent: null, value: "", title: "", textContent: "", hidden: false, selectionStart: 0, selectionEnd: 0, id: ""});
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
  get parentNode() { return this.parent; }
  adopt(nodes) { nodes.forEach((node) => { if (node instanceof El) { node.parent = this; } }); return nodes; }
  addEventListener(kind, run) { (this.listeners[kind] = this.listeners[kind] || []).push(run); }
  removeEventListener() {}
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  hasAttribute(key) { return Object.hasOwn(this.attrs, key); }
  removeAttribute(key) { delete this.attrs[key]; }
  replaceChildren(...nodes) { this.children = this.adopt(nodes.flat(Infinity).filter((node) => node !== null && node !== undefined)); }
  append(...nodes) { this.children.push(...this.adopt(nodes.flat(Infinity).filter((node) => node !== null && node !== undefined && node !== false))); }
  before(node) { const at = this.parent.children.indexOf(this); this.parent.children.splice(at, 0, ...this.parent.adopt([node])); }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((node) => node !== this); this.parent = null; } }
  focus() { context.document.activeElement = this; }
  closest() { return null; }
  getBoundingClientRect() { return {left: 10, right: 310, top: 300, bottom: 360, width: 300, height: 60}; }
  scrollIntoView() {}
  setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  dispatchEvent(event) { (this.listeners[event.type] || []).forEach((run) => run(event)); return true; }
  get classList() { return {add: (name) => { this.attrs.class = `${this.attrs.class || ""} ${name}`.trim(); }, contains: (name) => (this.attrs.class || "").split(" ").includes(name)}; }
  fire(kind, extra) {
    const event = {type: kind, key: "", ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, isComposing: false, repeat: false, defaultPrevented: false, target: this, ...extra};
    event.preventDefault = () => { event.defaultPrevented = true; };
    event.stopPropagation = () => null;
    (this.listeners[kind] || []).forEach((run) => run(event));
    return event;
  }
}
const h = (tag, attrs, ...children) => {
  const node = new El(tag, attrs || {});
  node.append(children);
  Object.entries((attrs && attrs.on) || {}).forEach(([kind, run]) => node.addEventListener(kind, run));
  return node;
};
const memory = new Map();
const storage = {getItem: (key) => (memory.has(key) ? memory.get(key) : null), setItem: (key, value) => { memory.set(key, value); }};
const window = {innerWidth: 1366, innerHeight: 800, setTimeout: () => 0, clearTimeout: () => null, addEventListener: () => null, removeEventListener: () => null, localStorage: storage};
const context = {
  El, h, window, console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, WeakMap, WeakSet, RegExp, Promise, Error,
  document: {body: new El("body"), activeElement: null, querySelectorAll: () => []},
  CSS: {supports: () => true}, Event: class { constructor(type) { this.type = type; } }, fetch: () => new Promise(() => null),
  TO_ONE: [["post", "Post"], ["call", "Call"]], TO_ALL: [["broadcast", "Broadcast"]], CLASSES: {post: "Post", call: "Call"},
  STORE: {sent: "kvb-orchestrator.radio-sent", answers: "kvb-orchestrator.answers", forgotten: "kvb-orchestrator.answers-forgotten", comments: "kvb-orchestrator.match-comments"},
  HUMAN: "Operator", PRESENCE: {}, revealed: String, titleOf: (row) => row.title, people: () => ({}), nameOf: (key) => key,
  state: {speech: {seconds: 30}, silence: null, messages: [], presence: {}, tasks: [], reasons: []}, ui: {agent: null},
  icon: (name) => h("svg", {icon: name}), named: (label, hint) => ({title: hint || label, "aria-label": label}), when: (ts) => h("time", {}, `at ${ts}`),
  toast: () => null, fieldMarkFollow: () => null, fieldMarkBind: () => null, Panels: {HOSTS: "[data-pin]"},
  micButton: () => h("button", {type: "button", class: "mic"}), attachWire: () => null, attachRow: () => h("div", {class: "attach-row"}),
  attachPicker: () => [h("input", {type: "file", class: "mic-attach-file"}), h("button", {type: "button", class: "mic-attach"})],
};
vm.createContext(context);
vm.runInContext(`${sources.join("\n")}
globalThis.probe = {answerKeep, answerRead, answerKey, historyBind, answerRecall, answerCloud, micFrame, slash};`, context);
const P = context.probe;
const key = (field, name, extra) => field.fire("keydown", {key: name, ...extra}).defaultPrevented;
const list = () => (P.slash.box ? P.slash.box.children.map((option) => option.attrs.title || "") : null);
const out = {};
P.answerKeep("comment", "rebase first");
P.answerKeep("stream-search", "agent:Main");
P.answerKeep("stream-search", "kind:radio");
out.comment = P.answerRead("comment").map((row) => row.text);
out.search = P.answerRead("stream-search").map((row) => row.text);

const search = h("input", {type: "search", "data-history": "stream-search"});
const frame = P.micFrame(search, []);
out.line = frame.children.map((node) => node.attrs.class);
search.focus();
search.value = "";
out.up = [key(search, "ArrowUp"), search.value];
out.up2 = [key(search, "ArrowUp"), search.value];
search.value = "";
out.ctrlR = key(search, "r", {ctrlKey: true});
out.list = list();
out.enter = [key(search, "Enter"), search.value, list()];

const tool = h("input", {type: "text", "data-history": "rule-tool"});
P.historyBind(tool);
tool.value = " Bash ";
tool.fire("change");
out.changeKept = P.answerRead("rule-tool").map((row) => row.text);
const reject = h("textarea", {rows: 6, "data-history": "comment"});
P.historyBind(reject);
reject.value = "typed, not sent";
reject.fire("change");
out.commentOnChange = P.answerRead("comment").map((row) => row.text);

P.answerKeep("deny", "make the gate green first");
const roomy = h("textarea", {rows: 3, "data-history": "deny"});
const sheet = h("div", {}, roomy);
P.historyBind(roomy);
out.roomy = sheet.children.map((node) => [node.tag, node.attrs.class || ""]);
out.roomyChips = sheet.children[0].children.map((chip) => chip.attrs["data-answer"]);
const low = h("textarea", {rows: 2, "data-history": "deny"});
const lowBox = h("div", {}, low);
P.historyBind(low);
out.low = lowBox.children.map((node) => node.tag);
const line = h("input", {type: "text", "data-history": "deny"});
const lineBox = h("div", {}, line);
P.historyBind(line);
out.oneLine = lineBox.children.map((node) => node.tag);
const clouded = h("textarea", {rows: 6, "data-history": "deny"});
const cloudedBox = h("div", {}, P.answerCloud(clouded, []), clouded);
P.historyBind(clouded);
out.clouded = cloudedBox.children.map((node) => node.tag);

const radio = h("textarea", {"data-history": "radio"});
out.radio = [P.answerRecall(radio), Object.keys(radio.listeners)];
const plain = h("input", {type: "text"});
out.plain = [P.answerRecall(plain), Object.keys(plain.listeners)];
out.keys = [...memory.keys()].filter((name) => name.startsWith("kvb-orchestrator.answers")).sort();
console.log(JSON.stringify(out));
"""


def picked(text: str, name: str) -> str:
    found = re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", text, re.MULTILINE | re.DOTALL)
    if found is None:
        raise AssertionError(f"{name} not found")
    return found.group(0)


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: file name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found driving the field kinds, the history keys and the cloud.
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
    sources = [helpers, *(read(name) for name in FILES), *(picked(read(name), part) for name, parts in PICKED.items() for part in parts)]
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(sources), capture_output=True, text=True, timeout=120, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestFieldKinds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_each_kind_keeps_its_own_store_and_the_comment_kind_keeps_the_store_of_req_132(self):
        self.assertEqual(self.data["keys"], ["kvb-orchestrator.answers", "kvb-orchestrator.answers.deny", "kvb-orchestrator.answers.rule-tool", "kvb-orchestrator.answers.stream-search"])
        self.assertEqual(self.data["comment"], ["rebase first"])
        self.assertEqual(self.data["search"], ["kind:radio", "agent:Main"])

    def test_a_one_line_field_gets_the_clock_and_up_recalls_the_latest_answer_of_its_kind(self):
        self.assertEqual(self.data["line"], [None, "answer-recall", "mic"])
        self.assertEqual(self.data["up"], [True, "kind:radio"])
        self.assertEqual(self.data["up2"], [True, "agent:Main"])

    def test_ctrl_r_lists_only_its_kind_and_enter_fills_the_field(self):
        self.assertTrue(self.data["ctrlR"])
        self.assertEqual(self.data["list"], ["kind:radio", "agent:Main"])
        self.assertEqual(self.data["enter"], [True, "kind:radio", None])

    def test_a_change_keeps_the_text_of_a_kind_while_the_comment_kind_keeps_only_what_is_sent(self):
        self.assertEqual(self.data["changeKept"], ["Bash"])
        self.assertEqual(self.data["commentOnChange"], ["rebase first"])

    def test_a_field_of_three_lines_shows_the_cloud_of_its_kind_and_lower_ones_do_not(self):
        self.assertEqual(self.data["roomy"], [["div", "chips answer-cloud"], ["textarea", ""]])
        self.assertEqual(self.data["roomyChips"], ["make the gate green first"])
        self.assertEqual(self.data["low"], ["textarea"])
        self.assertEqual(self.data["oneLine"], ["input"])
        self.assertEqual(self.data["clouded"], ["div", "textarea"])

    def test_the_radio_composer_and_a_field_without_a_kind_get_no_answer_history(self):
        self.assertEqual(self.data["radio"], [None, []])
        self.assertEqual(self.data["plain"], [None, []])

    def test_negative_control_one_store_for_every_kind_offers_a_reject_reason_in_a_search_field(self):
        found = probed({"page-cloud.js": ('(kind === HISTORY_COMMENT ? STORE.answers : `${STORE.answers}.${kind}`)', "STORE.answers")})
        self.assertIn("rebase first", found["search"])
        self.assertIn("rebase first", found["list"])

    def test_negative_control_without_the_room_check_a_one_line_field_gets_a_cloud(self):
        found = probed({"page-cloud.js": ('field.tagName === "TEXTAREA" && Number(field.getAttribute("rows")) >= HISTORY_ROOMY', "true")})
        self.assertEqual(found["oneLine"], ["div", "input"])
        self.assertEqual(found["low"], ["div", "textarea"])


if __name__ == "__main__":
    unittest.main()
