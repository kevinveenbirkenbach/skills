from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
WIDE = "kvb-orchestrator.match-wide"
FULL = "kvb-orchestrator.match-full"
PROBE = r"""
const vm = require("vm");
const kept = new Map();
const MatchSize = vm.runInNewContext(`${process.argv[2]}\n;MatchSize`, {});
const h = (tag, attrs, ...kids) => ({tag, attrs: {...attrs}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false)});
const page = (home = false) => {
  const sandbox = {draws: 0, MatchSize, matchView: {dom: {home}}, h, icon: (name) => h("svg", {"data-icon": name}),
    named: (label, hint) => ({title: hint || label, "aria-label": label}), Shortcuts: {hint: (id, text) => `${text} · Shift+F`},
    window: {localStorage: {getItem: (key) => (kept.has(key) ? kept.get(key) : null), setItem: (key, value) => kept.set(key, String(value))}}};
  sandbox.drawMatch = () => {
    sandbox.draws += 1;
  };
  vm.runInNewContext(process.argv[1], sandbox);
  return sandbox;
};
const raw = () => ["@WIDE@", "@FULL@"].map((key) => (kept.has(key) ? kept.get(key) : null));
const face = (one) => {
  const button = one.sizeButton();
  const [glyph, dots] = button.kids;
  return {mode: button.attrs["data-mode"], icon: glyph.attrs["data-icon"], label: button.attrs["aria-label"], tip: button.attrs.title, dots: dots.kids.map((dot) => dot.attrs["data-on"])};
};
const walk = (home) => {
  const one = page(home);
  const steps = [{mode: one.sizeMode(), raw: raw(), face: face(one)}];
  for (let click = 0; click < 3; click += 1) {
    one.cycleSize();
    steps.push({mode: one.sizeMode(), raw: raw(), face: face(one)});
  }
  return {steps, draws: one.draws};
};
const out = {fresh: page().sizeMode(), walk: walk(false)};
kept.clear();
page().cycleSize();
out.reload = page().sizeMode();
const stored = (wide, full) => {
  kept.clear();
  [["@WIDE@", wide], ["@FULL@", full]].filter(([, value]) => value !== null).forEach(([key, value]) => kept.set(key, value));
  return [page().sizeMode(), page(true).sizeMode()];
};
out.kept = {full: stored(null, "true"), both: stored("true", "true"), wide: stored("true", null), odd: ['"true"', "1", "yes", "{}"].map((value) => stored(value, value))};
kept.clear();
out.home = walk(true);
console.log(JSON.stringify(out));
""".replace("@WIDE@", WIDE).replace("@FULL@", FULL)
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
  Shortcuts: require(process.argv[2]), MatchSize: require(process.argv[3]), MatchRisk: {riskOf: () => ""}, Element, HTMLElement, draws: 0, comments: 0,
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
  return {prevented, mode: sandbox.sizeMode(), draws: sandbox.draws - before.draws, comments: sandbox.comments - before.comments};
};
const out = {cycle: [press("F", true), press("F", true), press("F", true)]};
out.typed = ["INPUT", "TEXTAREA", "DIV"].map((tag) => press("F", true, field(tag)));
out.plain = press("f", false);
sandbox.ui.screen = "home";
sandbox.matchView.dom.home = true;
out.home = press("F", true);
console.log(JSON.stringify(out));
"""
GUARD = "if (textTarget(event.target) || (overlayOpen()"
KEEP_WIDE = "keep(STORE.wide, flags.wide);"
FULL_FIRST = """    if (full && !home) {
      return "full";
    }
    return wide ? "wide" : "normal";"""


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


AS_IS = ("", "")


def probed(match: tuple[str, str], size: tuple[str, str]) -> dict:
    """Args:
        match: text of page-match.js to replace once and its replacement, a negative control; AS_IS for the file as it is.
        size: the same for sizecycle.js.

    Returns:
        What PROBE found: the mode of a fresh browser, three clicks with the button's face after each, a reload, the
        flags a browser kept before 393, and the Home tile's cycle.
    """
    return run(
        PROBE,
        "\n".join(
            [
                *stored_parts(),
                lifted(template("page-match.js", *match), ("matchHome", "sizeMode", "cycleSize")),
                lifted(template("matchlayout.js"), ("sizeButton",)),
            ]
        ),
        template("sizecycle.js", *size),
    )


def keyed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-keyboard.js to replace once, a negative control; empty for the file as it is.
        new: its replacement.

    Returns:
        What KEYS_PROBE found for Shift+F on the page, three times, typed into a text field, plain F, and on Home.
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
            "matchHome",
            "sizeMode",
            "cycleSize",
            "matchKey",
            "sudoKey",
        ),
    )
    return run(
        KEYS_PROBE,
        "\n".join([*stored_parts(), keyboard, match]),
        str(TEMPLATES / "shortcuts.js"),
        str(TEMPLATES / "sizecycle.js"),
    )


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchSizeCycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(AS_IS, AS_IS)
        cls.keys = keyed()

    def test_a_fresh_browser_starts_normal(self):
        self.assertEqual(self.data["fresh"], "normal")

    def test_three_clicks_go_wide_full_and_back_to_normal_storing_both_flags(self):
        steps = self.data["walk"]["steps"]
        self.assertEqual(
            [(step["mode"], step["raw"]) for step in steps],
            [
                ("normal", [None, None]),
                ("wide", ["true", "false"]),
                ("full", ["true", "true"]),
                ("normal", ["false", "false"]),
            ],
        )
        self.assertEqual(self.data["walk"]["draws"], 3)

    def test_the_icon_shows_the_current_mode_and_one_dot_is_on(self):
        faces = [step["face"] for step in self.data["walk"]["steps"]]
        self.assertEqual(
            [(face["mode"], face["icon"], face["label"], face["dots"]) for face in faces],
            [
                ("normal", "bi-square", "Size: Normal", ["true", "false", "false"]),
                ("wide", "bi-arrows-angle-expand", "Size: Wide", ["false", "true", "false"]),
                ("full", "bi-fullscreen", "Size: Full", ["false", "false", "true"]),
                ("normal", "bi-square", "Size: Normal", ["true", "false", "false"]),
            ],
        )

    def test_the_tip_names_the_current_mode_the_next_one_and_shift_f(self):
        tips = [step["face"]["tip"] for step in self.data["walk"]["steps"][:3]]
        for tip, now, then in zip(tips, ("Normal", "Wide", "Full"), ("Wide", "Full", "Normal"), strict=True):
            with self.subTest(now=now):
                self.assertTrue(tip.startswith(f"Size: {now},"), tip)
                self.assertIn(f"Next: {then},", tip)
                self.assertTrue(tip.endswith(" · Shift+F"), tip)

    def test_a_reload_reads_the_kept_mode_back(self):
        self.assertEqual(self.data["reload"], "wide")

    def test_flags_kept_before_the_cycle_read_back_and_full_wins_over_wide(self):
        kept = self.data["kept"]
        self.assertEqual(kept["full"], ["full", "normal"])
        self.assertEqual(kept["both"], ["full", "wide"])
        self.assertEqual(kept["wide"], ["wide", "wide"])
        self.assertEqual(kept["odd"], [["normal", "normal"]] * 4)

    def test_the_home_tile_cycles_normal_and_wide_only(self):
        steps = self.data["home"]["steps"]
        self.assertEqual([step["mode"] for step in steps], ["normal", "wide", "normal", "wide"])
        self.assertEqual(steps[0]["face"]["dots"], ["true", "false"])
        self.assertFalse(steps[0]["face"]["tip"].endswith("Shift+F"))

    def test_negative_control_a_cycle_that_does_not_keep_wide_loses_it_on_reload(self):
        found = probed((KEEP_WIDE, ""), AS_IS)
        self.assertEqual(found["reload"], "normal")

    def test_negative_control_wide_before_full_reads_old_full_browsers_as_wide(self):
        found = probed(AS_IS, (FULL_FIRST, '    if (wide) {\n      return "wide";\n    }\n    return full && !home ? "full" : "normal";'))
        self.assertEqual(found["kept"]["both"][0], "wide")

    def test_shift_f_moves_the_size_on_one_step_like_the_button(self):
        self.assertEqual(
            [(one["prevented"], one["mode"], one["draws"], one["comments"]) for one in self.keys["cycle"]],
            [(True, "wide", 1, 0), (True, "full", 1, 0), (True, "normal", 1, 0)],
        )

    def test_shift_f_typed_into_an_input_a_textarea_or_an_editable_text_moves_nothing(self):
        self.assertEqual(
            self.keys["typed"],
            [{"prevented": False, "mode": "normal", "draws": 0, "comments": 0}] * 3,
        )

    def test_plain_f_stays_the_comment_key_and_the_home_tile_keeps_its_size(self):
        self.assertEqual(
            self.keys["plain"],
            {"prevented": True, "mode": "normal", "draws": 0, "comments": 1},
        )
        self.assertEqual(
            self.keys["home"],
            {"prevented": False, "mode": "normal", "draws": 0, "comments": 0},
        )

    def test_negative_control_without_the_text_field_guard_typing_shift_f_moves_the_size(
        self,
    ):
        found = keyed(GUARD, "if ((overlayOpen()")
        self.assertEqual([one["mode"] for one in found["typed"]], ["wide", "full", "normal"])


if __name__ == "__main__":
    unittest.main()
