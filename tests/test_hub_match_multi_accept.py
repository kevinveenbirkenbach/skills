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
BLOCKS = ("decisionOf", "cardToggles", "cardOther", "otherBlock", "matchOptions", "refusedHere", "acceptCard", "matchKey", "sudoKey", "acceptHint", "syncAccept", "countAccept", "matchSwipes")
LINES = ("lapsedCard", "acceptsRunning","MATCH_KEYS", "matchShown", "PICK_AT_LEAST_ONE", "cardKey", "OTHER_FIRST", "otherAnswer", "toggledLabels", "pickOnly", "needsPick", "acceptLabel")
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
    this.dataset = {};
  }
  appendChild(kid) { this.kids.push(kid); return kid; }
  get className() { return this.attrs.class || ""; }
  has(name) { return this.className.split(" ").includes(name); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  toggleAttribute(key, force) { if (force) { this.attrs[key] = ""; } else { delete this.attrs[key]; } return Boolean(force); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  addEventListener(name, run) { (this.listeners[name] = this.listeners[name] || []).push(run); }
  fire(name, event) { (this.listeners[name] || []).forEach((run) => run(event || {preventDefault: () => {}})); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  find(name) { return this.all().filter((kid) => kid.has(name)); }
  querySelector() { return null; }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const calls = [];
const accept = h("button", {class: "match-act match-accept"});
const sandbox = {
  h, MatchRisk: {riskOf: () => ""}, Shortcuts: require(process.argv[2]), Answers: require(process.argv[3]), calls, PICKED: "\n", OTHER_LIMIT: 1000,
  shownPick: (label) => label.split("\n").join(", "), revealed: String, revealedLines: String, calledNow: (name) => name, icon: () => null,
  named: (label, hint) => ({title: hint || label, "aria-label": label}), mentionWire: (field) => field.value,
  ui: {screen: "match"}, refusedIds: new Map(), acceptGate: () => ({disabled: false, label: "Accept", hint: ""}),
  matchView: {toggles: new Map(), others: new Map(), decisions: new Map(), front: null, release: null, dom: {stack: {isConnected: true, querySelector: (selector) => (selector === ".match-actions .match-accept" ? accept : null)}}},
  decide: (card, verdict, feedback, label) => calls.push(["decide", card.ref, verdict, label]), toast: (title) => calls.push(["toast", title]),
  rejectCard: (card) => calls.push(["reject", card.ref]), laterCard: (card) => calls.push(["later", card.ref]), undoStep: () => calls.push(["undo"]),
  filesSeen: () => null, unseenOf: () => [], onSummary: () => false,
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
const press = (key) => {
  calls.length = 0;
  const taken = run(`matchKey(${JSON.stringify(key)}, false)`);
  return {taken, calls: [...calls]};
};
const look = () => ({disabled: accept.disabled, title: accept.dataset.tip || ""});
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
const field = other.kids[0];
const chooser = other;
out.dialog = {sends: dialog.find("choice-send").length, submits: other.all().filter((node) => node.attrs.type === "submit").length, pickButtons: dialog.find("option-pick").length, pick: chooser.getAttribute("aria-pressed")};
[2, 0, 1, 1].forEach((index) => buttons[index].fire("click"));
out.toggled = {...look(), pressed: buttons.map((button) => button.getAttribute("aria-pressed")), swipe: typeof run("matchSwipes(multi, false).accept"), lapsed: run("matchSwipes(multi, true).accept")};
out.toggled.key = press("d");
calls.length = 0;
run("matchSwipes(multi, false).accept()");
out.toggled.swiped = [...calls];
[0, 2].forEach((index) => buttons[index].fire("click"));
out.untoggled = {...look(), key: press("d")};
field.fire("focus");
out.focusOnly = chooser.getAttribute("aria-pressed");
field.fire("click");
out.clicked = {...look(), pick: chooser.getAttribute("aria-pressed"), pressed: buttons.map((button) => button.getAttribute("aria-pressed"))};
field.fire("focus");
field.value = "  Keep the old one  ";
field.fire("input");
calls.length = 0;
other.fire("submit");
out.typed = {...look(), submitted: [...calls], key: press("d")};
buttons[1].fire("click");
out.typedToggled = {...look(), key: press("d")};
field.fire("click");
out.other = {...look(), pick: chooser.getAttribute("aria-pressed"), pressed: buttons.map((button) => button.getAttribute("aria-pressed")), key: press("d")};
buttons[0].fire("click");
out.unpicked = {...look(), pick: chooser.getAttribute("aria-pressed")};
buttons[0].fire("click");
field.value = "";
field.fire("input");
out.emptyPicked = {...look(), key: press("d")};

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
const singleButtons = singleDialog.all().filter((node) => node.tag === "button" && node.has("option"));
singleButtons[1].fire("click");
out.single.picked = [...calls];
const singleOther = singleDialog.find("other")[0];
singleOther.kids[0].value = "Neither, wait";
singleOther.kids[0].fire("input");
out.single.pickedByTyping = singleOther.getAttribute("aria-pressed");
calls.length = 0;
singleButtons[0].fire("click");
out.single.refused = [...calls];
out.single.typed = {...look(), key: press("d")};
out.single.other = {...look(), key: press("d")};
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
        found = re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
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

    def test_the_match_dialog_has_no_send_and_no_pick_button_its_other_row_is_the_selectable_field(self):
        self.assertEqual(self.data["dialog"], {"sends": 0, "submits": 0, "pickButtons": 0, "pick": "false"})

    def test_a_focus_alone_such_as_a_redraw_restoring_it_does_not_pick_the_other_row(self):
        self.assertEqual(self.data["focusOnly"], "false")

    def test_clicking_the_other_field_selects_and_paints_the_row_and_clears_the_toggles(self):
        self.assertEqual(self.data["clicked"], {"disabled": True, "title": "Accept: Other is picked but empty: type an answer or unpick it · D", "pick": "true", "pressed": ["false"] * 3})

    def test_accept_sends_exactly_the_two_toggled_options_in_option_order(self):
        toggled = self.data["toggled"]
        picked = "Scratch (Recommended)\nWorktrees (Recommended)"
        self.assertEqual(toggled["pressed"], ["true", "false", "true"])
        self.assertEqual((toggled["disabled"], toggled["title"]), (False, "Accept: Scratch (Recommended), Worktrees (Recommended) (swipe right) · D"))
        self.assertEqual(toggled["key"], {"taken": True, "calls": [["decide", "m", "accept", picked]]})
        self.assertEqual((toggled["swipe"], toggled["lapsed"], toggled["swiped"]), ("function", None, [["decide", "m", "accept", picked]]))

    def test_untoggling_every_option_turns_accept_off_again(self):
        self.assertEqual(self.data["untoggled"], {"disabled": True, "title": "Pick at least one option", "key": {"taken": True, "calls": []}})

    def test_typed_other_text_is_the_answer_and_toggling_an_option_unpicks_it_so_accept_stays_off(self):
        blocked = "Accept: Text stands in Other: pick Other to send it, or clear the field first."
        typed = self.data["typed"]
        self.assertEqual((typed["disabled"], typed["title"], typed["submitted"]), (False, "Accept: Keep the old one (swipe right) · D", []))
        self.assertEqual(typed["key"], {"taken": True, "calls": [["decide", "m", "accept", "Keep the old one"]]})
        found = self.data["typedToggled"]
        self.assertEqual((found["disabled"], found["title"], found["key"]), (True, f"{blocked} · D", {"taken": True, "calls": [["toast", blocked]]}))
        self.assertEqual(self.data["unpicked"], {"disabled": True, "title": f"{blocked} · D", "pick": "false"})

    def test_clicking_the_field_picks_other_again_and_accept_sends_the_trimmed_text(self):
        other = self.data["other"]
        self.assertEqual((other["disabled"], other["title"], other["pick"], other["pressed"]), (False, "Accept: Keep the old one (swipe right) · D", "true", ["false"] * 3))
        self.assertEqual(other["key"], {"taken": True, "calls": [["decide", "m", "accept", "Keep the old one"]]})

    def test_other_picked_while_empty_keeps_accept_off(self):
        empty = "Accept: Other is picked but empty: type an answer or unpick it"
        self.assertEqual(self.data["emptyPicked"], {"disabled": True, "title": f"{empty} · D", "key": {"taken": True, "calls": [["toast", empty]]}})

    def test_the_inbox_row_keeps_its_own_send(self):
        self.assertEqual(self.data["inbox"], {"sends": 1, "before": True, "after": False, "sent": "Scratch (Recommended)\nWorktrees (Recommended)"})

    def test_a_single_choice_card_accepts_and_picks_as_before(self):
        single = self.data["single"]
        self.assertEqual((single["disabled"], single["title"], single["swipe"], single["sends"]), (False, "Accept: main (swipe right) · D", "function", 0))
        self.assertEqual(single["key"], {"taken": True, "calls": [["decide", "s", "accept", "main"]]})
        self.assertEqual(single["picked"], [["decide", "s", "accept", "dev"]])
        self.assertEqual(single["pickedByTyping"], "true")
        self.assertEqual(single["refused"], [["toast", "Pick refused"]])
        self.assertEqual(single["typed"], {"disabled": False, "title": "Accept: Neither, wait (swipe right) · D", "key": {"taken": True, "calls": [["decide", "s", "accept", "Neither, wait"]]}})
        self.assertEqual(self.data["open"], {"disabled": True, "title": "Accept: pick one of its options · D", "swipe": "function", "key": {"taken": True, "calls": [["toast", "Accept: pick one of its options"]]}})

    def test_every_choice_dialog_caller_names_its_toggle(self):
        lines = [*INBOX.read_text(encoding="utf-8").splitlines(), *MATCH.read_text(encoding="utf-8").splitlines()]
        calls = [line for line in lines if re.search(r"choiceDialog\((item|\{)", line)]
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertRegex(call, r"toggled, toggle: card\.multi \? resync : null, otherSelect, |toggled: new Set\(\), toggle: null, ", call)


if __name__ == "__main__":
    unittest.main()
