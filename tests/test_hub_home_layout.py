from __future__ import annotations

import json
import subprocess
import unittest

from home_support import PANELS, TEMPLATES, node
from hub_support import NAV

PIN = {"kind": "panel", "id": "tasks/gantt", "w": 6, "h": 4}
LAYOUT_PROBE = """
const P = require(process.argv[1]);
const pin = (id, extra) => ({kind: "task", id, w: 4, h: 3, ...extra});
const many = (count) => Array.from({length: count}, (_, index) => pin(`work/t${index}`));
const cases = {
  ok: [pin("work/a"), {kind: "panel", id: "tasks/gantt", w: 12, h: 1}],
  full: many(64),
  over: many(65),
  wide: [pin("work/a", {w: 13})],
  flat: [pin("work/a", {h: 0})],
  half: [pin("work/a", {w: 2.5})],
  text: [pin("work/a", {w: "4"})],
  space: [pin("work a")],
  long: [pin("x".repeat(201))],
  kind: [{kind: "k".repeat(33), id: "a", w: 1, h: 1}],
  empty: [{kind: "", id: "a", w: 1, h: 1}],
  extra: [pin("work/a", {x: 1})],
  twice: [pin("work/a"), pin("work/a")],
  object: {pins: []},
};
const valid = Object.fromEntries(Object.entries(cases).map(([name, value]) => [name, P.validLayout(value)]));
const cleaned = P.clean([pin("work/a"), pin("bad id"), pin("work/a"), null, pin("work/b", {extra: 1}), ...many(70)]);
console.log(JSON.stringify({valid, cleaned: [cleaned.length, cleaned[0], cleaned[1].id], notList: P.clean("x")}));
"""
REORDER_PROBE = """
const P = require(process.argv[1]);
const pins = ["a", "b", "c", "d"].map((id) => ({kind: "task", id, w: 4, h: 3}));
const ids = (list) => list.map((pin) => pin.id).join("");
const out = {
  place: [ids(P.place(pins, 0, 2)), ids(P.place(pins, 3, 0)), ids(P.place(pins, 1, 1)), ids(P.place(pins, 5, 0)), ids(P.place(pins, 0, -1))],
  move: [ids(P.move(pins, 0, -1)), ids(P.move(pins, 0, 1)), ids(P.move(pins, 3, 1)), ids(P.move(pins, 2, -1))],
  resize: [P.resize(pins, 1, 0, 13)[1], P.resize(pins, 1, 12, 1)[1], P.resize(pins, 1, 7.4, 2.6)[1]],
  stretch: [P.stretch({w: 4, h: 3}, 200, 0, 100, 80), P.stretch({w: 4, h: 3}, -1000, -1000, 100, 80), P.stretch({w: 4, h: 3}, 5000, 5000, 100, 80), P.stretch({w: 4, h: 3}, 140, 30, 100, 80)],
  untouched: ids(pins),
};
const full = Array.from({length: 64}, (_, index) => ({kind: "task", id: `t${index}`, w: 4, h: 3}));
const added = P.add(pins, "panel", "tasks/gantt");
const removed = P.remove(added.pins, "panel", "tasks/gantt");
out.add = [added.refused, added.pins.at(-1), P.add(added.pins, "panel", "tasks/gantt").pins.length, removed.length, P.remove(removed, "panel", "tasks/gantt").length,
  P.add(full, "task", "t64").refused, P.add(full, "task", "t64").pins.length, P.add(full, "task", "t3").refused, P.add(full, "task", "t3").pins.length];
out.keys = [ids(P.placeKey(pins, "task:a", "task:c")), ids(P.placeKey(pins, "task:x", "task:a")), ids(P.moveKey(pins, "task:b", 1)), ids(P.moveKey(pins, "task:x", 1)),
  P.resizeKey(pins, "task:b", 5, 2)[1], P.resizeBy(pins, "task:b", 1, -1)[1], ids(P.resizeBy(pins, "task:x", 1, 1)), ids(P.resizeKey(pins, "task:x", 1, 1))];
P.panel("agents/3d", "Agents: 3D", "#agents/3d", () => "a", "3d");
P.panel("tasks/3d", "Tasks: 3D", "#tasks/3d", () => "t", "3d");
const one = P.add(pins, "panel", "agents/3d");
const second = P.add(one.pins, "panel", "tasks/3d");
const swapped = P.add(P.remove(one.pins, "panel", "agents/3d"), "panel", "tasks/3d");
const both = [...one.pins, {kind: "panel", id: "tasks/3d", w: 6, h: 4}];
out.group = [one.refused, second.refused, second.holder, second.pins.length, swapped.refused, swapped.pins.at(-1).id, P.add(one.pins, "panel", "tasks/gantt").refused,
  P.firstOfGroup(both, both[4]), P.firstOfGroup(both, both[5]), P.firstOfGroup(both, both[0])];
P.panel("radio", "Radio", "#radio", () => "r", "", [12, 7]);
out.sized = [P.add(pins, "panel", "radio").pins.at(-1), P.add(pins, "panel", "tasks/gantt").pins.at(-1), P.add(pins, "task", "work/z").pins.at(-1)];
console.log(JSON.stringify(out));
"""
REGISTRY_PROBE = """
const P = require(process.argv[1]);
P.panel("tasks/gantt", "Tasks: Gantt", "#tasks/gantt", (size) => `gantt ${size.w}x${size.h}`);
P.item("task", (id) => `Task ${id}`, "#tasks/list", (size, id) => (id === "work/live" ? `task ${id} ${size.w}` : null));
P.item("artifact", "Artifact", "#artifacts/orbit", (size, id) => id);
const odd = "branch:/repo\\u0000feature x";
const token = P.token(odd);
const gantt = P.lookup("panel", "tasks/gantt");
const live = P.lookup("task", "work/live");
const art = P.lookup("artifact", token);
console.log(JSON.stringify({
  gantt: [gantt.title, gantt.render({w: 6, h: 4})],
  live: [live.title, live.render({w: 3, h: 2})],
  gone: P.lookup("task", "work/deleted").render({w: 3, h: 2}),
  unknownPanel: P.lookup("panel", "nope"),
  unknownKind: P.lookup("nope", "x"),
  token: [token, P.ID.test(token), P.raw(token) === odd, art.render({w: 1, h: 1}) === odd, P.token("work/plain"), P.token("a_b"), P.raw(P.token("a_b")), P.token("y".repeat(400)), P.token("1763.5/radio:work/x:9")],
}));
"""
STORE_PROBE = """
const P = require(process.argv[1]);
const calls = [];
const listeners = [];
const pin = (id) => ({kind: "task", id, w: 1, h: 1});
const backend = {
  value: [{kind: "task", id: "work/a", w: 4, h: 3}, {kind: "task", id: "bad id", w: 1, h: 1}],
  get(path) { calls.push(["get", path]); return this.value; },
  update(path, change) { this.value = change(this.value); calls.push(["update", path, this.value.map((one) => one.id)]); return Promise.resolve(true); },
  set(path) { throw new Error(`${path} holds a list: use update()`); },
  on(path, listen) { calls.push(["on", path]); listeners.push(listen); },
};
const store = P.store(backend, "home.pins");
const seen = [];
store.watch((pins) => seen.push(pins.length));
listeners.forEach((listen) => listen([{kind: "task", id: "work/b", w: 2, h: 2}, "junk"]));
(async () => {
  const read = store.read();
  backend.value = [...backend.value, pin("work/other")];
  const wrote = await store.change((pins) => [...pins, pin("work/c")]);
  const refused = await store.change(() => Array.from({length: 65}, (_, index) => pin(`t${index}`))).then(() => "stored", (error) => error.message);
  backend.value = Array.from({length: 64}, (_, index) => pin(`t${index}`));
  backend.get = () => backend.value.slice(0, 63);
  const late = await store.change((pins) => [...pins, pin("work/late")]);
  const memory = P.memory();
  const heard = [];
  memory.on("home.pins", (value) => heard.push(value.length));
  await memory.update("home.pins", () => [1, 2]);
  const unknownPath = () => { throw new Error("unknown view path home.pins"); };
  const strict = P.store({get: unknownPath, update: unknownPath, on: unknownPath, error: () => "another browser kept changing home.pins; try again"}, "home.pins");
  const thrown = await strict.change(() => []).then(() => "stored", (error) => error.message);
  const unknown = [strict.read(), strict.watch(() => null), thrown, strict.error(), P.store(backend, "home.pins").error()];
  console.log(JSON.stringify({read: read.map((one) => one.id), wrote, refused, late: [late, backend.value.length, calls.at(-1)[2].includes("work/late")], calls: calls.slice(0, 4), seen,
    memory: [memory.get("home.pins").length, heard], unknown}));
})();
"""
START_PROBE = """
const N = require(process.argv[1]);
console.log(JSON.stringify({
  first: N.TABS[0], icon: N.ICONS.home,
  routes: [["", 0], ["", 1], ["#", 3], ["#home", 0], ["#home", 2], ["#tasks/gantt", 2], ["#stream", 5], ["#bogus", 1], ["", undefined]].map(([hash, pinned]) => N.route(hash, pinned)),
}));
"""


class TestHomeLayout(unittest.TestCase):
    def test_the_layout_validation_takes_at_most_64_pins_of_kind_id_w_and_h_in_their_ranges(self):
        data = node(LAYOUT_PROBE, str(PANELS))
        self.assertEqual(data["valid"], {
            "ok": True, "full": True, "over": False, "wide": False, "flat": False, "half": False, "text": False, "space": False, "long": False,
            "kind": False, "empty": False, "extra": False, "twice": False, "object": False,
        })
        self.assertEqual(data["cleaned"], [64, {"kind": "task", "id": "work/a", "w": 4, "h": 3}, "work/t0"])
        self.assertEqual(data["notList"], [])


class TestHomeReorder(unittest.TestCase):
    def test_reorder_resize_add_and_remove_are_idempotent_and_hold_their_bounds(self):
        data = node(REORDER_PROBE, str(PANELS))
        self.assertEqual(data["place"], ["bcad", "dabc", "abcd", "abcd", "abcd"])
        self.assertEqual(data["move"], ["abcd", "bacd", "abcd", "acbd"])
        self.assertEqual([(pin["w"], pin["h"]) for pin in data["resize"]], [(1, 12), (12, 1), (7, 3)])
        self.assertEqual(data["stretch"], [{"w": 6, "h": 3}, {"w": 1, "h": 1}, {"w": 12, "h": 12}, {"w": 5, "h": 3}])
        self.assertEqual(data["untouched"], "abcd")
        self.assertEqual(data["add"], ["", PIN, 5, 4, 4, "full", 64, "", 64])

    def test_reorder_and_resize_find_their_pin_by_key_and_leave_the_list_alone_without_it(self):
        data = node(REORDER_PROBE, str(PANELS))
        resized = {"kind": "task", "id": "b", "w": 5, "h": 2}
        self.assertEqual(data["keys"], ["bcad", "abcd", "acbd", "abcd", resized, resized, "abcd", "abcd"])

    def test_home_holds_one_3d_tile_and_refuses_a_second_with_its_holder(self):
        data = node(REORDER_PROBE, str(PANELS))
        holder = {"kind": "panel", "id": "agents/3d", "w": 6, "h": 4}
        self.assertEqual(data["group"], ["", "group", holder, 5, "", "tasks/3d", "", True, False, True])

    def test_a_panel_with_its_own_size_is_pinned_at_it_and_the_rest_at_the_default(self):
        data = node(REORDER_PROBE, str(PANELS))
        self.assertEqual(data["sized"], [{"kind": "panel", "id": "radio", "w": 12, "h": 7}, PIN, {"kind": "task", "id": "work/z", "w": 4, "h": 3}])


class TestHomeRegistry(unittest.TestCase):
    def test_the_registry_finds_panels_and_item_kinds_and_a_missing_item_renders_none(self):
        data = node(REGISTRY_PROBE, str(PANELS))
        self.assertEqual(data["gantt"], ["Tasks: Gantt", "gantt 6x4"])
        self.assertEqual(data["live"], ["Task work/live", "task work/live 3"])
        self.assertIsNone(data["gone"])
        self.assertIsNone(data["unknownPanel"])
        self.assertIsNone(data["unknownKind"])
        self.assertEqual(data["token"], ["branch_3a_/repo_0_feature_20_x", True, True, True, "work/plain", "a_5f_b", "a_b", None, "1763.5/radio_3a_work/x_3a_9"])

    @unittest.skipUnless((TEMPLATES / "view-store.js").exists(), "waits on 007: view-store.js is not on this branch yet")
    def test_pin_ids_follow_the_view_store_id_grammar(self):
        probe = 'const P = require(process.argv[1]); const V = require(process.argv[2]); const ids = ["work/a", "branch:/r\\u0000x y", "a_b", "1763.5/radio:w:9"]; console.log(JSON.stringify(ids.map((id) => [P.token(id), V.id(id)])));'
        done = subprocess.run(["node", "-e", probe, str(PANELS), str(TEMPLATES / "view-store.js")], capture_output=True, text=True, timeout=60, check=True)
        for mine, theirs in json.loads(done.stdout):
            self.assertEqual(mine, theirs)

    def test_the_store_changes_the_stored_pins_through_update_and_refuses_an_invalid_layout_before_the_backend(self):
        data = node(STORE_PROBE, str(PANELS))
        self.assertEqual(data["read"], ["work/a"])
        self.assertTrue(data["wrote"])
        self.assertEqual(data["calls"], [["on", "home.pins"], ["get", "home.pins"], ["get", "home.pins"], ["update", "home.pins", ["work/a", "work/other", "work/c"]]])
        self.assertEqual(data["refused"], "invalid layout")
        self.assertEqual(data["late"], [True, 64, False])
        self.assertEqual(data["unknown"], [[], False, "unknown view path home.pins", "another browser kept changing home.pins; try again", ""])
        self.assertEqual(data["seen"], [1])
        self.assertEqual(data["memory"], [2, [2]])


class TestHomeStart(unittest.TestCase):
    def test_home_is_the_first_tab_and_the_start_once_a_pin_exists_while_an_explicit_hash_wins(self):
        data = node(START_PROBE, str(NAV))
        self.assertEqual((data["first"], data["icon"]), (["home", "Home"], "bi-house-door"))
        stream = {"screen": "stream", "view": None, "redirect": None}
        home = {"screen": "home", "view": None, "redirect": None}
        self.assertEqual(data["routes"], [
            stream, {"screen": "home", "view": None, "redirect": "#home"}, {"screen": "home", "view": None, "redirect": "#home"}, home, home,
            {"screen": "tasks", "view": "gantt", "redirect": None}, stream, stream, stream,
        ])


if __name__ == "__main__":
    unittest.main()
