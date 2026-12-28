from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, QUEUE_PAGES, signing, template_files

TEMPLATES = HUB / "templates"
PAGE_FILES = ["page-constants.js", "page-reveal.js", "page-dom.js", "page-face.js", "page-badge.js", "fulltext.js", "queueshares.js", "queuetab.js", "queueclock.js", *QUEUE_PAGES]
RAW = re.compile(r'\bh\("(?:code|pre|kbd|samp)", \{([^{}]*)\}, ([^\n]*)')
NAMED = re.compile(r'class: "[^"]*\b(?:\w*command\w*|\w*cmd\w*)\b', re.IGNORECASE)
FED = re.compile(r"^(?:revealed(?:Lines)?\()?[\w.]*?\b\w*(?:command|cmd)\w*\b", re.IGNORECASE)
HELD = re.compile(r'class: "(?:[^"]*\s)?command(?:\s[^"]*)?"[^{}]*\}, h\("(?:code|pre|kbd|samp)"')
RLO = chr(0x202E)
LONG = "make deploy " + " ".join(f"--flag-{n}=value-{n}" for n in range(40))
JOB = {"id": "test-7", "status": "waiting", "kind": "test", "agent": "Stage", "task": "work/a", "title": "Gate wt1", "cmd": LONG, "workdir": "/repo/wt1", "need_gb": 4,
       "waited_s": 125, "eta_s": 30, "reason": "waits in line behind deploy-1", "log": "/state/logs/test-7.log", "override": False}
PAGE = r"""const fs = require("fs");
const [dir, given] = [process.argv[2], JSON.parse(fs.readFileSync(process.argv[3], "utf8"))];
const source = given.files.map((name) => {
  const text = fs.readFileSync(`${dir}/${name}`, "utf8");
  return given.changes[name] ? text.replace(given.changes[name][0], given.changes[name][1]) : text;
}).join("\n");
class FakeNode {
  constructor(tag) { Object.assign(this, {tag, attrs: {}, nodes: [], parent: null, listeners: {}, hidden: false, style: {setProperty(name, value) { this[name] = value; }}, dataset: {}, computed: {overflowX: "visible", overflowY: "visible"}, scrollWidth: 0, clientWidth: 0, scrollHeight: 0, clientHeight: 0}); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return key in this.attrs ? this.attrs[key] : null; }
  hasAttribute(key) { return key in this.attrs; }
  removeAttribute(key) { delete this.attrs[key]; }
  append(...kids) { for (const kid of kids) { if (kid instanceof FakeNode) { kid.parent = this; } this.nodes.push(kid); } }
  replaceChildren(...kids) { this.nodes = []; this.append(...kids); }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  focus() {}
  closest(selector) {
    const tests = selector.split(",").map((one) => one.trim());
    for (let at = this; at; at = at.parent) {
      if (tests.some((one) => (one.startsWith(".") ? at.className.split(" ").includes(one.slice(1)) : at.tag === one))) {
        return at;
      }
    }
    return null;
  }
  get children() { return this.nodes.filter((kid) => kid instanceof FakeNode); }
  get textContent() { return this.nodes.map((kid) => (kid instanceof FakeNode ? kid.textContent : String(kid))).join(""); }
  get className() { return this.attrs.class || ""; }
  get classList() { return {add: () => null, remove: () => null, toggle: () => null, contains: (name) => this.className.split(" ").includes(name)}; }
}
const record = {shown: [], agents: [], proofs: 0};
const sheet = new FakeNode("div");
sheet.hidden = true;
const stub = new Proxy(function () {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : stub), apply: () => stub});
const provided = {
  document: {createElement: (tag) => new FakeNode(tag), createElementNS: (ns, tag) => new FakeNode(tag), getElementById: (id) => (id === "emoji-bases" ? {textContent: JSON.stringify(given.bases)} : sheet), querySelectorAll: () => [], addEventListener() {}},
  Node: FakeNode, getComputedStyle: (node) => node.computed, state: {people: {}, queue_jobs: given.jobs}, speech: {}, Faces: {SIZE: 24, of: () => ({parts: []})},
  CommandChip: {show: (node, text, shown) => record.shown.push([node.className, text, shown])}, openAgent: (name) => record.agents.push(name),
  proofFor: async () => { record.proofs += 1; return null; },
};
const scope = new Proxy({}, {has: (target, key) => typeof key === "string" && (key in provided || !(key in globalThis)), get: (target, key) => (key === Symbol.unscopables ? undefined : key in provided ? provided[key] : stub)});
const page = new Function("scope", `with (scope) {\n${source}\nreturn {commandChip, queueCard, FullText, QueueTab};\n}`)(scope);
const walk = (node) => (node instanceof FakeNode ? [node, ...node.nodes.flatMap(walk)] : []);
const find = (root, test) => walk(root).find(test);
const classed = (name) => (node) => node.className.split(" ").includes(name);
const fire = (target, type, extra) => {
  const event = {type, target, stopped: false, defaulted: false, stopPropagation() { this.stopped = true; }, preventDefault() { this.defaulted = true; }, ...extra};
  for (let at = target; at && !event.stopped; at = at.parent) {
    event.currentTarget = at;
    (at.listeners[type] || []).forEach((run) => run(event));
  }
  return event;
};
const chipOf = (node) => ({tag: node.tag, cls: node.className, role: node.getAttribute("role"), tabindex: node.getAttribute("tabindex"), popup: node.getAttribute("aria-haspopup"), text: node.textContent, full: node.getAttribute("data-full"), title: node.getAttribute("title")});
const terms = (root) => walk(root).filter((node) => node.tag === "dd" && node.getAttribute("data-term")).map((node) => [node.getAttribute("data-term"), node.textContent]);
(async () => {
  const out = {};
  const P = page;
  const chip = P.commandChip(given.multi, "job-cmd");
  out.chip = chipOf(chip);
  const inline = P.commandChip(given.multi, "in-line");
  out.inline = {...chipOf(inline), stopped: fire(inline, "click").stopped, opened: record.shown.length};
  out.approve = chipOf(P.commandChip(given.multi, "match-command approve"));
  out.click = fire(chip, "click").stopped;
  out.enter = fire(chip, "keydown", {key: "Enter"}).defaulted;
  fire(chip, "keydown", {key: "a"});
  out.shown = record.shown.splice(0);
  Object.assign(chip, {computed: {overflowX: "hidden", overflowY: "hidden"}, scrollWidth: 900, clientWidth: 300});
  const plain = P.commandChip("make lint");
  const long = P.commandChip(given.long);
  Object.assign(long, {computed: {overflowX: "hidden", overflowY: "hidden"}, scrollWidth: 4000, clientWidth: 300});
  out.tooltip = [P.FullText.fullOf(chip), P.FullText.fullOf(plain), P.FullText.fullOf(long)];
  out.details = given.jobs.map((job) => P.QueueTab.details(job));

  const job = given.jobs[0];
  const card = P.queueCard(P.QueueTab.cards([job])[0], job, 1);
  const head = find(card, classed("queue-card-head"));
  const face = find(head, classed("agent-face"));
  out.card = {face: [face.tag, face.className, find(face, (node) => node.getAttribute("data-face") !== null).getAttribute("data-face")], chip: Boolean(find(card, classed("cmd-chip"))), tip: card.getAttribute("title"), focusable: card.getAttribute("tabindex")};
  const opened = () => !sheet.hidden;
  out.routes = {};
  out.routes.face = [fire(face, "click").stopped, opened(), record.agents.splice(0)];
  const start = find(card, (node) => node.getAttribute("data-start") === job.id);
  out.routes.start = [fire(start, "click").stopped, opened()];
  await new Promise((done) => setImmediate(done));
  out.routes.proofs = record.proofs;
  fire(find(card, classed("queue-reason")), "click");
  out.routes.card = opened();
  out.sheet = {terms: terms(sheet), chip: chipOf(find(sheet, classed("cmd-chip"))), face: Boolean(find(sheet, classed("agent-face"))), start: Boolean(find(sheet, (node) => node.getAttribute("data-start") === job.id))};
  sheet.hidden = true;
  fire(head, "keydown", {key: "Enter"});
  out.routes.enterInside = opened();
  fire(card, "keydown", {key: "Enter"});
  out.routes.enterCard = opened();
  sheet.hidden = true;
  const ran = given.jobs[1];
  fire(P.queueCard(P.QueueTab.cards([ran])[0], ran, 0), "click");
  out.ran = {terms: terms(sheet), start: Boolean(find(sheet, (node) => node.getAttribute("data-start")))};
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error.stack); process.exit(1); });
"""
HIGHLIGHT = r"""
const vm = require("vm");
const input = JSON.parse(process.argv[1]);
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: [], parentElement: null, listeners: {}, hidden: false, style: {}, text: "", focused: 0, rect: {left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0}});
  }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  hasAttribute(key) { return Object.hasOwn(this.attrs, key); }
  removeAttribute(key) { delete this.attrs[key]; }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  append(...nodes) {
    for (const given of nodes) {
      const node = typeof given === "string" ? {textContent: given} : given;
      node.parentElement = this;
      this.kids.push(node);
    }
  }
  replaceChildren(...nodes) { this.kids = []; this.text = ""; this.append(...nodes); }
  get textContent() { return this.text + this.kids.map((kid) => kid.textContent).join(""); }
  set textContent(value) { this.text = String(value); this.kids = []; }
  contains(node) {
    for (let at = node; at; at = at.parentElement) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }
  getBoundingClientRect() { return this.rect; }
  focus() { this.focused += 1; }
}
const listeners = {};
const body = new El("body");
const document = {body, createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag), addEventListener: (name, run) => (listeners[name] ||= []).push(run)};
const window = {innerWidth: input.room[0], innerHeight: input.room[1], setTimeout: () => 0, clearTimeout: () => null, addEventListener: (name, run) => (listeners[`window:${name}`] ||= []).push(run)};
const out = {};
const sandbox = {document, window, getComputedStyle: () => ({overflowX: "visible", overflowY: "visible"}), navigator: {clipboard: {writeText: async (text) => { out.copied = text; }}}};
vm.runInNewContext(`${input.fulltext}\n${input.code}\nthis.FullText = FullText;\nthis.CommandChip = CommandChip;`, sandbox);
const C = sandbox.CommandChip;
const fire = (name, event) => {
  const sent = {stopped: 0, defaulted: 0, stopPropagation() { this.stopped += 1; }, stopImmediatePropagation() { this.stopped += 1; }, preventDefault() { this.defaulted += 1; }, ...event};
  (listeners[name] || []).forEach((run) => run(sent));
  return sent;
};
(async () => {
  C.boot(document);
  const box = body.kids[0];
  const [text, bar] = box.kids;
  const [copy, close] = bar.kids;
  box.rect = {left: 0, top: 0, right: input.size[0], bottom: input.size[1], width: input.size[0], height: input.size[1]};
  const chip = new El("code");
  chip.rect = {left: input.room[0] - 120, top: 40, right: input.room[0] - 10, bottom: 60, width: 110, height: 20};
  body.append(chip);
  out.before = [C.open(), box.hidden, box.attrs.role];
  C.show(chip, input.raw, input.shown);
  const [left, top] = [parseInt(box.style.left, 10), parseInt(box.style.top, 10)];
  out.shown = {open: C.open(), text: text.textContent, tag: text.tag, focus: text.focused, inside: left >= 0 && top >= 0 && left + input.size[0] <= input.room[0] && top + input.size[1] <= input.room[1],
    icons: bar.kids.map((button) => [button.attrs["aria-label"], button.kids[0].kids[0].attrs.href])};
  copy.listeners.click[0]();
  await new Promise((done) => setImmediate(done));
  out.copy = copy.attrs["aria-label"];
  fire("pointerdown", {target: text});
  fire("pointerdown", {target: chip});
  out.insideStays = C.open();
  const esc = fire("keydown", {key: "Escape"});
  out.esc = {open: C.open(), stopped: esc.stopped, chipFocus: chip.focused};
  out.quietEsc = fire("keydown", {key: "Escape"}).stopped;
  C.show(chip, input.raw, input.shown);
  fire("pointerdown", {target: body});
  out.outside = {open: C.open(), chipFocus: chip.focused};
  C.show(chip, input.raw, input.shown);
  out.reset = copy.attrs["aria-label"];
  close.listeners.click[0]();
  out.close = {open: C.open(), chipFocus: chip.focused};
  C.show(chip, input.raw, input.shown);
  (listeners["window:scroll"] || []).forEach((run) => run({target: body}));
  out.scroll = C.open();
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error.stack); process.exit(1); });
"""


def page_probe(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: per page file an (old, new) replaced once, for a negative control.

    Returns:
        What PAGE found rendering a chip and a queue card and routing clicks on them.
    """
    for name, (old, _) in (changes or {}).items():
        if old not in (TEMPLATES / name).read_text(encoding="utf-8"):
            raise AssertionError(f"{name} lost {old!r}")
    ran = {**JOB, "id": "test-8", "status": "active", "log": "", "workdir": None, "need_gb": None, "reason": ""}
    with tempfile.TemporaryDirectory() as scratch:
        harness, given = Path(scratch) / "harness.js", Path(scratch) / "given.json"
        harness.write_text(PAGE, encoding="utf-8")
        given.write_text(json.dumps({"files": PAGE_FILES, "changes": changes or {}, "bases": sorted(signing.EMOJI_BASES), "jobs": [JOB, ran],
                                     "multi": f"make test{RLO}\n  --fast", "long": LONG}), encoding="utf-8")
        done = subprocess.run(["node", str(harness), str(TEMPLATES), str(given)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-3000:])
    return json.loads(done.stdout)


def highlight_probe(room: tuple[int, int], change: tuple[str, str] | None = None) -> dict:
    """Args:
        room: (width, height) of the window.
        change: (old, new) replaced once in cmdchip.js for a negative control.

    Returns:
        What HIGHLIGHT found opening, copying and closing the highlight beside a chip at the right edge.
    """
    code = (TEMPLATES / "cmdchip.js").read_text(encoding="utf-8")
    if change:
        if change[0] not in code:
            raise AssertionError(f"cmdchip.js lost {change[0]!r}")
        code = code.replace(*change, 1)
    links = (TEMPLATES / "urllinks.js").read_text(encoding="utf-8")
    payload = {"code": f"{links}\n{code}", "fulltext": (TEMPLATES / "fulltext.js").read_text(encoding="utf-8"), "room": list(room), "size": [min(600, room[0] - 20), 200],
               "raw": f"make test{RLO}\n  --fast", "shown": "make test⟨U+202E⟩\n  --fast"}
    done = subprocess.run(["node", "-e", HIGHLIGHT, json.dumps(payload)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def unchipped(texts: dict[str, str]) -> list[str]:
    """Args:
        texts: page script name to source.

    Returns:
        name:line for every h() code, pre, kbd or samp element that draws a command itself: its class names a command,
        its first child is a command value, or it is the first child of a .command box. Such a command wraps or
        overflows instead of going through commandChip().
    """
    found = []
    for name, text in texts.items():
        for number, line in enumerate(text.splitlines(), 1):
            if HELD.search(line) or any(NAMED.search(call.group(1)) or FED.search(call.group(2)) for call in RAW.finditer(line)):
                found.append(f"{name}:{number}")
    return sorted(set(found))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestChip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page_probe()

    def test_the_chip_is_one_monospace_line_with_the_whole_command_as_its_full_text(self):
        chip = self.data["chip"]
        self.assertEqual((chip["tag"], chip["cls"], chip["role"], chip["tabindex"], chip["popup"], chip["title"]), ("code", "cmd-chip job-cmd", "button", "0", "dialog", None))
        self.assertEqual(chip["text"], "make test⟨U+202E⟩ ⏎   --fast")
        self.assertNotIn("\n", chip["text"])
        self.assertEqual(chip["full"], "make test⟨U+202E⟩\n  --fast")

    def test_a_click_and_enter_open_the_highlight_with_the_raw_and_the_shown_command_and_stop_there(self):
        self.assertEqual((self.data["click"], self.data["enter"]), (True, True))
        self.assertEqual(self.data["shown"], [["cmd-chip job-cmd", f"make test{RLO}\n  --fast", "make test⟨U+202E⟩\n  --fast"]] * 2)

    def test_a_chip_in_a_line_is_no_control_and_leaves_the_click_to_its_line(self):
        inline = self.data["inline"]
        self.assertEqual((inline["role"], inline["tabindex"], inline["popup"], inline["stopped"], inline["opened"]), (None, None, None, False, 0))
        self.assertEqual((inline["text"], inline["full"]), (self.data["chip"]["text"], self.data["chip"]["full"]))

    def test_the_tooltip_of_158_shows_the_whole_command_of_a_cut_or_broken_chip_and_nothing_on_a_short_one(self):
        self.assertEqual(self.data["tooltip"], ["make test⟨U+202E⟩\n  --fast", None, LONG])

    def test_a_command_waiting_for_approval_keeps_its_line_breaks_and_its_whole_text(self):
        approve = self.data["approve"]
        self.assertEqual((approve["cls"], approve["text"], approve["full"]), ("cmd-chip match-command approve", "make test⟨U+202E⟩\n  --fast", "make test⟨U+202E⟩\n  --fast"))

    def test_negative_control_an_approval_chip_on_the_one_line_form_hides_its_tail_behind_the_break(self):
        data = page_probe({"page-dom.js": ('whole ? shown : revealed', 'false ? shown : revealed')})
        self.assertEqual(data["approve"]["text"], "make test⟨U+202E⟩ ⏎   --fast")

    def test_negative_control_a_chip_without_its_full_text_leaves_the_tooltip_empty(self):
        data = page_probe({"page-dom.js": ('"cmd-chip", "data-full": shown}', '"cmd-chip"}')})
        self.assertEqual(data["tooltip"], [None, None, None])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestHighlight(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wide = highlight_probe((1920, 1080))
        cls.narrow = highlight_probe((390, 844))

    def test_it_opens_beside_the_chip_inside_the_window_wrapped_and_focused(self):
        for data in (self.wide, self.narrow):
            self.assertEqual(data["before"], [False, True, "dialog"])
            self.assertEqual(data["shown"], {"open": True, "text": "make test⟨U+202E⟩\n  --fast", "tag": "pre", "focus": 1, "inside": True,
                                             "icons": [["Copy", "#bi-clipboard"], ["Close", "#bi-x-lg"]]})

    def test_copy_copies_the_raw_command(self):
        self.assertEqual((self.wide["copied"], self.wide["copy"], self.wide["reset"]), (f"make test{RLO}\n  --fast", "Copied", "Copy"))

    def test_esc_closes_it_alone_and_hands_the_focus_back_a_closed_one_lets_esc_pass(self):
        self.assertTrue(self.wide["insideStays"])
        self.assertEqual(self.wide["esc"], {"open": False, "stopped": 1, "chipFocus": 1})
        self.assertEqual(self.wide["quietEsc"], 0)

    def test_a_press_outside_close_and_a_scroll_close_it(self):
        self.assertEqual(self.wide["outside"], {"open": False, "chipFocus": 1})
        self.assertEqual(self.wide["close"], {"open": False, "chipFocus": 2})
        self.assertFalse(self.wide["scroll"])

    def test_negative_control_without_the_stop_esc_also_closes_the_sheet_under_it(self):
        data = highlight_probe((1920, 1080), ("        event.stopPropagation();\n        event.preventDefault();\n        hide(true);", "        hide(true);"))
        self.assertEqual(data["esc"]["stopped"], 0)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestQueueCard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page_probe()

    def test_the_mini_card_shows_the_agent_face_and_leaves_the_command_to_its_tooltip_and_sheet(self):
        card = self.data["card"]
        self.assertEqual(card["face"], ["button", "agent-face", "Stage"])
        self.assertEqual((card["chip"], card["focusable"]), (False, "0"))
        self.assertIn(LONG, card["tip"].split("\n"))

    def test_the_face_opens_the_agent_start_now_signs_and_neither_opens_the_sheet(self):
        routes = self.data["routes"]
        self.assertEqual(routes["face"], [True, False, ["Stage"]])
        self.assertEqual((routes["start"], routes["proofs"]), ([True, False], 1))

    def test_a_click_or_enter_on_the_card_opens_the_sheet_and_enter_on_a_part_of_it_does_not(self):
        routes = self.data["routes"]
        self.assertEqual((routes["card"], routes["enterInside"], routes["enterCard"]), (True, False, True))

    def drawn(self, terms: list[list[str]], details: list[list[str]]) -> None:
        """Args:
            terms: the [term, text] of every dd of a sheet.
            details: what QueueTab.details() gave for its job.
        """
        self.assertEqual([term for term, _ in terms], [term for term, _ in details])
        self.assertEqual([pair for pair in terms if pair[0] != "Kind"], [pair for pair in details if pair[0] != "Kind"])

    def test_the_sheet_draws_every_detail_row_the_command_chip_the_face_and_start_now(self):
        sheet = self.data["sheet"]
        self.drawn(sheet["terms"], self.data["details"][0])
        self.assertEqual((sheet["chip"]["full"], sheet["face"], sheet["start"]), (LONG, True, True))

    def test_a_running_job_draws_its_detail_rows_and_no_start_now(self):
        self.drawn(self.data["ran"]["terms"], self.data["details"][1])
        self.assertFalse(self.data["ran"]["start"])

    def test_negative_control_a_face_that_lets_its_click_through_opens_the_sheet_too(self):
        data = page_probe({"page-dom.js": ("  const openFrom = (name) => (event) => {\n    event.stopPropagation();\n", "  const openFrom = (name) => (event) => {\n"),
                           "queue/card.js": ('event.target.closest("button, input, select, a, label, summary, .queue-slider")', 'event.target.closest("input, select, a, label, summary, .queue-slider")')})
        self.assertEqual(data["routes"]["face"][:2], [False, True])


class TestStaticCheck(unittest.TestCase):
    def test_no_page_script_draws_a_command_outside_the_chip(self):
        texts = {name: path.read_text(encoding="utf-8") for name, path in template_files(TEMPLATES, ".js")}
        self.assertEqual(unchipped(texts), [])

    def test_negative_control_a_raw_command_added_to_the_queue_sheet_is_found(self):
        source = (TEMPLATES / "queue" / "sheet.js").read_text(encoding="utf-8")
        raw = f'{source.rstrip()}\n      card.command ? h("code", {{}}, revealed(card.command)) : null,\n'
        self.assertEqual(unchipped({"queue/sheet.js": raw}), [f"queue/sheet.js:{len(raw.splitlines())}"])

    def test_negative_control_each_raw_shape_is_found_and_the_chip_is_not(self):
        self.assertEqual(unchipped({"page-x.js": 'h("pre", {class: "match-command"}, h("span", {}, x))'}), ["page-x.js:1"])
        self.assertEqual(unchipped({"page-x.js": 'h("code", {class: "job-cmd", title: x}, x)'}), ["page-x.js:1"])
        self.assertEqual(unchipped({"page-x.js": 'h("code", {}, host.command)'}), ["page-x.js:1"])
        self.assertEqual(unchipped({"page-x.js": 'h("kbd", {}, revealed(job.cmd))'}), ["page-x.js:1"])
        self.assertEqual(unchipped({"page-x.js": 'h("div", {class: "command", "data-path": where}, h("code", {}, text))'}), ["page-x.js:1"])
        self.assertEqual(unchipped({"page-x.js": 'commandChip(item.command), h("code", {class: "task-id"}, row.task)'}), [])


if __name__ == "__main__":
    unittest.main()
