"""Exercise requirements 123, 235 and 321: focus mode pages through a card's files, W and S step files, D and A judge them, the summary decides with the deck's buttons."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from _focus_support import MATCH, PROBE, SHORTCUTS, extracted, probed
from hub_support import HUB

__all__ = ["PROBE", "extracted"]
KEYBOARD = HUB / "templates" / "page-keyboard.js"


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


if __name__ == "__main__":
    unittest.main()
