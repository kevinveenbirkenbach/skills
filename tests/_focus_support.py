from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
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
  SignItems: {needText: () => ""},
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
