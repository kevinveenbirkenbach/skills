from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ("shortcuts.js", "keymap.js", "keyprofiles.js", "nav.js", "padmap.js")
PICKS = {
    "page-match.js": ("matchKey", "sudoKey", "MATCH_KEYS", "MATCH_FOCUS_KEYS"),
    "page-keyboard.js": ("keyLead", "KEY_LEAD_MS", "textTarget", "keyScope", "shortcutHere", "runShortcut", "pressChord"),
    "page-keys.js": ("padPress", "padFrame", "keyRow"),
    "page-pad.js": ("PAD_SEEN", "padView", "padGreet"),
}
PROBE = r"""
const vm = require("vm");
const [S, K, P, nav, M] = process.argv.slice(2, 7).map(require);
const source = process.argv[1];
const actions = () => [...S.TABLE, ...K.views(nav.TABS, nav.subViews, S.TABLE)];
const merged = (ids, profiles = P.SHIPPED) => P.merge(actions(), profiles.filter((one) => ids.includes(one.id)));
const out = {};

out.clashes = {standard: P.clashes(actions(), S.SCOPES, S.overlaps), defaults: P.clashes(merged(P.DEFAULT_ACTIVE), S.SCOPES, S.overlaps), all: P.clashes(merged(P.SHIPPED.map((one) => one.id)), S.SCOPES, S.overlaps)};
const rogue = {id: "rogue", label: "Rogue", keys: {"match-reject": ["k"]}};
out.clashes.negative = P.clashes(merged(["right", "rogue"], [...P.SHIPPED, rogue]), S.SCOPES, S.overlaps);
const right = merged(["right"]);
const keysOf = (table, id) => table.find((item) => item.id === id).keys;
out.taken = {github: keysOf(right, "match-github"), labels: keysOf(right, "match-labels"), range: keysOf(right, "range-next"), later: keysOf(right, "match-later")};

const calls = [];
const rec = (name) => (...args) => {
  calls.push([name, ...args.map((one) => (typeof one === "string" ? one : one && one.id)).filter(Boolean)].join(" "));
  return true;
};
const card = {id: "review:1", kind: "review"};
const store = new Map();
const sandbox = {
  Shortcuts: S, Keymap: K, KeyProfiles: P, PadMap: M, MatchRisk: {riskOf: () => ""}, calls, ui: {screen: "match", views: {}},
  matchView: {focus: null, front: card, release: null, slot: "later", needSkipped: new Set(), dom: {stack: {querySelector: () => ({})}}},
  matchShown: () => true, focusToggle: rec("mode"), focusEnter: rec("focus"), undoStep: rec("undo"), earlierCard: rec("before"), turnBack: rec("after"),
  acceptCard: rec("accept"), rejectCard: rec("reject"), laterCard: rec("later"), pauseDeck: rec("pause"), githubKey: rec("github"), matchMicro: rec("micro"),
  releaseTab: rec("release"), lapsedCard: () => false, notice: rec("notice"), MatchHold: {holdsFront: () => false},
  focusedOn: () => true, controlFocused: () => false, summaryKey: () => false, focusMoveKey: rec("page"),
  overlayOpen: () => false, SHORTCUT_RUNS: {}, HTMLElement: class {}, Element: class {},
  keysView: {recording: null, down: new Map(), polling: true, pads: {}, profiles: {active: []}}, keyBind: rec("bind"), keyActions: () => actions(), keyProfiles: () => sandbox.keysView.profiles,
  padMapClose: () => null, padSticks: () => null, padFallback: rec("fallback"), menuOpen: false, ctxShown: () => sandbox.menuOpen,
  ctxPad: (pad) => calls.push(`ctxPad ${pad.index}`), pausing: false, matchFeed: {hushes: () => sandbox.pausing},
  frames: [], window: {requestAnimationFrame: (run) => sandbox.frames.push(run)},
  stored: (key, fallback) => (store.has(key) ? store.get(key) : fallback), keep: (key, value) => store.set(key, value),
  appended: [], h: (tag, attrs, ...kids) => ({tag, attrs, kids, remove: () => null}), icon: (name) => name, padProfileLoad: () => null,
  keyRemove: rec("remove"), keyRecord: rec("record"), keyReset: rec("reset"),
};
sandbox.document = {activeElement: null, body: {append: (node) => sandbox.appended.push(node)}};
sandbox.document.activeElement = sandbox.document.body;
vm.runInNewContext(source, sandbox);
const run = (code) => vm.runInNewContext(code, sandbox);
const use = (ids) => S.use(merged(ids));
const press = (key, shift = false) => {
  calls.length = 0;
  const taken = run(`matchKey(${JSON.stringify(key)}, ${shift})`);
  return [taken, [...calls]];
};

const pairs = [["k", "d"], ["l", "s"], ["\u00f6", "a"], ["i", "e"], ["o", "w"], ["p", "q"], [",", "c"], [".", "x"], ["-", "Backspace"], ["y", "Backspace"]];
const modes = {};
for (const ids of [["standard"], P.DEFAULT_ACTIVE]) {
  use(ids);
  for (const focus of [null, {page: 0}]) {
    sandbox.matchView.focus = focus;
    const mode = `${ids.length}-${focus ? "file" : "card"}`;
    modes[mode] = Object.fromEntries(pairs.map(([mirror, left]) => [mirror, {mirror: press(mirror), left: press(left)}]));
    modes[mode]["Shift+k"] = {mirror: press("k", true), left: press("d", true)};
  }
}
out.modes = modes;

const pad = {index: 0, mapping: "standard", axes: [0, 0, 0, 0], buttons: Array.from({length: 17}, () => ({pressed: false, value: 0}))};
sandbox.navigator = {getGamepads: () => [pad]};
const frame = () => {
  const next = sandbox.frames.shift();
  if (next) {
    next();
  }
};
const tap = (index) => {
  calls.length = 0;
  sandbox.frames.length = 0;
  sandbox.frames.push(() => run("padFrame()"));
  pad.buttons[index] = {pressed: true, value: 1};
  frame();
  pad.buttons[index] = {pressed: false, value: 0};
  frame();
  return [...calls];
};
use([...P.DEFAULT_ACTIVE, "xbox360"]);
sandbox.matchView.focus = null;
out.pad = {a: tap(0), b: tap(1), x: tap(2)};
sandbox.matchView.focus = {page: 0};
out.pad.y = tap(3);
out.pad.rs = tap(11);
sandbox.matchView.focus = null;
sandbox.menuOpen = true;
out.pad.menu = tap(0);
sandbox.menuOpen = false;
sandbox.pausing = true;
out.pad.pause = [tap(0), tap(3)];
sandbox.pausing = false;
use(P.DEFAULT_ACTIVE);
out.pad.unloaded = tap(0);
out.pad.dpad = tap(15);

vm.runInNewContext("var padView = {greeted: false, overlay: null};", sandbox);
sandbox.appended.length = 0;
store.clear();
out.greet = {first: Boolean(run("padGreet()")), again: Boolean(run("padGreet()")), shown: sandbox.appended.length, kept: store.get("kvb-orchestrator.pad-seen")};
vm.runInNewContext("var padView = {greeted: Boolean(stored(PAD_SEEN, false)), overlay: null};", sandbox);
out.greet.otherTab = Boolean(run("padGreet()"));
store.clear();
vm.runInNewContext("var padView = {greeted: Boolean(stored(PAD_SEEN, false)), overlay: null};", sandbox);
out.greet.freshBrowser = Boolean(run("padGreet()"));
out.greet.rows = sandbox.appended[0].kids[1].kids[0].length;

const base = Object.fromEntries(actions().map((item) => [item.id, item.keys]));
const applied = (keys) => P.merge(K.effective(actions(), keys, {}), P.active(P.stateOf(null)));
const first = K.add(applied({}), S.SCOPES, {}, base, "match-accept", "j");
const second = K.add(applied(first.store), S.SCOPES, first.store, base, "match-reject", "j");
const third = K.add(applied(first.store), S.SCOPES, first.store, base, "match-reject", "k");
out.rebind = {first: first.store, holder: second.holder ? second.holder.id : null, kept: second.store, profileKey: third.holder ? third.holder.id : null};
S.use(applied(first.store));
out.rebind.sheet = S.sheet("Accept the front card").flatMap((group) => group.rows.map(([keys]) => keys));

out.trip = P.SHIPPED.map((profile) => JSON.stringify(P.parse(P.serialize(profile))) === JSON.stringify({id: profile.id, label: profile.label, keys: profile.keys}));
out.broken = ["{", JSON.stringify({format: "other", id: "x", label: "X", keys: {}}), JSON.stringify({format: "kvb-orchestrator.key-profile", id: "Bad Id", label: "X", keys: {}}), JSON.stringify({format: "kvb-orchestrator.key-profile", id: "x", label: "X", keys: {a: "k"}})].map((text) => {
  try {
    P.parse(text);
    return "parsed";
  } catch (error) {
    return error.name;
  }
});
const own = P.adopt(P.stateOf(null), P.parse(P.serialize({id: "couch", label: "Couch", keys: {"match-accept": ["pad:A"]}})));
out.state = {fresh: P.stateOf(null), adopted: own.active, listed: P.listed(P.stateOf(JSON.parse(JSON.stringify(own)))).map((one) => one.id), off: P.toggle(own, "right").active};

const couch = {couch: {label: "Couch", keys: {"match-later": ["pad:X"]}}, right: {label: "Shadow", keys: {}}};
const fresh = P.stateOf(null);
out.templates = {listed: P.listed(fresh, couch).map((one) => [one.id, Boolean(one.server)]), off: P.active(fresh, couch).map((one) => one.id), on: P.active(P.toggle(fresh, "couch"), couch).map((one) => one.id),
  saved: P.template({}, {id: "sofa", label: "Sofa", keys: {"match-accept": ["k"]}, server: true})};
const row = run(`keyRow({id: "match-accept", label: "Accept", keys: ["d", "k"]}, {}, ["d"])`);
out.chips = row.kids[1].kids[0].map((chip) => ({key: chip.attrs["data-key"], profile: chip.attrs["data-profile"] || null, remove: chip.kids.some((kid) => kid && kid.tag === "button")}));
const box = (left, top) => ({left, top, width: 20, height: 20});
const boxes = [box(100, 100), box(300, 110), box(200, 400), box(-200, 100), box(150, 105)];
out.nearest = ["pad:Right", "pad:Left", "pad:Down", "pad:Up", "pad:A"].map((key) => M.nearest(box(100, 100), boxes, key));
out.origin = M.nearest(M.origin("pad:Right", 1000, 600), boxes, "pad:Right");
out.scroll = [M.scrollStep(0.1), M.scrollStep(1), M.scrollStep(-0.5)];
console.log(JSON.stringify(out));
"""


def picked(path_name: str, names: tuple[str, ...], text: str | None = None) -> str:
    """Args:
        path_name: a template file name.
        names: the functions and constants to take from it.
        text: the file's text, as it stands or mutated for a negative control; read from disk when None.

    Returns:
        The named blocks, constants declared with var.
    """
    source = text if text is not None else (TEMPLATES / path_name).read_text(encoding="utf-8")
    parts = []
    for name in names:
        found = re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL) or re.search(rf"^  const {name} = .*?;$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {path_name}")
        parts.append(found.group(0).replace("  const ", "  var ", 1))
    return "\n".join(parts)


def swapped(name: str, mutate: dict[str, tuple[str, str]]) -> str:
    """Args:
        name: a template file name.
        mutate: template name to (old, new).

    Returns:
        The file's text with its swap applied, if it has one.

    Raises:
        AssertionError: the swap's old text is not in the file.
    """
    text = (TEMPLATES / name).read_text(encoding="utf-8")
    if name not in mutate:
        return text
    old, new = mutate[name]
    if old not in text:
        raise AssertionError(f"mutation target missing in {name}")
    return text.replace(old, new)


def probed(mutate: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        mutate: template name to (old, new), a text swap applied before the probe runs, for a negative control.

    Returns:
        What PROBE printed.
    """
    mutate = mutate or {}
    source = "\n".join(picked(name, names, swapped(name, mutate)) for name, names in PICKS.items())
    with tempfile.TemporaryDirectory() as scratch:
        modules = []
        for name in MODULES:
            copy = Path(scratch) / name
            copy.write_text(swapped(name, mutate), encoding="utf-8")
            modules.append(str(copy))
        done = subprocess.run(["node", "-e", PROBE, source, *modules], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestKeyProfiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_no_key_of_the_shipped_profiles_answers_two_actions_in_one_scope(self):
        clashes = self.data["clashes"]
        self.assertEqual((clashes["standard"], clashes["defaults"], clashes["all"]), ([], [], []))

    def test_negative_control_a_profile_giving_k_to_a_second_match_action_is_a_clash(self):
        self.assertEqual(self.data["clashes"]["negative"], ["match: k taken by match-accept, match-reject"])

    def test_the_right_mirror_takes_o_and_l_from_the_github_keys_and_shadows_p_only_on_match(self):
        taken = self.data["taken"]
        self.assertEqual((taken["github"], taken["labels"]), (["Shift+o"], ["Shift+l"]))
        self.assertEqual((taken["range"], taken["later"]), (["p"], ["q", "p"]))

    def test_standard_alone_leaves_the_mirror_keys_unbound_on_a_card(self):
        for key, result in self.data["modes"]["1-card"].items():
            with self.subTest(key=key):
                self.assertEqual(result["mirror"], [False, []])

    def test_every_mirror_and_left_cluster_key_does_what_its_wasd_twin_does_on_a_match_card(self):
        for mode in ("3-card", "3-file"):
            for key, result in self.data["modes"][mode].items():
                with self.subTest(mode=mode, key=key):
                    self.assertEqual(result["mirror"], result["left"])

    def test_k_accepts_l_goes_next_o_back_p_later_i_file_view_y_and_minus_undo_on_a_card(self):
        card = self.data["modes"]["3-card"]
        expected = {"k": "accept review:1", "\u00f6": "reject review:1", "l": "after review:1", "o": "before", "p": "later review:1", "i": "mode", "y": "undo", "-": "undo"}
        for key, call in expected.items():
            with self.subTest(key=key):
                self.assertEqual(card[key]["mirror"], [True, [call]])

    def test_period_marks_every_file_fine_and_comma_opens_the_summary_in_file_mode(self):
        files = self.data["modes"]["3-file"]
        self.assertEqual((files["."]["mirror"], files[","]["mirror"]), ([True, ["page selectAll review:1"]], [True, ["page overview review:1"]]))

    def test_a_fake_pad_accepts_rejects_and_skips_on_a_match_card_and_y_opens_the_summary(self):
        pad = self.data["pad"]
        self.assertEqual(pad["a"], ["ctxPad 0", "accept review:1", "ctxPad 0"])
        self.assertEqual(pad["b"], ["ctxPad 0", "reject review:1", "ctxPad 0"])
        self.assertEqual(pad["x"], ["ctxPad 0", "later review:1", "ctxPad 0"])
        self.assertEqual(pad["y"], ["ctxPad 0", "page overview review:1", "ctxPad 0"])
        self.assertEqual(pad["rs"], ["ctxPad 0", "page selectAll review:1", "ctxPad 0"])

    def test_while_the_context_menu_is_open_the_pad_goes_to_ctx_pad_alone(self):
        self.assertEqual(self.data["pad"]["menu"], ["ctxPad 0", "ctxPad 0"])

    def test_a_pad_press_in_the_pause_after_another_card_came_to_the_front_does_nothing(self):
        self.assertEqual(self.data["pad"]["pause"], [["ctxPad 0", "ctxPad 0"]] * 2)

    def test_without_the_xbox_profile_a_selects_the_focus_and_the_d_pad_moves_it(self):
        pad = self.data["pad"]
        self.assertEqual((pad["unloaded"], pad["dpad"]), (["ctxPad 0", "fallback pad:A", "ctxPad 0"], ["ctxPad 0", "fallback pad:Right", "ctxPad 0"]))

    def test_the_first_connect_shows_the_map_once_per_browser(self):
        greet = self.data["greet"]
        self.assertEqual((greet["first"], greet["again"], greet["shown"], greet["kept"]), (True, False, 1, True))
        self.assertEqual((greet["otherTab"], greet["freshBrowser"]), (False, True))
        self.assertGreater(greet["rows"], 10)

    def test_j_bound_to_accept_runs_there_and_a_second_action_is_refused_keeping_the_first(self):
        rebind = self.data["rebind"]
        self.assertEqual(rebind["first"], {"match-accept": ["d", "j"]})
        self.assertEqual((rebind["holder"], rebind["kept"], rebind["profileKey"]), ("match-accept", {"match-accept": ["d", "j"]}, "match-accept"))
        self.assertIn("D or J or K", rebind["sheet"])

    def test_export_then_import_yields_the_same_profile_and_broken_files_are_refused(self):
        self.assertEqual(self.data["trip"], [True] * 4)
        self.assertEqual(self.data["broken"], ["SyntaxError", "Error", "Error", "Error"])

    def test_profiles_switch_on_and_off_and_an_imported_one_stays_listed(self):
        state = self.data["state"]
        self.assertEqual(state["fresh"], {"active": ["standard", "left", "right"], "own": []})
        self.assertEqual(state["adopted"], ["standard", "left", "right", "couch"])
        self.assertEqual(state["listed"], ["standard", "left", "right", "xbox360", "couch"])
        self.assertEqual(state["off"], ["standard", "left", "couch"])

    def test_a_server_template_is_listed_in_a_fresh_browser_and_a_shipped_id_keeps_its_shipped_profile(self):
        templates = self.data["templates"]
        self.assertEqual(templates["listed"], [["standard", False], ["left", False], ["right", False], ["xbox360", False], ["couch", True]])
        self.assertEqual((templates["off"], templates["on"]), (["standard", "left", "right"], ["standard", "left", "right", "couch"]))
        self.assertEqual(templates["saved"], {"sofa": {"label": "Sofa", "keys": {"match-accept": ["k"]}}})

    def test_a_key_an_active_profile_adds_has_no_remove_button(self):
        self.assertEqual(self.data["chips"], [{"key": "d", "profile": None, "remove": True}, {"key": "k", "profile": "true", "remove": False}])

    def test_negative_control_a_row_that_ignores_the_profile_keys_offers_a_dead_remove_button(self):
        broken = probed({"page-keys.js": ("(own.includes(key) ? h(", "(true ? h(")})
        self.assertEqual(broken["chips"][1], {"key": "k", "profile": None, "remove": True})

    def test_negative_control_a_list_without_the_templates_hides_a_saved_template(self):
        broken = probed({"keyprofiles.js": ("    Object.entries(templates).forEach", "    [].forEach")})
        self.assertEqual(broken["templates"]["listed"][-1], ["xbox360", False])

    def test_the_d_pad_finds_the_nearest_control_that_way(self):
        self.assertEqual(self.data["nearest"], [4, 3, 2, -1, -1])
        self.assertEqual(self.data["origin"], 2)
        self.assertEqual(self.data["scroll"], [0, 24, -6])

    def test_negative_control_a_profile_merge_that_drops_its_keys_unbinds_the_mirror(self):
        broken = probed({"keyprofiles.js": (", ...own])];", "])];")})
        self.assertEqual(broken["modes"]["3-card"]["k"]["mirror"], [False, []])
        self.assertEqual(broken["pad"]["a"], ["ctxPad 0", "fallback pad:A", "ctxPad 0"])

    def test_negative_control_a_cone_free_d_pad_jumps_to_a_control_beside_the_focus(self):
        broken = probed({"padmap.js": ("along > 1 && across <= along * ACROSS_WEIGHT && ", "along > 1 && ")})
        self.assertEqual(broken["nearest"][2], 4)

    def test_negative_control_a_frame_that_skips_the_menu_check_lets_a_run_beside_the_open_menu(self):
        broken = probed({"page-keys.js": ("if (!menu && !ctxShown()) {", "if (true) {")})
        self.assertEqual(broken["pad"]["menu"], ["ctxPad 0", "accept review:1", "ctxPad 0"])

    def test_negative_control_a_frame_without_ctx_pad_never_reaches_the_radial_menu(self):
        broken = probed({"page-keys.js": ("      ctxPad(pad);\n", "")})
        self.assertEqual(broken["pad"]["a"], ["accept review:1"])


if __name__ == "__main__":
    unittest.main()
