from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PICKS = {
    "page-agentset.js": [r"  const AGENT_SWITCHES = \[.*?^  \];", r"  function agentSettings\(.*?^  }", r"  function paintAgentSettings\(.*?^  }"],
    "page-agent.js": [r"  const AGENT_TAB_KEY = .*?;", r"  function followHistory\(.*?^  }", r"  function agentTabs\(.*?^  }"],
}
PROBE = """
const vm = require("vm");
class Node {
  constructor(tag, attrs, kids) {
    this.tag = tag;
    this.attrs = {};
    this.dataset = {};
    this.listeners = {};
    this.hidden = Boolean(attrs.hidden);
    this.kids = kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false);
    this.scrollTop = 0;
    this.scrollHeight = 900;
    for (const [key, value] of Object.entries(attrs)) {
      if (key === "on") {
        Object.assign(this.listeners, value);
      } else if (key.startsWith("data-")) {
        this.dataset[key.slice(5).replace(/-([a-z])/g, (_, char) => char.toUpperCase())] = String(value);
      } else if (key !== "hidden") {
        this.attrs[key] = String(value);
      }
    }
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
  }
  getAttribute(key) {
    return key in this.attrs ? this.attrs[key] : null;
  }
  all() {
    return this.kids.filter((kid) => kid instanceof Node).flatMap((kid) => [kid, ...kid.all()]);
  }
  querySelectorAll(selector) {
    const key = selector.match(/^\\[data-([a-z-]+)\\]$/)[1].replace(/-([a-z])/g, (_, char) => char.toUpperCase());
    return this.all().filter((node) => key in node.dataset);
  }
  click() {
    this.listeners.click();
  }
}
const saved = {};
const outputs = {sound: true, aloud: false, bubbles: true};
const sandbox = {
  out: {}, placed: [], seen: () => null, placePopup: () => sandbox.placed.push(sandbox.seen()), Node, saved, ui: {}, agentDom: null,
  h: (tag, attrs, ...kids) => new Node(tag, attrs || {}, kids),
  named: (label, hint) => ({title: hint || label, "aria-label": label}),
  icon: (name) => new Node("svg", {"data-icon": name}, []),
  caret: () => new Node("svg", {"data-icon": "caret"}, []),
  nameOf: (key) => key,
  setAgent: (key, what) => { outputs[what] = !outputs[what]; },
  agentOn: (key, what) => outputs[what],
  keep: (key, value) => { saved[key] = JSON.stringify(value); },
  stored: (key, fallback) => (key in saved ? JSON.parse(saved[key]) : fallback),
};
vm.createContext(sandbox);
vm.runInContext(process.argv[1].replace(/^  const /gm, "  var "), sandbox);
vm.runInContext(`
  const chip = agentSettings("s1");
  paintAgentSettings(chip);
  out.chip = {tag: chip.tag, cls: chip.attrs.class, agent: chip.dataset.agent, kids: chip.kids.map((kid) => kid.tag),
    switches: chip.kids.map((kid) => [kid.dataset.switch, kid.attrs["aria-pressed"], kid.attrs["aria-label"], kid.title])};
  out.before = out.chip.switches;
  chip.kids[1].click();
  paintAgentSettings(chip);
  out.after = chip.kids.map((kid) => [kid.dataset.switch, kid.attrs["aria-pressed"], kid.attrs["aria-label"], kid.title]);
  const tabsOf = () => {
    const body = new Node("div", {}, []);
    const panes = [["tasks", "Tasks", new Node("div", {}, [])], ["history", "History", new Node("div", {hidden: true}, [])]];
    const bar = agentTabs(body, panes);
    const state = () => ({tab: body.dataset.tab, hidden: panes.map(([, , pane]) => pane.hidden), selected: bar.kids.map((kid) => kid.attrs["aria-selected"]), top: body.scrollTop});
    return {body, bar, state};
  };
  const first = tabsOf();
  out.fresh = first.state();
  seen = () => first.state().hidden;
  placed.length = 0;
  first.bar.kids[1].click();
  out.placed = [...placed];
  seen = () => null;
  out.history = first.state();
  out.stored = saved[AGENT_TAB_KEY];
  out.again = tabsOf().state();
  agentDom = {body: first.body};
  first.body.scrollTop = 100;
  ui.agentPinned = false;
  followHistory();
  out.scrolledUp = first.body.scrollTop;
  ui.agentPinned = true;
  followHistory();
  out.pinned = first.body.scrollTop;
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def source() -> str:
    """Returns:
        The picked constants and functions of PICKS as they stand in their templates.
    """
    parts = []
    for name, patterns in PICKS.items():
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        for pattern in patterns:
            found = re.search(rf"^{pattern}$", text, re.MULTILINE | re.DOTALL)
            if found is None:
                raise AssertionError(f"{pattern} not found in {name}")
            parts.append(found.group(0))
    return "\n".join(parts)


def probed(old: str, new: str) -> dict:
    """Args:
        old: a text of source() replaced once by new, a negative control; "" for the source as it stands.
        new: its replacement.

    Returns:
        What PROBE found.
    """
    text = source()
    if old and old not in text:
        raise AssertionError(f"the source lost {old!r}")
    done = subprocess.run(["node", "-e", PROBE, text.replace(old, new, 1) if old else text], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestAgentCardChips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed("", "")

    def test_the_outputs_are_three_toggle_buttons_in_the_head_without_a_menu(self):
        chip = self.data["chip"]
        self.assertEqual(chip["tag"], "div")
        self.assertNotIn("menu", chip["cls"].split())
        self.assertEqual(chip["agent"], "s1")
        self.assertEqual(chip["kids"], ["button", "button", "button"])
        self.assertEqual([what for what, *_ in chip["switches"]], ["sound", "aloud", "bubbles"])

    def test_each_toggle_reports_the_state_of_its_output_and_an_off_one_reads_false(self):
        pressed = {what: (state, label) for what, state, label, _ in self.data["chip"]["switches"]}
        self.assertEqual(pressed, {"sound": ("true", "Sound: on"), "aloud": ("false", "Read aloud: off"), "bubbles": ("true", "Bubbles: on")})

    @staticmethod
    def pressed(data: dict) -> tuple[list, list]:
        """Returns:
            The (switch, aria-pressed, aria-label, tooltip) rows of the toggle pressed in PROBE, Read aloud, before and
            after the press, then the rows of the other two before and after it.
        """
        before, after = data["before"], data["after"]
        return [before[1], after[1]], [[row for row in rows if row[0] != "aloud"] for rows in (before, after)]

    def test_a_press_flips_its_toggle_and_its_label_and_tooltip_follow_while_the_others_stay(self):
        (before, after), others = self.pressed(self.data)
        self.assertEqual((before[1], after[1]), ("false", "true"))
        self.assertNotEqual(after[2], before[2])
        self.assertNotEqual(after[3], before[3])
        self.assertEqual(others[0], others[1])

    def test_negative_control_without_the_repaint_of_its_tooltip_the_tooltip_keeps_the_old_state(self):
        (before, after), _ = self.pressed(probed("button.title = ", "button.stale = "))
        self.assertEqual((before[1], after[1]), ("false", "true"))
        self.assertEqual(after[3], before[3])

    def test_the_first_tab_shows_until_another_is_picked_and_the_pick_is_kept(self):
        self.assertEqual(self.data["fresh"], {"tab": "tasks", "hidden": [False, True], "selected": ["true", "false"], "top": 0})
        self.assertEqual(self.data["history"], {"tab": "history", "hidden": [True, False], "selected": ["false", "true"], "top": 900})
        self.assertEqual(self.data["stored"], '"history"')
        self.assertEqual(self.data["again"]["tab"], "history")

    def test_the_dialog_is_placed_anew_once_the_picked_pane_shows(self):
        self.assertEqual(self.data["placed"], [[True, False]])

    def test_history_follows_its_newest_entry_only_while_pinned(self):
        self.assertEqual((self.data["scrolledUp"], self.data["pinned"]), (100, 900))


if __name__ == "__main__":
    unittest.main()
