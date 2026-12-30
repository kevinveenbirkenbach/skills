from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = r"""
const [keymap, shortcuts, nav] = process.argv.slice(1).map(require);
const K = keymap;
const S = shortcuts;
const table = [...S.TABLE, ...K.views(nav.TABS, nav.subViews, S.TABLE)];
const base = Object.fromEntries(table.map((item) => [item.id, item.keys]));
const merged = (keys, pads = {}) => K.effective(table, keys, pads);
const found = (keys, scope, chord, pads = {}) => {
  S.use(merged(keys, pads));
  const entry = S.find(scope, chord);
  S.use(S.TABLE);
  return entry ? entry.id : null;
};
const holderOf = (keys, id, key) => {
  const holder = K.holder(merged(keys), S.SCOPES, id, key);
  return holder ? holder.id : null;
};
const out = {};

const added = K.add(merged({}), S.SCOPES, {}, base, "go-resources", "Ctrl+(");
out.added = {store: added.store, holder: added.holder, runs: found(added.store, "home", "Ctrl+("), defaults: [found(added.store, "home", "g r"), found(added.store, "home", "6")]};

const removed = K.unbind(added.store, base, "go-resources", "6");
out.removed = {store: removed, runs: found(removed, "home", "6"), still: found(removed, "home", "Ctrl+(")};
out.restoredByUnbind = K.unbind(K.bind({}, base, "go-home", "Ctrl+1"), base, "go-home", "Ctrl+1");

const clashes = [["go-resources", "1"], ["match-reject", "d"], ["stream-search", "h"], ["stream-search", "g"], ["go-resources", "g m"], ["menu-move", "?"], ["palette-ask", "d"]];
out.clashes = clashes.map(([id, key]) => {
  const tried = K.add(merged({}), S.SCOPES, {}, base, id, key);
  return [id, key, tried.holder ? tried.holder.id : null, tried.holder ? tried.holder.label : null, JSON.stringify(tried.store)];
});

const forced = K.bind({}, base, "go-resources", "1");
out.negative = {store: forced, problems: S.problems(merged(forced)).filter((line) => line.includes(" 1 "))};

const moved = K.move({}, base, "go-home", "go-resources", "1");
out.moved = {store: moved, runs: found(moved, "home", "1"), home: merged(moved).find((item) => item.id === "go-home").keys};

const two = {...added.store, "go-home": ["g h"]};
out.resetOne = K.reset(two, "go-resources");
out.resetAll = merged({}).every((item, index) => item === table[index]);

const pads = K.add(merged({}), S.SCOPES, {}, {}, "palette", "pad:A");
const padClash = K.add(merged({}, pads.store), S.SCOPES, pads.store, {}, "help", "pad:A");
out.pads = {store: pads.store, runs: found({}, "home", "pad:A", pads.store), clash: padClash.holder ? padClash.holder.id : null, keysKept: merged({}, pads.store).find((item) => item.id === "palette").keys};

out.views = K.views(nav.TABS, nav.subViews, S.TABLE).map((item) => [item.id, item.go || item.route]);
out.viewsWithoutRegistry = K.views(nav.TABS, () => [], S.TABLE).map((item) => item.id);

const pad = (pressed, axes = [0, 0, 0, 0], mapping = "standard") => ({index: 0, mapping, axes, buttons: Array.from({length: 17}, (_, at) => ({pressed: pressed.includes(at), value: pressed.includes(at) ? 1 : 0}))});
out.down = [
  K.padDown(pad([0])),
  K.padDown({...pad([]), buttons: pad([]).buttons.map((button, at) => (at === 7 ? {pressed: false, value: 0.8} : button))}),
  K.padDown(pad([], [-0.9, 0.2, 0, 0.7])),
  K.padDown(pad([], [-0.3, 0.3, 0.2, -0.2])),
  K.padDown(pad([12, 9])),
  K.padDown(pad([3], [0, 0, 0, 0], "")),
];
const frames = [[], ["pad:A"], ["pad:A"], ["pad:A"], [], ["pad:A"]];
let held = [];
out.edges = frames.map((now) => {
  const pressed = K.padEdges(held, now);
  held = now;
  return pressed;
});
out.padStore = K.padStore({palette: ["pad:A", "pad:A", "Ctrl+k", 3], help: "pad:B", sky: []});
out.padStoreBroken = [K.padStore(null), K.padStore([]), K.padStore("x")];

S.use(merged(added.store, pads.store));
out.shown = [S.shown("go-resources"), S.shownKey("pad:A"), S.shownKey("pad:L-Left"), S.hint("palette", "Commands")];
out.sheet = S.sheet("Go to Resources").map((group) => group.rows);
out.sheetUnbound = S.sheet("Leaked credentials").map((group) => group.rows);
S.use(merged({"choices-pick": ["Ctrl+1"]}));
out.text = [S.shown("choices-pick")];
S.use(S.TABLE);
out.text.push(S.shown("choices-pick"));
out.canonical = S.problems([...S.TABLE.filter((item) => item.id !== "palette"), {...S.entry("palette"), keys: ["Ctrl+k", "pad:A", "pad:"]}]);
console.log(JSON.stringify(out));
"""


def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "keymap.js"), str(TEMPLATES / "shortcuts.js"), str(TEMPLATES / "nav.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestKeymap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_an_added_chord_runs_its_action_and_the_default_keys_keep_working(self):
        added = self.data["added"]
        self.assertEqual(added["store"], {"go-resources": ["g r", "6", "Ctrl+("]})
        self.assertIsNone(added["holder"])
        self.assertEqual((added["runs"], added["defaults"]), ("go-resources", ["go-resources", "go-resources"]))

    def test_a_removed_default_key_no_longer_runs_and_a_list_back_at_its_default_leaves_the_store(self):
        removed = self.data["removed"]
        self.assertEqual(removed["store"], {"go-resources": ["g r", "Ctrl+("]})
        self.assertEqual((removed["runs"], removed["still"]), (None, "go-resources"))
        self.assertEqual(self.data["restoredByUnbind"], {})

    def test_a_binding_used_in_the_same_scope_is_refused_with_the_holding_action(self):
        clashes = {f"{entry[0]} {entry[1]}": entry[2:] for entry in self.data["clashes"]}
        self.assertEqual(clashes["go-resources 1"][:2], ["go-home", "Go to Home"])
        self.assertEqual(clashes["match-reject d"][0], "match-accept")
        self.assertEqual(clashes["stream-search h"][0], "sky")
        self.assertEqual(clashes["stream-search g"][0], "go-home")
        self.assertEqual(clashes["go-resources g m"][0], "go-match")
        for key, (holder, _, store) in clashes.items():
            if holder:
                with self.subTest(binding=key):
                    self.assertEqual(store, "{}")

    def test_scopes_that_never_meet_share_a_key(self):
        clashes = {f"{entry[0]} {entry[1]}": entry[2:] for entry in self.data["clashes"]}
        self.assertEqual((clashes["menu-move ?"][0], clashes["palette-ask d"][0]), (None, None))

    def test_negative_control_without_the_clash_check_a_duplicate_binding_is_stored(self):
        negative = self.data["negative"]
        self.assertEqual(negative["store"], {"go-resources": ["g r", "6", "1"]})
        self.assertTrue(any("go-home" in line and "go-resources" in line for line in negative["problems"]), negative["problems"])

    def test_the_operator_can_move_a_taken_binding(self):
        moved = self.data["moved"]
        self.assertEqual(moved["store"], {"go-home": ["g h"], "go-resources": ["g r", "6", "1"]})
        self.assertEqual((moved["runs"], moved["home"]), ("go-resources", ["g h"]))

    def test_reset_restores_one_action_and_reset_all_every_action(self):
        self.assertEqual(self.data["resetOne"], {"go-home": ["g h"]})
        self.assertTrue(self.data["resetAll"])

    def test_pad_buttons_bind_beside_the_keys_and_clash_like_keys(self):
        pads = self.data["pads"]
        self.assertEqual((pads["store"], pads["runs"], pads["clash"]), ({"palette": ["pad:A"]}, "palette", "palette"))
        self.assertEqual(pads["keysKept"], ["Ctrl+k", "/", "pad:A"])

    def test_every_tab_and_sub_view_of_the_registry_is_an_action(self):
        views = {action: target if isinstance(target, str) else tuple(target) for action, target in self.data["views"]}
        self.assertEqual((views["go-leaks"], views["go-radio"]), (("leaks", None), ("radio", None)))
        self.assertNotIn("go-home", views)
        self.assertEqual(views["view-rules-keys"], "#rules/keys")
        self.assertEqual(views["view-tasks-board"], "#tasks/board")
        self.assertEqual(views["view-stream-audit"], "#stream/audit")
        self.assertNotIn("view-tasks-match", views)
        self.assertEqual((views["go-harbour"], views["view-harbour-queue"]), (("harbour", None), "#harbour/queue"))
        self.assertEqual(len(views), len(self.data["views"]))
        self.assertEqual(self.data["viewsWithoutRegistry"], ["go-radio", "go-harbour", "go-leaks"])

    def test_the_standard_mapping_names_buttons_triggers_d_pad_and_stick_directions_past_the_dead_zone(self):
        self.assertEqual(self.data["down"], [["pad:A"], ["pad:RT"], ["pad:L-Left", "pad:R-Down"], [], ["pad:Start", "pad:Up"], ["pad:Button3"]])

    def test_a_held_button_presses_once_and_again_only_after_release(self):
        self.assertEqual(self.data["edges"], [[], ["pad:A"], [], [], [], ["pad:A"]])

    def test_this_browsers_pad_store_keeps_only_well_formed_pad_buttons(self):
        self.assertEqual(self.data["padStore"], {"palette": ["pad:A"]})
        self.assertEqual(self.data["padStoreBroken"], [{}, {}, {}])

    def test_the_sheet_and_the_tooltips_show_the_current_bindings(self):
        shown = self.data["shown"]
        self.assertEqual(shown[0], "G R or 6 or Ctrl+(")
        self.assertEqual(shown[1:3], ["🎮 A", "🎮 L-Left"])
        self.assertEqual(shown[3], "Commands · Ctrl+K or / or 🎮 A")
        self.assertEqual(self.data["sheet"], [[["G R or 6 or Ctrl+(", "Go to Resources"]]])
        self.assertEqual(self.data["sheetUnbound"], [])
        self.assertEqual(self.data["text"], ["Ctrl+1", "1 … 9"])

    def test_a_pad_button_is_a_valid_table_key_and_a_bare_pad_prefix_is_not(self):
        self.assertEqual(self.data["canonical"], ["palette: key pad: is not a chord"])


if __name__ == "__main__":
    unittest.main()
