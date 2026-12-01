"""Exercise requirement 131: the composer recalls the operator's own sent messages by arrows, Ctrl+R, 🕘 and Use again."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
FILES = ["shortcuts.js", "mentions.js", "page-composer.js", "page-slash.js", "page-mention.js", "page-radiolog.js", "page-context.js"]
PROBE = r"""
const vm = require("vm");
const sources = JSON.parse(require("fs").readFileSync(0, "utf8"));
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tag, attrs: {}, dataset: {}, children: [], listeners: {}, style: {}, found: {}, parent: null, value: "", title: "", textContent: "", disabled: false, checked: false, hidden: false, selectionStart: 0, selectionEnd: 0, rect: null});
    Object.entries(attrs || {}).forEach(([key, value]) => {
      if (key === "on" || value === null || value === undefined) {
        return;
      }
      if (["value", "title", "hidden"].includes(key)) {
        this[key] = value;
      }
      this.attrs[key] = String(value);
    });
  }
  get options() { return this.children.filter((child) => child instanceof El && child.tag === "option"); }
  adopt(nodes) { nodes.forEach((node) => { if (node instanceof El) { node.parent = this; } }); return nodes; }
  addEventListener(kind, run) { (this.listeners[kind] = this.listeners[kind] || []).push(run); }
  removeEventListener() {}
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  hasAttribute(key) { return Object.hasOwn(this.attrs, key); }
  removeAttribute(key) { delete this.attrs[key]; }
  replaceChildren(...nodes) { this.children = this.adopt(nodes.flat(Infinity)); }
  append(...nodes) { this.children.push(...this.adopt(nodes.flat(Infinity))); }
  prepend(...nodes) { this.children.unshift(...this.adopt(nodes.flat(Infinity))); }
  before(...nodes) { const list = this.parent.children; list.splice(list.indexOf(this), 0, ...this.parent.adopt(nodes)); }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((node) => node !== this); this.parent = null; } }
  focus() { context.document.activeElement = this; }
  querySelector(selector) { return Object.hasOwn(this.found, selector) ? this.found[selector] : null; }
  closest() { return null; }
  matches() { return false; }
  getBoundingClientRect() { return this.rect || {left: 10, right: 310, top: 600, bottom: 660, width: 300, height: 60}; }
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
const h = (tag, attrs, ...children) => {
  const node = new El(tag, attrs || {});
  node.append(children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  Object.entries((attrs && attrs.on) || {}).forEach(([kind, run]) => node.addEventListener(kind, run));
  return node;
};
const log = {sent: [], answer: true, kept: [], closedPopup: 0, spot: 0};
const memory = new Map();
const storage = {getItem: (key) => (memory.has(key) ? memory.get(key) : null), setItem: (key, value) => { memory.set(key, value); log.kept.push(key); }};
const window = {innerWidth: 1366, innerHeight: 800, setTimeout: () => 0, clearTimeout: () => null, setInterval: () => 0, clearInterval: () => null, addEventListener: () => null, removeEventListener: () => null};
let blocked = false;
Object.defineProperty(window, "localStorage", {get: () => {
  if (blocked) {
    throw new Error("SecurityError: storage is off");
  }
  return storage;
}});
const people = {"s-main": {name: "Main 2.0", now: "Main 2.0", names: ["Main 2.0"]}};
const context = {
  El, h, window, console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, WeakMap, WeakSet, RegExp, Promise, Error,
  document: {body: new El("body"), activeElement: null},
  CSS: {supports: () => true}, Event: class { constructor(type) { this.type = type; } }, fetch: () => new Promise(() => null),
  TO_ONE: [["post", "Post"], ["call", "Call"]], TO_ALL: [["newsletter", "Newsletter"], ["broadcast", "Broadcast"], ["mayday", "Mayday"]],
  CLASSES: {post: "Post", call: "Call", newsletter: "Newsletter", broadcast: "Broadcast", mayday: "Mayday"}, STORE: {sent: "kvb-orchestrator.radio-sent"},
  HUMAN: "Operator", PRESENCE: {}, revealed: String, titleOf: (row) => row.title, people: () => people, nameOf: (key) => people[key].now,
  state: {speech: {seconds: 30}, silence: null, messages: [], presence: {}, tasks: []}, ui: {agent: null},
  icon: (name) => h("svg", {icon: name}), named: (label, hint) => ({title: hint || label, "aria-label": label}), caret: () => h("svg", {}), iconBtn: () => h("button", {}),
  actionOf: () => ["clear-mayday", "Cancel mayday", "Lift it?", "Cancel mayday: hint"], micGap: () => "", voiceReplay: () => h("audio", {}),
  when: (ts) => h("time", {}, `at ${ts}`), toast: () => null, fieldMarkFollow: () => null, fieldMarkBind: () => null,
  closePopup: () => { log.closedPopup += 1; }, openSpot: () => { log.spot += 1; }, liveParts: () => [], Panels: {HOSTS: "[data-pin]"},
  micFrame: (field) => {
    const spacer = h("span", {class: "spacer"});
    const mic = h("button", {type: "button", class: "mic"});
    const foot = h("div", {class: "mic-foot"}, spacer, h("button", {type: "button", class: "mic-attach"}), mic);
    foot.found = {":scope > .spacer": spacer, ":scope > button.mic": mic};
    const frame = h("div", {class: "mic-frame"}, field, foot);
    frame.found = {".mic-foot": foot};
    return frame;
  },
};
vm.createContext(context);
vm.runInContext(`${sources.join("\n")}
radioSend = async (message) => {
  log.sent.push(message);
  return log.answer;
};
globalThis.probe = {composerForm, composer, sentRecord, sentValid, sentStep, sentRead, sentKeep, slash, slashBind, slashKeys, ctxSentItems, ctxFound, mentionWire, Shortcuts};`, Object.assign(context, {log}));
const P = context.probe;
const settle = async () => {
  for (let round = 0; round < 10; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const rig = () => {
  const made = P.composerForm();
  P.slashBind(made.text);
  made.text.focus();
  return made;
};
const send = async (made, words, channel, to) => {
  made.text.value = words;
  made.channel.value = channel;
  if (to) {
    made.recipient.append(h("option", {value: to}, to));
    made.recipient.value = to;
  }
  made.form.fire("submit");
  await settle();
};
const look = (made) => ({text: made.text.value, channel: made.channel.value, to: made.recipient.value});
const key = (made, name, extra) => {
  const event = made.text.fire("keydown", {key: name, ...extra});
  return {prevented: event.defaultPrevented, ...look(made)};
};
const list = () => (P.slash.box ? {label: P.slash.box.attrs["aria-label"], kind: P.slash.kind, rows: P.slash.box.children.map((option) => option.children.map(textOf)), left: P.slash.box.style.left, top: P.slash.box.style.top} : null);
const row = (n) => ({text: `note ${n}`, channel: "post", to: "Docs", ts: n});
(async () => {
  const out = {};
  const many = Array.from({length: 205}, (_, n) => row(n)).reduce((rows, entry) => P.sentRecord(rows, entry), []);
  out.bound = [many.length, many[0].text, many[199].text];
  const again = P.sentRecord(P.sentRecord(P.sentRecord([], row(1)), {...row(1), channel: "call"}), {...row(1), ts: 9});
  out.dedup = again.map((entry) => [entry.text, entry.channel, entry.ts]);
  out.valid = P.sentValid([row(3), {text: "  ", channel: "post", to: "Docs", ts: 1}, {text: "x", channel: "post", to: "Docs"}, null, "junk", row(2), {...row(3), ts: 1}]).map((entry) => [entry.text, entry.ts]);
  out.validJunk = [P.sentValid(null), P.sentValid({rows: []}), P.sentValid(Array.from({length: 250}, (_, n) => row(n))).length];

  const made = rig();
  out.foot = made.form.children[0].found[".mic-foot"].children.map((node) => node.attrs.class);
  out.recallTitle = out.foot.length ? made.form.children[0].found[".mic-foot"].children[1].title : "";
  await send(made, "first note", "broadcast", "");
  await send(made, "ask Stage about gate 15", "post", "Stage 2.0");
  log.answer = false;
  await send(made, "never went out", "call", "Docs");
  log.answer = true;
  out.kept = [memory.has("kvb-orchestrator.radio-sent"), JSON.parse(memory.get("kvb-orchestrator.radio-sent")).map((entry) => [entry.text, entry.channel, entry.to])];
  out.sentCount = log.sent.length;
  made.text.value = "";
  made.channel.value = "call";
  made.recipient.value = "Docs";
  out.up1 = key(made, "ArrowUp");
  out.up2 = key(made, "ArrowUp");
  out.up3 = key(made, "ArrowUp");
  out.down1 = key(made, "ArrowDown");
  out.down2 = key(made, "ArrowDown");
  out.down3 = key(made, "ArrowDown");
  made.text.value = "typed text";
  made.text.setSelectionRange(3, 3);
  out.typedUp = key(made, "ArrowUp");
  out.shiftUp = (made.text.value = "", key(made, "ArrowUp", {shiftKey: true}));
  await send(made, "line one\nline two", "post", "Docs");
  made.text.value = "";
  out.multi = key(made, "ArrowUp");
  out.multiCaret = key(made, "ArrowUp");
  made.text.setSelectionRange(0, 0);
  out.multiTop = key(made, "ArrowUp");
  out.arrowsSent = log.sent.length;

  made.text.value = "";
  made.channel.value = "call";
  made.recipient.value = "Docs";
  out.ctrlR = key(made, "r", {ctrlKey: true});
  out.opened = list();
  made.text.value = "gate";
  made.text.dispatchEvent(new context.Event("input"));
  out.filtered = list();
  out.enter = key(made, "Enter");
  out.afterEnter = [list(), log.sent.length];
  made.text.value = "";
  const recall = made.form.children[0].found[".mic-foot"].children[1];
  recall.fire("click");
  out.clicked = list() && list().rows.length;
  out.escape = [key(made, "Escape").prevented, list()];
  made.text.value = "zzz";
  key(made, "r", {ctrlKey: true});
  out.none = list();
  key(made, "Escape");
  out.hardReload = key(made, "R", {ctrlKey: true, shiftKey: true}).prevented;
  const other = h("textarea", {"data-skills": ""});
  P.slashBind(other);
  out.otherField = [other.fire("keydown", {key: "r", ctrlKey: true}).defaultPrevented, list()];
  out.global = ["home", "stream", "agents", "artifacts", "tasks", "resources", "inbox", "match", "rules"].map((screen) => P.Shortcuts.find(screen, "Ctrl+r"));
  window.innerWidth = 390;
  made.text.value = "";
  made.text.rect = {left: 10, right: 380, top: 700, bottom: 780, width: 370, height: 80};
  key(made, "r", {ctrlKey: true});
  out.mobile = [(list() || {}).left, (list() || {}).top];
  key(made, "Escape");
  window.innerWidth = 1366;
  made.text.rect = null;
  key(made, "r", {ctrlKey: true});
  out.desktop = [(list() || {}).left, (list() || {}).top];
  key(made, "Escape");

  context.state.messages = [
    {id: "m1", text: "please rebase @s-main", class: "call", to: "Docs", created_ts: 5},
    {id: "m2", text: "disk full", class: "mayday", to: "*", created_ts: 6},
    {id: "m3", text: "main is green", class: "newsletter", to: "*", created_ts: 7},
  ];
  const node = new El("li", {"data-sent": "m1"});
  out.found = P.ctxFound(node).map((seen) => [seen.kind, seen.id]);
  const items = P.ctxSentItems(node, "m1");
  out.items = items.map((item) => item.label);
  made.text.value = "";
  made.channel.value = "post";
  context.spotDom = {speak: {channel: made.channel, recipient: made.recipient, text: made.text}};
  const before = log.sent.length;
  items[0].run();
  out.useAgain = {...look(made), wire: P.mentionWire(made.text), sent: log.sent.length - before, popup: log.closedPopup, spot: log.spot};
  P.ctxSentItems(node, "m3")[0].run();
  out.useAll = look(made);
  out.mayday = P.ctxSentItems(node, "m2").length;
  out.unknown = P.ctxSentItems(node, "nope").length;

  blocked = true;
  P.composer.sent = [];
  P.sentKeep({text: "offline note", channel: "post", to: "Docs", ts: 1});
  out.blocked = P.sentRead().map((entry) => entry.text);
  blocked = false;
  console.log(JSON.stringify(out));
})().catch((error) => {
  console.error(error && error.stack || error);
  process.exit(1);
});
"""
STATE_HELPERS = re.compile(r"^  function (?:stored|keep)\(.*?^  }$", re.MULTILINE | re.DOTALL)


def sources(changes: dict[str, tuple[str, str]]) -> list[str]:
    """Args:
        changes: file name to (old, new), one replacement each, for the negative controls.

    Returns:
        The probed sources in load order, page-state.js reduced to its stored() and keep().
    """
    texts = []
    for name in FILES:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        texts.append(text)
    helpers = "\n".join(STATE_HELPERS.findall((TEMPLATES / "page-state.js").read_text(encoding="utf-8")))
    return [helpers, *texts]


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: as for sources().

    Returns:
        What PROBE found driving a composer with stubbed radioSend and storage.
    """
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(sources(changes)), capture_output=True, text=True, timeout=120, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


FIRST = {"text": "first note", "channel": "broadcast"}
GATE = {"text": "ask Stage about gate 15", "channel": "post", "to": "Stage 2.0"}


class TestSentStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_store_keeps_the_newest_200_and_one_entry_per_text_channel_and_recipient(self):
        self.assertEqual(self.data["bound"], [200, "note 204", "note 5"])
        self.assertEqual(self.data["dedup"], [["note 1", "post", 9], ["note 1", "call", 1]])

    def test_a_tampered_store_reads_as_its_valid_rows_deduplicated_and_bounded(self):
        self.assertEqual(self.data["valid"], [["note 3", 3], ["note 2", 2]])
        self.assertEqual(self.data["validJunk"], [[], [], 200])

    def test_only_a_successful_send_is_recorded_and_kept_in_the_browser(self):
        kept, rows = self.data["kept"]
        self.assertTrue(kept)
        self.assertEqual(rows, [["ask Stage about gate 15", "post", "Stage 2.0"], ["first note", "broadcast", "*"]])
        self.assertEqual(self.data["sentCount"], 3)

    def test_without_storage_the_history_still_holds_for_the_page(self):
        self.assertEqual(self.data["blocked"], ["offline note"])

    def test_the_store_key_lives_in_the_page_constants(self):
        self.assertIn('sent: "kvb-orchestrator.radio-sent"', (TEMPLATES / "page-constants.js").read_text(encoding="utf-8"))

    def test_negative_control_without_the_dedup_filter_duplicates_stay(self):
        found = probed({"page-composer.js": ("[entry, ...rows.filter((row) => !sentSame(row, entry))]", "[entry, ...rows]")})
        self.assertEqual(found["dedup"], [["note 1", "post", 9], ["note 1", "call", 1], ["note 1", "post", 1]])

    def test_negative_control_recording_every_attempt_keeps_the_failed_send(self):
        found = probed({"page-composer.js": ("if (sent && CHANNELS.some(([id]) => id === cls)) {", "if (CHANNELS.some(([id]) => id === cls)) {")})
        self.assertEqual(found["kept"][1][0], ["never went out", "call", "Docs"])


class TestArrows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_up_in_the_empty_field_recalls_text_channel_and_recipient_newest_first(self):
        self.assertEqual(self.data["up1"], {"prevented": True, **GATE})
        self.assertEqual({key: self.data["up2"][key] for key in ("prevented", "text", "channel")}, {"prevented": True, **FIRST})
        self.assertEqual(self.data["up3"]["text"], "first note")
        self.assertTrue(self.data["up3"]["prevented"])

    def test_down_steps_back_and_past_the_newest_empties_the_field(self):
        self.assertEqual(self.data["down1"]["text"], GATE["text"])
        self.assertEqual((self.data["down2"]["prevented"], self.data["down2"]["text"]), (True, ""))
        self.assertEqual((self.data["down3"]["prevented"], self.data["down3"]["text"]), (False, ""))

    def test_up_in_a_field_with_typed_text_moves_the_caret_and_changes_nothing(self):
        self.assertEqual(self.data["typedUp"], {"prevented": False, "text": "typed text", "channel": "post", "to": "Stage 2.0"})
        self.assertFalse(self.data["shiftUp"]["prevented"])

    def test_up_below_the_first_line_of_a_recalled_text_moves_the_caret_first(self):
        self.assertEqual((self.data["multi"]["prevented"], self.data["multi"]["text"]), (True, "line one\nline two"))
        self.assertEqual((self.data["multiCaret"]["prevented"], self.data["multiCaret"]["text"]), (False, "line one\nline two"))
        self.assertEqual((self.data["multiTop"]["prevented"], self.data["multiTop"]["text"]), (True, GATE["text"]))

    def test_the_arrows_send_nothing(self):
        self.assertEqual(self.data["arrowsSent"], 4)

    def test_negative_control_without_the_typed_text_guard_up_replaces_typed_text(self):
        found = probed({"page-composer.js": ('if ((value !== "" && !browsing) || !count) {', "if (!count) {")})
        self.assertTrue(found["typedUp"]["prevented"])
        self.assertNotEqual(found["typedUp"]["text"], "typed text")


class TestPopup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_ctrl_r_in_the_field_opens_the_list_of_sent_messages_on_two_lines(self):
        self.assertTrue(self.data["ctrlR"]["prevented"])
        opened = self.data["opened"]
        self.assertEqual((opened["label"], opened["kind"]), ("Sent messages", "history"))
        self.assertEqual([row[0] for row in opened["rows"]], ["line one\nline two", "ask Stage about gate 15", "first note"])
        self.assertEqual([row[1].rsplit(" · ", 1)[0] for row in opened["rows"]], ["Post · Docs", "Post · Stage 2.0", "Broadcast · all"])
        self.assertTrue(all(row[1].rsplit(" · ", 1)[1].startswith("at ") for row in opened["rows"]), opened)

    def test_typing_filters_and_enter_fills_text_channel_and_recipient_and_sends_nothing(self):
        self.assertEqual([row[0] for row in self.data["filtered"]["rows"]], ["ask Stage about gate 15"])
        self.assertEqual(self.data["enter"], {"prevented": True, **GATE})
        self.assertEqual(self.data["afterEnter"], [None, 4])

    def test_the_clock_opens_the_same_list_and_esc_closes_it(self):
        self.assertEqual(self.data["clicked"], 3)
        self.assertEqual(self.data["escape"], [True, None])
        self.assertEqual(self.data["none"]["rows"], [["No sent message matches."]])

    def test_ctrl_r_outside_the_composer_field_is_left_to_the_browser(self):
        self.assertFalse(self.data["hardReload"])
        self.assertEqual(self.data["otherField"], [False, None])
        self.assertEqual(self.data["global"], [None] * 9)

    def test_the_list_fits_a_390_px_screen_and_opens_above_a_field_near_the_bottom(self):
        self.assertEqual(self.data["mobile"], ["8px", "636px"])
        self.assertEqual(self.data["desktop"], ["10px", "664px"])

    def test_the_foot_holds_the_clock_between_the_paperclip_and_the_mic_and_no_other_new_control(self):
        self.assertEqual(self.data["foot"], ["mic-attach", "composer-recall", "mic", "ptt-split", "btn small danger mayday-toggle"])
        self.assertTrue(self.data["recallTitle"].startswith("Sent messages: "), self.data["recallTitle"])
        self.assertTrue(self.data["recallTitle"].endswith(" · Ctrl+R"), self.data["recallTitle"])

    def test_negative_control_a_pick_that_only_sets_the_text_loses_channel_and_recipient(self):
        found = probed({"page-slash.js": ("composerRecall(composer.parts.get(field), row);", "field.value = row.text;")})
        self.assertNotEqual(found["enter"], {"prevented": True, **GATE})

    def test_negative_control_without_the_search_key_ctrl_r_opens_nothing(self):
        found = probed({"shortcuts.js": ('keys: ["Ctrl+r"]', 'keys: ["Ctrl+e"]')})
        self.assertFalse(found["ctrlR"]["prevented"])
        self.assertIsNone(found["opened"])


class TestUseAgain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_right_click_on_an_own_sent_message_offers_use_again(self):
        self.assertIn(["sent", "m1"], self.data["found"])
        self.assertEqual(self.data["items"], ["Use again"])
        self.assertEqual((self.data["mayday"], self.data["unknown"]), (0, 0))

    def test_use_again_fills_text_channel_and_recipient_with_the_agents_named_and_sends_nothing(self):
        self.assertEqual(self.data["useAgain"], {"text": "please rebase @Main 2.0", "channel": "call", "to": "Docs", "wire": "please rebase @s-main", "sent": 0, "popup": 1, "spot": 1})
        self.assertEqual((self.data["useAll"]["text"], self.data["useAll"]["channel"]), ("main is green", "newsletter"))

    def test_stream_and_radio_log_rows_carry_the_ledger_id_of_an_own_message(self):
        self.assertIn('"data-sent": ledger ? ledger.id : null,', (TEMPLATES / "page-stream.js").read_text(encoding="utf-8"))
        self.assertIn('"data-sent": sent ? message.id : null,', (TEMPLATES / "page-radiolog.js").read_text(encoding="utf-8"))
        self.assertIn('{kind: "sent", id: ctxAttr("data-sent"), title: () => "Sent message", items: ctxSentItems},', (TEMPLATES / "page-context.js").read_text(encoding="utf-8"))

    def test_negative_control_without_the_channel_check_use_again_offers_a_mayday(self):
        found = probed({"page-context.js": ("return entry && CHANNELS.some(([channel]) => channel === entry.channel) ?", "return entry ?")})
        self.assertEqual(found["mayday"], 1)


class TestQuietLook(unittest.TestCase):
    def test_the_clock_and_the_list_glow_nowhere(self):
        css = (TEMPLATES / "style-ui.css").read_text(encoding="utf-8")
        lines = [line for line in css.splitlines() if "composer-recall" in line or 'data-kind="history"' in line]
        self.assertEqual(len(lines), 3)
        self.assertFalse([line for line in lines if re.search(r"animation|box-shadow|glow|pulse", line)], lines)


if __name__ == "__main__":
    unittest.main()
