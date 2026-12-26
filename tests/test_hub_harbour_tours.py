from __future__ import annotations

import functools
import json
import subprocess
import unittest

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [TEMPLATES / "queuetab.js", TEMPLATES / "radioset.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json",
           TEMPLATES / "page-constants.js", HARBOUR / "view" / "camera.js", HARBOUR / "motion" / "feed.js", HARBOUR / "motion" / "ship.js", HARBOUR / "motion" / "carriers.js",
           HARBOUR / "motion" / "engine.js", HARBOUR / "scene" / "captions.js", HARBOUR / "tour" / "legend.js", HARBOUR / "tour" / "day.js", HARBOUR / "tour" / "plan.js",
           HARBOUR / "tour" / "page.js"]
PROBE = LAYOUT + r"""
const fs = require("fs");
const vm = require("vm");
const [tabPath, radioPath, modelPath, layoutPath, spritesPath, constantsPath, cameraPath, feedPath, shipPath, carriersPath, enginePath, captionsPath, legendPath, dayPath, planPath,
  pagePath] = process.argv.slice(1);
global.QueueTab = require(tabPath);
global.RadioSet = require(radioPath);
const M = require(modelPath);
const L = global.HarbourLayout = harbourLayout(layoutPath);
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
global.HarbourCamera = require(cameraPath);
global.HarbourFeed = require(feedPath);
global.HarbourShip = require(shipPath);
global.HarbourCarriers = require(carriersPath);
const E = require(enginePath);
global.HarbourCaptions = require(captionsPath);
global.HarbourLegend = require(legendPath);
global.HarbourDay = require(dayPath);
const T = require(planPath);
const [Cam, F, S, C, K, G] = [HarbourCamera, HarbourFeed, HarbourShip, HarbourCarriers, HarbourCaptions, HarbourLegend];

const sandbox = {console, JSON, Math, Date, Intl, Promise, Set, Map, Number, String, Array, Object, RegExp, Boolean, Error,
  document: {currentScript: null}, window: {location: {hash: ""}, setTimeout: () => 0, matchMedia: () => ({matches: false})}, state: {}, ui: {}, settings: {}};
const classes = JSON.parse(vm.runInNewContext(`${fs.readFileSync(constantsPath, "utf8")}\nJSON.stringify(RADIO_CLASSES);`, sandbox));

const DAY = 86400;
const nodes = [
  {id: "op", kind: "operator", label: "Operator"},
  {id: "s-ann", kind: "session", label: "Ann"},
  {id: "s-cid", kind: "session", label: "Cid"},
  {id: "s-dee", kind: "session", label: "Dee"},
  {id: "sub-1", kind: "subagent", label: "Helper", parent: "s-ann"},
  {id: "ext-1", kind: "session", label: "Visitor", scope: "external"},
  {id: "p-eve", kind: "person", label: "Eve"},
];
const job = (id, status, position, extra = {}) => ({id, kind: "gate", agent: "Ann", session: "s-ann", task: "t1", status, position, reason: "", eta_s: null, override: false, class: "feature", ...extra});
const harbour = {repos: ["alpha"], memory: "ok"};
const full = {graph: {everyone: nodes}, presence: {"s-ann": "working", "s-cid": "alive", "s-dee": "sleeping"}, night: "drain", tasks: [{task: "t1", worker: "Ann", repo: "alpha", ended: null}],
  queue_jobs: [job("a1", "active", null), job("w1", "waiting", 1, {barrier: true}), job("w2", "waiting", 2)], badges: {tasks: 2}};
const sparse = {graph: {everyone: nodes.slice(0, 2)}, presence: {"s-ann": "working"}, tasks: [], queue_jobs: [], badges: {tasks: 0}};
const row = (cls, ts) => ({ts, class: cls, from: "Ann", source: "s-ann", to: ["Cid"], targets: ["s-cid"], text: `${cls} text`, readers: []});
const timeline = {radio: [row("post", 5000), row("post", 6000), row("call", 7000), row("mayday", 30000)], grants: [{ts: 50000, to: "s-ann", kind: "gate", id: "w9"}], jobs: [], since: 0, until: DAY};
const releases = {alpha: {merged: [], changelog: [], gates: [], ci: null, tags: [[75000, "1.2.3"]]}};
const format = (t) => `${String(Math.floor(t / 3600)).padStart(2, "0")}h`;
const contextOf = (state, extra = {}) => ({history: F.history({...state, ...timeline, ...extra}, {...harbour, releases}, classes), span: [0, DAY], classes, format});
const yards = {full: L.place(M.build({state: full, harbour}), table), sparse: L.place(M.build({state: sparse, harbour}), table)};
const shifted = {graph: {everyone: ["working", "unreachable", "alive", "drain", "suspend"].map((how) => ({id: `s-${how}`, kind: "session", label: how}))},
  presence: {"s-working": "working", "s-unreachable": "unreachable", "s-alive": "alive", "s-drain": "sleeping", "s-suspend": "sleeping"}, night_parts: {"s-drain": "drain", "s-suspend": "suspend"},
  tasks: [], queue_jobs: [], badges: {tasks: 0}};
const shiftYard = L.place(M.build({state: shifted, harbour}), table);
const islandYard = L.place(M.build({state: shifted, harbour: {...harbour, releases: {alpha: {deploys: [[100, true]]}}}}), table);
const contexts = {full: contextOf(full), sparse: {history: null, span: [0, DAY], classes, format}};
const setup = {levels: table.levels, viewport: {w: 1366, h: 768}};
const flat = (step) => ({id: step.id, aim: step.aim, target: step.target, kind: step.kind, caption: step.caption, level: step.level, ms: step.ms, replay: step.replay});
const tourOf = (id) => T.TOURS.find((tour) => tour.id === id);
const walkTo = (run, id) => {
  let at = run;
  while (!at.ended && T.current(at).id !== id) {
    at = T.go(at, 1, 0);
  }
  return at;
};

const out = {
  tours: T.TOURS.map((tour) => ({id: tour.id, title: tour.title, day: Boolean(tour.day), steps: tour.day ? [] : tour.steps.map((step) => ({id: step.id, aims: step.aims.map((aim) => ({caption: aim.caption || null}))}))})),
  entities: Object.fromEntries(Object.entries(yards).map(([name, scene]) => [name, Object.fromEntries(scene.entities.map((one) => [one.id, {label: one.label, kind: one.kind, box: one.box}]))])),
  stationCaptions: Object.fromEntries(yards.full.entities.filter((one) => one.kind === "station").map((one) => [one.id, K.of(one.id)])),
  plans: {}, walks: {},
};
for (const [name, scene] of Object.entries(yards)) {
  out.plans[name] = Object.fromEntries(T.TOURS.map((tour) => [tour.id, T.plan(tour, scene, contexts[name]).map(flat)]));
  out.walks[name] = Object.fromEntries(T.TOURS.map((tour) => {
    let run = T.start(tour, scene, contexts[name], {cam: {x: 1, y: 2, scale: 3}, calm: false, now: 0});
    const seen = [];
    for (let guard = 0; guard < 50 && !run.ended; guard += 1) {
      seen.push(T.current(run).id);
      run = T.go(run, 1, guard + 1);
    }
    return [tour.id, {seen, ended: run.ended, current: T.current(run), home: T.leave(run).cam}];
  }));
}

const probe = {id: "probe", title: "Probe", steps: [{id: "gone", aims: [{kind: "apprentice", caption: "{name} helps."}]}, {id: "here", aims: [{station: "lighthouse"}]}]};
const lost = {id: "lost", title: "Lost", steps: [{id: "gone", aims: [{kind: "apprentice", caption: "{name} helps."}]}]};
out.skip = {
  full: T.plan(probe, yards.full, contexts.full).map((step) => step.id),
  sparse: T.plan(probe, yards.sparse, contexts.sparse).map((step) => step.id),
  lostSparse: T.start(lost, yards.sparse, contexts.sparse, {cam: null, calm: false, now: 0}).ended,
  lostFull: T.start(lost, yards.full, contexts.full, {cam: null, calm: false, now: 0}).ended,
};

const who = tourOf("who");
const begun = T.start(who, yards.full, contexts.full, {cam: null, calm: false, now: 0});
const moved = T.replan(walkTo(begun, "apprentice"), yards.sparse, 500);
const stayed = T.replan(walkTo(begun, "talk"), yards.sparse, 500);
const tail = {id: "tail", title: "Tail", steps: [{id: "here", aims: [{station: "lighthouse"}]}, {id: "gone", aims: [{kind: "apprentice", caption: "{name} helps."}]}]};
const cut = T.replan(walkTo(T.start(tail, yards.full, contexts.full, {cam: null, calm: false, now: 0}), "gone"), yards.sparse, 500);
out.replan = {to: T.current(moved).id, ended: moved.ended, kept: T.current(stayed).id, back: T.go(begun, -1, 0).at, movedDue: T.due(moved), keptDue: T.due(stayed),
  cut: {ended: cut.ended, current: T.current(cut), due: T.due(cut)}};

const cam = {x: 10, y: 20, scale: 5};
const calmRun = T.start(who, yards.full, contexts.full, {cam, calm: true, now: 100});
const liveRun = T.start(who, yards.full, contexts.full, {cam, calm: false, now: 100});
const paused = T.toggle(liveRun, 200);
out.motion = {
  calm: {playing: calmRun.playing, due: T.due(calmRun), toggled: T.toggle(calmRun, 200).playing, dueToggled: T.due(T.toggle(calmRun, 200)), shot: T.shot(calmRun, yards.full, setup), leave: T.leave(calmRun)},
  live: {playing: liveRun.playing, due: T.due(liveRun), ms: T.current(liveRun).ms, shot: T.shot(liveRun, yards.full, setup), leave: T.leave(liveRun), paused: T.due(paused), resumed: T.due(T.toggle(paused, 300))},
};

const stepOf = (tour, id) => T.plan(tourOf(tour), yards.full, contexts.full).find((step) => step.id === id);
out.camera = Object.fromEntries([["request-to-ship", "request"], ["who", "agent"], ["request-to-ship", "sail"]].map(([tour, id]) => {
  const step = stepOf(tour, id);
  const view = T.camera(step, yards.full, setup);
  return [id, {target: step.target, cam: view, level: Cam.levelOf(table.levels, view.scale), fit: Cam.fit(yards.full.world, setup.viewport)}];
}));

const today = tourOf("today");
out.day = {
  plan: T.plan(today, yards.full, contexts.full).map(flat),
  more: T.plan(today, yards.full, contextOf(full, {grants: [...timeline.grants, {ts: 20000, to: "s-ann", kind: "gate", id: "w8"}]})).map(flat),
  half: T.plan(today, yards.full, {...contexts.full, span: [0, DAY / 2]}).map(flat),
  inverted: T.plan(today, yards.full, {...contexts.full, span: [5000, 4000]}).map(flat),
  empty: T.plan(today, yards.full, {...contexts.full, span: [4000, 4000]}).map(flat),
  opening: Object.fromEntries([["halfHour", 1800], ["hour", 3600], ["twoHours", 7200], ["day", DAY]].map(([name, width]) => [name,
    HarbourDay.steps(today.day, {...contexts.sparse, span: [0, width]})[0].aims[0].caption])),
};

const sent = (cls, ts, source = "s-ann") => ({kind: "radio", cls, ts, source});
const granted = (ts) => ({kind: "grant", ts});
const aimedAt = (events) => T.resolve({id: "chapter", aims: HarbourDay.aims(HarbourDay.chapters({events}, [0, 600], 1, classes)[0], "chapter")}, yards.full).target;
out.aimed = {
  mayday: aimedAt([granted(10), sent("mayday", 20), granted(30)]),
  stranger: aimedAt([granted(10), sent("mayday", 20, "s-zed"), granted(30)]),
  tie: aimedAt([granted(10), sent("post", 20), granted(30), sent("post", 40)]),
  calm: aimedAt([granted(10), sent("post", 20), granted(30)]),
};

const chapter = walkTo(T.start(today, yards.full, contexts.full, {cam, calm: false, now: 0}), "chapter-1");
const held = T.pause(chapter, 3000);
const again = T.toggle(held, 10000);
out.pace = {
  half: T.moment(chapter, 4500), held: {playing: held.playing, spent: held.spent, due: T.due(held), moment: T.moment(held, 8000)},
  again: {due: T.due(again), moment: T.moment(again, 12000), end: T.moment(again, T.due(again))},
  reshown: T.moment(T.replan(again, yards.full, 12000), 12000),
};

const fake = () => new Proxy(function fake() {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key in target ? target[key] : (target[key] = fake())), apply: () => fake()});
const pageOf = () => {
  const now = {ms: 0, wall: DAY};
  const engine = E.create({classes, table});
  E.scene(engine, yards.full);
  E.feed(engine, {state: {...full, ...timeline}, harbour}, DAY);
  E.seek(engine, 20000, DAY);
  E.play(engine, true, DAY, 60);
  const events = new Map();
  const context = {HarbourLayout: L, HarbourTour: T, HarbourEngine: E, HarbourCaptions: K, HarbourLegend: G, HarbourModel: M, HarbourShip: S, HarbourCarriers: C,
    HARBOUR_SPRITES: {levels: table.levels}, RADIO_CLASSES: classes, HarbourRegistry: {register: (kind, entry) => events.set(entry.on, entry.run)},
    window: {addEventListener: () => {}, setTimeout: () => 1, clearTimeout: () => {}}, performance: {now: () => now.ms}, document: {activeElement: null, body: null},
    calm: {matches: false}, ui: {screen: "harbour"}, clock: {format: (date) => String(date.getTime())},
    harbourView: {dom: {stage: fake(), screen: {dataset: {}}}, scene: yards.full, cam, size: setup.viewport, spots: new Map()},
    harbourMotion: {engine}, harbourMotionWall: () => now.wall, harbourPaint: () => {}, harbourMove: () => {},
    iconBtn: fake, h: fake, icon: fake, FullText: fake(), Shortcuts: fake(), HarbourInput: fake(),
    overlayOpen: () => false, menuOpen: () => false, popupDialog: () => ({open: false}), harbourMenuShow: () => {}, Element: function Element() {}};
  const page = vm.runInNewContext(`${fs.readFileSync(pagePath, "utf8")}\n({tour: harbourTour, start: harbourTourStart, go: harbourTourGo, toggle: harbourTourToggle});`, context);
  events.get("tools")({tools: []});
  events.get("scene")({scene: yards.full});
  const at = (ms) => Object.assign(now, {ms, wall: DAY + ms / 1000});
  const seen = () => ({run: page.tour.run ? {id: T.current(page.tour.run).id, playing: page.tour.run.playing, spent: page.tour.run.spent} : null,
    clock: {mode: engine.clock.mode, at: engine.clock.at, playing: engine.clock.playing}});
  return {page, at, seen, close: events.get("close")};
};
const playing = pageOf();
const before = playing.seen();
playing.page.start("today");
playing.at(3000);
playing.page.go(1);
playing.at(7500);
playing.close({hidden: true});
const hidden = playing.seen();
playing.at(9000);
playing.close({hidden: true});
const twice = playing.seen();
playing.close({hidden: false});
const stopped = pageOf();
stopped.page.start("today");
stopped.at(3000);
stopped.page.go(1);
stopped.at(5000);
stopped.page.toggle();
stopped.at(8000);
stopped.close({hidden: true});
out.close = {before, hidden, twice, left: playing.seen(), paused: stopped.seen()};

const marksOf = (view) => E.MARKS.filter((mark) => view.marks.has(mark));
const viewOf = (payload, at) => {
  const engine = E.create({classes, table});
  E.scene(engine, yards.full);
  E.feed(engine, payload, DAY);
  E.seek(engine, at, DAY);
  return E.view(engine, DAY, {calm: false, detail: 2});
};
const paintedOf = (port) => (L.place(M.build({state: sparse, harbour: port}), table).sprites.some((one) => one.paint === L.QUERY) ? [L.QUERY] : []);
const read = {repos: ["alpha"], memory: "ok", cpu: {cpu: 40, upper: 80}, releases: {alpha: {ci: {state: "green", ts: 1}}}};
out.marks = {drawn: marksOf(viewOf({state: {...full, ...timeline}, harbour}, 30001)), plain: marksOf(viewOf({state: {...full, ...timeline}, harbour: {...harbour, releases}}, 20000)),
  painted: paintedOf({repos: ["alpha"], memory: null}), known: paintedOf(read)};

const tables = {kinds: Object.keys(L.TAGS), shifts: M.PLACES, ship: [...S.STAGES, S.SAILING], classes, carriers: Object.keys(C.SECONDS), marks: [...E.MARKS, L.QUERY]};
out.legend = {
  rows: G.rows(tables),
  tables: {kinds: tables.kinds, shifts: Object.keys(M.PLACES), ship: tables.ship, classes, carriers: tables.carriers, marks: tables.marks},
  grown: G.rows({kinds: [...tables.kinds, "lantern"], shifts: {...tables.shifts, "on-leave": "night"}, ship: [...tables.ship, "ship-figurehead"],
    classes: {...classes, foghorn: {label: "Foghorn", tone: "warn", icon: "bi-bell", carrier: "horn"}}, carriers: [...tables.carriers, "kite"], marks: [...tables.marks, "fog"]}),
  silenced: G.rows({...tables, classes: {...classes, post: {...classes.post, carrier: null}}}),
  unmarked: G.rows({...tables, marks: []}),
  drawable: {
    kinds: [...new Set([...yards.full.entities, ...shiftYard.entities, ...islandYard.entities].map((one) => one.kind))],
    shifts: [...new Set(shiftYard.entities.filter((one) => one.kind === "worker").map((one) => one.shift))],
    ship: table.sprites.filter((entry) => entry.group === "ship").map((entry) => entry.name),
    carriers: Object.keys(C.SECONDS),
    marks: [...out.marks.drawn, ...out.marks.painted],
  },
};

const built = M.build({state: full, harbour});
const stations = [...built.stations, built.guestPier];
out.captions = {
  missing: K.missing(stations), extra: K.missing([...stations, {id: "station:rope-walk"}]), dropped: K.missing(stations.filter((one) => one.id !== "station:lighthouse")),
};
process.stdout.write(JSON.stringify(out));
"""
EXPECTED = {
    "request-to-ship": ["station:goods-entrance", "station:design-office", "station:noticeboard", "agent:s-ann", "job:w1", "station:inspection-shed", "station:customs-gate", "operator:op", "repo:alpha", None],
    "error": [None, "job:w2", "station:inspection-shed", "hold:w1", "station:signal-mast", "station:lighthouse", "operator:op"],
    "who": ["operator:op", "person:p-eve", "agent:s-ann", "subagent:sub-1", "agent:s-cid", "agent:s-dee", "guest:ext-1", "station:lighthouse"],
}
SPARSE_WHO = {"operator": ("operator:op", 0), "agent": ("agent:s-ann", 1), "idle": ("station:break-room", 1), "night": ("station:bunkhouse", 1), "guest": ("station:guest-pier", 1), "talk": ("station:lighthouse", 0)}


def undrawable(rows: list[dict], drawable: dict, classes: dict) -> list[tuple[str, str]]:
    """Args:
        rows: legend rows {section, key, ...}.
        drawable: what the scene can draw: kinds and shifts of placed yards, the ship sprites of sprites.json, the
            carriers of HarbourCarriers.SECONDS and the marks over the picture, those the motion engine's view sets
            and those HarbourLayout paints.
        classes: the Radio page's RADIO_CLASSES, a class drawn by its carrier.

    Returns:
        (section, key) of every row whose thing the scene cannot draw, in row order.
    """
    things = {"yard": drawable["kinds"], "workers": drawable["shifts"], "ship": drawable["ship"], "marks": drawable["marks"]}

    def drawn(row: dict) -> bool:
        if row["section"] != "carriers":
            return row["key"] in things[row["section"]]
        carrier = classes[row["key"]]["carrier"] if row["key"] in classes else row["key"]
        return carrier in drawable["carriers"]

    return [(row["section"], row["key"]) for row in rows if not drawn(row)]


def unlisted(rows: list[dict], marks: list[str]) -> list[str]:
    """Args:
        rows: legend rows {section, key, ...}.
        marks: the marks the motion engine's view sets.

    Returns:
        Every mark without a row in the legend's marks section, in the order given.
    """
    listed = {row["key"] for row in rows if row["section"] == "marks"}
    return [mark for mark in marks if mark not in listed]


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestHarbourTours(unittest.TestCase):
    def test_each_tour_resolves_on_the_fixture_yard_to_every_step_with_a_target_and_its_own_caption(self):
        found = probed()
        plans, entities, stations = found["plans"]["full"], found["entities"]["full"], found["stationCaptions"]
        for tour in found["tours"]:
            with self.subTest(tour=tour["id"]):
                steps = plans[tour["id"]]
                self.assertTrue(steps)
                captions = [step["caption"] for step in steps]
                self.assertTrue(all(isinstance(caption, str) and caption.strip() for caption in captions), captions)
                self.assertEqual(len(set(captions)), len(captions), captions)
                for step in steps:
                    self.assertTrue((step["target"] is None and step["kind"] == "bay") or step["target"] in entities, step)
                if tour["day"]:
                    continue
                self.assertEqual([step["id"] for step in steps], [step["id"] for step in tour["steps"]])
                self.assertEqual([step["target"] for step in steps], EXPECTED[tour["id"]])
                for step, spec in zip(steps, tour["steps"], strict=True):
                    wording = spec["aims"][step["aim"]]["caption"]
                    if wording is None:
                        self.assertEqual(step["caption"], stations[step["target"]], step)
                    if wording and "{name}" in wording:
                        self.assertIn(entities[step["target"]]["label"], step["caption"], step)
                    if wording and "{station}" in wording:
                        self.assertTrue(step["caption"].startswith(stations[step["target"]]), step)

    def test_every_tour_runs_end_to_end_on_a_full_and_a_sparse_yard(self):
        found = probed()
        for name in ("full", "sparse"):
            for tour in found["tours"]:
                with self.subTest(yard=name, tour=tour["id"]):
                    walk = found["walks"][name][tour["id"]]
                    self.assertEqual(walk["seen"], [step["id"] for step in found["plans"][name][tour["id"]]])
                    self.assertTrue(walk["seen"])
                    self.assertTrue(walk["ended"])
                    self.assertIsNone(walk["current"])
                    self.assertEqual(walk["home"], {"x": 1, "y": 2, "scale": 3})

    def test_a_step_whose_target_is_missing_is_re_aimed_or_skipped(self):
        found = probed()
        steps = {step["id"]: step for step in found["plans"]["sparse"]["who"]}
        self.assertNotIn("apprentice", steps)
        self.assertEqual({key: (step["target"], step["aim"]) for key, step in steps.items()}, SPARSE_WHO)
        self.assertEqual(steps["idle"]["caption"], found["stationCaptions"]["station:break-room"])
        self.assertEqual(found["skip"]["full"], ["gone", "here"])
        self.assertEqual(found["skip"]["sparse"], ["here"])
        self.assertTrue(found["skip"]["lostSparse"])
        self.assertFalse(found["skip"]["lostFull"])

    def test_a_running_tour_planned_again_stays_on_its_step_or_moves_to_the_one_now_in_its_place(self):
        replan = probed()["replan"]
        self.assertEqual(replan["to"], "idle")
        self.assertFalse(replan["ended"])
        self.assertEqual(replan["kept"], "talk")
        self.assertEqual(replan["back"], 0)
        self.assertEqual((replan["movedDue"], replan["keptDue"]), (7500, 7000))
        self.assertEqual(replan["cut"], {"ended": True, "current": None, "due": None})

    def test_pause_then_resume_keeps_the_rest_of_the_step_and_the_replay_moment_follows_it(self):
        pace = probed()["pace"]
        self.assertAlmostEqual(pace["half"], 9699.5, places=3)
        self.assertEqual((pace["held"]["playing"], pace["held"]["spent"], pace["held"]["due"]), (False, 3000, None))
        self.assertAlmostEqual(pace["held"]["moment"], 8132.667, places=3)
        self.assertEqual(pace["again"]["due"], 16000)
        self.assertAlmostEqual(pace["again"]["moment"], 10221.778, places=3)
        self.assertAlmostEqual(pace["again"]["end"], 14400, places=3)
        self.assertAlmostEqual(pace["reshown"], 10221.778, places=3)

    def test_a_hidden_tab_only_pauses_a_playing_tour_and_a_left_harbour_does_not_return_to_the_replay(self):
        close = probed()["close"]
        self.assertEqual(close["before"], {"run": None, "clock": {"mode": "replay", "at": 20000, "playing": True}})
        for case, spent, at in (("hidden", 4500, 9699.5), ("twice", 4500, 9699.5), ("paused", 2000, 7088.111)):
            with self.subTest(case=case):
                self.assertEqual(close[case]["run"], {"id": "chapter-1", "playing": False, "spent": spent})
                self.assertEqual((close[case]["clock"]["mode"], close[case]["clock"]["playing"]), ("replay", False))
                self.assertAlmostEqual(close[case]["clock"]["at"], at, places=3)
        self.assertEqual(close["left"], {"run": None, "clock": {"mode": "live", "at": 0, "playing": False}})

    def test_reduced_motion_jumps_and_nothing_plays_by_itself(self):
        motion = probed()["motion"]
        calm, live = motion["calm"], motion["live"]
        self.assertEqual((calm["playing"], calm["due"], calm["toggled"], calm["dueToggled"]), (False, None, False, None))
        self.assertFalse(calm["shot"]["fly"])
        self.assertFalse(calm["leave"]["fly"])
        self.assertEqual(calm["shot"]["cam"], live["shot"]["cam"])
        self.assertTrue(live["playing"])
        self.assertEqual(live["due"], 100 + live["ms"])
        self.assertTrue(live["shot"]["fly"])
        self.assertTrue(live["leave"]["fly"])
        self.assertEqual(calm["leave"]["cam"], live["leave"]["cam"])
        self.assertIsNone(live["paused"])
        self.assertEqual(live["resumed"], 200 + live["ms"])

    def test_the_camera_frames_a_station_at_the_pier_level_a_worker_closer_and_the_bay_whole(self):
        found = probed()
        entities = found["entities"]["full"]
        for key, level in (("request", 1), ("agent", 2)):
            with self.subTest(step=key):
                shot = found["camera"][key]
                box = entities[shot["target"]]["box"]
                self.assertEqual(shot["level"], level)
                self.assertAlmostEqual(shot["cam"]["x"], box["x"] + box["w"] / 2)
                self.assertAlmostEqual(shot["cam"]["y"], box["y"] + box["h"] / 2)
        sail = found["camera"]["sail"]
        self.assertIsNone(sail["target"])
        self.assertEqual(sail["cam"], sail["fit"])

    def test_today_in_60_seconds_narrates_each_chapter_and_drives_the_replay(self):
        day = probed()["day"]
        plan = day["plan"]
        self.assertEqual([step["id"] for step in plan], ["start", *(f"chapter-{at}" for at in range(1, 7)), "now"])
        self.assertEqual(sum(step["ms"] for step in plan), 60000)
        self.assertEqual([step["target"] for step in plan], [None, "station:lighthouse", None, "agent:s-ann", "queue:railway", None, "repo:alpha", None])
        self.assertEqual(plan[0]["replay"], {"at": 0, "play": False})
        self.assertEqual(plan[-1]["replay"], {"live": True})
        chapters = plan[1:-1]
        self.assertTrue(all(step["replay"]["play"] for step in chapters))
        self.assertEqual(chapters[0]["replay"]["at"], 4999)
        self.assertEqual(chapters[1]["replay"]["at"], 14400)
        starts = [step["replay"]["at"] for step in chapters]
        self.assertEqual(starts, sorted(starts))
        for plans, ends in ((chapters, [14400, 28800, 43200, 57600, 72000, 86400]), (day["half"][1:-1], [7200, 14400, 21600, 28800, 36000, 43200])):
            reached = [step["replay"]["at"] + step["replay"]["speed"] * step["ms"] / 1000 for step in plans]
            for got, end in zip(reached, ends, strict=True):
                self.assertAlmostEqual(got, end, places=6)
        more = day["more"]
        for span in ("inverted", "empty"):
            self.assertEqual([(step["id"], step["replay"]) for step in day[span]], [("now", {"live": True})])
        changed = [step["id"] for step, again in zip(plan, more, strict=True) if step != again]
        self.assertEqual(changed, ["chapter-2"])
        self.assertEqual(more[2]["target"], "queue:railway")
        self.assertNotEqual(more[2]["caption"], plan[2]["caption"])

    def test_the_opening_names_the_span_and_each_step_in_minutes_below_an_hour_and_in_hours_from_one(self):
        self.assertEqual(probed()["day"]["opening"], {
            "halfHour": "The last 30 minutes, replayed in 60 seconds; each step covers about 5 minutes.",
            "hour": "The last 1 hour, replayed in 60 seconds; each step covers about 10 minutes.",
            "twoHours": "The last 2 hours, replayed in 60 seconds; each step covers about 20 minutes.",
            "day": "The last 24 hours, replayed in 60 seconds; each step covers about 4 hours.",
        })

    def test_a_chapter_with_a_mayday_aims_at_its_sender_else_at_its_most_frequent_kind_radio_first_on_a_tie(self):
        self.assertEqual(probed()["aimed"], {"mayday": "agent:s-ann", "stranger": "station:lighthouse", "tie": "station:lighthouse", "calm": "queue:railway"})

    def test_the_legend_lists_exactly_the_kinds_the_tables_hold(self):
        legend = probed()["legend"]
        rows, tables = legend["rows"], legend["tables"]

        def keys(found: list[dict], section: str) -> list[str]:
            return [row["key"] for row in found if row["section"] == section]

        radio = [cls for cls, row in tables["classes"].items() if row["carrier"]]
        drawn = {tables["classes"][cls]["carrier"] for cls in radio}
        self.assertEqual(keys(rows, "yard"), tables["kinds"])
        self.assertEqual(keys(rows, "workers"), tables["shifts"])
        self.assertEqual(keys(rows, "ship"), tables["ship"])
        self.assertEqual(keys(rows, "carriers"), [*radio, *(carrier for carrier in tables["carriers"] if carrier not in drawn)])
        self.assertEqual(keys(rows, "marks"), tables["marks"])
        self.assertTrue(all(row["label"].strip() and row["text"].strip() for row in rows), rows)
        for row in rows:
            if row["section"] == "carriers" and row["key"] in tables["classes"]:
                entry = tables["classes"][row["key"]]
                self.assertEqual((row["label"], row["icon"], row["tone"]), (entry["label"], entry["icon"], entry["tone"]))

    def test_every_legend_row_names_a_thing_the_scene_draws_and_a_row_of_nothing_drawn_is_named(self):
        found = probed()
        legend, marks = found["legend"], found["marks"]
        self.assertEqual(undrawable(legend["rows"], legend["drawable"], legend["tables"]["classes"]), [])
        self.assertEqual((marks["painted"], marks["known"]), (["query"], []))
        known = {**legend["drawable"], "marks": [*marks["drawn"], *marks["known"]]}
        self.assertEqual(undrawable(legend["rows"], known, legend["tables"]["classes"]), [("marks", "query")])
        self.assertEqual(undrawable(legend["grown"], legend["drawable"], legend["tables"]["classes"]),
                         [("yard", "lantern"), ("workers", "on-leave"), ("ship", "ship-figurehead"), ("carriers", "foghorn"), ("carriers", "kite"), ("marks", "fog")])

    def test_every_mark_the_motion_sets_has_a_legend_row_and_one_without_a_row_is_named(self):
        found = probed()
        legend, marks = found["legend"], found["marks"]
        self.assertEqual((marks["drawn"], marks["plain"]), (["unknown", "alarm"], []))
        self.assertEqual(unlisted(legend["rows"], marks["drawn"]), [])
        self.assertEqual(unlisted(legend["unmarked"], marks["drawn"]), ["unknown", "alarm"])

    def test_negative_control_a_row_added_to_a_table_appears_in_the_legend_and_a_carrier_taken_away_leaves(self):
        legend = probed()["legend"]
        grown = {(row["section"], row["key"]): row for row in legend["grown"]}
        for section, key in (("yard", "lantern"), ("workers", "on-leave"), ("ship", "ship-figurehead"), ("carriers", "foghorn"), ("carriers", "kite"), ("marks", "fog")):
            self.assertIn((section, key), grown)
        self.assertEqual((grown[("carriers", "foghorn")]["label"], grown[("carriers", "foghorn")]["icon"]), ("Foghorn", "bi-bell"))
        self.assertEqual(len(legend["grown"]), len(legend["rows"]) + 6)
        self.assertNotIn("post", [row["key"] for row in legend["silenced"] if row["section"] == "carriers"])
        self.assertIn("post", [row["key"] for row in legend["rows"] if row["section"] == "carriers"])

    def test_every_station_has_exactly_one_caption(self):
        self.assertEqual(probed()["captions"]["missing"], [])

    def test_negative_control_a_station_without_a_caption_or_a_caption_without_a_station_is_named(self):
        captions = probed()["captions"]
        self.assertEqual(captions["extra"], ["station:rope-walk"])
        self.assertEqual(captions["dropped"], ["caption:lighthouse"])


if __name__ == "__main__":
    unittest.main()
