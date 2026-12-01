"""Exercise requirement 117: Accept on a multi-choice decision card sends the toggled options, and stays off while none is toggled."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
DIALOG = HUB / "templates" / "page-dialog.js"
INBOX = HUB / "templates" / "page-inbox.js"
SHORTCUTS = HUB / "templates" / "shortcuts.js"
ANSWERS = HUB / "templates" / "answers.js"
BLOCKS = ("decisionOf", "cardToggles", "matchOptions", "refusedHere", "acceptCard", "matchKey", "acceptHint", "syncAccept", "matchSwipes")
LINES = ("lapsedCard", "MATCH_KEYS", "PICK_AT_LEAST_ONE", "cardKey", "toggledLabels", "pickOnly", "needsPick", "acceptLabel")
PROBE = r"""
const vm = require("vm");
class El {
  constructor(tag, attrs, kids) {
    this.tag = tag;
    this.kids = kids;
    this.listeners = {};
    this.attrs = {};
    for (const [key, value] of Object.entries(attrs || {})) {
      if (key === "on") {
        Object.entries(value).forEach(([name, run]) => this.addEventListener(name, run));
      } else if (value !== null && value !== undefined && value !== false) {
        this.attrs[key] = value;
      }
    }
    this.disabled = Boolean(this.attrs.disabled);
    this.title = this.attrs.title || "";
    this.value = this.attrs.value || "";
  }
  get className() { return this.attrs.class || ""; }
  has(name) { return this.className.split(" ").includes(name); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  addEventListener(name, run) { (this.listeners[name] = this.listeners[name] || []).push(run); }
  fire(name, event) { (this.listeners[name] || []).forEach((run) => run(event || {preventDefault: () => {}})); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  find(name) { return this.all().filter((kid) => kid.has(name)); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const calls = [];
const accept = h("button", {class: "match-act match-accept"});
const sandbox = {
  h, Shortcuts: require(process.argv[2]), Answers: require(process.argv[3]), calls, PICKED: "\n", OTHER_LIMIT: 1000,
  shownPick: (label) => label.split("\n").join(", "), revealed: String, revealedLines: String, icon: () => null,
  named: (label, hint) => ({title: hint || label, "aria-label": label}), mentionWire: (field) => field.value,
  ui: {screen: "match"}, refusedIds: new Map(),
  matchView: {toggles: new Map(), decisions: new Map(), front: null, release: null, dom: {stack: {isConnected: true, querySelector: (selector) => (selector === ".match-actions .match-accept" ? accept : null)}}},
  decide: (card, verdict, feedback, label) => calls.push(["decide", card.ref, verdict, label]), toast: (title) => calls.push(["toast", title]),
  rejectCard: (card) => calls.push(["reject", card.ref]), laterCard: (card) => calls.push(["later", card.ref]), undoStep: () => calls.push(["undo"]),
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
const press = (key) => {
  calls.length = 0;
  const taken = run(`matchKey(${JSON.stringify(key)}, false)`);
  return {taken, calls: [...calls]};
};
const look = () => ({disabled: accept.disabled, title: accept.title});
const options = ["Scratch (Recommended)", "Logs", "Worktrees (Recommended)"].map((label) => ({label, description: ""}));
const card = (id, more) => ({id: `decision:${id}`, ref: id, hash: "h1", kind: "decision", entry: "decision", blocked: "", blocked_kind: "", stale: false, agent: "s1", ...more});
const out = {};

const multi = card("m", {multi: true, options, recommended: "Scratch (Recommended)\nWorktrees (Recommended)"});
sandbox.multi = multi;
sandbox.matchView.front = multi;
run("syncAccept(matchView.dom.stack.querySelector('.match-actions .match-accept'), multi)");
out.empty = {...look(), label: run("acceptLabel(multi)"), swipe: run("matchSwipes(multi, false).accept"), key: press("d")};
calls.length = 0;
run("acceptCard(multi)");
out.empty.click = [...calls];

const dialog = run("matchOptions(multi)");
const buttons = dialog.all().filter((node) => node.tag === "button" && node.has("option"));
const other = dialog.find("other")[0];
const submit = other.all().find((node) => node.attrs.type === "submit");
out.dialog = {sends: dialog.find("choice-send").length, otherSend: submit.className};
[2, 0, 1, 1].forEach((index) => buttons[index].fire("click"));
out.toggled = {...look(), pressed: buttons.map((button) => button.getAttribute("aria-pressed")), swipe: typeof run("matchSwipes(multi, false).accept"), lapsed: run("matchSwipes(multi, true).accept")};
out.toggled.key = press("d");
calls.length = 0;
run("matchSwipes(multi, false).accept()");
out.toggled.swiped = [...calls];
[0, 2].forEach((index) => buttons[index].fire("click"));
out.untoggled = {...look(), key: press("d")};
other.kids[0].value = "  Keep the old one  ";
calls.length = 0;
other.fire("submit");
out.other = {calls: [...calls], toggles: sandbox.matchView.toggles.size};

let sent = null;
const inbox = run("choiceDialog")({...multi, id: "m2"}, {pick: (label) => { sent = label; }, toggled: new Set(), toggle: null, chosen: "", locked: false, hint: "signs", group: "", other: "Other"});
const inboxSend = inbox.find("choice-send")[0];
const inboxButtons = inbox.all().filter((node) => node.tag === "button" && node.has("option"));
out.inbox = {sends: inbox.find("choice-send").length, before: inboxSend.disabled};
[0, 2].forEach((index) => inboxButtons[index].fire("click"));
out.inbox.after = inboxSend.disabled;
inboxSend.fire("click");
out.inbox.sent = sent;

const single = card("s", {multi: false, options: [{label: "main", description: ""}, {label: "dev", description: ""}], recommended: "main"});
sandbox.single = single;
sandbox.matchView.front = single;
run("syncAccept(matchView.dom.stack.querySelector('.match-actions .match-accept'), single)");
out.single = {...look(), swipe: typeof run("matchSwipes(single, false).accept"), key: press("d")};
calls.length = 0;
const singleDialog = run("matchOptions(single)");
out.single.sends = singleDialog.find("choice-send").length;
singleDialog.all().filter((node) => node.tag === "button" && node.has("option"))[1].fire("click");
out.single.picked = [...calls];
const open = card("o", {multi: false, options: [{label: "main", description: ""}, {label: "dev", description: ""}], recommended: ""});
sandbox.open = open;
sandbox.matchView.front = open;
run("syncAccept(matchView.dom.stack.querySelector('.match-actions .match-accept'), open)");
out.open = {...look(), swipe: typeof run("matchSwipes(open, false).accept"), key: press("d")};
console.log(JSON.stringify(out));
"""


def extracted() -> str:
    source = MATCH.read_text(encoding="utf-8")
    parts = [DIALOG.read_text(encoding="utf-8")]
    for name in BLOCKS:
        found = re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0))
    for name in LINES:
        found = re.search(rf"^  const {name} = .*;$", source, re.MULTILINE)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0))
    return "\n".join(parts)


class TestMatchMultiAccept(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, extracted(), str(SHORTCUTS), str(ANSWERS)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_nothing_toggled_disables_accept_with_its_tooltip_and_d_swipe_and_click_do_nothing(self):
        empty = self.data["empty"]
        self.assertEqual((empty["disabled"], empty["title"], empty["label"]), (True, "Pick at least one option", ""))
        self.assertIsNone(empty["swipe"])
        self.assertEqual(empty["key"], {"taken": True, "calls": []})
        self.assertEqual(empty["click"], [])

    def test_the_match_dialog_has_no_send_and_the_other_send_is_green(self):
        self.assertEqual(self.data["dialog"]["sends"], 0)
        self.assertIn("primary", self.data["dialog"]["otherSend"].split())

    def test_accept_sends_exactly_the_two_toggled_options_in_option_order(self):
        toggled = self.data["toggled"]
        picked = "Scratch (Recommended)\nWorktrees (Recommended)"
        self.assertEqual(toggled["pressed"], ["true", "false", "true"])
        self.assertEqual((toggled["disabled"], toggled["title"]), (False, "Accept: Scratch (Recommended), Worktrees (Recommended) (swipe right) · D"))
        self.assertEqual(toggled["key"], {"taken": True, "calls": [["decide", "m", "accept", picked]]})
        self.assertEqual((toggled["swipe"], toggled["lapsed"], toggled["swiped"]), ("function", None, [["decide", "m", "accept", picked]]))

    def test_untoggling_every_option_turns_accept_off_again(self):
        self.assertEqual(self.data["untoggled"], {"disabled": True, "title": "Pick at least one option", "key": {"taken": True, "calls": []}})

    def test_the_other_send_sends_the_trimmed_typed_text(self):
        self.assertEqual(self.data["other"], {"calls": [["decide", "m", "accept", "Keep the old one"]], "toggles": 0})

    def test_the_inbox_row_keeps_its_own_send(self):
        self.assertEqual(self.data["inbox"], {"sends": 1, "before": True, "after": False, "sent": "Scratch (Recommended)\nWorktrees (Recommended)"})

    def test_a_single_choice_card_accepts_and_picks_as_before(self):
        single = self.data["single"]
        self.assertEqual((single["disabled"], single["title"], single["swipe"], single["sends"]), (False, "Accept: main (swipe right) · D", "function", 0))
        self.assertEqual(single["key"], {"taken": True, "calls": [["decide", "s", "accept", "main"]]})
        self.assertEqual(single["picked"], [["decide", "s", "accept", "dev"]])
        self.assertEqual(self.data["open"], {"disabled": True, "title": "Accept: pick one of its options · D", "swipe": "function", "key": {"taken": True, "calls": [["toast", "Accept: pick one of its options"]]}})

    def test_every_choice_dialog_caller_names_its_toggle(self):
        lines = [*INBOX.read_text(encoding="utf-8").splitlines(), *MATCH.read_text(encoding="utf-8").splitlines()]
        calls = [line for line in lines if re.search(r"choiceDialog\((item|\{)", line)]
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertRegex(call, r"toggled, toggle, |toggled: new Set\(\), toggle: null, ", call)


if __name__ == "__main__":
    unittest.main()
