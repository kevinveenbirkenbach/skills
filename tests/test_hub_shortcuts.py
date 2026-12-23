"""Exercise requirement 107: one shortcut table feeds every key handler, tooltip, menu hint and the cheat sheet."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB, template_files

TEMPLATES = HUB / "templates"
SHORTCUTS = TEMPLATES / "shortcuts.js"
KEYBOARD = TEMPLATES / "page-keyboard.js"
LITERAL = re.compile(r'event\.key\s*===\s*"((?:[^"\\]|\\.)*)"')
MAPPED = re.compile(r"Object\.hasOwn\((\w+),\s*event\.key\)|event\.key in (\w+)|(\w+)\[event\.key\]")
MAP_KEY = re.compile(r'[{,]\s*(?:"([^"]+)"|([A-Za-z_$][\w$]*))\s*:')
MODIFIERS = {"Shift", "Control", "Alt", "Meta"}
PREFIX = re.compile(r"^(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?")
PRESSED = re.compile(r'\b(?:keyAttrs|keyed|keyBtn)\("([a-z0-9-]+)"')
TOOLBAR_PAGES = {"artifacts", "tasks", "inbox", "rules", "queue", "stream", "audit"}
TABLE_PROBE = r"""
const S = require(process.argv[1]);
const extra = JSON.parse(process.argv[2]);
const CYCLE = [86400, 604800, 2592000, 0];
const press =(key, mods = {}) => S.chordOf({key, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...mods});
console.log(JSON.stringify({
  table: S.TABLE,
  scopes: S.SCOPES.map(([id, , page]) => [id, page]),
  problems: S.problems(S.TABLE),
  broken: extra.map((entries) => S.problems([...S.TABLE, ...entries])),
  chords: [press("d"), press("D", {shiftKey: true}), press("k", {ctrlKey: true}), press("K", {metaKey: true}), press("?", {shiftKey: true}), press("Tab", {shiftKey: true}), press(" "), press("Shift", {shiftKey: true}), press("/")],
  shown: ["palette", "go-match", "match-accept-all", "resources-back", "choices-pick", "nothing"].map(S.shown),
  hint: [S.hint("match-accept", "Accept"), S.hint("nothing", "Accept")],
  found: [["match", "d"], ["inbox", "d"], ["inbox", "a"], ["match", "a"], ["home", "g m"], ["resources", "ArrowLeft"], ["home", "ArrowLeft"], ["inbox", "Escape"]].map(([page, key]) => (S.find(page, key) || {id: null}).id),
  leads: [S.leads("home", "g"), S.leads("match", "d")],
  moves: {macro: S.moves("match", "macro"), step: S.moves("resources", "step"), zoom: S.moves("match", "zoom"), page: S.moves("focus", "page")},
  goes: ["home", "stream", "agents", "artifacts", "tasks", "resources", "inbox", "match", "rules"].map((screen) => S.goOf(screen)),
  sheetAll: S.sheet("").map((group) => [group.scope, group.rows.length]),
  sheetGm: S.sheet("g m").map((group) => [group.scope, group.rows]),
  sheetMatch: S.sheet("MATCH").map((group) => group.scope),
  sheetNone: S.sheet("zzz-no-such-key"),
  rangeKeys: ["range-next", "range-back", "kanban-prune"].map((id) => [S.entry(id).page, S.entry(id).keys, S.shown(id)]),
  rangeFound: [["tasks", "p"], ["resources", "Shift+p"], ["tasks", "z"]].map(([page, key]) => (S.find(page, key) || {id: null}).id),
  rangeForward: [86400, 604800, 2592000, 0, 3600, 864000].map((at) => S.rangeStep(CYCLE, at, 1)),
  rangeBack: [86400, 604800, 2592000, 0, 3600, 864000].map((at) => S.rangeStep(CYCLE, at, -1)),
  rangeSheet: S.sheet("statistics window").map((group) => [group.scope, group.rows.map(([keys]) => keys)]),
}));
"""
KEYBOARD_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [shortcuts, keyboard] = [process.argv[1], process.argv[2]];
class Element {}
class HTMLElement extends Element {
  constructor(tag) { super(); Object.assign(this, {tagName: tag.toUpperCase(), isContentEditable: false, children: [], listeners: {}, attrs: {}, value: ""}); }
  closest() { return null; }
  focus() { calls.push("focus " + this.tagName); }
  replaceChildren(...nodes) { this.children = nodes; }
}
const calls = [];
const overlays = {palette: {hidden: true}, sheet: {hidden: true}};
const control = (name, opts = {}) => ({disabled: Boolean(opts.disabled), closest: () => (opts.hidden ? {} : null), matches: () => Boolean(opts.field), click: () => calls.push(`click ${name}`), focus: () => calls.push(`focus ${name}`)});
const pressable = {
  "kanban-apply": [control("disabled", {disabled: true}), control("hidden", {hidden: true}), control("live")],
  "tasks-search": [control("search", {field: true})],
  "kanban-discard": [control("disabled", {disabled: true})],
  "kanban-prune": [control("prune")], "queue-apply": [control("queue apply")], "queue-settings": [control("queue settings")],
};
const body = new HTMLElement("body");
const h = (tag, attrs, ...children) => {
  const node = new HTMLElement(tag);
  Object.assign(node.attrs, attrs);
  node.listeners = (attrs && attrs.on) || {};
  node.children = children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false);
  return node;
};
const context = {
  Shortcuts: require(shortcuts), FieldMarks: require(shortcuts.replace(/shortcuts\.js$/, "field-marks.js")), Element, HTMLElement, Date, JSON, Object, String, Number, Boolean, Array, Math, calls, h,
  MENUS: "details.menu, .ctx-menu", menus: [],
  document: {body, getElementById: (id) => overlays[id], querySelectorAll: (selector) => (selector === context.MENUS ? context.menus : pressable[/data-shortcut="([^"]+)"/.exec(selector)[1]] || [])},
  window: {setTimeout: (run) => run()}, Nav: require(shortcuts.replace(/shortcuts\.js$/, "nav.js")),
  controlsStep: (move) => { calls.push(`step ${move}`); return true; }, stepRange: (move) => { calls.push(`range ${move}`); return true; }, nextRequestChip: () => { calls.push("chip"); return true; },
  ui: {screen: "home", cursor: 0, views: {tasks: "board", artifacts: "tree"}}, space: {look: false}, stream: {dom: null}, inboxDom: null, slashOpen: () => false, slashClose: () => calls.push("close list"),
  go: (screen, view) => calls.push(`go ${screen} ${view}`), openPalette: () => calls.push("palette"), closePalette: () => calls.push("close palette"),
  closeSheet: () => calls.push("close sheet"), skyLook: (on) => calls.push(`sky ${on}`), popupDialog: () => ({open: false}), closePopup: () => calls.push("close popup"),
  closeMenus: () => calls.push("close menus"), openSheet: (title, body) => { calls.push(`sheet ${title}`); context.sheetBody = body; },
  listedInbox: () => [], drawInbox: () => {}, feedbackKey: () => false, matchKey: (key, shift) => { calls.push(`match ${key} ${shift}`); return true; }, flipBack: () => false,
  deckShown: false, matchShown: () => context.deckShown, dataDrawerOpen: () => false, closeDataDrawer: () => calls.push("close drawer"),
  resourceStepKey: () => false, resourceOverviewKey: () => false, resourceReloadKey: () => false, settingsSheet: () => calls.push("settings"), toggleBubbles: () => calls.push("bubbles"),
  toggle: () => {}, approveOne: () => {}, dialogLapsed: () => false, openItem: () => {}, notices: 0, noticeShut: () => context.notices > 0 && Boolean(calls.push(`close notice ${context.notices--}`)),
  focusOpen: false, focusHere: () => context.focusOpen,
  focused: true, matchFocusQuit: () => { const was = context.focused; context.focused = false; return was && calls.push("quit focus") > 0; },
};
vm.runInNewContext(fs.readFileSync(keyboard, "utf8"), context);
const field = new HTMLElement("input");
const press = (key, extra = {}) => {
  calls.length = 0;
  let prevented = false;
  context.keyboard({key, target: body, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, isComposing: false, defaultPrevented: false, ...extra, preventDefault: () => { prevented = true; }});
  return {prevented, calls: [...calls]};
};
const out = {};
out.gm = [press("g"), press("m")];
out.gt = [press("g"), press("t")];
out.gr = [press("g"), press("r")];
out.digit = press("6");
out.typedGm = [press("g", {target: field}), press("m", {target: field})];
const openMenu = {open: true, hidden: false, classList: {contains: () => false}};
context.menus = [openMenu];
out.fieldEsc = press("Escape", {target: field});
context.menus = [];
out.fieldEscBare = press("Escape", {target: field});
out.fieldCtrlK = press("k", {target: field, ctrlKey: true});
out.slash = press("/");
out.taken = press("h", {defaultPrevented: true});
out.ctrlD = press("d", {ctrlKey: true});
out.homeNoDeck = [press("w"), press("s")];
context.deckShown = true;
out.homeDeck = [press("w"), press("s"), press("PageDown"), press("h"), press("s", {target: field})];
out.homeE = [press("e"), press("e", {target: field})];
context.deckShown = false;
out.homeNoDeckE = press("e");
context.ui.screen = "match";
out.commaSettings = press(",");
context.focusOpen = true;
out.commaFocus = press(",");
out.commaFocusInField = press(",", {target: field});
context.focusOpen = false;
out.matchC = press("c");
out.matchD = press("d");
out.matchShiftD = press("D", {shiftKey: true});
out.matchInField = press("d", {target: field});
out.matchEnter = press("Enter");
out.matchE = press("e");
out.matchEsc = press("Escape");
out.matchFieldEsc = press("Escape", {target: field});
context.menus = [openMenu];
out.matchMenuEsc = press("Escape");
context.menus = [];
context.notices = 2; context.focused = true;
out.noticeEsc = [press("Escape"), press("Escape", {target: field}), press("Escape"), press("Escape")];
context.notices = 1;
context.menus = [openMenu];
out.menuOverNoticeEsc = press("Escape");
context.menus = [];
context.notices = 0;
context.ui.screen = "home";
out.help = press("?");
const [search, list, legend] = context.sheetBody;
out.helpGroups = list.children.map((group) => group.attrs["data-scope"]);
const legendRows = () => (legend.hidden ? [] : legend.children[1].children.flat().filter((node) => node.tagName === "DT").map((node) => node.children[0].attrs.class));
out.legend = [legend.attrs["data-scope"], legendRows()];
search.value = "g m";
search.listeners.input();
out.filtered = list.children.map((group) => [group.attrs["data-scope"], group.children[1].children.flat().map((node) => node.children.map((child) => (typeof child === "string" ? child : child.children.join(""))).join(""))]);
search.value = "zzz";
search.listeners.input();
out.empty = list.children.map((node) => node.children.join(""));
out.legendEmpty = legendRows();
search.value = "dotted";
search.listeners.input();
out.legendDotted = legendRows();
overlays.sheet.hidden = false;
out.underSheet = press("d");
out.sheetEsc = press("Escape");
out.paletteOverSheet = press("/");
overlays.sheet.hidden = true;
context.ui.screen = "tasks";
out.pressApply = press("y");
out.pressSearch = press("s");
out.pressNone = press("x");
out.view = press("v");
out.tasksRange = [press("p"), press("P", {shiftKey: true}), press("p", {target: field}), press("P", {target: field, shiftKey: true}), press("z")];
context.ui.views.tasks = "queue"; out.queueView = [press("y"), press("S", {shiftKey: true}), press("s")]; context.ui.views.tasks = "board";
context.ui.screen = "artifacts";
out.artifactsView = press("v");
context.ui.screen = "rules";
out.tab = [press("]"), press("[")];
context.ui.screen = "inbox";
out.chip = press("c");
context.ui.screen = "resources";
out.resourcesRange = [press("p"), press("P", {shiftKey: true})];
console.log(JSON.stringify(out));
"""


def node(script: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", script, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def normal(key: str) -> str:
    """Args:
        key: a KeyboardEvent.key literal of a handler.

    Returns:
        The base key as the table writes it: a space as Space, a letter in lower case.
    """
    if key == " ":
        return "Space"
    return key.lower() if re.fullmatch(r"[A-Za-z]", key) else key


def handler_keys(name: str, text: str) -> set[str]:
    """Args:
        name: the page script's file name.
        text: its source.

    Returns:
        "file: key" for every key its keydown handlers compare event.key with, directly or through a key map
        defined in the same file; bare modifier names are no shortcut and stay out.
    """
    keys = {normal(json.loads(f'"{found}"')) for found in LITERAL.findall(text)}
    for groups in MAPPED.findall(text):
        mapping = next(group for group in groups if group)
        bodies = re.findall(rf"(?:const|let)\s+{mapping}\s*=\s*(\{{[^}}]*\}})", text)
        keys |= {normal(quoted or bare) for body in bodies for quoted, bare in MAP_KEY.findall(body)}
    return {f"{name}: {key}" for key in keys - MODIFIERS}


def table_bases(table: list[dict]) -> set[str]:
    return {PREFIX.sub("", chord) for entry in table for key in entry["keys"] for chord in key.split(" ")}


def missing(sources: dict[str, str], table: list[dict]) -> list[str]:
    """Args:
        sources: page script file name to source.
        table: the Shortcuts.TABLE entries.

    Returns:
        Every "file: key" a handler uses that no table entry holds, sorted.
    """
    bases = table_bases(table)
    used = set().union(*(handler_keys(name, text) for name, text in sources.items()))
    return sorted(item for item in used if item.split(": ", 1)[1] not in bases)


def press_problems(sources: dict[str, str], table: list[dict]) -> list[str]:
    """Args:
        sources: page script file name to source.
        table: the Shortcuts.TABLE entries.

    Returns:
        Every control key (keyAttrs, keyed or keyBtn) that names no table entry of kind press, and every press entry
        no control carries, sorted.
    """
    kinds = {entry["id"]: entry.get("kind") for entry in table}
    used = {(name, found) for name, text in sources.items() for found in PRESSED.findall(text)}
    found = [f"{name}: {key} is no press entry" for name, key in used if kinds.get(key) != "press"]
    carried = {key for _, key in used}
    found += [f"{entry['id']}: no control carries it" for entry in table if entry.get("kind") == "press" and entry["id"] not in carried]
    return sorted(found)


def stray_ws(table: list[dict]) -> list[str]:
    """Args:
        table: the Shortcuts.TABLE entries.

    Returns:
        The ids of the Match and focus entries that bind w or s to anything but the card before or after (296).
    """
    steps = {"w": ("before", "cardBefore"), "s": ("after", "cardAfter")}
    return [entry["id"] for entry in table if entry["page"] in ("match", "focus") for key in entry["keys"] if key in steps and entry.get("move") not in steps[key]]


def page_sources() -> dict[str, str]:
    return {name: path.read_text(encoding="utf-8") for name, path in template_files(TEMPLATES, ".js")}


class TestShortcutTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        extra = [
            [{"id": "dup", "page": "match", "keys": ["d"], "label": "x"}],
            [{"id": "shadow", "page": "inbox", "keys": ["h"], "label": "x"}],
            [{"id": "lead", "page": "general", "keys": ["g"], "label": "x"}],
            [{"id": "upper", "page": "home", "keys": ["D"], "label": "x"}],
            [{"id": "palette", "page": "nowhere", "keys": ["F10"], "label": "x"}],
        ]
        cls.data = node(TABLE_PROBE, str(SHORTCUTS), json.dumps(extra))

    def test_the_table_has_no_clash_and_every_key_is_a_chord(self):
        self.assertEqual(self.data["problems"], [])

    def test_two_entries_with_one_key_on_one_page_fail_the_lint(self):
        dup, shadow, lead, upper, scope = self.data["broken"]
        self.assertEqual(dup, ["match: d taken by match-accept, dup"])
        self.assertEqual(shadow, ["inbox: h taken by sky, shadow"])
        self.assertIn("general: g is also the lead of a sequence", lead)
        self.assertEqual(upper, ["upper: key D is not a chord"])
        self.assertEqual(scope, ["palette: unknown page nowhere", "palette: duplicate id"])

    def test_a_keydown_becomes_the_chord_the_table_writes(self):
        self.assertEqual(self.data["chords"], ["d", "Shift+d", "Ctrl+k", "Ctrl+k", "?", "Shift+Tab", "Space", "", "/"])

    def test_keys_show_in_upper_case_with_arrows_and_alternatives(self):
        self.assertEqual(self.data["shown"], ["Ctrl+K or /", "G M", "Shift+D", "←", "1 … 9", ""])
        self.assertEqual(self.data["hint"], ["Accept · D", "Accept"])

    def test_a_page_takes_its_own_entry_first_then_the_general_one(self):
        self.assertEqual(self.data["found"], ["match-accept", None, "inbox-grant", "match-reject", "go-match", "resources-back", None, "close"])
        self.assertEqual(self.data["leads"], [True, False])

    def test_the_match_and_resources_handlers_read_their_moves_from_the_table(self):
        self.assertEqual(self.data["moves"]["macro"], {"d": "accept", "a": "reject", "q": "later", "Backspace": "undo", "w": "before", "s": "after", "o": "github", "m": "merge", "r": "read", "l": "labels", "Shift+d": "acceptAll"})
        self.assertEqual(self.data["moves"]["step"], {"ArrowLeft": -1, "ArrowRight": 1})
        self.assertEqual(self.data["moves"]["zoom"], {"Enter": "focusOpen", "e": "focusToggle", "Shift+f": "sizeCycle", "Space": "space", "c": "overview", "x": "selectAll", "Shift+x": "selectNone"})
        self.assertEqual(self.data["moves"]["page"], {
            "d": "fine", "a": "flag", "w": "cardBefore", "s": "cardAfter", "PageDown": "after", "Backspace": "undo", "Space": "accept", "Tab": "release", "Shift+Tab": "unrelease", "ArrowLeft": "before", "ArrowRight": "after",
            "ArrowUp": "scrollUp", "ArrowDown": "scrollDown", "c": "overview", ",": "overview", "x": "selectAll", "Shift+x": "selectNone",
        })

    def test_c_and_comma_jump_to_the_summary_x_and_shift_x_judge_every_file_and_the_summary_tab_keys_stay(self):
        entries = {entry["id"]: entry for entry in self.data["table"]}
        self.assertEqual([entries[name]["keys"] for name in ("focus-overview", "focus-select-all", "focus-select-none")], [["c", ","], ["x"], ["Shift+x"]])
        self.assertEqual((entries["focus-release"]["keys"], entries["focus-unrelease"]["keys"]), (["Tab"], ["Shift+Tab"]))
        self.assertEqual((entries["focus-release"]["move"], entries["focus-unrelease"]["move"]), ("release", "unrelease"))

    def test_w_and_s_step_cards_in_every_match_deck_context_and_file_mode(self):
        self.assertEqual(stray_ws(self.data["table"]), [])

    def test_negative_control_the_old_focus_skip_on_w_fails_the_card_step_check(self):
        old = [*self.data["table"], {"id": "focus-skip-old", "page": "focus", "keys": ["w"], "label": "x", "kind": "page", "move": "after"}]
        self.assertEqual(stray_ws(old), ["focus-skip-old"])

    def test_e_toggles_file_mode_in_card_mode_and_closes_it_in_file_mode(self):
        entries = {entry["id"]: entry for entry in self.data["table"]}
        self.assertEqual((entries["match-mode"]["keys"], entries["match-mode"]["move"]), (["e"], "focusToggle"))
        self.assertEqual(entries["match-focus"]["keys"], ["Enter"])
        self.assertEqual(entries["focus-close"]["keys"], ["Escape", "e"])

    def test_every_page_opens_with_g_and_its_own_letter(self):
        self.assertEqual(self.data["goes"], ["go-home", "go-stream", "go-agents", "go-artifacts", "go-tasks", "go-resources", "go-operator", "go-match", "go-firewall"])
        letters = {key: entry["go"] for entry in self.data["table"] if entry.get("go") for key in entry["keys"] if key.startswith("g ")}
        self.assertEqual(letters, {
            "g h": ["home", None], "g s": ["stream", None], "g a": ["agents", None], "g w": ["artifacts", None], "g t": ["tasks", None], "g r": ["resources", None],
            "g m": ["match", None], "g o": ["inbox", None], "g f": ["rules", None], "g c": ["rules", "schedules"], "g d": ["data", None],
        })

    def test_the_cheat_sheet_lists_every_entry_grouped_by_page_and_filters_by_typing(self):
        scopes = [scope for scope, _ in self.data["scopes"]]
        rows = dict(self.data["sheetAll"])
        self.assertEqual([scope for scope, _ in self.data["sheetAll"]], [scope for scope in scopes if scope in rows] + ["gestures"])
        self.assertEqual(sum(count for scope, count in self.data["sheetAll"] if scope != "gestures"), len(self.data["table"]))
        self.assertEqual(self.data["sheetGm"], [["general", [["G M", "Go to Tasks › Match"]]]])
        self.assertEqual(self.data["sheetMatch"], ["general", "match"])
        self.assertEqual(self.data["sheetNone"], [])

    def test_p_and_shift_p_step_the_statistics_window_everywhere_and_prune_moved_to_z(self):
        self.assertEqual(self.data["rangeKeys"], [["general", ["p"], "P"], ["general", ["Shift+p"], "Shift+P"], ["tasks", ["z"], "Z"]])
        self.assertEqual(self.data["rangeFound"], ["range-next", "range-back", "kanban-prune"])
        self.assertEqual(self.data["rangeSheet"], [["general", ["P", "Shift+P"]]])

    def test_the_range_cycle_runs_24_h_7_d_30_d_all_and_back_and_a_window_outside_it_joins_at_its_length(self):
        day = 86400
        self.assertEqual(self.data["rangeForward"], [7 * day, 30 * day, 0, day, day, 30 * day])
        self.assertEqual(self.data["rangeBack"], [0, day, 7 * day, 30 * day, 0, 7 * day])

    def test_a_cycle_that_does_not_wrap_fails_the_check(self):
        source = SHORTCUTS.read_text(encoding="utf-8")
        wrap = "cycle[(at + step + cycle.length) % cycle.length]"
        self.assertIn(wrap, source)
        broken = source.replace(wrap, "cycle[Math.min(Math.max(at + step, 0), cycle.length - 1)]")
        probe = "const S = new Function(`${process.argv[1]}\\nreturn Shortcuts;`)();\nconsole.log(JSON.stringify([S.rangeStep([1, 2, 0], 0, 1), S.rangeStep([1, 2, 0], 1, -1)]));"
        self.assertEqual(node(probe, broken), [0, 1])
        self.assertEqual(node(probe, source), [1, 0])


class TestHandlerLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = node(TABLE_PROBE, str(SHORTCUTS), "[]")["table"]

    def test_every_handler_key_of_the_page_scripts_is_in_the_table(self):
        sources = page_sources()
        self.assertGreater(len(set().union(*(handler_keys(name, text) for name, text in sources.items()))), 20)
        self.assertEqual(missing(sources, self.table), [])

    def test_a_handler_key_missing_from_the_table_fails_the_lint(self):
        sources = page_sources()
        sources["page-usage.js"] += '\n  const QUIZ = {u: 1};\n  function quiz(event) {\n    return event.key === "F7" || Object.hasOwn(QUIZ, event.key);\n  }\n'
        self.assertEqual(missing(sources, self.table), ["page-usage.js: F7", "page-usage.js: u"])

    def test_every_toolbar_key_belongs_to_a_control_and_every_control_key_to_a_press_entry(self):
        sources = page_sources()
        self.assertEqual(press_problems(sources, self.table), [])
        carried = {key for text in sources.values() for key in PRESSED.findall(text)}
        self.assertGreaterEqual(len(carried), 20)
        pages = {entry["page"] for entry in self.table if entry.get("kind") in ("press", "view", "tab")}
        self.assertEqual(pages, TOOLBAR_PAGES)
        for entry in self.table:
            with self.subTest(entry=entry["id"]):
                if entry.get("kind") == "view":
                    self.assertEqual(entry["view"], entry["page"])
                if entry.get("kind") == "tab":
                    self.assertIn(entry["move"], (-1, 1))

    def test_a_control_key_without_an_entry_or_an_entry_without_a_control_fails_the_lint(self):
        sources = page_sources()
        sources["page-usage.js"] += '\n  const quiz = h("button", {...keyAttrs("quiz-key", named("Quiz"))});\n'
        sources["page-kanban.js"] = sources["page-kanban.js"].replace('keyAttrs("kanban-old", ', "(")
        self.assertEqual(press_problems(sources, self.table), ["kanban-old: no control carries it", "page-usage.js: quiz-key is no press entry"])


class TestGlobalKeyboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(KEYBOARD_PROBE, str(SHORTCUTS), str(KEYBOARD))

    def test_g_then_a_letter_opens_its_page(self):
        self.assertEqual(self.data["gm"], [{"prevented": True, "calls": []}, {"prevented": True, "calls": ["go match null"]}])
        self.assertEqual(self.data["gt"][1]["calls"], ["go tasks null"])
        self.assertEqual(self.data["gr"][1]["calls"], ["go resources null"])
        self.assertEqual(self.data["digit"], {"prevented": True, "calls": ["go resources null"]})

    def test_typing_g_m_in_a_text_field_only_types_it(self):
        self.assertEqual(self.data["typedGm"], [{"prevented": False, "calls": []}, {"prevented": False, "calls": []}])
        self.assertEqual(self.data["fieldCtrlK"], {"prevented": False, "calls": []})
        self.assertEqual(self.data["matchInField"], {"prevented": False, "calls": []})

    def test_esc_works_in_a_text_field_and_closes_the_top_layer(self):
        self.assertEqual(self.data["fieldEsc"]["calls"], ["close menus"])
        self.assertEqual(self.data["fieldEscBare"]["calls"], [])
        self.assertEqual(self.data["sheetEsc"]["calls"], ["close sheet"])

    def test_slash_opens_the_palette_also_over_a_sheet(self):
        self.assertEqual(self.data["slash"], {"prevented": True, "calls": ["palette"]})
        self.assertEqual(self.data["paletteOverSheet"], {"prevented": True, "calls": ["palette"]})

    def test_a_key_a_focused_control_took_or_with_ctrl_or_under_a_sheet_does_nothing(self):
        for case in ("taken", "ctrlD", "underSheet"):
            with self.subTest(case=case):
                self.assertEqual(self.data[case], {"prevented": False, "calls": []})

    def test_a_toolbar_key_clicks_the_first_enabled_shown_control_and_focuses_a_field(self):
        self.assertEqual(self.data["pressApply"], {"prevented": True, "calls": ["click live"]})
        self.assertEqual(self.data["pressSearch"], {"prevented": True, "calls": ["focus search"]})
        self.assertEqual(self.data["pressNone"], {"prevented": False, "calls": []})

    def test_v_steps_to_the_next_view_and_the_brackets_step_the_controls_tabs(self):
        self.assertEqual(self.data["view"], {"prevented": True, "calls": ["go tasks rasci"]})
        self.assertEqual(self.data["artifactsView"], {"prevented": True, "calls": ["go artifacts 3d"]})
        self.assertEqual(self.data["tab"], [{"prevented": True, "calls": ["step 1"]}, {"prevented": True, "calls": ["step -1"]}])
        self.assertEqual(self.data["chip"], {"prevented": True, "calls": ["chip"]})

    def test_p_steps_the_window_forward_and_shift_p_back_on_tasks_and_resources_and_z_prunes(self):
        forward, back, typed, typed_shift, prune = self.data["tasksRange"]
        self.assertEqual((forward, back), ({"prevented": True, "calls": ["range 1"]}, {"prevented": True, "calls": ["range -1"]}))
        self.assertEqual(prune, {"prevented": True, "calls": ["click prune"]})
        self.assertEqual(self.data["resourcesRange"], [{"prevented": True, "calls": ["range 1"]}, {"prevented": True, "calls": ["range -1"]}])
        self.assertEqual((typed, typed_shift),({"prevented": False, "calls": []}, {"prevented": False, "calls": []}))

    def test_match_keys_go_to_match_key_as_the_chord_that_found_them(self):
        self.assertEqual(self.data["matchD"], {"prevented": True, "calls": ["match d false"]})
        self.assertEqual(self.data["matchShiftD"], {"prevented": True, "calls": ["match Shift+d false"]})

    def test_c_reaches_match_key_and_comma_does_in_file_mode_instead_of_settings(self):
        self.assertEqual(self.data["matchC"], {"prevented": True, "calls": ["match c false"]})
        self.assertEqual(self.data["commaSettings"]["calls"], ["settings"])
        self.assertEqual(self.data["commaFocus"], {"prevented": True, "calls": ["match , false"]})
        self.assertEqual(self.data["commaFocusInField"]["calls"], [])

    def test_on_home_the_match_keys_reach_a_shown_match_tile_and_the_general_keys_stay_first(self):
        self.assertEqual(self.data["homeNoDeck"], [{"prevented": False, "calls": []}] * 2)
        walk, sky, typed = self.data["homeDeck"][:3], self.data["homeDeck"][3], self.data["homeDeck"][4]
        self.assertEqual(walk, [{"prevented": True, "calls": [f"match {key} false"]} for key in ("w", "s", "PageDown")])
        self.assertEqual(sky["calls"], ["sky true"])
        self.assertEqual(typed, {"prevented": False, "calls": []})

    def test_enter_goes_to_match_key_and_esc_quits_focus_mode_only_with_no_menu_open_and_not_from_a_field(self):
        self.assertEqual(self.data["matchEnter"], {"prevented": True, "calls": ["match Enter false"]})
        self.assertEqual(self.data["matchEsc"]["calls"], ["quit focus"])

    def test_e_goes_to_match_key_on_the_match_screen_and_a_shown_home_tile_but_never_from_a_field(self):
        self.assertEqual(self.data["matchE"], {"prevented": True, "calls": ["match e false"]})
        self.assertEqual(self.data["homeE"], [{"prevented": True, "calls": ["match e false"]}, {"prevented": False, "calls": []}])
        self.assertEqual(self.data["homeNoDeckE"], {"prevented": False, "calls": []})
        self.assertEqual(self.data["matchFieldEsc"]["calls"], [])
        self.assertEqual(self.data["matchMenuEsc"]["calls"], ["close menus"])

    def test_esc_closes_a_menu_first_then_quits_focus_mode_before_any_notice_then_closes_the_newest_notice(self):
        self.assertEqual([step["calls"] for step in self.data["noticeEsc"]], [["quit focus"], ["close notice 2"], ["close notice 1"], []])
        self.assertEqual(self.data["menuOverNoticeEsc"]["calls"], ["close menus"])

    def test_question_mark_opens_the_sheet_grouped_by_page_and_typing_filters_it(self):
        self.assertEqual(self.data["help"]["calls"], ["sheet Keyboard shortcuts", "focus INPUT"])
        self.assertEqual(self.data["helpGroups"][:5], ["general", "stream", "artifacts", "tasks", "inbox"])
        self.assertEqual(self.data["helpGroups"][-1], "gestures")
        self.assertEqual(self.data["filtered"], [["general", ["G M", "Go to Tasks › Match"]]])
        self.assertEqual(self.data["empty"], ["No shortcut matches."])

    def test_the_sheet_holds_the_legend_of_the_field_marks_and_typing_filters_it(self):
        scope, classes = self.data["legend"]
        self.assertEqual(scope, "marks")
        self.assertEqual(len(classes), 13)
        self.assertTrue(all(name.startswith("field-mark hl-") for name in classes), classes)
        self.assertEqual(self.data["legendEmpty"], [])
        self.assertEqual(self.data["legendDotted"], ["field-mark hl-agent-suspended", "field-mark hl-task-blocked"])


class TestShownWhereUsed(unittest.TestCase):

    def test_a_toolbar_control_with_a_key_names_it_after_its_tooltip(self):
        source = (TEMPLATES / "page-dom.js").read_text(encoding="utf-8")
        lines = [line for line in source.splitlines() if re.match(r"  const (named|keyAttrs) = ", line)]
        self.assertEqual(len(lines), 2)
        probe = "const Shortcuts = require(process.argv[1]);\n" + "\n".join(lines) + '\nconsole.log(JSON.stringify([keyAttrs("artifacts-reload", named("Reload", "Reload: read the tree")), keyAttrs("kanban-prune", named("Stale: 2")), keyAttrs("nothing", named("X", "x"))]));'
        self.assertEqual(node(probe, str(SHORTCUTS)), [
            {"title": "Reload: read the tree · R", "aria-label": "Reload", "data-shortcut": "artifacts-reload"},
            {"title": "Stale: 2 · Z", "aria-label": "Stale: 2", "data-shortcut": "kanban-prune"},
            {"title": "x", "aria-label": "X", "data-shortcut": "nothing"},
        ])

    def test_the_page_ships_the_table_before_the_page_script(self):
        page = (TEMPLATES / "app.js.j2").read_text(encoding="utf-8")
        self.assertLess(page.index('{% include "shortcuts.js" %}'), page.index('{% include "page-constants.js" %}'))


if __name__ == "__main__":
    unittest.main()
