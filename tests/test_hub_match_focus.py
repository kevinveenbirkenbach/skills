"""Exercise requirement 123: focus mode pages through a card's files, D and A judge them, the summary decides the card once."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
KEYBOARD = HUB / "templates" / "page-keyboard.js"
SHORTCUTS = HUB / "templates" / "shortcuts.js"
CSS = HUB / "templates" / "style-match.css"
BLOCKS = (
    "frontFiles", "showFile", "matchMicro", "matchKey", "marksOf", "refusedHere", "judgedOf", "openFocus", "matchFocusQuit", "judgeFile", "undoVerdict",
    "turnPage", "focusMoveKey", "focusEnter", "focusSummary", "focusDecide", "focusSwipes", "focusDots", "focusSummaryPage", "focusBar",
)
LINES = ("MATCH_KEYS", "MATCH_FOCUS_KEYS", "FOCUS_BUSY", "FOCUS_VERDICTS", "MATCH_SCROLL_SHARE", "lapsedCard", "droppable", "cardKey", "lineWhere", "markLine", "focusedOn")
PROBE = r"""
const vm = require("vm");
class Element {
  constructor(sel) { this.sel = sel; }
  closest(selector) { return this.sel && selector.split(", ").includes(this.sel) ? this : null; }
}
const calls = [];
const body = new Element("");
const scroller = {clientHeight: 400, scrollBy: (options) => calls.push(`scroll ${options.top}`)};
const h = (tag, attrs, ...children) => ({tag, attrs: attrs || {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false)});
const sandbox = {
  Shortcuts: require(process.argv[2]), Element, ui: {screen: "match"}, calm: {matches: true}, FEEDBACK_LIMIT: 2000, h,
  document: {activeElement: body, body},
  matchView: {dom: {stack: {isConnected: true, querySelector: () => sandbox.article}}, front: null, release: null, focus: null, judged: new Map(), marks: new Map(), files: {card: "", current: "", closed: []}},
  article: {dataset: {card: ""}, querySelector: () => scroller, querySelectorAll: () => []},
  drawMatch: () => calls.push("draw"), openDraft: (card, path, line) => calls.push(`draft ${path}:${line}`), undoStep: () => calls.push("undo card"),
  acceptCard: (card) => calls.push(`accept ${card.id}`), rejectCard: (card) => calls.push(`reject ${card.id}`), laterCard: (card) => calls.push(`later ${card.id}`),
  decide: (card, verdict, feedback, label) => calls.push(`decide ${card.id} ${verdict} ${JSON.stringify(feedback)} ${JSON.stringify(label)}`),
  dropCard: (card) => calls.push(`drop ${card.id}`), toast: (title) => calls.push(`toast ${title}`), expiredWords: () => "expired",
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
out.w = {key: press("w"), page: page(), verdicts: verdicts()};
out.s = {key: press("s"), page: page(), verdicts: verdicts()};
out.shiftD = press("D", "shift");
out.tab = press("Tab");
out.down = press("ArrowDown");
out.enterInside = press("Enter");
out.dots = nodes(run("focusDots(card, files, matchView.focus.page)"), classed("match-dot")).map((dot) => [dot.attrs["data-verdict"], dot.attrs["aria-current"] || ""]);

mv.focus.page = 0;
for (let step = 0; step < files.length; step += 1) {
  press("d");
}
out.last = {page: page(), words: text(run("focusDots(card, files, matchView.focus.page)").children[1])};
out.summaryD = press("d");
out.summaryA = press("a");
out.summaryRight = {key: press("ArrowRight"), page: page()};
out.swipes = {summary: run("[focusSwipes(card).accept, focusSwipes(card).reject].map(Boolean)")};
out.bar = {summary: nodes(run("focusBar(card)"), (node) => node.tag === "button").map((button) => [button.attrs["aria-label"], Boolean(button.attrs.disabled)])};
const allFine = run("focusSummaryPage(card, files)");
out.allFine = {rows: nodes(allFine, classed("match-focus-row")).map((row) => [row.attrs["data-path"], row.attrs["data-verdict"]]), button: text(nodes(allFine, classed("match-focus-decide"))[0]), verdict: nodes(allFine, classed("match-focus-decide"))[0].attrs["data-verdict"]};

mv.focus.page = 0;
out.swipes.file = run("[focusSwipes(card).accept, focusSwipes(card).reject].map(Boolean)");
run("judgedOf(card).set('src/f3.py', 'flag'); judgedOf(card).set('src/f5.py', 'flag'); judgedOf(card).delete('src/f7.py');");
mv.marks.set("review:7@h7", [{id: 1, path: "src/f3.py", line: 0, comment: "split this"}, {id: 2, path: "src/f1.py", line: 4, comment: "rename"}]);
const summary = run("focusSummary(files, judgedOf(card), marksOf(card))");
out.summary = {verdict: summary.verdict, words: summary.words, lines: summary.lines, rows: summary.rows.map((row) => [row.path, row.verdict, row.comments.length])};
const flagged = run("focusSummaryPage(card, files)");
out.flaggedPage = {
  rows: nodes(flagged, classed("match-focus-row")).map((row) => [row.attrs["data-path"], row.attrs["data-verdict"], text(nodes(row, classed("pill"))[0])]),
  comments: nodes(flagged, classed("match-focus-comments")).map(text),
  button: text(nodes(flagged, classed("match-focus-decide"))[0]),
};
calls.length = 0;
sandbox.summary = summary;
run("focusDecide(card, summary)");
out.rejectSent = [...calls];
out.oneComment = run("focusSummary(files.slice(0, 1), new Map([['src/f1.py', 'flag']]), [{path: 'src/f1.py', line: 2, comment: 'x'}]).words");
calls.length = 0;
run("focusDecide(card, focusSummary(files, new Map(), []))");
out.acceptSent = [...calls];
calls.length = 0;
run("focusDecide({...card, id: 'ask:e', blocked: 'it expired', blocked_kind: 'expired'}, summary)");
out.expiredSent = [...calls];
calls.length = 0;
run("focusDecide({...card, id: 'review:q', blocked: 'queued on the runner', blocked_kind: 'queued'}, summary)");
out.blockedSent = [...calls];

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


def probed(source: str) -> dict:
    """Args:
        source: the text of page-match.js, real or mutated.

    Returns:
        What PROBE found.
    """
    done = subprocess.run(["node", "-e", PROBE, extracted(source), str(SHORTCUTS)], capture_output=True, text=True, timeout=60, check=False)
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

    def test_d_judges_the_file_fine_and_shows_the_next_page(self):
        self.assertEqual(self.data["d"], {"key": {"taken": True, "calls": ["draw"]}, "page": 1, "verdicts": {"src/f1.py": "fine"}})

    def test_a_flags_the_file_and_opens_its_comment_field_on_the_same_page(self):
        self.assertEqual(self.data["a"], {"key": {"taken": True, "calls": ["draft src/f2.py:0"]}, "page": 1, "verdicts": {"src/f1.py": "fine", "src/f2.py": "flag"}})

    def test_the_arrows_turn_pages_without_a_verdict_and_stop_at_the_first(self):
        self.assertEqual(self.data["right"], {"key": {"taken": True, "calls": ["draw"]}, "page": 2, "verdicts": {"src/f1.py": "fine", "src/f2.py": "flag"}})
        self.assertEqual(self.data["left"]["page"], 1)
        self.assertEqual(self.data["left"]["verdicts"], self.data["right"]["verdicts"])
        self.assertEqual(self.data["edge"], {"key": {"taken": True, "calls": []}, "page": 0})

    def test_w_skips_a_file_and_s_takes_back_the_last_verdict(self):
        self.assertEqual(self.data["w"], {"key": {"taken": True, "calls": ["draw"]}, "page": 1, "verdicts": {"src/f1.py": "fine", "src/f2.py": "flag"}})
        self.assertEqual(self.data["s"], {"key": {"taken": True, "calls": ["draw"]}, "page": 1, "verdicts": {"src/f1.py": "fine"}})

    def test_inside_focus_no_key_acts_on_the_card(self):
        for key in ("shiftD", "tab", "enterInside"):
            with self.subTest(key=key):
                self.assertEqual(self.data[key], {"taken": False, "calls": []})
        self.assertEqual(self.data["down"], {"taken": True, "calls": ["scroll 100"]})
        every = [call for step in ("d", "a", "right", "left", "w", "s") for call in self.data[step]["key"]["calls"]]
        self.assertFalse([call for call in every if call.split()[0] in ("accept", "reject", "later", "undo")], every)

    def test_the_dot_strip_shows_each_verdict_and_the_open_page(self):
        self.assertEqual(self.data["dots"], [["fine", ""], ["open", "page"], *[["open", ""]] * 5, ["summary", ""]])

    def test_after_the_last_page_comes_the_summary_which_takes_no_file_verdict(self):
        self.assertEqual(self.data["last"], {"page": 7, "words": "Summary of 7 files"})
        self.assertEqual(self.data["summaryD"], {"taken": False, "calls": []})
        self.assertEqual(self.data["summaryA"], {"taken": False, "calls": []})
        self.assertEqual(self.data["summaryRight"], {"key": {"taken": True, "calls": []}, "page": 7})
        self.assertEqual(self.data["swipes"], {"summary": [False, False], "file": [True, True]})
        self.assertEqual(self.data["bar"]["summary"], [["Flag", True], ["Back", False], ["Next", True], ["Fine", True]])

    def test_a_summary_without_a_flag_lists_every_file_fine_and_offers_accept(self):
        self.assertEqual(self.data["allFine"]["rows"], [[f"src/f{number}.py", "fine"] for number in range(1, 8)])
        self.assertEqual((self.data["allFine"]["button"], self.data["allFine"]["verdict"]), ("Accept", "accept"))
        self.assertEqual(self.data["acceptSent"], ["accept review:7"])

    def test_a_flagged_summary_offers_reject_with_the_file_comments_and_sends_them_like_121(self):
        summary = self.data["summary"]
        self.assertEqual((summary["verdict"], summary["words"]), ("reject", "Reject with 3 file comments"))
        self.assertEqual(summary["lines"], ["src/f3.py: split this", "src/f1.py:4: rename", "src/f5.py: flagged"])
        self.assertEqual(summary["rows"][:3], [["src/f1.py", "fine", 1], ["src/f2.py", "fine", 0], ["src/f3.py", "flag", 1]])
        self.assertEqual(summary["rows"][6], ["src/f7.py", "", 0])
        page = self.data["flaggedPage"]
        self.assertEqual(page["rows"][2], ["src/f3.py", "flag", "Flagged"])
        self.assertEqual(page["rows"][6], ["src/f7.py", "open", "Not judged"])
        self.assertEqual(page["comments"], ["src/f1.py:4: rename", "src/f3.py: split this"])
        self.assertEqual(page["button"], "Reject with 3 file comments")
        self.assertEqual(self.data["rejectSent"], ['decide review:7 reject "src/f3.py: split this\\nsrc/f1.py:4: rename\\nsrc/f5.py: flagged" ""'])
        self.assertEqual(self.data["oneComment"], "Reject with 1 file comment")

    def test_a_lapsed_card_drops_and_a_blocked_card_refuses_the_reject(self):
        self.assertEqual(self.data["expiredSent"], ["drop ask:e"])
        self.assertEqual(self.data["blockedSent"], ["toast Reject: not possible now"])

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
        branch = "if (matchView.focus && focusedOn(matchView.front)) {"
        self.assertIn(branch, self.source)
        found = probed(self.source.replace(branch, "if (false) {", 1))
        self.assertEqual(found["d"]["key"]["calls"], ["accept review:7"])

    def test_negative_control_a_summary_blind_to_flags_offers_accept(self):
        flagged = 'const flagged = rows.some((row) => row.verdict === "flag");'
        self.assertIn(flagged, self.source)
        found = probed(self.source.replace(flagged, "const flagged = false;", 1))
        self.assertEqual((found["summary"]["verdict"], found["summary"]["words"]), ("accept", "Accept"))


ESC_PROBE = r"""
const vm = require("vm");
class HTMLElement { constructor(tag) { this.tagName = tag; this.isContentEditable = false; } }
const calls = [];
const menu = (cls, open, hidden) => ({open, hidden, classList: {contains: (name) => name === cls}});
const state = {menus: [], popup: false, list: false};
const sandbox = {
  HTMLElement, MENUS: "details.menu, .ctx-menu", space: {look: false}, slashOpen: () => state.list, slashClose: () => calls.push("close list"),
  document: {getElementById: () => ({hidden: true}), querySelectorAll: () => state.menus},
  closePalette: () => calls.push("close palette"), closeSheet: () => calls.push("close sheet"), skyLook: () => calls.push("sky"),
  popupDialog: () => ({open: state.popup}), closePopup: () => calls.push("close popup"), closeMenus: () => calls.push("close menus"), matchFocusQuit: () => calls.push("quit focus"), noticeShut: () => false,
};
vm.runInNewContext(process.argv[1], sandbox);
const esc = (menus, popup, target, list) => {
  calls.length = 0;
  Object.assign(state, {menus, popup, list: Boolean(list)});
  vm.runInNewContext("closeTop(target)", Object.assign(sandbox, {target}));
  return [...calls];
};
const body = new HTMLElement("BODY");
console.log(JSON.stringify({
  list: esc([menu("menu", true, false)], true, body, true),
  menu: esc([menu("menu", true, false)], false, body),
  context: esc([menu("ctx-menu", undefined, false)], false, body),
  contextClosing: esc([menu("ctx-menu", undefined, true)], false, body),
  popup: esc([], true, body),
  bare: esc([menu("menu", false, false)], false, body),
  field: esc([], false, new HTMLElement("TEXTAREA")),
}));
"""


def esc_probed(source: str) -> dict:
    """Args:
        source: the text of page-keyboard.js, real or mutated.

    Returns:
        What ESC_PROBE found running its menuOpen, textTarget and closeTop.
    """
    parts = [re.search(rf"^  const {name} = .*;$", source, re.MULTILINE).group(0).replace("const ", "var ", 1) for name in ("menuOpen", "textTarget")]
    parts.append(re.search(r"^  function closeTop\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0))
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

    def test_esc_with_nothing_open_quits_focus_mode_but_never_from_a_text_field(self):
        self.assertEqual(self.data["bare"], ["quit focus"])
        self.assertEqual(self.data["contextClosing"], ["quit focus"])
        self.assertEqual(self.data["field"], [])

    def test_esc_with_the_list_of_a_field_open_closes_only_that_list_first(self):
        self.assertEqual(self.data["list"], ["close list"])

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


class TestFocusWiring(unittest.TestCase):
    def test_a_focus_page_renders_the_file_as_the_whole_card_does_so_withheld_stays_withheld(self):
        source = MATCH.read_text(encoding="utf-8")
        page = re.search(r"^  function focusPage\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)
        block = re.search(r"^  function fileBlock\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)
        details = re.search(r"^  function fileDetails\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)
        self.assertIn("fileDetails(card, file, true)", page)
        self.assertIn("fileDetails(card, file, opened)", block)
        self.assertIn("fileModes(card, file, table)", details)
        self.assertIn("const fileable = (file) => file.status !== \"B\" && file.note !== WITHHELD;", (HUB / "templates" / "filemode.js").read_text(encoding="utf-8"))

    def test_drawing_ends_focus_when_its_card_leaves_the_front_and_shows_the_thin_bar(self):
        source = MATCH.read_text(encoding="utf-8")
        draw = re.search(r"^  function drawMatch\(.*?^  }$", source, re.MULTILINE | re.DOTALL).group(0)
        self.assertIn("if (matchView.focus && (releasing || !focusedOn(byOpen.get(rotation[0])))) {\n      matchView.focus = null;", draw)
        self.assertIn("const actions = focused ? focusBar(front) : front.github ? githubActs(front, later) : h(\"div\", {class: \"match-actions\"}, reject, later, accept);", draw)
        self.assertIn("draggable(shown, focusSwipes(front), () => false);", draw)
        self.assertIn("dom.stack.dataset.focus = String(Boolean(matchView.focus));", draw)

    def test_esc_closes_focus_mode_from_the_global_close(self):
        keyboard = KEYBOARD.read_text(encoding="utf-8")
        self.assertIn("close: (event) => closeTop(event.target),", keyboard)
        self.assertIn("} else if (!noticeShut() && !textTarget(target)) {\n      matchFocusQuit();", keyboard)

    def test_the_card_takes_the_full_width_and_its_head_one_line_without_a_glow(self):
        css = CSS.read_text(encoding="utf-8")
        self.assertIn('.match-stack[data-focus="true"] { width: 100%; }', css)
        self.assertIn(".match-head.match-focus-head { display: flex; flex-wrap: nowrap;", css)
        focus = "\n".join(line for line in css.splitlines() if "focus" in line or "match-dot" in line)
        self.assertNotIn("animation", focus)
        self.assertNotIn("is-working", MATCH.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
