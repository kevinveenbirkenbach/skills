from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
NAMES = ("FOCUS_TOP", "HAND_SCROLL_MS", "cardKey", "focusedOn", "focusScroll", "followFile", "drawMatch", "streamSizes", "streamSized")
PROBE = r"""
const vm = require("vm");
const frames = [];
const log = [];
const heads = [];
const body = {
  isConnected: true, top: 0, listeners: [], dataset: {},
  get scrollTop() { return this.top; },
  set scrollTop(value) { this.top = Math.max(0, Math.min(1900, value)); },
  getBoundingClientRect: () => ({top: 0}),
  querySelector: (selector) => (selector === ".match-dots" ? {offsetHeight: 20} : heads.find((head) => selector.endsWith(`[data-page="${head.dataset.page}"]`)) || null),
  querySelectorAll: () => heads,
  addEventListener: (type, listener) => body.listeners.push(listener),
};
[0, 100, 200, 2200].forEach((offset, page) => heads.push({dataset: {page: String(page)}, getBoundingClientRect: () => ({top: offset - body.scrollTop})}));
const sandbox = {
  body, dom: {stack: {isConnected: true}},
  window: {requestAnimationFrame: (frame) => frames.push(frame)}, document: {visibilityState: "visible"}, performance,
  focusSeen: (card) => log.push(`seen ${card.id}`), handScrolled: () => null,
  focusGo: (card, page) => { log.push(`go ${page}`); sandbox.matchView.focus.page = page; },
  matchView: {focus: null, follow: "", dom: null, handAt: -Infinity},
};
vm.runInNewContext(process.argv[1], sandbox);
sandbox.card = {id: "review:7", hash: "h7"};
const run = (source) => vm.runInNewContext(source, sandbox);
const flush = () => frames.splice(0).forEach((frame) => frame());
const scroll = (to) => {
  body.scrollTop = to;
  body.listeners.forEach((listener) => listener());
};
const focusOn = (page, kept = false, top = 0) => {
  body.listeners.length = 0;
  body.top = top;
  sandbox.matchView.focus = {key: "review:7@h7", page, steps: []};
  sandbox.kept = kept;
  run("focusScroll(card, body, kept)");
};
const out = {};
focusOn(3);
out.queued = log.splice(0);
flush();
out.placed = [body.scrollTop, ...log.splice(0)];
sandbox.matchView.handAt = performance.now();
scroll(body.scrollTop);
out.own = log.splice(0);
scroll(150);
out.hand = log.splice(0);
sandbox.document.visibilityState = "hidden";
focusOn(1);
flush();
out.hidden = [body.scrollTop, ...log.splice(0)];
sandbox.document.visibilityState = "visible";
focusOn(1);
body.isConnected = false;
flush();
out.redrawn = [log.splice(0), body.listeners.length];
body.isConnected = true;
focusOn(1, true, 500);
flush();
out.kept = [body.scrollTop, ...log.splice(0)];

const follow = (armed, next) => {
  Object.assign(sandbox.matchView, {follow: armed, focus: null});
  sandbox.next = next;
  run("followFile(next, dom)");
  return [sandbox.matchView.follow, sandbox.matchView.focus && sandbox.matchView.focus.key];
};
out.follow = {
  same: follow("review:1", {id: "review:1", hash: "h1", files: [{path: "a"}]}),
  next: follow("review:1", {id: "review:2", hash: "h2", files: [{path: "b"}]}),
  bare: follow("review:1", {id: "decision:3", hash: "h3", files: []}),
  release: follow("review:1", undefined),
  idle: follow("", {id: "review:2", hash: "h2", files: [{path: "b"}]}),
};
const skipped = (dom) => {
  Object.assign(sandbox.matchView, {follow: "review:1", dom});
  run("drawMatch(true)");
  return sandbox.matchView.follow;
};
out.skipped = [skipped({stack: {isConnected: false}}), skipped(null)];
const pages = (heights) => heights.map((height, page) => ({dataset: {page: String(page)}, style: {}, getBoundingClientRect: () => ({height})}));
const stream = (nodes) => ({querySelectorAll: (selector) => (selector.includes(".match-file") ? nodes.slice(0, -1) : nodes)});
const before = pages([5700, 11300, 300]);
const after = pages([0, 0, 0]);
Object.assign(sandbox, {before: stream(before), after: stream(after)});
run("streamSized(streamSizes(before), after)");
const tall = after.reduce((sum, node, page) => sum + (node.style.containIntrinsicSize ? Number(/(\d+)px/.exec(node.style.containIntrinsicSize)[1]) : page < 2 ? 600 : 300), 0);
out.redraw = [after.map((node) => node.style.containIntrinsicSize || ""), Math.min(6368, tall - 700)];
console.log(JSON.stringify(out));
"""


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-match.js to replace once, a negative control; empty for the file as it is.
        new: its replacement.

    Returns:
        What PROBE found over a focused card's scroll, its seen record and the file-mode mark.
    """
    source = MATCH.read_text(encoding="utf-8")
    if old:
        if old not in source:
            raise AssertionError(f"page-match.js lost {old!r}")
        source = source.replace(old, new, 1)
    parts = []
    for name in NAMES:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFocusScroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_page_counts_nothing_before_its_frame_then_scrolls_as_far_as_the_stream_goes_and_counts_it_seen(self):
        self.assertEqual((self.data["queued"], self.data["placed"]), ([], [1900, "seen review:7"]))

    def test_negative_control_a_record_before_the_frame_counts_a_page_never_painted(self):
        found = probed("    window.requestAnimationFrame(() => {\n      if (!body.isConnected", "    focusSeen(card);\n    window.requestAnimationFrame(() => {\n      if (!body.isConnected")
        self.assertEqual(found["queued"], ["seen review:7"])

    def test_the_summary_after_a_long_last_file_stays_while_a_scroll_by_hand_goes_to_the_file_it_reaches(self):
        self.assertEqual((self.data["own"], self.data["hand"]), ([], ["go 1"]))

    def test_negative_control_the_frames_own_scroll_bounces_the_summary_back_to_the_last_file(self):
        found = probed("Math.abs(body.scrollTop - placed) < 1 || ", "")
        self.assertEqual(found["own"], ["go 2"])

    def test_a_hidden_tab_scrolls_the_page_but_counts_nothing_and_a_redraw_before_the_frame_does_neither(self):
        self.assertEqual((self.data["hidden"], self.data["redrawn"]), ([80], [[], 0]))

    def test_negative_control_a_record_in_a_hidden_tab_counts_a_file_nobody_saw(self):
        found = probed('      if (document.visibilityState === "visible") {', "      if (true) {")
        self.assertEqual(found["hidden"], [80, "seen review:7"])

    def test_a_redraw_of_the_same_page_keeps_where_the_operator_stands_and_still_counts_it_seen(self):
        self.assertEqual(self.data["kept"], [500, "seen review:7"])

    def test_negative_control_a_redraw_that_scrolls_again_jumps_to_the_page_head(self):
        found = probed("kept ? null : body.querySelector(", "body.querySelector(")
        self.assertEqual(found["kept"], [80, "seen review:7"])

    def test_a_redrawn_stream_keeps_each_file_height_so_the_restored_place_is_not_clamped(self):
        self.assertEqual(self.data["redraw"], [["auto 5700px", "auto 11300px", ""], 6368])

    def test_negative_control_a_redrawn_stream_of_placeholders_clamps_the_place_near_the_top(self):
        found = probed("        node.style.containIntrinsicSize = `auto ${sizes.get(node.dataset.page)}px`;\n", "")
        self.assertEqual(found["redraw"], [["", "", ""], 800])

    def test_the_next_card_with_files_opens_in_file_mode_and_every_other_next_card_ends_the_mark(self):
        self.assertEqual(self.data["follow"], {
            "same": ["review:1", None], "next": ["", "review:2@h2"], "bare": ["", None], "release": ["", None], "idle": ["", None],
        })

    def test_negative_control_a_card_without_files_opened_in_file_mode(self):
        found = probed("    if (next && (next.files || []).length) {", "    if (next) {")
        self.assertEqual(found["follow"]["bare"], ["", "decision:3@h3"])

    def test_a_draw_skipped_off_the_page_ends_the_mark(self):
        self.assertEqual(self.data["skipped"], ["", ""])

    def test_negative_control_a_skipped_draw_keeps_the_mark_armed(self):
        found = probed('    if (!dom || !dom.stack.isConnected) {\n      matchView.follow = "";\n', "    if (!dom || !dom.stack.isConnected) {\n")
        self.assertEqual(found["skipped"], ["review:1", "review:1"])


if __name__ == "__main__":
    unittest.main()
