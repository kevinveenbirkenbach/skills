"""Exercise requirement 106: WASD decides on the Match deck, the arrows only scroll and switch files, Shift+D only on the release card; S and W leave a needs-you card in front (277 decision 5)."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
SHORTCUTS = HUB / "templates" / "shortcuts.js"
HOLD = HUB / "templates" / "matchhold.js"
HOLD_HINT = "✋ Needs you: S and W leave this card in front; Later puts it aside · Q"
BLOCKS = ("frontFiles", "showFile", "matchMicro", "releaseTab", "matchKey", "acceptRisks", "unreleasable", "releasePlan", "toFront", "toBack", "cardBefore", "earlierCard", "turnBack")
LINES = ("MATCH_KEYS", "MATCH_FOCUS_KEYS", "MATCH_SCROLL_SHARE", "lapsedCard", "acceptsRunning","risky", "matchShown")
SCREEN_GATE = "if (!move || !matchShown()) {"
PROBE = r"""
const vm = require("vm");
const calls = [];
const body = {clientHeight: 400, scrollBy: (options) => calls.push(["scroll", options.top]), getBoundingClientRect: () => ({top: 0})};
const file = (path, open, top = 0) => ({open, dataset: {path}, scrollIntoView: () => calls.push(["into", path]), getBoundingClientRect: () => ({top})});
const article = (id, files) => ({dataset: {card: id}, querySelector: () => body, querySelectorAll: () => files});
const sandbox = {
  Shortcuts: require(process.argv[2]), calls, ui: {screen: "match"}, calm: {matches: true}, refusedIds: new Map(), expiredWords: () => "expired", acceptGate: () => ({disabled: false, label: "Accept", hint: ""}), unseenWhy: () => "",
  matchView: {dom: {stack: {isConnected: true, querySelector: () => sandbox.front}}, front: null, release: null, files: {card: "", current: "", closed: []},
    order: ["review:1", "review:2", "review:3"], ring: {ids: ["review:1", "review:2", "review:3"], idle: new Set()}, needSkipped: new Set(["review:3"]), flying: false, slot: "later", focus: null},
  front: null,
  handScrolled: () => null, undoStep: () => calls.push(["undo"]), acceptCard: (card) => calls.push(["accept", card.id]), rejectCard: (card) => calls.push(["reject", card.id]),
  laterCard: (card) => calls.push(["later", card.id]), drawMatch: () => calls.push(["draw"]), toast: (title) => calls.push(["toast", title]), pauseDeck: () => calls.push(["pause"]),
  MatchHold: require(process.argv[3]), notice: (spec) => calls.push(["notice", spec.title]),
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
const out = {};
const press = (key, shift = false, repeat = false) => {
  calls.length = 0;
  const taken = run(`matchKey(${JSON.stringify(key)}, ${shift}, ${repeat})`);
  return {taken, calls: calls.map((call) => call.join(" "))};
};
const opened = (files) => files.filter((entry) => entry.open).map((entry) => entry.dataset.path);

out.map = run("({macro: MATCH_KEYS.macro, micro: MATCH_KEYS.micro})");

const card = {id: "review:1", kind: "review", blocked_kind: ""};
const mv = sandbox.matchView;
mv.front = card;
sandbox.front = article(card.id, []);
out.card = {};
for (const key of ["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown", "d", "a", "q", "Backspace", "D"]) {
  out.card[key] = press(key);
}
out.card["Shift+d"] = press("D", true);
out.card["Tab"] = press("Tab");
out.card["Shift+Tab"] = press("Tab", true);
out.card.w = {...press("w"), order: [...mv.order], skipped: [...mv.needSkipped]};
out.card.s = {...press("s"), order: [...mv.order], skipped: [...mv.needSkipped]};
out.held = {d: press("d", false, true), a: press("a", false, true)};
out.before = run(`[cardBefore(["A", "B", "C", "D"], new Set(["C", "D"])), cardBefore(["C", "D", "E"], new Set(["C", "D", "E"])), cardBefore(["A", "C"], new Set(["C"])), cardBefore([], new Set())]`);
mv.ring = {ids: ["review:1"], idle: new Set()};
out.alone = {w: press("w"), s: press("s")};
mv.ring = {ids: ["review:1", "review:2"], idle: new Set(["review:2"])};
out.grouped = press("s");
const kept = [mv.front, mv.order];
mv.front = {id: "review:9", kind: "review", blocked_kind: "needs_you"};
const holding = (ids) => {
  mv.order = [...ids];
  mv.ring = {ids: [...ids], idle: new Set()};
  return {w: press("w"), s: press("s"), order: [...mv.order]};
};
out.needs = {alone: holding(["review:9"]), behind: holding(["review:9", "review:1"]), later: press("q")};
mv.needSkipped.add("review:9");
mv.order = ["review:9", "review:1"];
out.needs.aside = {s: press("s"), order: [...mv.order]};
mv.needSkipped.delete("review:9");
[mv.front, mv.order] = kept;
mv.ring = {ids: ["review:1", "review:2"], idle: new Set()};
sandbox.ui.screen = "home";
out.home = {w: press("w"), s: press("s"), d: press("d")};
mv.dom.stack.isConnected = false;
out.detached = {w: press("w"), s: press("s")};
mv.dom.stack.isConnected = true;
sandbox.ui.screen = "match";
mv.slot = "pause";
out.idle = {q: press("q"), s: press("s"), w: press("w")};
mv.slot = "later";
const heads = [file("one.py", false, -50), file("two.py", true, 0), file("three.py", false, 120)];
sandbox.front = article("review:5", heads);
out.pageDown = {key: press("PageDown"), current: mv.files.current, open: opened(heads)};
out.pageUp = {key: press("PageUp"), current: mv.files.current};
sandbox.front = article(card.id, []);

const three = () => [file("one.py", false), file("two.py", true), file("three.py", false)];
let files = three();
sandbox.front = article("review:2", files);
out.next = {key: press("ArrowRight"), open: opened(files)};
files = three();
sandbox.front = article("review:3", files);
out.previous = {key: press("ArrowLeft"), open: opened(files)};
out.firstEdge = {key: press("ArrowLeft"), open: opened(files)};
out.close = {key: press("Tab"), open: opened(files), closed: [...sandbox.matchView.files.closed]};
out.closedNone = press("Tab");
out.reopen = {key: press("Tab", true), open: opened(files), current: sandbox.matchView.files.current};
out.reopenNone = press("Tab", true);
press("Tab");
files = three();
sandbox.front = article("review:4", files);
out.otherCard = {key: press("Tab", true), open: opened(files)};

const red = (id) => ({id, ref: id, kind: "commit", gate: "fail", blocked: "", blocked_kind: "", files: [], diff_sha256: "d"});
const picked = [[red("review:r1"), {verdict: "accept", risk: false}], [red("review:r2"), {verdict: "accept", risk: false}],
  [{id: "ask:1", ref: "ask:1", kind: "ask", blocked: "", blocked_kind: ""}, {verdict: "reject", risk: false}]];
sandbox.picked = picked;
sandbox.front = article("release", []);
sandbox.matchView.release = {
  accept: () => calls.push(["release"]), reject: () => calls.push(["stack"]), later: () => calls.push(["stack"]),
  acceptAll: () => sandbox.acceptRisks(sandbox.releasePlan(picked).held),
};
out.release = {};
mv.ring = {ids: ["release", "review:1"], idle: new Set()};
for (const key of ["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowDown", "d", "a", "q", "w", "s"]) {
  out.release[key] = press(key);
}
out.heldBefore = run("releasePlan(picked).held.length");
out.release["Shift+d"] = press("D", true);
out.after = run("({held: releasePlan(picked).held.length, lone: releasePlan(picked).lone.length, rest: releasePlan(picked).rest.length, verdicts: picked.map(([, decision]) => decision.verdict)})");
out.release.again = press("D", true);

const rowOf = (id) => ({dataset: {card: id}, attrs: {}, querySelector: () => ({click: () => calls.push(["main", id])}), setAttribute(name, value) { this.attrs[name] = value; }, scrollIntoView: () => {}});
let rows = ["a", "b", "c"].map(rowOf);
sandbox.matchView.dom.stack.querySelectorAll = () => rows;
const walk = (key, shift) => ({...press(key, shift), at: sandbox.matchView.releaseAt, focused: rows.filter((row) => row.attrs["data-focused"] === "true").map((row) => row.dataset.card)});
out.releaseTab = {
  forward: [walk("Tab"), walk("Tab"), walk("Tab"), walk("Tab")].map((step) => [step.taken, step.at, step.focused, step.calls]),
  back: [walk("Tab", true), walk("Tab", true)].map((step) => [step.taken, step.at, step.focused, step.calls]),
  space: press("Space"),
};
rows = [];
sandbox.matchView.releaseAt = "";
out.releaseTab.none = [press("Tab"), press("Tab", true), press("Space")];
console.log(JSON.stringify(out));
"""


def extracted(source: str) -> str:
    """Args:
        source: the text of page-match.js, as it stands or mutated for a negative control.

    Returns:
        The BLOCKS functions and LINES constants of it, constants declared with var.
    """
    parts = []
    for name in BLOCKS:
        found = re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0))
    for name in LINES:
        found = re.search(rf"^  const {name} = .*;$", source, re.MULTILINE)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0))
    return "\n".join(part.replace("  const ", "  var ", 1) if part.startswith("  const ") else part for part in parts)


def probe(source: str) -> dict:
    """Args:
        source: the text of page-match.js the probe runs.

    Returns:
        What PROBE printed for it.
    """
    done = subprocess.run(["node", "-e", PROBE, extracted(source), str(SHORTCUTS), str(HOLD)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestMatchKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe(MATCH.read_text(encoding="utf-8"))

    def test_the_map_keeps_the_arrows_micro_only_and_wasd_macro_only(self):
        macro, micro = self.data["map"]["macro"], self.data["map"]["micro"]
        self.assertEqual(macro, {"d": "accept", "a": "reject", "q": "later", "Backspace": "undo", "w": "before", "s": "after", "o": "github", "m": "merge", "r": "read", "l": "labels", "Shift+d": "acceptAll"})
        self.assertEqual(set(micro), {"ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Tab", "Shift+Tab", "PageUp", "PageDown"})
        self.assertEqual((micro["PageUp"], micro["PageDown"]), ("headBefore", "headAfter"))
        self.assertFalse(set(macro) & set(micro))
        self.assertFalse({"accept", "reject", "later", "undo", "acceptAll", "before", "after"} & set(micro.values()))

    def test_w_steps_back_to_the_last_card_and_s_turns_the_front_card_to_the_back_both_deciding_nothing(self):
        self.assertEqual(self.data["card"]["w"], {"taken": True, "calls": ["draw"], "order": ["review:3", "review:1", "review:2"], "skipped": []})
        self.assertEqual(self.data["card"]["s"], {"taken": True, "calls": ["draw"], "order": ["review:3", "review:2", "review:1"], "skipped": []})
        self.assertEqual(self.data["alone"], {"w": {"taken": False, "calls": []}, "s": {"taken": False, "calls": []}})

    def test_s_and_w_leave_a_needs_you_card_in_front_alone_or_with_cards_behind_it_and_show_why(self):
        held = {"taken": True, "calls": [f"notice {HOLD_HINT}"]}
        self.assertEqual(self.data["needs"]["alone"], {"w": held, "s": held, "order": ["review:9"]})
        self.assertEqual(self.data["needs"]["behind"], {"w": held, "s": held, "order": ["review:9", "review:1"]})

    def test_later_still_puts_a_needs_you_card_aside_and_s_then_turns_it(self):
        self.assertEqual(self.data["needs"]["later"], {"taken": True, "calls": ["later review:9"]})
        self.assertEqual(self.data["needs"]["aside"], {"s": {"taken": True, "calls": ["draw"]}, "order": ["review:1", "review:9"]})

    def test_negative_control_without_the_hold_s_and_w_move_past_a_needs_you_card(self):
        source = MATCH.read_text(encoding="utf-8")
        broken = probe(source.replace('(move === "before" || move === "after") && MatchHold.holdsFront(', 'false && MatchHold.holdsFront(', 1))
        self.assertEqual(broken["needs"]["behind"], {"w": {"taken": True, "calls": ["draw"]}, "s": {"taken": True, "calls": ["draw"]}, "order": ["review:1", "review:9"]})

    def test_s_leaves_a_card_alone_in_its_group_in_front_and_says_so(self):
        self.assertEqual(self.data["grouped"], {"taken": False, "calls": []})

    def test_negative_control_without_the_release_branch_tab_walks_nothing_on_the_release_card(self):
        source = MATCH.read_text(encoding="utf-8")
        gate = 'if (matchView.release && (move === "fileClose" || move === "fileReopen" || move === "space")) {'
        self.assertIn(gate, source)
        broken = probe(source.replace(gate, "if (false) {", 1))
        self.assertEqual(broken["releaseTab"]["space"], {"taken": False, "calls": []})
        self.assertEqual(broken["releaseTab"]["forward"][0][2], [])

    def test_negative_control_s_as_later_stamps_the_card(self):
        source = MATCH.read_text(encoding="utf-8")
        broken = probe(source.replace("return Boolean(matchView.front) && turnBack(matchView.front);", "laterCard(matchView.front);\n      return true;", 1))
        self.assertEqual(broken["card"]["s"]["calls"], ["later review:1"])

    def test_negative_control_s_that_ignores_the_groups_turns_an_action_card_behind_the_idle_ones(self):
        source = MATCH.read_text(encoding="utf-8")
        broken = probe(source.replace("cardBefore(matchView.ring.ids, matchView.ring.idle) === null", "matchView.ring.ids.length < 2", 1))
        self.assertEqual(broken["grouped"], {"taken": True, "calls": ["draw"]})

    def test_negative_control_s_that_always_says_taken_hides_a_refused_turn(self):
        source = MATCH.read_text(encoding="utf-8")
        broken = probe(source.replace("return Boolean(matchView.front) && turnBack(matchView.front);", "turnBack(matchView.front);\n      return true;", 1))
        self.assertEqual(broken["alone"]["s"], {"taken": True, "calls": []})

    def test_a_held_d_or_a_in_card_mode_neither_accepts_nor_rejects(self):
        self.assertEqual(self.data["held"], {"d": {"taken": True, "calls": []}, "a": {"taken": True, "calls": []}})

    def test_negative_control_without_the_repeat_check_a_held_d_accepts_card_after_card(self):
        source = MATCH.read_text(encoding="utf-8")
        broken = probe(source.replace('    if (repeat && (move === "accept" || move === "reject")) {\n      return true;\n    }\n', "", 1))
        self.assertEqual(broken["held"], {"d": {"taken": True, "calls": ["accept review:1"]}, "a": {"taken": True, "calls": ["reject review:1"]}})

    def test_the_card_before_is_the_last_of_the_front_cards_group(self):
        self.assertEqual(self.data["before"], ["B", "E", None, None])

    def test_w_and_s_move_cards_in_the_home_match_tile_and_nothing_without_a_shown_deck(self):
        self.assertEqual(self.data["home"], {"w": {"taken": True, "calls": ["draw"]}, "s": {"taken": True, "calls": ["draw"]}, "d": {"taken": True, "calls": ["accept review:1"]}})
        self.assertEqual(self.data["detached"], {"w": {"taken": False, "calls": []}, "s": {"taken": False, "calls": []}})

    def test_in_an_idle_deck_q_pauses_while_s_and_w_still_move_cards(self):
        self.assertEqual(self.data["idle"], {"q": {"taken": True, "calls": ["pause"]}, "s": {"taken": True, "calls": ["draw"]}, "w": {"taken": True, "calls": ["draw"]}})

    def test_page_down_and_page_up_jump_to_the_next_and_the_previous_file_head(self):
        self.assertEqual(self.data["pageDown"], {"key": {"taken": True, "calls": ["into three.py"]}, "current": "three.py", "open": ["two.py", "three.py"]})
        self.assertEqual(self.data["pageUp"], {"key": {"taken": True, "calls": ["into one.py"]}, "current": "one.py"})

    def test_negative_control_the_old_match_screen_gate_leaves_the_home_tile_deaf(self):
        source = MATCH.read_text(encoding="utf-8")
        broken = probe(source.replace(SCREEN_GATE, 'if (!move || ui.screen !== "match" || !matchShown()) {'))
        self.assertEqual(broken["home"]["s"], {"taken": False, "calls": []})
        self.assertNotEqual(broken["home"], self.data["home"])

    def test_arrows_on_a_front_card_decide_nothing_and_up_down_scroll_its_body(self):
        card = self.data["card"]
        self.assertEqual(card["ArrowDown"], {"taken": True, "calls": ["scroll 100"]})
        self.assertEqual(card["ArrowUp"], {"taken": True, "calls": ["scroll -100"]})
        self.assertEqual(card["ArrowRight"], {"taken": False, "calls": []})
        self.assertEqual(card["ArrowLeft"], {"taken": False, "calls": []})

    def test_d_a_q_and_backspace_decide_skip_and_undo(self):
        card = self.data["card"]
        self.assertEqual([card[key]["calls"] for key in ("d", "a", "q", "Backspace", "D")], [["accept review:1"], ["reject review:1"], ["later review:1"], ["undo"], ["accept review:1"]])

    def test_shift_d_and_tab_without_an_open_file_do_nothing_on_a_front_card(self):
        card = self.data["card"]
        self.assertEqual((card["Shift+d"], card["Tab"], card["Shift+Tab"]), ({"taken": False, "calls": []},) * 3)

    def test_with_file_two_of_three_open_right_opens_three_and_left_opens_one(self):
        self.assertEqual(self.data["next"], {"key": {"taken": True, "calls": ["into three.py"]}, "open": ["three.py"]})
        self.assertEqual(self.data["previous"], {"key": {"taken": True, "calls": ["into one.py"]}, "open": ["one.py"]})
        self.assertEqual(self.data["firstEdge"], {"key": {"taken": True, "calls": []}, "open": ["one.py"]})

    def test_tab_closes_the_open_file_and_shift_tab_reopens_it(self):
        self.assertEqual(self.data["close"], {"key": {"taken": True, "calls": []}, "open": [], "closed": ["one.py"]})
        self.assertEqual(self.data["closedNone"], {"taken": False, "calls": []})
        self.assertEqual(self.data["reopen"], {"key": {"taken": True, "calls": ["into one.py"]}, "open": ["one.py"], "current": "one.py"})
        self.assertEqual(self.data["reopenNone"], {"taken": False, "calls": []})

    def test_shift_tab_never_reopens_a_file_of_the_card_before(self):
        self.assertEqual(self.data["otherCard"], {"key": {"taken": False, "calls": []}, "open": ["two.py"]})

    def test_on_the_release_card_tab_walks_the_rows_that_need_a_manual_release_wraps_and_releases_nothing(self):
        walk = self.data["releaseTab"]
        self.assertEqual(walk["forward"], [[True, "a", ["a"], []], [True, "b", ["b"], []], [True, "c", ["c"], []], [True, "a", ["a"], []]])
        self.assertEqual(walk["back"], [[True, "c", ["c"], []], [True, "b", ["b"], []]])

    def test_on_the_release_card_space_runs_the_main_action_of_the_row_under_the_cursor_and_no_row_leaves_the_keys_alone(self):
        walk = self.data["releaseTab"]
        self.assertEqual(walk["space"], {"taken": True, "calls": ["main b"]})
        self.assertEqual(walk["none"], [{"taken": False, "calls": []}] * 3)

    def test_on_the_release_card_d_releases_a_and_q_return_to_the_stack_and_arrows_do_neither(self):
        release = self.data["release"]
        self.assertEqual([release[key]["calls"] for key in ("d", "a", "q", "s", "w")], [["release"], ["stack"], ["stack"], ["stack"], ["draw"]])
        self.assertEqual(release["ArrowDown"]["calls"], ["scroll 100"])
        for key in ("ArrowRight", "ArrowLeft"):
            self.assertEqual(release[key], {"taken": False, "calls": []}, key)

    def test_shift_d_on_the_release_card_accepts_every_waiting_risk_and_sends_no_release(self):
        self.assertEqual(self.data["heldBefore"], 2)
        self.assertEqual(self.data["release"]["Shift+d"], {"taken": True, "calls": ["draw"]})
        self.assertEqual(self.data["after"], {"held": 0, "lone": 2, "rest": 1, "verdicts": ["accept", "accept", "reject"]})
        self.assertEqual(self.data["release"]["again"], {"taken": True, "calls": ["toast Nothing waits for approval"]})


if __name__ == "__main__":
    unittest.main()
