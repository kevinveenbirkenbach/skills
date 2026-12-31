const fs = require("fs");
const vm = require("vm");
const [tabPath, radioPath, modelPath, layoutPath, spritesPath, constantsPath, cameraPath, feedPath, shipPath, carriersPath, enginePath, captionsPath, legendPath, dayPath, planPath,
  pagePath, runsPath, reviewPath] = process.argv.slice(1);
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
global.ReviewRuns = require(runsPath);
const reviewYard = L.place(M.build({state: sparse, harbour}), table, {}, [{id: "review", entities: (model, scene) => require(reviewPath).entities([{id: "r1", session: "s-ann", state: "running", lenses: []}], scene, table)}]);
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

const sent = (cls, ts, source) => ({kind: "radio", cls, ts, source});
const granted = (ts) => ({kind: "grant", ts});
const aimedAt = (events) => T.resolve({id: "chapter", aims: HarbourDay.aims(HarbourDay.chapters({events}, [0, 600], 1, classes)[0], "chapter")}, yards.full).target;
out.aimed = {
  mayday: aimedAt([granted(10), sent("mayday", 20, "s-ann"), granted(30)]),
  stranger: aimedAt([granted(10), sent("mayday", 20, "s-zed"), granted(30)]),
  tie: aimedAt([granted(10), sent("post", 20, "s-ann"), granted(30), sent("post", 40, "s-ann")]),
  calm: aimedAt([granted(10), sent("post", 20, "s-ann"), granted(30)]),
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
    kinds: [...new Set([...yards.full.entities, ...shiftYard.entities, ...islandYard.entities, ...reviewYard.entities].map((one) => one.kind))],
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
