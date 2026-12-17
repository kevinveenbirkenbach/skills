from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
KEY = "kvb-orchestrator.match-full"
PROBE = r"""
const vm = require("vm");
const kept = new Map();
const page = () => {
  const sandbox = {draws: 0, window: {localStorage: {getItem: (key) => (kept.has(key) ? kept.get(key) : null), setItem: (key, value) => kept.set(key, String(value))}}};
  sandbox.drawMatch = () => {
    sandbox.draws += 1;
  };
  vm.runInNewContext(process.argv[1], sandbox);
  return sandbox;
};
const raw = () => (kept.has("@KEY@") ? kept.get("@KEY@") : null);
const first = page();
const fresh = first.matchFull();
first.flipFull();
const on = {mode: first.matchFull(), raw: raw(), draws: first.draws};
const reloaded = page();
const back = reloaded.matchFull();
reloaded.flipFull();
const off = {mode: reloaded.matchFull(), raw: raw(), draws: reloaded.draws, reload: page().matchFull()};
const odd = ['"true"', "1", "yes", "{}"].map((value) => {
  kept.set("@KEY@", value);
  return page().matchFull();
});
console.log(JSON.stringify({fresh, on, back, off, odd}));
""".replace("@KEY@", KEY)
KEYS_PROBE = r"""
const vm = require("vm");
const kept = new Map();
class Element {
  constructor(tag, inStack) {
    Object.assign(this, {tagName: tag, inStack, isContentEditable: false});
  }
  closest(selector) {
    return this.inStack && selector === ".match-stack" ? this : null;
  }
}
class HTMLElement extends Element {}
const body = new HTMLElement("BODY", false);
const sandbox = {
  Shortcuts: require(process.argv[2]), MatchRisk: {riskOf: () => ""}, Element, HTMLElement, draws: 0, comments: 0,
  window: {localStorage: {getItem: (key) => (kept.has(key) ? kept.get(key) : null), setItem: (key, value) => kept.set(key, String(value))}},
  document: {body, getElementById: () => ({hidden: true})},
  ui: {screen: "match", views: {}},
  matchView: {dom: {stack: {isConnected: true}, home: false}, focus: null, front: null, release: null},
};
sandbox.drawMatch = () => {
  sandbox.draws += 1;
};
sandbox.feedbackKey = () => {
  sandbox.comments += 1;
  return true;
};
vm.runInNewContext(process.argv[1], sandbox);
const field = (tag) => Object.assign(new HTMLElement(tag, true), {isContentEditable: tag === "DIV"});
const press = (key, shiftKey, target = body) => {
  const before = {draws: sandbox.draws, comments: sandbox.comments};
  let prevented = false;
  sandbox.keyboard({key, shiftKey, target, ctrlKey: false, metaKey: false, altKey: false, repeat: false, isComposing: false, defaultPrevented: false, preventDefault: () => {
    prevented = true;
  }});
  return {prevented, mode: sandbox.matchFull(), stored: kept.has("@KEY@") ? kept.get("@KEY@") : null, draws: sandbox.draws - before.draws, comments: sandbox.comments - before.comments};
};
const out = {on: press("F", true), off: press("F", true)};
out.typed = ["INPUT", "TEXTAREA", "DIV"].map((tag) => press("F", true, field(tag)));
out.plain = press("f", false);
sandbox.ui.screen = "home";
sandbox.matchView.dom.home = true;
out.home = press("F", true);
console.log(JSON.stringify(out));
""".replace("@KEY@", KEY)
GUARD = "if (textTarget(event.target) || (overlayOpen()"


def lifted(source: str, names: tuple[str, ...]) -> str:
    """Args:
        source: a page template.
        names: its top-level constants and functions to lift out.

    Returns:
        Their source, each const turned into a var so the probe's context sees it.
    """
    parts = []
    for name in names:
        found = re.search(
            rf"^  const {name} = [^\n]*;$", source, re.MULTILINE
        ) or re.search(
            rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$",
            source,
            re.MULTILINE | re.DOTALL,
        )
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def template(name: str, old: str = "", new: str = "") -> str:
    """Args:
        name: a file under orchestrator/templates.
        old: its text to replace once, a negative control; empty for the file as it is.
        new: the replacement.

    Returns:
        The file's source with the replacement made.
    """
    source = (TEMPLATES / name).read_text(encoding="utf-8")
    if old:
        if old not in source:
            raise AssertionError(f"{name} lost {old!r}")
        source = source.replace(old, new, 1)
    return source


def run(probe: str, script: str, *args: str) -> dict:
    """Args:
        probe: the node script that drives the lifted code.
        script: the lifted code.
        args: further arguments of the probe.

    Returns:
        What the probe printed.
    """
    done = subprocess.run(
        ["node", "-e", probe, script, *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def stored_parts() -> list[str]:
    return [
        lifted(template("page-constants.js"), ("STORE",)),
        lifted(template("page-state.js"), ("stored", "keep")),
    ]


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-match.js to replace once, a negative control; empty for the file as it is.
        new: its replacement.

    Returns:
        What PROBE found: the mode of a fresh browser, after ⛶, after a reload, after ⛶ again, and for odd stored values.
    """
    return run(
        PROBE,
        "\n".join(
            [
                *stored_parts(),
                lifted(template("page-match.js", old, new), ("matchFull", "flipFull")),
            ]
        ),
    )


def keyed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-keyboard.js to replace once, a negative control; empty for the file as it is.
        new: its replacement.

    Returns:
        What KEYS_PROBE found for Shift+F on the page, twice, typed into a text field, plain F, and on Home.
    """
    keyboard = lifted(
        template("page-keyboard.js", old, new),
        (
            "keyLead",
            "KEY_LEAD_MS",
            "overlayOpen",
            "textTarget",
            "SHORTCUT_RUNS",
            "runShortcut",
            "keyboard",
            "keyScope",
            "shortcutHere",
            "pressChord",
        ),
    )
    match = lifted(
        template("page-match.js"),
        (
            "MATCH_KEYS",
            "MATCH_FOCUS_KEYS",
            "matchShown",
            "matchFull",
            "flipFull",
            "matchKey",
            "sudoKey",
        ),
    )
    return run(
        KEYS_PROBE,
        "\n".join([*stored_parts(), keyboard, match]),
        str(TEMPLATES / "shortcuts.js"),
    )


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchFullSize(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()
        cls.keys = keyed()

    def test_the_mode_starts_off_and_the_switch_stores_it_on(self):
        self.assertFalse(self.data["fresh"])
        self.assertEqual(self.data["on"], {"mode": True, "raw": "true", "draws": 1})

    def test_a_reload_reads_the_stored_mode_back_and_the_switch_turns_it_off_again(
        self,
    ):
        self.assertTrue(self.data["back"])
        self.assertEqual(
            self.data["off"],
            {"mode": False, "raw": "false", "draws": 1, "reload": False},
        )

    def test_negative_control_an_odd_stored_value_reads_as_off(self):
        self.assertEqual(self.data["odd"], [False, False, False, False])

    def test_negative_control_a_switch_that_does_not_store_loses_the_mode_on_reload(
        self,
    ):
        found = probed("keep(STORE.full, !matchFull());", "!matchFull();")
        self.assertEqual((found["on"]["mode"], found["back"]), (False, False))

    def test_shift_f_on_the_match_page_switches_the_mode_on_and_off_like_the_button(
        self,
    ):
        self.assertEqual(
            self.keys["on"],
            {
                "prevented": True,
                "mode": True,
                "stored": "true",
                "draws": 1,
                "comments": 0,
            },
        )
        self.assertEqual(
            self.keys["off"],
            {
                "prevented": True,
                "mode": False,
                "stored": "false",
                "draws": 1,
                "comments": 0,
            },
        )

    def test_shift_f_typed_into_an_input_a_textarea_or_an_editable_text_switches_nothing(
        self,
    ):
        self.assertEqual(
            self.keys["typed"],
            [
                {
                    "prevented": False,
                    "mode": False,
                    "stored": "false",
                    "draws": 0,
                    "comments": 0,
                }
            ]
            * 3,
        )

    def test_plain_f_stays_the_comment_key_and_the_home_tile_keeps_its_size(self):
        self.assertEqual(
            self.keys["plain"],
            {
                "prevented": True,
                "mode": False,
                "stored": "false",
                "draws": 0,
                "comments": 1,
            },
        )
        self.assertEqual(
            self.keys["home"],
            {
                "prevented": False,
                "mode": False,
                "stored": "false",
                "draws": 0,
                "comments": 0,
            },
        )

    def test_negative_control_without_the_text_field_guard_typing_shift_f_switches_the_mode(
        self,
    ):
        found = keyed(GUARD, "if ((overlayOpen()")
        self.assertEqual([one["mode"] for one in found["typed"]], [True, False, True])


if __name__ == "__main__":
    unittest.main()
