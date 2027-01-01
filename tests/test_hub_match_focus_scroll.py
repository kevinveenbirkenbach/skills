from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
NAMES = ("FOCUS_TOP", "FOCUS_SETTLE_FRAMES", "HAND_SCROLL_MS", "cardKey", "focusedOn", "focusStart", "focusEnd", "handScrolled", "focusSpy", "focusMark", "pageWords", "focusScroll", "followFile", "parkedLast", "sudoHold", "drawMatch", "streamSizes", "streamSized")
PROBE = r"""
const vm = require("vm");
const frames = [];
const log = [];
const heads = [];
class Element {}
const article = {dataset: {}};
class Body extends Element {
  constructor() {
    super();
    Object.assign(this, {isConnected: true, top: 0, dataset: {}});
  }
  get scrollTop() { return this.top; }
  set scrollTop(value) { this.top = Math.max(0, Math.min(1900, value)); }
  getBoundingClientRect() { return {top: 0}; }
  matches(selector) { return selector === ".match-focus-body"; }
  closest(selector) { return selector === ".match-focus-body" ? this : selector === ".match-card" ? article : null; }
  querySelector(selector) { return selector === ".match-dots" ? {offsetHeight: 20} : heads.find((head) => selector.endsWith(`[data-page="${head.dataset.page}"]`)) || null; }
  querySelectorAll() { return heads; }
}
class Outside extends Element {
  matches() { return false; }
  closest() { return null; }
}
const body = new Body();
class Dot extends Element {
  matches() { return false; }
  closest(selector) { return selector === ".match-dots" ? this : selector === ".match-focus-body" ? body : null; }
}
const stack = {
  isConnected: true, listeners: [],
  addEventListener(type, listener, options) {
    const entry = [type, listener];
    stack.listeners.push(entry);
    options.signal.addEventListener("abort", () => stack.listeners.splice(stack.listeners.indexOf(entry), 1));
  },
};
const shift = {by: 0};
[0, 100, 200, 2200].forEach((offset, page) => heads.push({dataset: {page: String(page)}, getBoundingClientRect: () => ({top: offset + (page ? shift.by : 0) - body.scrollTop})}));
const sandbox = {
  body, Element, AbortController, dom: {stack}, MatchRisk: {riskOf: () => ""},
  window: {requestAnimationFrame: (frame) => frames.push(frame)}, document: {visibilityState: "visible"}, performance,
  focusSeen: (card) => log.push(`seen ${card.id}`), handScrolled: () => null, paintReach: () => null,
  focusGo: (card, page, held) => { log.push(`go ${page}${held ? " held" : ""}`); sandbox.matchView.focus.page = page; },
  matchView: {focus: null, follow: "", dom: null, handAt: -Infinity, front: null, focusDraw: 0},
};
vm.runInNewContext(process.argv[1], sandbox);
const realMark = sandbox.focusMark;
sandbox.focusMark = () => log.push(`mark ${sandbox.matchView.focus.page}`);
sandbox.card = {id: "review:7", hash: "h7"};
sandbox.matchView.front = sandbox.card;
const run = (source) => vm.runInNewContext(source, sandbox);
const flush = () => frames.splice(0).forEach((frame) => frame());
const fire = (type, event) => stack.listeners.filter(([kind]) => kind === type).forEach(([, listener]) => listener(event));
const scroll = (to, target = body) => {
  body.scrollTop = to;
  fire("scroll", {target});
};
const live = () => stack.listeners.filter(([type]) => type === "scroll").length;
const focusOn = (page, kept = false, top = 0) => {
  if (!sandbox.matchView.focus) {
    run("focusStart(card, dom)");
  }
  body.top = top;
  sandbox.matchView.focus.page = page;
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
out.hand = [log.splice(0), sandbox.matchView.focus.page, body.scrollTop];
sandbox.document.visibilityState = "hidden";
focusOn(1);
flush();
out.hidden = [body.scrollTop, ...log.splice(0)];
sandbox.matchView.handAt = performance.now();
scroll(250);
out.hiddenHand = log.splice(0);
sandbox.document.visibilityState = "visible";
focusOn(1);
body.isConnected = false;
flush();
out.redrawn = log.splice(0);
body.isConnected = true;
focusOn(1, true, 500);
flush();
out.kept = [body.scrollTop, ...log.splice(0)];

const fromTop = (event) => {
  focusOn(0);
  flush();
  log.length = 0;
  sandbox.matchView.handAt = -Infinity;
  fire("wheel", event);
  scroll(150);
  return log.splice(0);
};
out.zoom = {ctrl: fromTop({ctrlKey: true, target: body}), plain: fromTop({ctrlKey: false, target: body}), outside: fromTop({ctrlKey: false, target: new Outside()}), dot: fromTop({ctrlKey: false, target: new Dot()})};
focusOn(0);
flush();
log.length = 0;
Object.assign(sandbox.matchView, {handAt: performance.now(), focusDraw: 7});
sandbox.matchView.focus.page = 1;
scroll(40);
out.waiting = [log.splice(0), sandbox.matchView.focus.page];
sandbox.matchView.focusDraw = 0;
scroll(40, new Outside());
out.foreign = log.splice(0);

run("focusEnd()");
out.listeners = [live()];
run("focusStart(card, dom)");
out.listeners.push(live());
for (let draw = 0; draw < 20; draw += 1) {
  run("focusScroll(card, body, true)");
  flush();
}
out.listeners.push(live());
run("focusStart(card, dom)");
out.listeners.push(live());
run("focusEnd()");
out.listeners.push(live(), stack.listeners.length);

const settled = (hand, quiet) => {
  run("focusStart(card, dom)");
  Object.assign(sandbox.matchView, {handAt: -Infinity});
  log.length = 0;
  shift.by = 0;
  body.top = 0;
  sandbox.matchView.focus.page = 2;
  run("focusScroll(card, body, false)");
  flush();
  const first = body.scrollTop;
  if (hand) {
    body.scrollTop = 400;
  }
  for (let frame = 0; frame < quiet; frame += 1) {
    flush();
  }
  shift.by = 526;
  flush();
  flush();
  shift.by = 0;
  run("focusEnd()");
  return [first, body.scrollTop, log.splice(0)];
};
out.settle = {late: settled(false, 0), later: settled(false, 2), hand: settled(true, 0)};

const dots = [0, 1, 2, 3].map(() => {
  const dot = {attrs: {}, setAttribute: (name, value) => { dot.attrs[name] = value; }, removeAttribute: (name) => { delete dot.attrs[name]; }};
  return dot;
});
const markup = (bar) => {
  const words = {children: [], replaceChildren: (...nodes) => { words.children = nodes; }};
  dots.forEach((dot) => { dot.attrs = {}; });
  dots[0].attrs["aria-current"] = "page";
  return {dataset: {page: "0"}, querySelectorAll: () => dots, querySelector: () => words, words, bar};
};
const marked = (page) => {
  const bar = {replaced: null, replaceWith: (node) => { bar.replaced = node; }};
  const view = markup(bar);
  Object.assign(sandbox, {h: (tag, attrs, ...children) => ({tag, text: children.join("")}), revealed: (text) => text, focusBar: (card, alone) => ({page: sandbox.matchView.focus.page, alone}), view, realMark});
  Object.assign(sandbox.matchView, {focus: {key: "review:7@h7", page}, dom: {stack: {querySelector: () => bar}}, ring: {ids: ["review:7", "review:8"]}});
  sandbox.files = {files: [{path: "a.py"}, {path: "b.py"}, {path: "c.py"}]};
  run("realMark(files, view)");
  return [view.dataset.page, view.dataset.summary || "", dots.map((dot) => dot.attrs["aria-current"] || ""), view.words.children.map((node) => (typeof node === "string" ? node : node.text)).join(""), bar.replaced];
};
out.mark = {file: marked(1), summary: marked(3)};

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

Object.assign(sandbox, {
  RELEASE: "release", DAY: 86400, HIDDEN_CARDS: "hidden", state: {now: 0}, githubView: {data: null}, MatchClock: {due: () => false}, matchRefresh: () => 0, fetchMatch: () => null,
  matchOrder: (cards) => cards, githubCards: () => [], settleDrafts: () => null, matchHidden: () => new Set(), veilsShown: () => false, veiledKeys: () => new Set(), hiddenKeys: () => new Set(),
  DIFFS_AHEAD: 5, matchFeed: {unreachable: 0, failed: new Map()}, matchDiff: () => null, showSplit: (cards) => ({open: cards, hidden: 0, filtered: 0}),
  dealt: (split) => split.open, showCounts: () => ({}), waitsHidden: () => 0, releasedRows: () => [], NeedsYou: {front: (order) => order}, deckOrder: (order) => order, ReleaseStates: {cardShows: () => false},
  needsAction: () => true, liveJob: () => null, awaitedOf: () => null, deckSlot: () => null, paintLiveLog: () => null, paintReviews: () => null, matchAnswers: () => null, peeksShown: () => false, sizeMode: () => "normal", IdleDeck: {runs: () => false, acceptGlyphs: () => ""},
  Answers: {pair: () => null}, lapsedCard: () => false, pickOnly: () => false, matchAct: () => ({dataset: {}}), syncAccept: () => null, deckStrip: () => null,
  fadeCard: (node) => node, tintCard: (node) => node, veilButton: () => null, draggable: () => null, focusSwipes: () => null, layersOf: () => [], stripSpots: () => null, glideStrip: () => null, stripScroll: () => null,
  keepDrafts: (root, then) => then(), keepTyping: (root, swap) => swap(), fadeSwap: (box, nodes, around) => around(box, () => null),
});
const front = {id: "review:7", hash: "h7", kind: "commit", files: [{path: "a"}, {path: "b"}, {path: "c"}], blocked: "", blocked_kind: ""};
const turned = (handTo) => {
  log.length = 0;
  body.top = 0;
  const left = {scrollTop: 700};
  const words = {replaceChildren: () => null};
  const old = {dataset: {card: front.id, page: "0"}, classList: {contains: () => false}, querySelector: (selector) => (selector === ".match-page-words" ? words : left), querySelectorAll: (selector) => (selector.includes("match-dot") ? [] : pages([5700, 11300, 300]))};
  const fresh = pages([0, 0, 0]);
  const shown = {dataset: {page: "1"}, isConnected: true, append: () => null, querySelector: (selector) => (selector === ".match-body" ? body : null), querySelectorAll: () => fresh};
  const deck = {stack: {isConnected: true, dataset: {}, querySelector: (selector) => (selector.includes("match-actions") ? null : old)}, count: {}, answer: {}, eye: {paint: () => null}, tally: {}, peeks: {setAttribute: () => null}, decisions: {}};
  Object.assign(sandbox.matchView, {dom: deck, cards: [front], loading: true, decisions: new Map(), order: [front.id], needSkipped: new Set(), parked: new Set(), openBefore: 0, flipped: "", sig: "", hiddenOnly: false,
    revealed: false, lingers: 0, release: null, front, slot: "later", follow: "", ring: {ids: [front.id]}, focus: {key: "review:7@h7", page: handTo, steps: [], dom: deck}});
  if (handTo === 1) {
    Object.assign(sandbox, {old, files: front, focusBar: () => null});
    run("realMark(files, old)");
  }
  Object.assign(sandbox.matchView.focus, {page: 1});
  Object.assign(sandbox, {matchCard: () => shown, focusBar: () => null});
  run("drawMatch(true)");
  const swapped = body.scrollTop;
  flush();
  return [swapped, body.scrollTop, fresh.map((node) => node.style.containIntrinsicSize || "")];
};
out.turn = {hand: turned(1), keyed: turned(0)};
const parked = new Set(["operator:cli"]);
sandbox.order = ["operator:cli", "review:1", "release", "operator:queued"];
sandbox.parked = parked;
out.parked = [run("parkedLast(order, parked)"), run("parkedLast(order, new Set())")];
console.log(JSON.stringify(out));
"""


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-match.js to replace once, a negative control; empty for the file as it is.
        new: its replacement.

    Returns:
        What PROBE found over a focused card's scroll spy, its marker, its listeners and its redraws.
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
        found = probed("    place(FOCUS_SETTLE_FRAMES);", "    focusSeen(card);\n    place(FOCUS_SETTLE_FRAMES);")
        self.assertEqual(found["queued"], ["seen review:7"])

    def test_a_scroll_by_hand_moves_only_the_marker_to_the_file_it_reaches_and_never_the_scroll_nor_a_redraw(self):
        self.assertEqual((self.data["own"], self.data["hand"]), ([], [["mark 1", "seen review:7"], 1, 150]))

    def test_negative_control_the_frames_own_scroll_bounces_the_summary_back_to_the_last_file(self):
        found = probed("Math.abs(body.scrollTop - focus.placed) < 1 || ", "")
        self.assertEqual(found["own"], ["mark 2", "seen review:7"])

    def test_a_ctrl_wheel_zoom_a_wheel_outside_the_stream_and_a_pointer_on_the_dot_row_move_no_marker_while_a_plain_wheel_does(self):
        self.assertEqual(self.data["zoom"], {"ctrl": [], "plain": ["mark 1", "seen review:7"], "outside": [], "dot": []})

    def test_negative_control_a_dot_click_counted_as_a_scroll_by_hand_moves_the_marker(self):
        found = probed(' && !event.target.closest(".match-dots")', "")
        self.assertEqual(found["zoom"]["dot"], ["mark 1", "seen review:7"])

    def test_negative_control_a_zoom_counted_as_a_scroll_by_hand_moves_the_marker(self):
        found = probed("!event || (!event.ctrlKey && ", "!event || (")
        self.assertEqual(found["zoom"]["ctrl"], ["mark 1", "seen review:7"])

    def test_a_scroll_by_hand_leaves_a_key_turn_waiting_for_its_draw_alone_and_a_foreign_scroll_moves_nothing(self):
        self.assertEqual((self.data["waiting"], self.data["foreign"]), ([[], 1], []))

    def test_negative_control_a_scroll_by_hand_turns_the_page_of_a_pending_d_back(self):
        found = probed(" || matchView.focusDraw || ", " || ")
        self.assertEqual(found["waiting"], [["mark 0", "seen review:7"], 0])

    def test_a_hidden_tab_scrolls_the_page_and_moves_the_marker_but_counts_nothing_and_a_redraw_before_the_frame_does_neither(self):
        self.assertEqual((self.data["hidden"], self.data["hiddenHand"], self.data["redrawn"]), ([80], ["mark 2"], []))

    def test_negative_control_a_record_in_a_hidden_tab_counts_a_file_nobody_saw(self):
        found = probed('      if (first && document.visibilityState === "visible") {', "      if (first) {")
        self.assertEqual(found["hidden"], [80, "seen review:7"])

    def test_a_redraw_of_the_same_page_keeps_where_the_operator_stands_and_still_counts_it_seen(self):
        self.assertEqual(self.data["kept"], [500, "seen review:7"])

    def test_negative_control_a_redraw_that_scrolls_again_jumps_to_the_page_head(self):
        found = probed("kept ? null : body.querySelector(", "body.querySelector(")
        self.assertEqual(found["kept"], [80, "seen review:7"])

    def test_one_scroll_listener_per_focus_none_added_by_20_redraws_and_none_left_once_it_ends(self):
        self.assertEqual(self.data["listeners"], [0, 1, 1, 1, 0, 0])

    def test_negative_control_a_focus_that_never_ends_the_one_before_leaves_its_listeners(self):
        found = probed("    focusEnd();\n    matchView.focusWatch", "    matchView.focusWatch")
        self.assertEqual(found["listeners"][3:], [2, 1, 4])

    def test_a_jump_places_the_head_again_when_the_files_above_it_render_taller_but_never_after_a_hand_scroll(self):
        self.assertEqual(self.data["settle"], {"late": [180, 706, ["seen review:7"]], "later": [180, 706, ["seen review:7"]], "hand": [180, 400, ["seen review:7"]]})

    def test_negative_control_a_single_frame_leaves_the_head_below_the_dots_once_the_files_above_render(self):
        found = probed("        place(left - 1);\n", "")
        self.assertEqual(found["settle"]["late"], [180, 180, ["seen review:7"]])

    def test_the_marker_moves_the_current_dot_the_page_words_the_bar_and_the_card_page(self):
        self.assertEqual(self.data["mark"], {
            "file": ["1", "", ["", "page", "", ""], "2/3 b.py", {"page": 1, "alone": False}],
            "summary": ["3", "true", ["", "", "", "page"], "Summary of 3 files", {"page": 3, "alone": False}],
        })

    def test_a_redraw_after_a_hand_scroll_keeps_the_place_and_every_file_height_while_a_key_turn_scrolls_to_the_page_head(self):
        self.assertEqual(self.data["turn"], {"hand": [700, 700, ["auto 5700px", "auto 11300px", "auto 300px"]], "keyed": [0, 80, ["", "", ""]]})

    def test_negative_control_a_marker_that_leaves_the_card_page_makes_the_next_redraw_jump_to_the_page_head(self):
        found = probed("    article.dataset.page = String(page);\n", "")
        self.assertEqual(found["turn"]["hand"], [0, 80, ["", "", ""]])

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

    def test_a_parked_cli_only_card_goes_behind_every_other_card_and_the_release_card(self):
        self.assertEqual(self.data["parked"], [["review:1", "release", "operator:queued", "operator:cli"], ["operator:cli", "review:1", "release", "operator:queued"]])


if __name__ == "__main__":
    unittest.main()
