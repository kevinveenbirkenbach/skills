from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
KEYBOARD = HUB / "templates" / "page-keyboard.js"
PROBE = r"""
const vm = require("vm");
const calls = [];
class HTMLElement {}
const sandbox = {
  HTMLElement, calls,
  slashOpen: () => false, document: {getElementById: () => ({hidden: true})}, space: {look: false}, popupDialog: () => ({open: false}),
  dataDrawerOpen: () => false, noticeShut: () => calls.push("close notice") > 0, flipBack: () => calls.push("flip"), drawMatch: () => calls.push("quit focus"),
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (connected, same) => {
  calls.length = 0;
  const dom = {stack: {isConnected: connected}};
  const watch = new AbortController();
  sandbox.matchView = {focus: {key: "review:7@h7", page: 0, steps: [], dom}, dom: same ? dom : null, focusWatch: watch};
  vm.runInNewContext("closeTop(new HTMLElement())", sandbox);
  return {calls: [...calls], focus: Boolean(sandbox.matchView.focus), unbound: watch.signal.aborted};
};
console.log(JSON.stringify({left: run(false, false), shown: run(true, true)}));
"""


def probed(match: str) -> dict:
    """Args:
        match: the text of page-match.js, real or mutated.

    Returns:
        What one Esc did with focus mode left on a Match screen no longer shown and a notice open, then with focus mode
        on the Match screen shown now.
    """
    keyboard = KEYBOARD.read_text(encoding="utf-8")
    parts = [re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL).group(0) for source, name in ((match, "matchFocusQuit"), (match, "focusEnd"), (keyboard, "closeTop"), (keyboard, "innerMenuHost"))]
    parts += [re.search(rf"^  const {name} = .*;$", source, re.MULTILINE).group(0).replace("const ", "var ", 1) for source, name in ((match, "focusHere"), (match, "matchShown"), (keyboard, "textTarget"), (keyboard, "menuOpen"))]
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts).replace("[...document.querySelectorAll(MENUS)]", "[]")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestFocusModeLeftBehind(unittest.TestCase):
    def setUp(self):
        self.found = probed(MATCH.read_text(encoding="utf-8"))

    def test_one_esc_on_another_screen_closes_the_notice_and_ends_focus_mode_with_its_scroll_listener(self):
        self.assertEqual(self.found["left"], {"calls": ["close notice"], "focus": False, "unbound": True})

    def test_esc_on_the_match_screen_quits_focus_mode_before_any_notice_and_unbinds_its_scroll_listener(self):
        self.assertEqual(self.found["shown"], {"calls": ["quit focus"], "focus": False, "unbound": True})

    def test_negative_control_focus_mode_quit_without_the_screen_check_swallows_the_esc(self):
        found = probed(MATCH.read_text(encoding="utf-8").replace("    if (!focusHere()) {\n", "    if (!matchView.focus) {\n", 1))
        self.assertEqual(found["left"], {"calls": ["quit focus"], "focus": False, "unbound": True})

    def test_negative_control_a_quit_that_only_drops_the_focus_leaves_its_scroll_listener_bound(self):
        found = probed(MATCH.read_text(encoding="utf-8").replace("    focusEnd();\n    drawMatch(true);\n    return true;", "    matchView.focus = null;\n    drawMatch(true);\n    return true;", 1))
        self.assertEqual(found["shown"], {"calls": ["quit focus"], "focus": False, "unbound": False})


if __name__ == "__main__":
    unittest.main()
