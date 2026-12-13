from __future__ import annotations

import functools
import json
import subprocess
import unittest

from harbour_support import LAYOUT
from hub_case import HubCase
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [TEMPLATES / "queuetab.js", TEMPLATES / "nav.js", HARBOUR / "registry.js", HARBOUR / "view" / "camera.js", HARBOUR / "view" / "atlas.js", HARBOUR / "view" / "portrait.js",
           HARBOUR / "view" / "render.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json", HARBOUR / "ui" / "filters.js",
           TEMPLATES / "shortcuts.js", HARBOUR / "ui" / "input.js"]
PROBE = LAYOUT + r"""
const fs = require("fs");
const [tabPath, navPath, registryPath, cameraPath, atlasPath, portraitPath, renderPath, modelPath, layoutPath, spritesPath, filtersPath, shortcutsPath, inputPath] = process.argv.slice(1);
global.QueueTab = require(tabPath);
const N = require(navPath);
global.HarbourRegistry = require(registryPath);
global.HarbourCamera = require(cameraPath);
global.HarbourAtlas = require(atlasPath);
global.HarbourPortrait = require(portraitPath);
const R = require(renderPath);
const M = require(modelPath);
global.HarbourModel = M;
const L = harbourLayout(layoutPath);
const F = require(filtersPath);
global.Shortcuts = require(shortcutsPath);
const I = require(inputPath);
const G = global.HarbourRegistry;
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const told = [];
G.onError((title) => told.push(title));
const job = (id, status, position, extra = {}) => ({id, kind: "gate", agent: "Ann", session: "s-ann", task: "work/a", status, position, reason: "", eta_s: null, override: false, class: "feature", ...extra});
const jobs = [job("a1", "active", null), job("w1", "waiting", 3), job("w2", "waiting", 1, {barrier: true, session: "s-bob"}), job("w3", "waiting", 2), job("w4", "waiting", 4, {barrier: true})];
const nodes = [
  {id: "op", kind: "operator", label: "Operator"},
  {id: "s-ann", kind: "session", label: "Ann"},
  {id: "s-bob", kind: "session", label: "Bob"},
  {id: "s-cid", kind: "session", label: "Cid"},
  {id: "s-dee", kind: "session", label: "Dee"},
  {id: "s-eve", kind: "session", label: "Eve"},
  {id: "s-gone", kind: "session", label: "Gone"},
  {id: "s-ura", kind: "session", label: "Ura"},
  {id: "s-yard", kind: "session", label: "Yard"},
  {id: "sub-1", kind: "subagent", label: "Helper", parent: "s-ann"},
  {id: "ext-1", kind: "session", label: "Visitor", scope: "external"},
];
const state = {
  graph: {everyone: nodes},
  humans: {people: [{id: "participant:guest", kind: "person", label: "Guest", scope: "external"}, {id: "kim", kind: "person", label: "Kim"}]},
  presence: {"s-ann": "working", "s-bob": "working", "s-cid": "alive", "s-dee": "sleeping", "s-eve": "sleeping", "s-gone": "dead", "s-ura": "unreachable", "s-yard": "working"},
  night: "drain",
  night_parts: {"s-eve": "suspend"},
  tasks: [{task: "t1", worker: "Ann", repo: "alpha", ended: null}, {task: "t2", worker: "Bob", repo: "beta"}, {task: "t3", worker: "Ura", repo: "alpha"}],
  queue_jobs: jobs,
  badges: {tasks: 3},
};
const harbour = {repos: ["gamma", "beta"], memory: "ok"};
const shuffled = {...state, graph: {everyone: [...nodes].reverse()}, tasks: [...state.tasks].reverse(), queue_jobs: [...jobs].reverse()};
const model = (s, h) => M.build({state: s, harbour: h});
const scene = (s, h, stored, extras, run) => L.place(model(s, h), table, stored, extras, run);
const flat = (built) => ({
  entities: built.entities.map(({id, kind, box, repo, problem, actions, slot, shift, avatar}) => ({id, kind, box, repo, problem, actions, slot: slot === undefined ? null : slot, shift: shift || null, avatar: avatar || null})),
  sprites: built.sprites.map(({id, sprite, paint, state: bound, entity, face}) => ({id, sprite: sprite || null, paint: paint || null, state: bound === undefined ? null : bound, entity, face: face || null})),
  piers: built.piers,
});
const attempt = (run) => {
  try {
    run();
    return {threw: false, message: ""};
  } catch (error) {
    return {threw: true, message: String(error.message)};
  }
};
const collected = [];
const collect = (kind, extra, call, fallback) => {
  try {
    return call();
  } catch (error) {
    collected.push(`${kind}:${extra.id}`);
    return fallback;
  }
};
const yard = scene(state, harbour);
const out = {jobs, repos: harbour.repos, tasks: state.tasks, yard: flat(yard)};
out.same = JSON.stringify(yard) === JSON.stringify(scene(state, harbour));
out.shuffled = JSON.stringify(yard) === JSON.stringify(scene(shuffled, {...harbour, repos: [...harbour.repos].reverse()}));
out.moved = flat(scene(state, harbour, {piers: {beta: 13}}));
out.stopped = flat(scene(state, {...harbour, memory: "stop"}));

const sprite = (id, name, bound, extra = {}) => ({id, sprite: name, state: bound, entity: null, x: 1, y: 1, w: 1, h: 1, depth: 4, ...extra});
const offer = (id, list) => ({id, sprites: () => list});
out.negative = attempt(() => scene(state, harbour, {}, [offer("loose", [sprite("loose/hills", "hills", undefined)])]));
const checked = scene(state, harbour, {}, [
  offer("tied", [sprite("layout/extra-hills", "hills", "layout")]),
  offer("right-kind", [sprite("job:w1/extra-crate", "crate", "job:w1")]),
  offer("wrong-kind", [sprite("station:lighthouse/extra-crate", "crate", "station:lighthouse")]),
  offer("unreal", [sprite("job:nope/extra-crate", "crate", "job:nope")]),
  offer("release", [sprite("release:alpha/extra-keel", "ship-keel", "release:alpha")]),
  offer("release-unreal", [sprite("release:nowhere/extra-keel", "ship-keel", "release:nowhere")]),
  offer("mail", [sprite("mail:s-ann/extra-mailbox", "mailbox", "mail:s-ann")]),
  offer("mail-astray", [sprite("mail:lighthouse/extra-mailbox", "mailbox", "mail:lighthouse")]),
  {id: "keeper", entities: () => [{id: "keeper:1", kind: "keeper", label: "Keeper", box: {x: 1, y: 1, w: 1, h: 1}}]},
  {id: "no-box", entities: () => [{id: "x:1", kind: "x", label: "X"}]},
  offer("keeper-lamp", [sprite("keeper:1/lamp", null, "keeper:1", {paint: "lamp", entity: "keeper:1"})]),
], collect);
out.checked = {sprites: checked.sprites.map((one) => one.id), entities: checked.entities.filter((one) => ["keeper:1", "x:1"].includes(one.id)), collected: [...collected]};
out.lanterns = yard.sprites.filter((one) => one.sprite === "lantern").map((one) => [one.state, one.entity]).sort();

const typed = (type) => [...F.lit(yard.entities, {...F.EMPTY, type})].sort();
out.types = {human: typed("human"), agent: typed("agent"), principals: F.options(yard.entities).principals.map(([key]) => key).sort()};

const handlers = {};
const pressed = [];
I.attach({addEventListener: (name, run) => {
  handlers[name] = run;
}, getBoundingClientRect: () => ({left: 0, top: 0, width: 200, height: 100})}, {pan: (dx, dy) => pressed.push(["pan", Math.sign(dx), Math.sign(dy)]),
  zoom: (factor) => pressed.push(["zoom", factor > 1 ? "in" : "out"]), jump: () => pressed.push(["jump"]), fit: () => pressed.push(["fit"])});
const press = (key) => handlers.keydown({key, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, target: null, preventDefault: () => null, stopPropagation: () => null});
["+", "-", "0", "ArrowLeft", "ArrowDown", "f"].forEach(press);
const stock = pressed.splice(0);
Shortcuts.use(Shortcuts.TABLE.map((entry) => (entry.id === "harbour-fit" ? {...entry, keys: ["f"]} : entry)));
["0", "f"].forEach(press);
out.keys = {stock, rebound: pressed.splice(0), problems: Shortcuts.problems(Shortcuts.TABLE), clash: Shortcuts.problems([...Shortcuts.TABLE, {id: "e2e-zero", page: "general", keys: ["0"], label: "Zero"}])};
Shortcuts.use(Shortcuts.TABLE);

const capped = [job("c1", "waiting", 1, {reason: "package 92 °C reaches the cap 90 °C"}), job("c2", "waiting", 2, {reason: "waits in line behind c1"})];
out.capped = flat(scene({...state, queue_jobs: capped}, harbour)).entities.filter((one) => one.kind === "crate");

const fresh = told.length;
const thrower = {id: "boom-event", on: "state", run: () => {
  throw new Error("event boom");
}};
const heard = [];
G.register("event", thrower);
G.register("event", {id: "quiet-event", on: "state", run: (payload) => heard.push(payload.n)});
const bare = attempt(() => thrower.run({n: 0}));
G.emit("state", {n: 1});
G.emit("state", {n: 2});
out.events = {bare, heard, told: told.slice(fresh)};

const spared = told.length;
const isolated = scene(state, harbour, {}, [{id: "throws", sprites: () => {
  throw new Error("contributor boom");
}}, offer("unbound", [sprite("unbound/hills", "hills", undefined)]), offer("fine", [sprite("layout/fine", "hills", "layout")])], G.guard);
out.isolated = {sprites: isolated.sprites.map((one) => one.id), told: told.slice(spared)};
out.unguarded = attempt(() => scene(state, harbour, {}, [{id: "throws-bare", sprites: () => {
  throw new Error("contributor boom");
}}]));

const drawnBy = [];
const calls = [];
const ctx = new Proxy({}, {
  get: (target, key) => (key in target ? target[key] : (...args) => {
    calls.push(String(key));
    return {addColorStop: () => null};
  }),
  set: (target, key, value) => {
    target[key] = value;
    return true;
  },
});
const layerBoom = {id: "boom-layer", depth: 4, draw: () => {
  throw new Error("layer boom");
}};
G.register("layer", layerBoom);
G.register("layer", {id: "quiet-layer", depth: 4, draw: () => drawnBy.push("quiet-layer")});
G.register("tween", {id: "boom-tween", at: () => {
  throw new Error("tween boom");
}});
G.register("paint", {id: "boom-paint", draw: () => {
  throw new Error("paint boom");
}});
G.register("paint", {id: "quiet-paint", draw: () => drawnBy.push("quiet-paint")});
const painted = told.length;
const frame = {ctx, cam: {x: 10, y: 10, scale: 10}, viewport: {w: 400, h: 400}, dpr: 1, level: 1, table, image: () => null, lit: null, colors: {bg: "#000", bad: "#f00"}, now: 0,
  sprites: [sprite("memory:stop/ball", null, "memory:stop", {paint: "ball"}), sprite("x/unknown-paint", null, "layout", {paint: "nope"}), sprite("x/ghost", "ghost", "layout"),
    sprite("x/boom-paint", null, "layout", {paint: "boom-paint"}), sprite("x/quiet-paint", null, "layout", {paint: "quiet-paint"})]};
const first = attempt(() => R.draw(frame));
const second = attempt(() => R.draw(frame));
out.render = {first, second, drawnBy, told: told.slice(painted), saves: calls.filter((one) => one === "save").length, restores: calls.filter((one) => one === "restore").length,
  bare: attempt(() => layerBoom.draw(ctx, frame))};

out.nav = {queue: N.route("#harbour/queue").view, bay: N.route("#harbour").view, link: N.route(N.hashOf("harbour", N.HARBOUR_QUEUE)).view, problems: N.subViewProblems()};
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


FLOAT_SLACK = 1e-9


def inside(box: dict, other: dict) -> bool:
    return (other["x"] >= box["x"] - FLOAT_SLACK and other["y"] >= box["y"] - FLOAT_SLACK
            and other["x"] + other["w"] <= box["x"] + box["w"] + FLOAT_SLACK and other["y"] + other["h"] <= box["y"] + box["h"] + FLOAT_SLACK)


class TestHarbourLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def entities(self, key: str = "yard") -> dict[str, dict]:
        return {one["id"]: one for one in self.data[key]["entities"]}

    def figure(self, entity: str) -> dict:
        return next(one for one in self.data["yard"]["sprites"] if one["state"] == entity and one["entity"] == entity and one["sprite"] and one["sprite"].startswith(("robot-", "human-", "apprentice-")))

    def shed(self, repo: str, key: str = "yard") -> dict:
        return next(pier["shed"] for pier in self.data[key]["piers"] if pier["repo"] == repo)

    def test_the_same_yard_lays_out_the_same_whatever_order_the_state_lists_it_in(self):
        self.assertTrue(self.data["same"])
        self.assertTrue(self.data["shuffled"])

    def test_every_repository_gets_one_pier_from_the_tree_and_from_open_tasks(self):
        expected = sorted({*self.data["repos"], *(row["repo"] for row in self.data["tasks"])})
        piers = [one for one in self.data["yard"]["entities"] if one["kind"] == "pier"]
        self.assertEqual(sorted(one["repo"] for one in piers), expected)
        self.assertEqual(len({one["box"]["x"] for one in piers}), len(piers))

    def test_an_operator_moved_pier_keeps_its_stored_offset_and_takes_its_crew_along(self):
        moved = {pier["repo"]: pier["x"] for pier in self.data["moved"]["piers"]}
        kept = {pier["repo"]: pier["x"] for pier in self.data["yard"]["piers"]}
        self.assertAlmostEqual(moved["beta"], kept["beta"] + 13)
        self.assertEqual(moved["alpha"], kept["alpha"])
        self.assertTrue(inside(self.shed("beta", "moved"), self.entities("moved")["agent:s-bob"]["box"]))

    def test_a_working_agent_stands_at_a_workbench_on_its_repositorys_pier(self):
        found = self.entities()
        self.assertTrue(inside(self.shed("alpha"), found["agent:s-ann"]["box"]))
        self.assertTrue(inside(self.shed("beta"), found["agent:s-bob"]["box"]))
        self.assertFalse(inside(self.shed("beta"), found["agent:s-ann"]["box"]))

    def test_an_unreachable_agent_waits_at_its_bench_and_marks_itself_and_its_pier(self):
        found = self.entities()
        ura = found["agent:s-ura"]
        self.assertEqual((ura["shift"], ura["problem"]), ("unreachable", True))
        self.assertTrue(inside(self.shed("alpha"), ura["box"]))
        self.assertNotEqual(self.figure("agent:s-ura")["sprite"], self.figure("agent:s-ann")["sprite"])
        self.assertTrue(found["repo:alpha"]["problem"])
        self.assertFalse(found["agent:s-ann"]["problem"])
        self.assertFalse(found["repo:beta"]["problem"])

    def test_an_idle_agent_stands_in_the_break_room_and_a_drained_or_suspended_one_in_the_bunkhouse(self):
        found = self.entities()
        self.assertTrue(inside(found["station:break-room"]["box"], found["agent:s-cid"]["box"]))
        self.assertTrue(inside(found["station:bunkhouse"]["box"], found["agent:s-dee"]["box"]))
        self.assertTrue(inside(found["station:bunkhouse"]["box"], found["agent:s-eve"]["box"]))
        self.assertEqual((found["agent:s-dee"]["shift"], found["agent:s-eve"]["shift"]), ("drained", "suspended"))
        self.assertFalse(inside(found["station:break-room"]["box"], found["agent:s-ann"]["box"]))

    def test_a_dead_session_leaves_the_yard_and_a_working_agent_without_a_pier_stays_on_the_quay(self):
        found = self.entities()
        self.assertNotIn("agent:s-gone", found)
        rooms = [one["shed"] for one in self.data["yard"]["piers"]] + [found["station:break-room"]["box"], found["station:bunkhouse"]["box"]]
        self.assertFalse(any(inside(room, found["agent:s-yard"]["box"]) for room in rooms))

    def test_a_subagent_stands_beside_its_parent_at_the_parents_bench(self):
        found = self.entities()
        helper, parent = found["subagent:sub-1"], found["agent:s-ann"]
        self.assertEqual(helper["repo"], parent["repo"])
        self.assertTrue(inside(self.shed("alpha"), helper["box"]))
        self.assertLess(abs(helper["box"]["x"] - (parent["box"]["x"] + parent["box"]["w"])), 1)

    def test_each_waiting_job_is_one_crate_and_its_slot_follows_the_queue_position(self):
        waiting = sorted((row for row in self.data["jobs"] if row["status"] == "waiting"), key=lambda row: row["position"])
        crates = [one for one in self.data["yard"]["entities"] if one["kind"] == "crate" and one["slot"] is not None]
        by_slot = sorted(crates, key=lambda one: one["slot"])
        self.assertEqual([one["id"] for one in by_slot], [f"job:{row['id']}" for row in waiting])
        self.assertEqual([one["box"]["x"] for one in by_slot], sorted(one["box"]["x"] for one in by_slot))
        running = [one for one in self.data["yard"]["entities"] if one["kind"] == "crate" and one["slot"] is None]
        self.assertEqual([one["id"] for one in running], [f"job:{row['id']}" for row in self.data["jobs"] if row["status"] == "active"])

    def test_each_hold_lowers_one_boom_behind_its_job_and_marks_every_crate_behind_it(self):
        found = self.entities()
        barriers = [row["id"] for row in self.data["jobs"] if row.get("barrier")]
        booms = [one for one in self.data["yard"]["entities"] if one["kind"] == "boom"]
        self.assertEqual(sorted(one["id"] for one in booms), sorted(f"hold:{ident}" for ident in barriers))
        first = min(barriers, key=lambda ident: found[f"job:{ident}"]["slot"])
        boom = found[f"hold:{first}"]
        crate = found[f"job:{first}"]
        later = [one for one in found.values() if one["kind"] == "crate" and one["slot"] is not None and one["slot"] > crate["slot"]]
        self.assertGreater(boom["box"]["x"], crate["box"]["x"])
        self.assertTrue(all(one["box"]["x"] > boom["box"]["x"] and one["problem"] for one in later))
        self.assertFalse(crate["problem"])

    def test_a_job_the_queue_holds_by_the_temperature_cap_is_a_held_crate_before_any_boom(self):
        crates = {one["id"]: one for one in self.data["capped"]}
        self.assertTrue(crates["job:c1"]["problem"])
        self.assertFalse(crates["job:c2"]["problem"])

    def test_a_memory_stop_raises_the_red_ball_and_halts_the_railway(self):
        stopped = self.entities("stopped")
        signals = [one for one in self.data["stopped"]["sprites"] if one["state"] == "memory:stop"]
        self.assertIn("station:signal-mast", {one["entity"] for one in signals})
        self.assertTrue(stopped["station:signal-mast"]["problem"])
        self.assertTrue(stopped["queue:railway"]["problem"])
        self.assertTrue(all(one["problem"] for one in stopped.values() if one["kind"] == "crate" and one["slot"] is not None))
        self.assertFalse([one for one in self.data["yard"]["sprites"] if one["state"] == "memory:stop"])
        self.assertFalse(self.entities()["queue:railway"]["problem"])

    def test_external_principals_stand_on_the_guest_pier_and_offer_no_assign_action(self):
        found = self.entities()
        dock = found["station:guest-pier"]["box"]
        guests = [one for one in found.values() if one["kind"] == "guest"]
        self.assertEqual(sorted(one["id"] for one in guests), ["guest:ext-1", "guest:participant:guest"])
        self.assertTrue(all(dock["x"] <= one["box"]["x"] and one["box"]["x"] + one["box"]["w"] <= dock["x"] + dock["w"] for one in guests))
        self.assertTrue(all("assign" not in one["actions"] for one in guests))
        self.assertNotIn("agent:ext-1", found)
        self.assertIn("assign", found["agent:s-ann"]["actions"])

    def test_humans_wear_an_avatar_disc_on_their_figure_and_only_agents_get_a_drawn_face(self):
        found = self.entities()
        for human in ("operator:op", "guest:participant:guest"):
            with self.subTest(human=human):
                disc, box = found[human]["avatar"], found[human]["box"]
                self.assertTrue(disc and disc["r"] > 0, found[human])
                self.assertTrue(box["x"] <= disc["x"] <= box["x"] + box["w"] and box["y"] <= disc["y"] <= box["y"] + box["h"], found[human])
                self.assertIsNone(self.figure(human)["face"])
        for agent, key in (("guest:ext-1", "ext-1"), ("agent:s-ann", "s-ann"), ("subagent:sub-1", "sub-1")):
            with self.subTest(agent=agent):
                self.assertEqual(self.figure(agent)["face"], key)
                self.assertIsNone(found[agent]["avatar"])

    def test_every_sprite_is_bound_to_a_real_state_its_binds_allow_and_any_other_is_refused(self):
        self.assertTrue(all(isinstance(one["state"], str) and one["state"] for one in self.data["yard"]["sprites"]))
        self.assertTrue(self.data["negative"]["threw"])
        self.assertIn("loose/hills", self.data["negative"]["message"])
        checked = self.data["checked"]
        for kept in ("layout/extra-hills", "job:w1/extra-crate", "release:alpha/extra-keel", "mail:s-ann/extra-mailbox", "keeper:1/lamp"):
            self.assertIn(kept, checked["sprites"])
        for refused in ("station:lighthouse/extra-crate", "job:nope/extra-crate", "release:nowhere/extra-keel", "mail:lighthouse/extra-mailbox"):
            self.assertNotIn(refused, checked["sprites"])
        self.assertEqual(sorted(checked["collected"]), ["entities:no-box", "sprites:mail-astray", "sprites:release-unreal", "sprites:unreal", "sprites:wrong-kind"])

    def test_each_pier_lantern_is_bound_to_its_own_pier(self):
        self.assertEqual(self.data["lanterns"], [[f"repo:{repo}", f"repo:{repo}"] for repo in ("alpha", "beta", "gamma")])

    def test_a_contributed_entity_joins_the_walk_with_the_yards_defaults_and_a_malformed_one_is_dropped(self):
        entities = {one["id"]: one for one in self.data["checked"]["entities"]}
        self.assertEqual(list(entities), ["keeper:1"])
        self.assertEqual((entities["keeper:1"]["actions"], entities["keeper:1"]["principals"], entities["keeper:1"]["problem"]), (["open"], [], False))


class TestHarbourIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_throwing_event_entry_is_told_once_and_the_other_entries_still_hear_every_event(self):
        events = self.data["events"]
        self.assertTrue(events["bare"]["threw"])
        self.assertEqual(events["heard"], [1, 2])
        self.assertEqual(events["told"], ["Harbour event boom-event failed"])

    def test_a_throwing_or_unbound_contributor_is_dropped_while_the_scene_and_the_others_are_built(self):
        isolated = self.data["isolated"]
        self.assertIn("layout/fine", isolated["sprites"])
        self.assertNotIn("unbound/hills", isolated["sprites"])
        self.assertTrue(any(one.startswith("station:") for one in isolated["sprites"]))
        self.assertEqual(sorted(isolated["told"]), ["Harbour sprites throws failed", "Harbour sprites unbound failed"])
        self.assertTrue(self.data["unguarded"]["threw"])

    def test_a_throwing_layer_tween_or_paint_leaves_the_frame_and_the_other_entries_drawing(self):
        render = self.data["render"]
        self.assertTrue(render["bare"]["threw"])
        self.assertEqual((render["first"]["threw"], render["second"]["threw"]), (False, False), render)
        self.assertEqual(render["drawnBy"].count("quiet-layer"), 2)
        self.assertEqual(render["drawnBy"].count("quiet-paint"), 2)
        self.assertEqual(sorted(render["told"]), ["Harbour layer boom-layer failed", "Harbour paint boom-paint failed", "Harbour tween boom-tween failed"])
        self.assertEqual(render["saves"], render["restores"])


class TestHarbourFiltersAndKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_type_filter_files_principals_by_the_models_figure_so_an_external_agent_is_no_human(self):
        types = self.data["types"]
        self.assertEqual(types["human"], ["guest:participant:guest", "operator:op", "person:kim"])
        self.assertEqual(types["agent"], [*(f"agent:s-{name}" for name in ("ann", "bob", "cid", "dee", "eve", "ura", "yard")), "guest:ext-1", "subagent:sub-1"])
        self.assertNotIn("guest:ext-1", types["human"])
        self.assertEqual(types["principals"], ["ext-1", "kim", "op", "participant:guest", "s-ann", "s-bob", "s-cid", "s-dee", "s-eve", "s-ura", "s-yard", "sub-1"])

    def test_the_stage_keys_come_from_the_shortcut_table_so_a_rebinding_moves_them_and_a_clash_shows(self):
        keys = self.data["keys"]
        self.assertEqual(keys["stock"], [["zoom", "in"], ["zoom", "out"], ["fit"], ["pan", 1, 0], ["pan", 0, -1]])
        self.assertEqual(keys["rebound"], [["fit"]])
        self.assertEqual(keys["problems"], [])
        self.assertTrue(any("harbour-fit" in problem and "e2e-zero" in problem for problem in keys["clash"]), keys["clash"])


class TestHarbourNavigation(unittest.TestCase):
    def test_the_crane_queue_view_has_its_own_route_and_the_bare_tab_opens_the_bay(self):
        nav = probed()["nav"]
        self.assertEqual((nav["queue"], nav["link"]), ("queue", "queue"))
        self.assertIsNone(nav["bay"])
        self.assertEqual(nav["problems"], [])


class TestHarbourView(HubCase):
    def test_the_harbour_view_names_the_tree_repositories_and_the_watch_memory_stage(self):
        self.write_tree()
        self.write_council({"watch.json": {"memory_stage": "stop"}})
        status, _, body = self.get("/api/harbour")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertIn("github.com/me/demo", view["repos"])
        self.assertEqual(view["memory"], "stop")
        self.write_council({"watch.json": {"memory_stage": "panic"}})
        self.assertIsNone(json.loads(self.get("/api/harbour")[2])["memory"])


if __name__ == "__main__":
    unittest.main()
