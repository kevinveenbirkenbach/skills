"""Exercise requirements 123, 235 and 321: focus mode pages through a card's files, W and S step files, D and A judge them, the summary decides with the deck's buttons."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
KEYBOARD = HUB / "templates" / "page-keyboard.js"
SHORTCUTS = HUB / "templates" / "shortcuts.js"
BLOCKS = (
    "frontFiles", "showFile", "matchMicro", "matchKey", "sudoKey", "marksOf", "refusedHere", "judgedOf", "judgeFiles", "focusStart", "focusEnd", "openFocus", "focusGo", "matchFocusQuit", "judgeFile", "undoVerdict", "parkCard",
    "turnPage", "overviewJump", "judgeAll", "focusMoveKey", "focusEnter", "focusToggle", "focusSummary", "onSummary", "focusReject", "summaryActs", "summaryKey", "summaryStep", "focusSwipes", "focusDots", "focusSummaryPage",
    "focusDeck", "sudoHold", "focusBar", "matchAct", "cardBefore", "earlierCard", "turnBack",
)
LINES = (
    "MATCH_KEYS", "MATCH_FOCUS_KEYS", "FOCUS_BUSY", "FOCUS_VERDICTS", "fileComments", "MATCH_SCROLL_SHARE", "lapsedCard", "acceptsRunning","DROP_KINDS", "droppable", "cardKey", "lineWhere", "markLine",
    "focusedOn", "matchShown", "fileHunks", "focusHere", "controlFocused", "pageWords",
)
PROBE = r"""
const vm = require("vm");
class Element {
  constructor(sel) { this.sel = sel; }
  closest(selector) { return this.sel && selector.split(", ").includes(this.sel) ? this : null; }
}
const calls = [];
const body = new Element("");
const scroller = {clientHeight: 400, scrollBy: (options) => calls.push(`scroll ${options.top}`), getBoundingClientRect: () => ({top: 0})};
const h = (tag, attrs, ...children) => ({tag, attrs: attrs || {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false)});
const sandbox = {
  Shortcuts: require(process.argv[2]), MatchRisk: {riskOf: () => ""}, MatchSeen: require(process.argv[3]), MatchHold: require(process.argv[4]), notice: (spec) => calls.push(`notice ${spec.title}`), matchSeenView: (card) => card, Element, ui: {screen: "match"}, calm: {matches: true}, FEEDBACK_LIMIT: 2000, h,
  document: {activeElement: body, body}, AbortController, focusSpy: () => null, marked: [], markVerdicts: (card, paths, verdict) => sandbox.marked.push([card.id, paths, verdict]),
  wentOver: (card) => card.files.map((file) => file.path).filter((path) => !sandbox.unseen.some((file) => file.path === path)),
  matchView: {dom: {stack: {isConnected: true, querySelector: () => sandbox.article, addEventListener: () => null}}, front: null, release: null, focus: null, judged: new Map(), marks: new Map(), files: {card: "", current: "", closed: []},
    order: [], ring: {ids: [], idle: new Set()}, needSkipped: new Set(), parked: new Set(), flying: false},
  article: {dataset: {card: ""}, querySelector: () => scroller, querySelectorAll: () => []},
  toFront: (id) => calls.push(`front ${id}`), toBack: (id) => calls.push(`back ${id}`), drawMatch: () => calls.push("draw"), openDraft: (card, path, line) => calls.push(`draft ${path}:${line}`), undoStep: () => calls.push("undo card"),
  acceptCard: (card) => calls.push(`accept ${card.id}`), laterCard: (card) => calls.push(`later ${card.id}`), opened: [],
  focusGoSoon: (card, page) => sandbox.focusGo(card, page), handScrolled: () => null,
  markOpened: (key, path) => sandbox.opened.push(`${key} ${path}`), matchOpenKey: (card) => card.id, seenSync: () => null,
  seenPages: [], focusSeen: (card) => sandbox.seenPages.push(card.files[sandbox.matchView.focus.page].path), unseen: [], unseenOf: () => sandbox.unseen,
  rejectCard: (card, written) => calls.push(written === undefined ? `reject ${card.id}` : `reject ${card.id} ${JSON.stringify(written)}`),
  syncAccept: (button, card) => Object.assign(button.attrs, {disabled: Boolean(card.blocked), title: "Accept (swipe right) · D"}),
  iconBtn: (name, label, cls, run, hint) => h("button", {type: "button", class: `${cls} icon-only`, title: hint || label, "aria-label": label, on: {click: run}}, h("svg", {icon: name})),
  named: (label, hint) => ({title: hint || label, "aria-label": label}), pill: (words, tone) => h("span", {class: "pill", "data-tone": tone}, words), icon: (name) => h("svg", {icon: name}), revealed: (words) => words,
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
const mv = sandbox.matchView;
const text = (node) => (typeof node === "string" ? node : node && node.children ? node.children.map(text).join("") : "");
const nodes = (node, test) => (node && node.children ? [...(test(node) ? [node] : []), ...node.children.flatMap((child) => nodes(child, test))] : []);
const classed = (name) => (node) => String(node.attrs.class || "").split(" ").includes(name);
const press = (key, ...held) => {
  calls.length = 0;
  const taken = run(`matchKey(${JSON.stringify(key)}, ${held.includes("shift")})`);
  return {taken, calls: [...calls]};
};
const out = {};
const files = Array.from({length: 7}, (_, index) => ({path: `src/f${index + 1}.py`, status: "M", note: index === 5 ? "content withheld" : ""}));
const card = {id: "review:7", hash: "h7", kind: "commit", files, blocked: "", blocked_kind: ""};
sandbox.card = card;
sandbox.files = files;
mv.front = card;
const verdicts = () => Object.fromEntries(run("judgedOf(card)"));
const page = () => (mv.focus ? mv.focus.page : null);

out.enter = {key: press("Enter"), page: page(), focusKey: mv.focus && mv.focus.key, words: text(run("focusDots(card, files, matchView.focus.page)").children[1])};
out.d = {key: press("d"), page: page(), verdicts: verdicts()};
out.a = {key: press("a"), page: page(), verdicts: verdicts()};
out.right = {key: press("ArrowRight"), page: page(), verdicts: verdicts()};
out.left = {key: press("ArrowLeft"), page: page(), verdicts: verdicts()};
press("ArrowLeft");
out.edge = {key: press("ArrowLeft"), page: page()};
out.pageDown = {key: press("PageDown"), page: page(), verdicts: verdicts()};
out.backspace = {key: press("Backspace"), page: page(), verdicts: verdicts()};
out.marked = sandbox.marked.splice(0);
out.shiftD = press("D", "shift");
out.tab = press("Tab");
out.down = press("ArrowDown");
out.enterInside = press("Enter");
out.dots = nodes(run("focusDots(card, files, matchView.focus.page)"), classed("match-dot")).map((dot) => [dot.attrs["data-verdict"], dot.attrs["aria-current"] || ""]);

mv.focus.page = 0;
sandbox.seenPages.length = 0;
for (let step = 0; step < files.length; step += 1) {
  press("d");
}
out.judgedSeen = [...sandbox.seenPages];
out.last ={page: page(), words: text(run("focusDots(card, files, matchView.focus.page)").children[1])};
out.summaryD = press("d"); out.space = [false, true].map((held) => { calls.length = 0; return {taken: run(`matchKey("Space", false, ${held})`), calls: [...calls]}; });
out.summaryA = press("a");
out.summarySkip = press("PageDown");
out.summaryRight = {key: press("ArrowRight"), page: page()};
out.githubSummaryD = run("summaryKey('accept', {...card, github: 'o/r#1'})");
out.swipes = {summary: run("[focusSwipes(card).accept, focusSwipes(card).reject, focusSwipes(card).later].map(Boolean)")};
const buttonsOf = (node) => nodes(node, (child) => child.tag === "button");
const deckOf = (bar) => ({cls: bar.attrs.class, buttons: buttonsOf(bar).map((button) => [button.attrs["aria-label"], button.attrs.class, Boolean(button.attrs.disabled)])});
out.bar = {summary: deckOf(run("focusBar(card, false)")), alone: deckOf(run("focusBar(card, true)")).buttons[1][2]};
const click = (bar, index) => {
  calls.length = 0;
  buttonsOf(bar)[index].attrs.on.click();
  return [...calls];
};
out.bar.clicks = [0, 1, 2].map((index) => click(run("focusBar(card, false)"), index));
const allFine = run("focusSummaryPage(card, files)");
out.allFine = {rows: nodes(allFine, classed("match-focus-row")).map((row) => [row.attrs["data-path"], row.attrs["data-verdict"]]), buttons: buttonsOf(allFine).map(text), verdict: allFine.attrs["data-verdict"]};
const dotsNav = run("focusDots(card, files, matchView.focus.page)");
const back = buttonsOf(dotsNav)[0];
out.cardView = {first: back.attrs.class, label: back.attrs["aria-label"], title: back.attrs.title, beforeDots: dotsNav.children[0].children.map((child) => child.tag)};

mv.focus.page = 0;
out.swipes.file = run("[focusSwipes(card).accept, focusSwipes(card).reject, focusSwipes(card).later].map(Boolean)");
out.fileBar = buttonsOf(run("focusBar(card, false)")).map((button) => button.attrs["aria-label"]);
out.fileCardView = buttonsOf(run("focusDots(card, files, 0)"))[0].attrs["aria-label"];
run("judgedOf(card).set('src/f3.py', 'flag'); judgedOf(card).set('src/f5.py', 'flag'); judgedOf(card).delete('src/f7.py');");
mv.marks.set("review:7@h7", [{id: 1, path: "src/f3.py", line: 0, comment: "split this"}, {id: 2, path: "src/f1.py", line: 4, comment: "rename"}]);
const summary = run("focusSummary(files, judgedOf(card), marksOf(card))");
out.summary = {verdict: summary.verdict, words: summary.words, lines: summary.lines, rows: summary.rows.map((row) => [row.path, row.verdict, row.comments.length])};
mv.focus.page = files.length;
const flagged = run("focusSummaryPage(card, files)");
out.flaggedPage = {
  rows: nodes(flagged, classed("match-focus-row")).map((row) => [row.attrs["data-path"], row.attrs["data-verdict"], text(nodes(row, classed("pill"))[0])]),
  comments: nodes(flagged, classed("match-focus-comments")).map(text),
  buttons: buttonsOf(flagged).map(text),
  verdict: flagged.attrs["data-verdict"],
};
out.rejectSent = click(run("focusBar(card, false)"), 0);
out.rejectKey = press("a").calls;
out.oneComment = run("focusSummary(files.slice(0, 1), new Map([['src/f1.py', 'flag']]), [{path: 'src/f1.py', line: 2, comment: 'x'}]).words");
out.expired = {accept: Boolean(run("summaryActs({...card, id: 'ask:e', blocked: 'it expired', blocked_kind: 'expired'}).accept")),
  cancel: deckOf(run("focusDeck({...card, id: 'ask:e', blocked: 'it expired', blocked_kind: 'expired'}, false)")).buttons[0][2]};
const blocked = run("focusDeck({...card, id: 'review:q', blocked: 'queued on the runner', blocked_kind: 'queued'}, false)");
out.blocked = {cancel: buttonsOf(blocked)[0].attrs.disabled, title: buttonsOf(blocked)[0].attrs["data-tip"], accept: buttonsOf(blocked)[2].attrs.disabled};
calls.length = 0;
back.attrs.on.click();
out.cardViewClick = {calls: [...calls], focus: mv.focus};
mv.focus = {key: "review:7@h7", page: files.length, steps: [], dom: mv.dom};
calls.length = 0;
out.quit = [run("matchFocusQuit()"), mv.focus, [...calls], run("matchFocusQuit()")];
out.kept = verdicts();
out.outsideD = press("d");
out.outsideA = press("a");
out.outsideRight = press("ArrowRight");

sandbox.document.activeElement = new Element("button");
out.busyEnter = {key: press("Enter"), focus: mv.focus};
sandbox.document.activeElement = body;
mv.release = {accept: () => calls.push("release")};
out.releaseEnter = {key: press("Enter"), focus: mv.focus};
mv.release = null;
mv.front = {id: "ask:1", hash: "a1", kind: "ask", files: [], blocked: "", blocked_kind: ""};
out.emptyEnter = {key: press("Enter"), focus: mv.focus};
mv.front = card;
mv.focus = {key: "review:other@h0", page: 0, steps: []};
out.otherCardD = press("d");
mv.focus = null;
calls.length = 0;
run("openFocus(card, 99)");
out.clamped = page();

mv.focus = null;
const opened = () => (mv.focus ? [mv.focus.key, mv.focus.page] : null);
out.eOpen = {key: press("e"), focus: opened()};
out.eClose = {key: press("e"), focus: opened(), kept: verdicts()};
sandbox.document.activeElement = new Element("button");
out.eBusy = {key: press("e"), focus: opened()};
sandbox.document.activeElement = body;
mv.focus = null;
mv.release = {accept: () => calls.push("release")};
out.eRelease = {key: press("e"), focus: opened()};
mv.release = null;
mv.front = {id: "ask:1", hash: "a1", kind: "ask", files: [], blocked: "", blocked_kind: ""};
out.eEmpty = {key: press("e"), focus: opened()};
mv.front = card;
mv.ring = {ids: ["review:7", "review:8", "review:9"], idle: new Set()};
run("openFocus(card, 3)");
sandbox.opened.length = 0;
out.sFocus = {key: press("s"), page: page(), opened: [...sandbox.opened], verdicts: verdicts()};
out.wFocus = {key: press("w"), page: page()};
run("openFocus(card, 0)");
out.wFirst = {key: press("w"), page: page()};
mv.focus = {key: "review:7@h7", page: files.length - 1, steps: []};
out.sLast = {key: press("s"), page: page()};
out.summaryS = {key: press("s"), page: page()};
out.summaryW = {key: press("w"), page: page()};

mv.focus = {key: "review:7@h7", page: files.length, steps: [], dom: mv.dom};
const fiveFine = () => run("judgedOf(card).clear(); files.slice(0, 5).forEach((file) => judgedOf(card).set(file.path, 'fine'));");
fiveFine();
sandbox.unseen = [{path: "src/f6.py"}];
const tabbed = (shift, held) => {
  calls.length = 0;
  const taken = run(`matchKey("Tab", ${shift}, ${held})`);
  return {taken, calls: [...calls], released: mv.focus.released ? [...mv.focus.released] : null, verdicts: verdicts()};
};
out.tabs = [tabbed(false, false), tabbed(true, false), tabbed(false, false), tabbed(false, true), tabbed(false, false)];
mv.focus = {key: "review:7@h7", page: files.length, steps: [], dom: mv.dom};
fiveFine();
sandbox.document.activeElement = new Element("button");
out.tabBusy = tabbed(false, false);
sandbox.document.activeElement = body;
mv.focus.page = 2;
out.tabFile = tabbed(false, false);

mv.focus = {key: "review:7@h7", page: 2, steps: [], dom: mv.dom};
const jumped = (key, ...held) => ({...press(key, ...held), page: page()});
out.overview = [jumped("c"), jumped("c"), jumped(","), jumped(","), jumped("c"), jumped(",")];
mv.focus = {key: "review:7@h7", page: files.length, steps: [], dom: mv.dom};
out.overviewFresh = jumped("c");
mv.focus = null;
out.overviewClosed = press("c");
out.selectClosed = [press("x"), press("X", "shift")];

mv.focus = {key: "review:7@h7", page: 2, steps: [], dom: mv.dom};
sandbox.unseenOf = (shown) => shown.files.filter((file) => file.path === "src/f6.py" || !sandbox.seenPages.includes(file.path));
sandbox.seenPages.length = 0;
sandbox.seenPages.push(...files.filter((file) => file.path !== "src/f6.py" && file.path !== "src/f3.py").map((file) => file.path));
run("judgedOf(card).clear(); judgedOf(card).set('src/f2.py', 'flag');");
out.selectAll = {key: press("x"), verdicts: verdicts(), page: page(), steps: mv.focus.steps.length, unseen: run("unseenOf(card).map((file) => file.path)")};
out.selectAllUndo = {key: press("Backspace"), verdicts: Object.keys(verdicts()).length};
run("matchView.focus.steps.length = 0");
out.selectNone = {key: press("X", "shift"), verdicts: verdicts(), page: page()};
mv.focus.page = files.length;
const sweepButtons = buttonsOf(run("focusSummaryPage(card, files)"));
out.sweepButtons = sweepButtons.map(text);
sweepButtons[0].attrs.on.click();
out.sweepAll = Object.values(verdicts());
sweepButtons[1].attrs.on.click();
out.sweepNone = Object.values(verdicts());

const cli = {id: "operator:cli", hash: "c1", kind: "command", files: files.slice(0, 3), blocked: "run it in your terminal", blocked_kind: "terminal"};
mv.front = cli;
mv.focus = {key: "operator:cli@c1", page: 1, steps: [], dom: mv.dom};
sandbox.unseen = [{path: "src/f3.py"}];
sandbox.seenPages.length = 0;
sandbox.marked.length = 0;
calls.length = 0;
const heldD = [run('matchKey("d", false, true)'), [...calls], [...mv.parked]];
out.park = {held: heldD, key: press("d"), parked: [...mv.parked], follow: mv.follow, marked: [...sandbox.marked], seen: [...sandbox.seenPages], verdicts: Object.fromEntries(run("judgedOf(matchView.front)"))};
console.log(JSON.stringify(out));
"""


def extracted(source: str) -> str:
    """Args:
        source: the text of page-match.js, real or mutated.

    Returns:
        The BLOCKS functions and LINES constants as they stand in it, constants declared with var.
    """
    parts = []
    for name in BLOCKS:
        found = re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0))
    for name in LINES:
        found = re.search(rf"^  const {name} = .*;$", source, re.MULTILINE)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0).replace("const ", "var ", 1))
    return "\n".join(parts)


def probed(source: str, shortcuts: Path = SHORTCUTS) -> dict:
    """Args:
        source: the text of page-match.js, real or mutated.
        shortcuts: the shortcuts.js the probe loads, real or a mutated copy.

    Returns:
        What PROBE found.
    """
    done = subprocess.run(["node", "-e", PROBE, extracted(source), str(shortcuts), str(HUB / "templates" / "matchseen.js"), str(HUB / "templates" / "matchhold.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestMatchFocus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_enter_opens_focus_mode_on_page_one_of_seven(self):
        enter = self.data["enter"]
        self.assertEqual(enter["key"], {"taken": True, "calls": ["draw"]})
        self.assertEqual((enter["page"], enter["focusKey"], enter["words"]), (0, "review:7@h7", "1/7 src/f1.py"))

    def test_d_judges_the_file_fine_and_shows_the_next_page_and_a_flags_it_and_opens_its_comment_field_on_the_same_page(self):
        self.assertEqual(self.data["d"], {"key": {"taken": True, "calls": ["draw"]}, "page": 1, "verdicts": {"src/f1.py": "fine"}})
        self.assertEqual(self.data["a"], {"key": {"taken": True, "calls": ["draft src/f2.py:0"]}, "page": 1, "verdicts": {"src/f1.py": "fine", "src/f2.py": "flag"}})

    def test_the_arrows_turn_pages_without_a_verdict_and_stop_at_the_first(self):
        self.assertEqual(self.data["right"], {"key": {"taken": True, "calls": ["draw"]}, "page": 2, "verdicts": {"src/f1.py": "fine", "src/f2.py": "flag"}})
        self.assertEqual(self.data["left"]["page"], 1)
        self.assertEqual(self.data["left"]["verdicts"], self.data["right"]["verdicts"])
        self.assertEqual(self.data["edge"], {"key": {"taken": True, "calls": []}, "page": 0})

    def test_page_down_skips_a_file_and_backspace_takes_back_the_last_verdict(self):
        self.assertEqual(self.data["pageDown"], {"key": {"taken": True, "calls": ["draw"]}, "page": 1, "verdicts": {"src/f1.py": "fine", "src/f2.py": "flag"}})
        self.assertEqual(self.data["backspace"], {"key": {"taken": True, "calls": ["draw"]}, "page": 1, "verdicts": {"src/f1.py": "fine"}})

    def test_every_verdict_and_its_take_back_goes_to_the_hubs_marks(self):
        self.assertEqual(self.data["marked"], [["review:7", ["src/f1.py"], "fine"], ["review:7", ["src/f2.py"], "flag"], ["review:7", ["src/f2.py"], ""]])

    def test_d_in_the_detail_view_of_a_cli_only_card_judges_the_files_went_over_fine_and_parks_it_without_an_accept(self):
        self.assertEqual(self.data["park"], {
            "held": [True, [], []], "key": {"taken": True, "calls": ["later operator:cli"]}, "parked": ["operator:cli"], "follow": "operator:cli",
            "marked": [["operator:cli", ["src/f1.py", "src/f2.py"], "fine"]], "seen": ["src/f2.py"], "verdicts": {"src/f1.py": "fine", "src/f2.py": "fine"},
        })

    def test_negative_control_without_the_cli_only_branch_d_only_judges_the_page_and_turns_it(self):
        branch = '      if (focused && page === "fine" && matchView.front.blocked_kind === "terminal") {\n        return repeat || parkCard(matchView.front);\n      }\n'
        self.assertIn(branch, self.source)
        found = probed(self.source.replace(branch, "", 1))["park"]
        self.assertEqual((found["key"]["calls"], found["parked"], found["verdicts"]), (["draw"], [], {"src/f2.py": "fine", "src/f3.py": "fine"}))

    def test_inside_focus_no_key_acts_on_the_card(self):
        for key in ("shiftD", "tab", "enterInside"):
            with self.subTest(key=key):
                self.assertEqual(self.data[key], {"taken": False, "calls": []})
        self.assertEqual(self.data["down"], {"taken": True, "calls": ["scroll 100"]})
        every = [call for step in ("d", "a", "right", "left", "pageDown", "backspace") for call in self.data[step]["key"]["calls"]]
        self.assertFalse([call for call in every if call.split()[0] in ("accept", "reject", "later", "undo")], every)

    def test_the_dot_strip_shows_each_verdict_and_the_open_page(self):
        self.assertEqual(self.data["dots"], [["fine", ""], ["open", "page"], *[["open", ""]] * 5, ["summary", ""]])

    def test_on_the_summary_d_stops_a_fresh_space_accepts_a_held_one_not_a_and_page_down_act_as_the_deck_does(self):
        self.assertEqual(self.data["last"], {"page": 7, "words": "Summary of 7 files"})
        self.assertEqual(self.data["summaryD"], {"taken": True, "calls": []})
        self.assertEqual(self.data["space"], [{"taken": True, "calls": ["accept review:7"]}, {"taken": True, "calls": []}])
        self.assertEqual(self.data["summaryA"], {"taken": True, "calls": ['reject review:7 ""']})
        self.assertEqual(self.data["summarySkip"], {"taken": True, "calls": ["later review:7"]})
        self.assertEqual(self.data["summaryRight"], {"key": {"taken": True, "calls": []}, "page": 7})
        self.assertFalse(self.data["githubSummaryD"])
        self.assertEqual(self.data["swipes"], {"summary": [True, True, True], "file": [True, True, False]})

    def test_a_verdict_counts_its_file_seen_on_its_own_page_so_a_key_before_the_next_frame_leaves_none_unseen(self):
        self.assertEqual(self.data["judgedSeen"], [f"src/f{number}.py" for number in range(1, 8)])

    def test_negative_control_a_verdict_that_counts_nothing_leaves_every_file_to_its_draw(self):
        found = probed(self.source.replace("      return false;\n    }\n    focusSeen(card);\n", "      return false;\n    }\n", 1))
        self.assertEqual(found["judgedSeen"], [])

    def test_on_the_summary_tab_releases_the_seen_files_shift_tab_takes_it_back_and_a_fresh_second_tab_accepts(self):
        fine = {f"src/f{number}.py": "fine" for number in range(1, 6)}
        released = {"taken": True, "calls": ["draw"], "released": ["src/f7.py"], "verdicts": {**fine, "src/f7.py": "fine"}}
        self.assertEqual(self.data["tabs"], [
            released,
            {"taken": True, "calls": ["draw"], "released": None, "verdicts": fine},
            released,
            {**released, "calls": []},
            {**released, "calls": ["accept review:7"]},
        ])
        self.assertEqual(self.data["tabBusy"], {"taken": False, "calls": [], "released": None, "verdicts": fine})
        self.assertEqual(self.data["tabFile"], {"taken": False, "calls": [], "released": None, "verdicts": fine})

    def test_negative_control_a_summary_that_hands_tab_to_the_deck_releases_nothing_and_never_accepts(self):
        step = 'if (move === "release" || move === "unrelease") {\n      return summaryStep(move, card, repeat);\n    }\n'
        found = probed(self.source.replace(step, "", 1))
        self.assertEqual([tab["calls"] for tab in found["tabs"]], [[]] * 5)
        self.assertEqual([tab["released"] for tab in found["tabs"]], [None] * 5)

    def test_the_summary_bar_is_the_decks_row_cancel_skip_accept_in_its_places_and_its_body_holds_no_decision_button(self):
        bar = self.data["bar"]
        self.assertIn("match-actions", bar["summary"]["cls"].split())
        self.assertNotIn("match-focus-bar", bar["summary"]["cls"].split())
        self.assertEqual([button[0] for button in bar["summary"]["buttons"]], ["Cancel", "Skip", "Accept"])
        self.assertEqual([button[1].split()[:2] for button in bar["summary"]["buttons"]], [["match-act", "match-reject"], ["match-act", "match-later"], ["match-act", "match-accept"]])
        self.assertEqual([button[2] for button in bar["summary"]["buttons"]], [False, False, False])
        self.assertTrue(bar["alone"])
        self.assertEqual(bar["clicks"], [['reject review:7 ""'], ["later review:7"], ["accept review:7"]])
        self.assertEqual(self.data["fileBar"], ["Flag", "Back", "Next", "Fine"])
        self.assertEqual(self.data["allFine"]["rows"], [[f"src/f{number}.py", "fine"] for number in range(1, 8)])
        self.assertEqual((self.data["allFine"]["buttons"], self.data["allFine"]["verdict"]), (["All fine", "None"], "accept"))
        self.assertEqual(self.data["flaggedPage"]["buttons"], ["All fine", "None"])

    def test_the_card_view_control_sits_left_of_the_dots_on_every_page_and_returns_to_the_card(self):
        view = self.data["cardView"]
        self.assertIn("match-card-view", view["first"].split())
        self.assertEqual(view["label"], "Card view")
        self.assertTrue(view["title"].startswith("Card view"), view)
        self.assertEqual(view["beforeDots"], ["button", "ol"])
        self.assertEqual(self.data["fileCardView"], "Card view")
        self.assertEqual(self.data["cardViewClick"], {"calls": ["draw"], "focus": None})

    def test_a_flagged_summary_cancel_opens_the_reject_with_the_file_comments(self):
        summary = self.data["summary"]
        self.assertEqual((summary["verdict"], summary["words"]), ("reject", "Reject with 3 file comments"))
        self.assertEqual(summary["lines"], ["src/f3.py: split this", "src/f1.py:4: rename", "src/f5.py: flagged"])
        self.assertEqual(summary["rows"][:3], [["src/f1.py", "fine", 1], ["src/f2.py", "fine", 0], ["src/f3.py", "flag", 1]])
        self.assertEqual(summary["rows"][6], ["src/f7.py", "", 0])
        page = self.data["flaggedPage"]
        self.assertEqual(page["rows"][2], ["src/f3.py", "flag", "Flagged"])
        self.assertEqual(page["rows"][6], ["src/f7.py", "open", "Not judged"])
        self.assertEqual(page["comments"], ["src/f1.py:4: rename", "src/f3.py: split this"])
        self.assertEqual(page["verdict"], "reject")
        sent = ['reject review:7 "src/f3.py: split this\\nsrc/f1.py:4: rename\\nsrc/f5.py: flagged"']
        self.assertEqual(self.data["rejectSent"], sent)
        self.assertEqual(self.data["rejectKey"], sent)
        self.assertEqual(self.data["oneComment"], "Reject with 1 file comment")

    def test_a_lapsed_card_has_no_accept_and_a_blocked_card_greys_cancel(self):
        self.assertEqual(self.data["expired"], {"accept": False, "cancel": False})
        self.assertEqual(self.data["blocked"], {"cancel": True, "title": "Cancel: not possible now. queued on the runner · A", "accept": True})

    def test_esc_returns_to_the_whole_card_with_every_verdict_kept_and_the_keys_act_on_the_card_again(self):
        self.assertEqual(self.data["quit"], [True, None, ["draw"], False])
        self.assertEqual(self.data["kept"], {"src/f1.py": "fine", "src/f2.py": "fine", "src/f3.py": "flag", "src/f4.py": "fine", "src/f5.py": "flag", "src/f6.py": "fine"})
        self.assertEqual(self.data["outsideD"], {"taken": True, "calls": ["accept review:7"]})
        self.assertEqual(self.data["outsideA"], {"taken": True, "calls": ["reject review:7"]})
        self.assertEqual(self.data["outsideRight"], {"taken": False, "calls": []})

    def test_enter_on_a_focused_control_the_release_card_or_a_card_without_files_opens_nothing(self):
        for case in ("busyEnter", "releaseEnter", "emptyEnter"):
            with self.subTest(case=case):
                self.assertEqual(self.data[case], {"key": {"taken": False, "calls": []}, "focus": None})

    def test_focus_mode_binds_only_its_own_card(self):
        self.assertEqual(self.data["otherCardD"], {"taken": True, "calls": ["accept review:7"]})
        self.assertEqual(self.data["clamped"], 6)

    def test_negative_control_without_the_focus_branch_d_accepts_the_whole_card(self):
        branch = "if (matchView.focus && focusedOn(matchView.front)) {\n      const focused"
        found = probed(self.source.replace(branch, "if (false) {\n      const focused", 1))
        self.assertEqual(found["d"]["key"]["calls"], ["accept review:7"])

    def test_negative_control_a_summary_blind_to_flags_offers_accept(self):
        flagged = 'const flagged = rows.some((row) => row.verdict === "flag");'
        found = probed(self.source.replace(flagged, "const flagged = false;", 1))
        self.assertEqual((found["summary"]["verdict"], found["summary"]["words"]), ("accept", "Accept"))

    def test_negative_control_an_accept_inside_the_summary_body_is_found(self):
        hint = 'h("p", {class: "muted match-focus-hint"}, hint)'
        found = probed(self.source.replace(hint, 'h("div", {class: "actions"}, h("button", {type: "button", class: "btn primary match-focus-decide"}, "Accept"))', 1))
        self.assertEqual(found["allFine"]["buttons"], ["All fine", "None", "Accept"])

    def test_negative_control_a_summary_without_the_stop_and_the_repeat_guard_accepts_on_d_and_on_a_held_space(self):
        summed = 'const summed = MATCH_FOCUS_KEYS.skip.includes(chord) ? "later" : page === "fine" || page === "accept" ? page : MATCH_KEYS.macro[chord];'
        found = probed(self.source.replace(summed, summed.replace('page === "fine" || ', "", 1), 1).replace('move === "fine" || (move === "accept" && repeat) ? null', 'move === "fine" ? null', 1))
        self.assertEqual((found["summaryD"]["calls"], found["space"][1]["calls"]), (["accept review:7"], ["accept review:7"]))

    def test_e_opens_file_mode_at_the_first_file_and_e_again_closes_it_with_every_verdict_kept(self):
        self.assertEqual(self.data["eOpen"], {"key": {"taken": True, "calls": ["draw"]}, "focus": ["review:7@h7", 0]})
        self.assertEqual(self.data["eClose"], {"key": {"taken": True, "calls": ["draw"]}, "focus": None, "kept": self.data["kept"]})

    def test_e_opens_also_under_a_focused_control_but_the_release_card_or_a_card_without_files_stays_in_card_mode(self):
        self.assertEqual(self.data["eBusy"], {"key": {"taken": True, "calls": ["draw"]}, "focus": ["review:7@h7", 0]})
        for case in ("eRelease", "eEmpty"):
            with self.subTest(case=case):
                self.assertEqual(self.data[case], {"key": {"taken": False, "calls": []}, "focus": None})

    def test_in_file_mode_s_and_w_step_to_the_next_and_previous_file_opened_only_by_its_draw_never_another_card(self):
        self.assertEqual(self.data["sFocus"], {"key": {"taken": True, "calls": ["draw"]}, "page": 4, "opened": [], "verdicts": self.data["kept"]})
        self.assertEqual(self.data["wFocus"], {"key": {"taken": True, "calls": ["draw"]}, "page": 3})
        self.assertEqual(self.data["wFirst"], {"key": {"taken": True, "calls": []}, "page": 0})

    def test_s_after_the_last_file_shows_the_summary_and_stays_on_the_card(self):
        self.assertEqual(self.data["sLast"], {"key": {"taken": True, "calls": ["draw"]}, "page": 7})
        self.assertEqual(self.data["summaryS"], {"key": {"taken": True, "calls": []}, "page": 7})
        self.assertEqual(self.data["summaryW"], {"key": {"taken": True, "calls": ["draw"]}, "page": 6})

    def test_negative_control_without_the_e_dispatch_e_does_nothing(self):
        dispatch = 'if (move === "focusToggle") {\n      return focusToggle();\n    }\n'
        found = probed(self.source.replace(dispatch, "", 1))
        self.assertEqual(found["eOpen"], {"key": {"taken": False, "calls": []}, "focus": None})

    def test_negative_control_a_toggle_without_its_close_branch_reopens_file_mode_instead_of_closing(self):
        close = "if (matchView.focus && focusedOn(matchView.front)) {\n      return matchFocusQuit();\n    }\n"
        found = probed(self.source.replace(close, "", 1))
        self.assertEqual(found["eClose"]["focus"], ["review:7@h7", 0])

    def test_negative_control_without_the_file_steps_w_and_s_in_file_mode_do_nothing(self):
        steps = 'if (move === "cardBefore" || move === "cardAfter") {\n      return turnPage(card, move === "cardAfter" ? 1 : -1);\n    }\n'
        found = probed(self.source.replace(steps, "", 1))
        self.assertEqual((found["sFocus"]["key"], found["wFocus"]["key"]), ({"taken": False, "calls": []},) * 2)

    def test_negative_control_s_stepping_the_card_moves_the_deck_instead_of_the_file(self):
        steps = 'return turnPage(card, move === "cardAfter" ? 1 : -1);'
        found = probed(self.source.replace(steps, "laterCard(card);\n      return true;", 1))
        self.assertEqual(found["sFocus"]["key"]["calls"], ["later review:7"])
        self.assertEqual(found["sFocus"]["page"], 3)

    def test_negative_control_the_old_focus_table_with_skip_on_w_and_undo_on_s_leaves_page_down_and_backspace_dead(self):
        table = SHORTCUTS.read_text(encoding="utf-8")
        skip = 'id: "focus-skip", page: "focus", keys: ["PageDown"]'
        undo = 'id: "focus-undo", page: "focus", keys: ["Backspace"]'
        old = table.replace(skip, 'id: "focus-skip", page: "focus", keys: ["w"]', 1).replace(undo, 'id: "focus-undo", page: "focus", keys: ["s"]', 1)
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "shortcuts.js"
            path.write_text(old, encoding="utf-8")
            found = probed(self.source, path)
        self.assertEqual((found["pageDown"]["key"], found["backspace"]["key"]), ({"taken": False, "calls": []},) * 2)


ESC_PROBE = r"""
const vm = require("vm");
class HTMLElement { constructor(tag) { this.tagName = tag; this.isContentEditable = false; } }
const calls = [];
const menu = (cls, open, hidden) => ({open, hidden, classList: {contains: (name) => name === cls}});
const state = {menus: [], popup: false, list: false, focus: true, notice: false, drawer: false};
const sandbox = {
  HTMLElement, MENUS: "details.menu, .ctx-menu", space: {look: false}, slashOpen: () => state.list, slashClose: () => calls.push("close list"),
  document: {getElementById: () => ({hidden: true}), querySelectorAll: () => state.menus},
  closePalette: () => calls.push("close palette"), closeSheet: () => calls.push("close sheet"), skyLook: () => calls.push("sky"),
  popupDialog: () => ({open: state.popup}), closePopup: () => calls.push("close popup"), closeMenus: () => calls.push("close menus"),
  matchFocusQuit: () => Boolean(state.focus && calls.push("quit focus")), noticeShut: () => Boolean(state.notice && calls.push("close notice")),
  flipBack: () => false, dataDrawerOpen: () => state.drawer, closeDataDrawer: () => calls.push("close drawer"),
};
vm.runInNewContext(process.argv[1], sandbox);
const esc = (menus, popup, target, list, layers, run = "closeTop(target)") => {
  calls.length = 0;
  Object.assign(state, {menus, popup, list: Boolean(list), focus: true, notice: false, drawer: false}, layers || {});
  vm.runInNewContext(run, Object.assign(sandbox, {target}));
  return [...calls];
};
const body = new HTMLElement("BODY");
const field = new HTMLElement("TEXTAREA");
console.log(JSON.stringify({
  list: esc([menu("menu", true, false)], true, body, true),
  menu: esc([menu("menu", true, false)], false, body),
  context: esc([menu("ctx-menu", undefined, false)], false, body),
  contextClosing: esc([menu("ctx-menu", undefined, true)], false, body),
  popup: esc([], true, body),
  bare: esc([menu("menu", false, false)], false, body),
  field: esc([], false, field),
  toast: esc([], false, body, false, {notice: true}),
  toastCardMode: esc([], false, body, false, {notice: true, focus: false}),
  toastField: esc([], false, field, false, {notice: true}), drawer: esc([], false, body, false, {drawer: true}), drawerUnderMenu: esc([menu("menu", true, false)], false, body, false, {drawer: true}),
  global: esc([], false, body, false, null, "SHORTCUT_RUNS.close({target})"),
}));
"""


def esc_probed(source: str) -> dict:
    """Args:
        source: the text of page-keyboard.js, real or mutated.

    Returns:
        What ESC_PROBE found running its menuOpen, textTarget, innerMenuHost and closeTop.
    """
    parts = [re.search(rf"^  const {name} = .*;$", source, re.MULTILINE).group(0).replace("const ", "var ", 1) for name in ("menuOpen", "textTarget")]
    parts += [re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL).group(0) for name in ("innerMenuHost", "closeTop")]
    parts += [re.search(r"^  const SHORTCUT_RUNS = \{.*?^  \};$", source, re.MULTILINE | re.DOTALL).group(0).replace("const ", "var ", 1)]
    done = subprocess.run(["node", "-e", ESC_PROBE, "\n".join(parts)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestEscLayers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = KEYBOARD.read_text(encoding="utf-8")
        cls.data = esc_probed(cls.source)

    def test_esc_with_an_open_menu_or_context_menu_or_popup_closes_only_that(self):
        self.assertEqual(self.data["menu"], ["close menus"])
        self.assertEqual(self.data["context"], ["close menus"])
        self.assertEqual(self.data["popup"], ["close popup"])
        self.assertEqual(self.data["list"], ["close list"])

    def test_the_global_close_key_runs_the_esc_layers_and_negative_control_a_close_key_bound_elsewhere_quits_nothing(self):
        self.assertEqual((self.data["global"], esc_probed(self.source.replace("close: (event) => closeTop(event.target),", "close: () => false,", 1))["global"]), (["quit focus"], []))

    def test_esc_with_nothing_open_quits_focus_mode_but_never_from_a_text_field(self):
        self.assertEqual(self.data["bare"], ["quit focus"])
        self.assertEqual(self.data["contextClosing"], ["quit focus"])
        self.assertEqual(self.data["field"], [])

    def test_esc_with_a_notice_open_returns_to_card_mode_first_and_closes_the_notice_outside_focus_mode_or_from_a_field(self):
        self.assertEqual(self.data["toast"], ["quit focus"])
        self.assertEqual(self.data["toastCardMode"], ["close notice"])
        self.assertEqual(self.data["toastField"], ["close notice"])

    def test_negative_control_with_the_notice_above_focus_mode_esc_leaves_the_detail_view_open(self):
        layer = "} else if ((textTarget(target) || !matchFocusQuit()) && !noticeShut() && !textTarget(target)) {\n      flipBack();\n    }"
        self.assertIn(layer, self.source)
        found = esc_probed(self.source.replace(layer, "} else if (!noticeShut() && !textTarget(target) && !flipBack()) {\n      matchFocusQuit();\n    }", 1))
        self.assertEqual(found["toast"], ["close notice"])

    def test_negative_control_without_the_list_layer_esc_closes_the_popup_under_the_list(self):
        layer = "if (slashOpen()) {\n      slashClose();\n    } else if"
        self.assertIn(layer, self.source)
        found = esc_probed(self.source.replace(layer, "if", 1))
        self.assertEqual(found["list"], ["close popup"])

    def test_negative_control_without_the_menu_layer_one_esc_also_quits_focus_mode(self):
        layer = "} else if (menuOpen()) {"
        self.assertIn(layer, self.source)
        found = esc_probed(self.source.replace(layer, "} else if (false) {", 1))
        self.assertEqual(found["menu"], ["quit focus"])
        self.assertEqual(found["context"], ["quit focus"])


class TestMatchOverview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_c_on_file_page_three_shows_the_summary_and_c_again_shows_page_three(self):
        self.assertEqual([step["page"] for step in self.data["overview"]], [7, 2, 7, 2, 7, 2])
        self.assertTrue(all(step["taken"] for step in self.data["overview"]))

    def test_comma_does_the_same_as_c(self):
        self.assertEqual([step["page"] for step in self.data["overview"][2:4]], [7, 2])

    def test_c_on_a_summary_nobody_left_a_file_for_goes_to_the_last_file(self):
        self.assertEqual(self.data["overviewFresh"]["page"], 6)

    def test_c_x_and_shift_x_do_nothing_outside_file_mode(self):
        self.assertEqual(self.data["overviewClosed"], {"taken": False, "calls": []})
        self.assertEqual([found["taken"] for found in self.data["selectClosed"]], [False, False])

    def test_x_marks_every_file_fine_and_stays_on_the_page(self):
        found = self.data["selectAll"]
        self.assertEqual((found["key"]["taken"], found["page"]), (True, 2))
        self.assertEqual(found["verdicts"], {f"src/f{number}.py": "fine" for number in range(1, 8)})

    def test_x_keeps_the_seen_gate_a_file_never_opened_stays_unseen(self):
        self.assertEqual(self.data["selectAll"]["unseen"], ["src/f6.py"])

    def test_backspace_takes_one_file_of_the_sweep_back(self):
        self.assertEqual(self.data["selectAllUndo"]["verdicts"], 6)

    def test_shift_x_removes_every_verdict(self):
        self.assertEqual((self.data["selectNone"]["key"]["taken"], self.data["selectNone"]["verdicts"]), (True, {}))

    def test_the_summary_page_shows_both_as_buttons_that_do_the_same(self):
        self.assertEqual(self.data["sweepButtons"], ["All fine", "None"])
        self.assertEqual(self.data["sweepAll"], ["fine"] * 7)
        self.assertEqual(self.data["sweepNone"], [])

    def test_negative_control_a_c_that_always_goes_to_the_summary_never_comes_back(self):
        back = "    focusGo(card, Math.min(Math.max(focus.left === undefined ? last : focus.left, 0), last));"
        self.assertIn(back, self.source)
        found = probed(self.source.replace(back, "    focusGo(card, last + 1);", 1))
        self.assertEqual([step["page"] for step in found["overview"]][:2], [7, 7])

    def test_negative_control_an_x_that_stops_at_the_verdicts_leaves_files_unjudged(self):
        sweep = "    judgeFiles(card, changed, verdict);\n    focus.released = null;"
        self.assertIn(sweep, self.source)
        found = probed(self.source.replace(sweep, "    focus.released = null;", 1))
        self.assertNotEqual(found["selectAll"]["verdicts"], {f"src/f{number}.py": "fine" for number in range(1, 8)})


if __name__ == "__main__":
    unittest.main()
