"""Exercise requirement 137: one notice() with an X, a ×N merge, a timeout by tone, Close all and Esc."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

DOM = HUB / "templates" / "page-dom.js"
PROBE = r"""
const vm = require("vm");
class Node {}
class El extends Node {
  constructor(tag) {
    super();
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {}, kids: [], parentElement: null, listeners: {}, dataset: {}, style: {}, hidden: false});
    this.classList = {contains: (name) => (this.attrs.class || "").split(" ").includes(name)};
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
    if (key === "hidden") {
      this.hidden = true;
    }
    if (key.startsWith("data-")) {
      this.dataset[key.slice(5).replace(/-(\w)/g, (_, char) => char.toUpperCase())] = String(value);
    }
  }
  addEventListener(name, run) {
    (this.listeners[name] ||= []).push(run);
  }
  adopt(node, first) {
    if (node instanceof El) {
      node.remove();
      node.parentElement = this;
    }
    this.kids[first ? "unshift" : "push"](node);
  }
  append(...nodes) {
    nodes.forEach((node) => this.adopt(node, false));
  }
  prepend(...nodes) {
    [...nodes].reverse().forEach((node) => this.adopt(node, true));
  }
  replaceWith(node) {
    const parent = this.parentElement;
    node.remove();
    parent.kids[parent.kids.indexOf(this)] = node;
    node.parentElement = parent;
    this.parentElement = null;
  }
  remove() {
    if (this.parentElement) {
      this.parentElement.kids = this.parentElement.kids.filter((kid) => kid !== this);
      this.parentElement = null;
    }
  }
  get children() {
    return this.kids.filter((kid) => kid instanceof El);
  }
  get isConnected() {
    let at = this;
    while (at.parentElement) {
      at = at.parentElement;
    }
    return at === body;
  }
  get textContent() {
    return this.kids.map((kid) => (typeof kid === "string" ? kid : kid.textContent)).join("");
  }
  set textContent(value) {
    this.kids = [String(value)];
  }
  find(cls) {
    return [this, ...this.children.flatMap((kid) => [kid, ...kid.children.flatMap((deep) => [deep, ...deep.children])])].find((node) => node.classList.contains(cls)) || null;
  }
  click() {
    (this.listeners.click || []).forEach((run) => run({}));
  }
}
const body = new El("body");
let stack = new El("div");
const layer = new El("div");
body.append(stack, layer);
let timers = [];
const context = {
  Node, NS: "svg",
  document: {body, createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag), getElementById: (id) => ({toasts: stack, bubbles: layer})[id] || null},
  window: {
    setTimeout: (run, ms) => timers.push({run, ms, live: true}),
    clearTimeout: (id) => {
      if (timers[id - 1]) {
        timers[id - 1].live = false;
      }
    },
  },
};
vm.createContext(context);
vm.runInContext(process.argv[1], context);
const run = (code) => vm.runInContext(code, context);
const fresh = () => {
  stack = new El("div");
  body.append(stack);
  timers = [];
};
const open = () => stack.children.filter((node) => node.classList.contains("notice"));
const titles = () => open().map((node) => node.find("notice-title").textContent);
const allButton = () => stack.children.find((node) => node.classList.contains("notice-all")) || null;
const elapse = (ms) => timers.filter((timer) => timer.live && timer.ms <= ms).forEach((timer) => {
  timer.live = false;
  timer.run();
});
const found = {};

fresh();
run('toast("Release: 10 decisions: not signed", [], false)');
const first = open()[0];
run('toast("Other", [], true)');
const again = run('toast("Release: 10 decisions: not signed", [], false)');
found.merge = {
  count: open().length, replaced: again !== first && !first.isConnected, counter: again.find("notice-count").textContent, counterHidden: again.find("notice-count").hidden,
  firstHidden: first.find("notice-count").hidden, newest: titles()[titles().length - 1], text: again.textContent,
};
run('toast("Release: 10 decisions: not signed", [], false)');
found.merge.third = open().map((node) => node.find("notice-count").textContent);
run('toast("Release: 10 decisions: not signed", ["other line"], false)');
run('notice({title: "Release: 10 decisions: not signed", tone: "wait", body: []})');
found.mergeApart = open().length;

fresh();
run('toast("Saved", [], true); toast("Failed", ["boom"], false); notice({title: "Undo", tone: "wait", body: []})');
found.timers = timers.filter((timer) => timer.live).map((timer) => timer.ms);
elapse(9000);
found.after9 = titles();
elapse(60000);
found.after60 = titles();

fresh();
run('toast("One", [], false)');
found.allWithOne = allButton() ? allButton().hidden : "missing";
run('toast("Two", [], false); toast("Three", [], false)');
const all = allButton();
found.allWithThree = {hidden: all.hidden, first: stack.children[0] === all, label: all.attrs["aria-label"], text: all.textContent};
all.click();
found.allClicked = {left: open().length, hidden: all.hidden};

fresh();
found.escEmpty = run("noticeShut()");
run('toast("Old", [], false); toast("Middle", [], false); toast("New", [], false)');
found.esc = [run("noticeShut()"), titles()];
run('toast("Old", [], false)');
found.escAfterMerge = [run("noticeShut()"), titles()];

fresh();
let closed = 0;
context.onClose = () => {
  closed += 1;
};
run('toast("A", [], false); notice({title: "B", tone: "bad", onClose}); toast("C", [], false)');
const close = open()[1].find("notice-close");
found.x = {label: close.attrs["aria-label"], icon: close.kids[0].kids[0].attrs.href, tag: close.tagName};
close.click();
close.click();
found.xClosed = {titles: titles(), closed};

fresh();
const bubble = run('notice({title: "Agent A", loose: true, timer: 0, cls: "speech-bubble", attrs: {role: null}, onClose})');
found.loose = {inStack: open().length, parent: bubble.parentElement === null, role: bubble.attrs.role || null, classes: bubble.attrs.class, timers: timers.filter((timer) => timer.live).length};
bubble.find("notice-close").click();
found.loose.closed = closed;

fresh();
const speech = run('notice({title: "Agent B", loose: true, timer: 0, cls: "speech-bubble", onClose})');
layer.append(speech);
run('toast("Beside a bubble", [], false)');
found.beside = {hidden: allButton().hidden};
allButton().click();
Object.assign(found.beside, {left: open().length, bubble: speech.isConnected, closed, after: allButton().hidden});
const fading = run('notice({title: "Agent C", loose: true, timer: 0, cls: "speech-bubble leaving"})');
layer.append(fading);
run('toast("Beside a fading bubble", [], false)');
found.fading = allButton().hidden;
console.log(JSON.stringify(found));
"""
MUTANTS = {
    "merge": ('node.dataset.sig === sig', "false"),
    "tone": ('tone === "good" ? NOTICE_INFO_MS : 0', "NOTICE_INFO_MS"),
    "all": ("noticeShown(stack).length < 2", "noticeShown(stack).length < 99"),
    "esc": ("closeNotice(open[open.length - 1]);", "closeNotice(open[0]);"),
    "x": ('close.addEventListener("click", () => closeNotice(box));', 'close.addEventListener("click", () => (home ? noticeOpen(home) : [box]).forEach(closeNotice));'),
}


def probe(source: str) -> dict:
    """
    Args:
        source: the page-dom.js text to run.

    Returns:
        What PROBE found in it.
    """
    done = subprocess.run(["node", "-e", PROBE, source], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestNotice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = DOM.read_text(encoding="utf-8")
        cls.data = probe(cls.source)
        cls.mutants = {}
        for name, (old, new) in MUTANTS.items():
            if old not in cls.source:
                raise AssertionError(f"mutant {name}: {old!r} is not in page-dom.js")
            cls.mutants[name] = probe(cls.source.replace(old, new, 1))

    def test_a_duplicate_takes_the_open_notices_place_with_its_counter_up_at_the_newest_place(self):
        merge = self.data["merge"]
        self.assertEqual((merge["count"], merge["replaced"], merge["counter"], merge["counterHidden"], merge["firstHidden"]), (2, True, "×2", False, True), merge)
        self.assertEqual(merge["newest"], "Release: 10 decisions: not signed")
        self.assertIn("×2", merge["text"])
        self.assertEqual(merge["third"], ["", "×3"])
        self.assertEqual(self.data["mergeApart"], 4)

    def test_negative_control_without_the_signature_match_duplicates_stack(self):
        self.assertEqual(self.mutants["merge"]["merge"]["count"], 3)

    def test_info_fades_after_9_s_and_errors_and_timers_stay_until_closed(self):
        self.assertEqual(self.data["timers"], [9000])
        self.assertEqual(self.data["after9"], ["Failed", "Undo"])
        self.assertEqual(self.data["after60"], ["Failed", "Undo"])

    def test_negative_control_a_timeout_for_every_tone_takes_the_error_away(self):
        self.assertEqual(self.mutants["tone"]["after60"], [])

    def test_close_all_shows_from_two_notices_above_the_stack_and_closes_every_one(self):
        self.assertTrue(self.data["allWithOne"])
        self.assertEqual(self.data["allWithThree"], {"hidden": False, "first": True, "label": "Close all", "text": "Close all"})
        self.assertEqual(self.data["allClicked"], {"left": 0, "hidden": True})

    def test_close_all_counts_and_closes_the_speech_bubble_beside_a_notice(self):
        self.assertEqual(
            self.data["beside"],
            {"hidden": False, "left": 0, "bubble": False, "closed": 3, "after": True},
        )
        self.assertTrue(self.data["fading"])

    def test_negative_control_a_wrong_threshold_hides_close_all(self):
        self.assertTrue(self.mutants["all"]["allWithThree"]["hidden"])

    def test_esc_closes_the_newest_notice_and_reports_when_there_is_none(self):
        self.assertFalse(self.data["escEmpty"])
        self.assertEqual(self.data["esc"], [True, ["Old", "Middle"]])
        self.assertEqual(self.data["escAfterMerge"], [True, ["Middle"]])

    def test_negative_control_closing_the_oldest_fails_the_esc_check(self):
        self.assertEqual(self.mutants["esc"]["esc"], [True, ["Middle", "New"]])

    def test_the_x_is_a_named_bi_x_lg_button_that_closes_only_its_notice_and_runs_on_close_once(self):
        self.assertEqual(self.data["x"], {"label": "Close", "icon": "#bi-x-lg", "tag": "BUTTON"})
        self.assertEqual(self.data["xClosed"], {"titles": ["A", "C"], "closed": 1})

    def test_negative_control_an_x_that_closes_every_notice_fails_the_check(self):
        self.assertEqual(self.mutants["x"]["xClosed"]["titles"], [])

    def test_a_loose_notice_stays_out_of_the_stack_without_timer_and_its_x_runs_on_close(self):
        self.assertEqual(self.data["loose"], {"inStack": 0, "parent": True, "role": None, "classes": "notice speech-bubble", "timers": 0, "closed": 2})


if __name__ == "__main__":
    unittest.main()
