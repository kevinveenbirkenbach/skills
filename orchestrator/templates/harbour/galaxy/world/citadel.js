const HarbourGalaxyCitadel = (() => {
  "use strict";
  const ID = "citadel";
  const ENGINE = "engine-room";
  const PLATE = {radius: 60, rim: 4};
  const LANDING = [0, 54];
  const ROOM = {radius: 18, rim: 2};
  const ROOM_LANDING = [0, 14];
  const DOOR = 9;
  const MINUTE = 60;
  const MAYDAY = "mayday";
  const UNKNOWN = "unknown";
  const NO_GPU = "no GPU reading";
  const REQUIREMENT = "requirement";
  const QUEUED = "queued";
  const LIT = ["night", "astronomical", "nautical", "civil"];
  const DARK = ["golden", "day"];
  const DUSK = 0.5;
  const BEAMS = ["green", "amber", "red"];
  const CAP = {windows: 12, hulls: 4, anchors: 8, lights: 12, shelves: 10, seals: 12, guests: 8, figures: 8, sheets: 12, crates: 12, panel: 10};
  const SHELF_ROWS = 50;
  const TINTS = {neutral: "stone", cool: "water", warm: "litWood", hot: "ember"};
  const HEATS = {cool: "green", warm: "amber", hot: "red"};
  const OBJECT_MODELS = {"key-stand": "citadel-key-stand", "slipway-winch": "citadel-slipways", furnaces: "machine-furnace", "water-tank": "machine-water-tank",
    "pressure-gauge": "machine-pressure-gauge", dynamo: "machine-dynamo", silos: "machine-silo", thermometer: "machine-thermometer", "container-machines": "machine-container-machine"};
  const BUILDINGS = [
    {id: "match-office", label: "Match office", art: "harbour-office", offset: [0, 26], size: [12, 8, 9], paper: "brick", opens: ["match", null], objects: ["Card table"]},
    {id: "kanban-hall", label: "Kanban hall", art: "noticeboard", offset: [-26, 16], size: [12, 7, 8], paper: "wood", opens: ["tasks", "board"], objects: ["Kanban board"]},
    {id: "queue-shipyard", label: "Queue shipyard", art: "inspection-shed", offset: [26, 16], size: [14, 7, 10], paper: "darkWood", opens: ["tasks", "queue"], objects: ["Slipway winch"]},
    {id: "radio-tower", label: "Radio tower", art: "signal-mast", offset: [-40, -6], size: [4, 18, 4], paper: "slate", opens: ["radio", null], objects: ["Radio set"]},
    {id: "archive", label: "Archive", art: "warehouse", offset: [40, -6], size: [14, 8, 10], paper: "stone", opens: ["audit", null], objects: ["Shelves"]},
    {id: "vault", label: "Vault", art: "customs-gate", offset: [-16, -24], size: [10, 7, 8], paper: "slate", opens: ["leaks", null], objects: ["Key stand"]},
    {id: "ci-lighthouse", label: "CI lighthouse", art: "lighthouse", offset: [44, 30], size: [5, 16, 5], paper: "paper", opens: ["tasks", "repos"], objects: ["Lamp"]},
    {id: "guest-pier", label: "Guest pier", art: "guest-pier", offset: [-44, 30], size: [14, 2, 6], paper: "wood", opens: ["agents", null], objects: ["Guest book"]},
    {id: ENGINE, label: "Engine room entrance", art: "forge", offset: [0, 0], size: [10, 7, 10], paper: "brick", opens: null,
      objects: ["Furnaces", "Water tank", "Pressure gauge", "Dynamo", "Silos", "Thermometer", "Container machines"]},
    {id: "break-room", label: "Break room", art: "break-room", offset: [16, -26], size: [10, 6, 8], paper: "litWood", opens: ["agents", null], objects: ["Bench"]},
    {id: "bunkhouse", label: "Bunkhouse", art: "bunkhouse", offset: [-32, -40], size: [12, 6, 8], paper: "haze", opens: ["agents", null], objects: ["Bunks"]},
    {id: "design-office", label: "Design office", art: "design-office", offset: [34, -40], size: [10, 7, 8], paper: "brick", opens: ["artifacts", "tree"], objects: ["Drawing board"]},
    {id: "goods-entrance", label: "Goods entrance", art: "goods-entrance", offset: [0, -50], size: [12, 6, 8], paper: "wood", opens: ["inbox", null], objects: ["Crates"]},
  ];
  const TABLE = Object.fromEntries(BUILDINGS.map((spec) => [spec.id, {interior: `interior-${spec.art}`, objects: [...spec.objects]}]));

  const whole = (value) => (Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0);
  const share = (value) => (Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0);
  const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;
  const objectOr = (value) => (value && typeof value === "object" ? value : null);
  const rows = (value) => (Array.isArray(value) ? value.filter(objectOr) : []);
  const times = (count, make) => Array.from({length: count}, (_, index) => make(index));
  const slug = (label) => label.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  const percent = (value) => `${Math.round(value * 100)} %`;
  const piece = (shape, size, at, look) => ({shape, size, at, ...look});
  const said = (value, missing) => (typeof value === "string" && value ? value : missing);

  /**
   * @param {string} id a building id of BUILDINGS.
   * @returns {Object|null} its entry, null for an unknown id.
   */
  const building = (id) => BUILDINGS.find((spec) => spec.id === id) || null;

  /**
   * @param {string} id a building id.
   * @returns {Array|null} [screen, view] of the hub page its spot opens (396 decision 2); null for the engine room
   * entrance, whose stairs lead down into the engine room, and for an unknown id.
   */
  const opens = (id) => {
    const spec = building(id);
    return spec && spec.opens ? [...spec.opens] : null;
  };

  /**
   * @param {string} id a building id.
   * @returns {number[]} [x, z] of its door on the island, DOOR metres in front of it: where leaving its interior stands.
   */
  const door = (id) => {
    const spec = building(id);
    return [spec.offset[0], spec.offset[1] + DOOR];
  };

  /**
   * @param {string} stage the Cosmos stage of the page, data-cosmos-stage: night, astronomical, nautical, civil,
   * golden or day; "" while Cosmos sets none.
   * @param {number} minutes local minutes since midnight.
   * @param {string} mode the hub theme: dark or light.
   * @returns {boolean} whether the lantern layer of every building is lit (396 decision 7): through the night and the
   * twilights, never at golden hour or by day; without a stage, while today's tint is more night than day.
   */
  function lanterns(stage, minutes, mode) {
    if (LIT.includes(stage) || DARK.includes(stage)) {
      return LIT.includes(stage);
    }
    return HarbourTint.night(minutes, mode) >= DUSK;
  }

  /**
   * @param {Object} world a HarbourGalaxyWorld.build() world.
   * @returns {Object} the lighthouse {signal, reading}: red when any planet's CI is red, amber when none is and one is
   * pending, green when every known one is green, null (dark) while no planet's CI is known.
   */
  function beam(world) {
    const rings = rows(objectOr(world) ? world.planets : null).map((planet) => planet.ring).filter((ring) => BEAMS.includes(ring));
    const worst = rings.reduce((top, ring) => (BEAMS.indexOf(ring) > BEAMS.indexOf(top) ? ring : top), rings.length ? BEAMS[0] : null);
    return {signal: worst, reading: worst ? `beam ${worst}, the worst CI of ${plural(rings.length, "planet", "planets")}` : "dark: no planet's CI is known"};
  }

  /**
   * @param {Object} state the hub state: radio its rows {ts, class}.
   * @param {number} now the moment in epoch seconds.
   * @returns {Object} the radio tower {lights, signal, reading}: one light per post of the last MINUTE, red for a mayday
   * and lamp-lit for any other, at most CAP.lights; the tower's light red while a mayday of that minute stands.
   */
  function radio(state, now) {
    const posts = rows(state.radio).filter((row) => Number.isFinite(row.ts) && row.ts > now - MINUTE && row.ts <= now);
    const mayday = posts.some((row) => row.class === MAYDAY);
    return {lights: posts.slice(-CAP.lights).map((row) => (row.class === MAYDAY ? "red" : null)), signal: mayday ? "red" : null,
      reading: `${plural(posts.length, "post", "posts")} in the last minute${mayday ? " · mayday" : ""}`};
  }

  /**
   * @param {Object} state the hub state: tasks its rows.
   * @returns {Object} the kanban hall {panels, reading}: one wall panel per column of Kanban.COLUMNS with its card count.
   */
  function board(state) {
    const listed = rows(state.tasks).filter((row) => Kanban.onBoard(row));
    const panels = Kanban.COLUMNS.map(([id, label]) => ({id, label, count: listed.filter((row) => Kanban.columnOf(row) === id).length}));
    return {panels, reading: panels.map((panel) => `${panel.label} ${panel.count}`).join(" · ")};
  }

  /**
   * @param {Object} state the hub state: tasks its rows.
   * @returns {Object} the design office {sheets, reading}: the build orders of 401 waiting for a blueprint, the
   * requirement tasks still queued.
   */
  function orders(state) {
    const waiting = rows(state.tasks).filter((row) => row.kind === REQUIREMENT && Kanban.columnOf(row) === QUEUED).length;
    return {sheets: Math.min(CAP.sheets, waiting), reading: `${plural(waiting, "build order waits", "build orders wait")} for a blueprint`};
  }

  /**
   * @param {Object} queue HarbourModel.build()'s queue {running, waiting}.
   * @returns {Object} the queue shipyard {hulls, anchored, reading}: running jobs on the slipways, waiting ones at anchor.
   */
  const shipyard = (queue) => ({hulls: Math.min(CAP.hulls, queue.running.length), anchored: Math.min(CAP.anchors, queue.waiting.length),
    reading: `${queue.running.length} running · ${queue.waiting.length} waiting`});

  /**
   * @param {number|null} alerts the open credential leaks, null while unknown.
   * @returns {Object} the vault {seals, signal, reading}: one red seal per open leak, red while any is open.
   */
  function vault(alerts) {
    const open = whole(alerts);
    return {seals: Math.min(CAP.seals, open), signal: open ? "red" : null,
      reading: alerts === null ? "release key · leaks unknown" : `release key · ${plural(open, "open credential leak", "open credential leaks")}`};
  }

  /**
   * @param {Object[]} workers HarbourModel.build()'s workers, each {place}.
   * @returns {Object} the break room and the bunkhouse {figures, reading}: the idle heroes, the drained and suspended.
   */
  function crew(workers) {
    const [idle, asleep] = [HarbourModel.PLACES.idle, HarbourModel.PLACES.drained].map((place) => workers.filter((worker) => worker.place === place).length);
    return {"break-room": {figures: Math.min(CAP.figures, idle), reading: `${idle} idle`}, bunkhouse: {figures: Math.min(CAP.figures, asleep), reading: `${asleep} asleep`}};
  }

  /**
   * @param {Object|null} room the citadel read, null while unread.
   * @returns {Object} the engine room entrance {smoke, reading} by the CPU share, the archive {shelves, reading} filled
   * by the audit rows of the day, SHELF_ROWS a shelf, and the goods entrance {crates, reading} by the GitHub inbox;
   * each says so while unread.
   */
  function kept(room) {
    const engine = objectOr(room && room.engine);
    const smoke = engine && Number.isFinite(engine.smoke) ? engine.smoke : null;
    const audit = room && Number.isFinite(room.archive) ? room.archive : null;
    const inbox = objectOr(room && room.inbox);
    const [issues, requests] = inbox ? [whole(inbox.issues), whole(inbox.requests)] : [0, 0];
    return {
      [ENGINE]: {smoke, reading: smoke === null ? "CPU unknown" : `CPU ${percent(smoke)}`},
      archive: {shelves: Math.min(CAP.shelves, Math.ceil(whole(audit) / SHELF_ROWS)), reading: audit === null ? "not read yet" : `${plural(audit, "audit row", "audit rows")} today`},
      "goods-entrance": {crates: Math.min(CAP.crates, issues + requests),
        reading: inbox ? `${plural(issues, "issue", "issues")} · ${plural(requests, "pull request", "pull requests")}` : "not read yet"},
    };
  }

  /**
   * @param {Object} input {state, world, room, now}: the hub state, the HarbourGalaxyWorld.build() world, the citadel
   * read of /api/galaxy/citadel (null while unread) and the moment in epoch seconds.
   * @returns {Object} the live sign of every building by id, each {reading, ...} with what its parts show (396
   * decision 2); the page computes no fact of its own but counts what the hub state and the citadel read carry.
   */
  function signs(input) {
    const state = objectOr(input.state) || {};
    const model = HarbourModel.build({state, harbour: {}});
    return {
      "match-office": {windows: Math.min(CAP.windows, model.match), reading: plural(model.match, "open Match card", "open Match cards")},
      "kanban-hall": board(state),
      "queue-shipyard": shipyard(model.queue),
      "radio-tower": radio(state, input.now),
      vault: vault(model.alerts),
      "ci-lighthouse": beam(input.world),
      "guest-pier": {guests: Math.min(CAP.guests, model.guests.length), reading: plural(model.guests.length, "guest", "guests")},
      "design-office": orders(state),
      ...crew(model.workers),
      ...kept(objectOr(input.room)),
    };
  }

  const PARTS = {
    "match-office": ([w, , d], sign) => times(sign.windows, (index) => piece("pane", [1.2, 1.4, 0], [-w / 2 + 1.5 + (index % 6) * 1.8, 2 + Math.floor(index / 6) * 2.2, d / 2 + 0.05],
      {paper: "lamp", name: "sign-window"})),
    "kanban-hall": ([, , d], sign) => sign.panels.map((panel, index) => piece("box", [2.4, 0.6 + 0.5 * Math.min(CAP.panel, panel.count), 0.3], [-3 + index * 3, 3, d / 2 + 0.6],
      {paper: "paper", name: "sign-panel"})),
    "queue-shipyard": ([w, , d], sign) => [...times(sign.hulls, (index) => piece("box", [3, 1, 1.2], [-w / 2 + 2 + index * 3.4, 0.5, d / 2 + 2], {paper: "wood", name: "sign-hull"})),
      ...times(sign.anchored, (index) => piece("box", [1.6, 0.6, 0.8], [-w / 2 + index * 2, 0.3, d / 2 + 6], {paper: "darkWood", name: "sign-anchor"}))],
    "radio-tower": (size, sign) => sign.lights.map((signal, index) => piece("ball", [0.6, 0.6, 0.6], [0.9, 2 + index * 1.3, 0.9], signal ? {signal, name: "sign-light"} : {paper: "lamp", name: "sign-light"})),
    archive: ([w], sign) => times(sign.shelves, (index) => piece("box", [1.2, 0.3, 4], [w / 2 + 1, 0.4 + index * 0.6, 0], {paper: "darkWood", name: "sign-shelf"})),
    vault: ([w, , d], sign) => [piece("box", [0.6, 1.6, 0.6], [0, 0.8, d / 2 + 0.6], {paper: "lamp", name: "sign-key"}),
      ...times(sign.seals, (index) => piece("disc", [0.7, 0.15, 0], [-w / 2 + 1 + index * 0.8, 1.2, d / 2 + 0.1], {signal: "red", name: "sign-seal"}))],
    "ci-lighthouse": ([, h], sign) => (sign.signal ? [piece("cone", [6.4, 22, 0], [0, h + 11, 0], {signal: sign.signal, alpha: 0.35, flip: true, name: "sign-beam"})] : []),
    "guest-pier": ([w, , d], sign) => times(sign.guests, (index) => piece("box", [1.4, 1, 3], [-w / 2 + 1 + index * 1.7, 0.6, d / 2 + 2.6], {paper: "litWood", name: "sign-guest"})),
    [ENGINE]: ([w, h, d], sign) => [piece("box", [2, 1, 3], [0, 0.5, d / 2 + 2], {paper: "stone", name: "sign-stairs"}),
      ...(sign.smoke === null ? [] : [piece("cone", [2.4, 2 + 8 * sign.smoke, 0], [w / 4, h + 1 + 4 * sign.smoke, 0], {paper: "haze", name: "sign-smoke"})])],
    "break-room": ([w, , d], sign) => times(sign.figures, (index) => piece("rod", [0.6, 1.7, 0], [-w / 2 + 1 + index * 1.2, 0.85, d / 2 + 0.6], {paper: "paper", name: "sign-figure"})),
    bunkhouse: ([w, h], sign) => times(sign.figures, (index) => piece("ball", [1.4, 1, 1.4], [-w / 2 + 1 + index * 1.5, h + 1.5, 0], {paper: "paper", name: "sign-dream"})),
    "design-office": ([w, , d], sign) => times(sign.sheets, (index) => piece("pane", [0.9, 1.2, 0], [-w / 2 + 1 + (index % 6) * 1.4, 2 + Math.floor(index / 6) * 1.6, d / 2 + 0.05],
      {paper: "paper", name: "sign-sheet"})),
    "goods-entrance": ([w, , d], sign) => times(sign.crates, (index) => piece("box", [1.2, 1.2, 1.2], [-w / 2 + (index % 6) * 1.6, 0.6 + Math.floor(index / 6) * 1.3, d / 2 + 1.6],
      {paper: "wood", name: "sign-crate"})),
  };

  /**
   * @param {Object} input as signs() takes it, with stage, minutes and mode as lanterns() takes them.
   * @returns {Object} the island drawn at Z2 (396 decision 1), a town of HarbourGalaxyTown: {citadel, planet, plate,
   * landing, town, lit, buildings, sites, lookouts}; each building {id, kind, label, model, pos, turn, beam, name,
   * pieces}, its name the building's name and its live reading, its pieces the stand-in, the parts of its sign and,
   * while lit, its lantern.
   */
  function island(input) {
    const sign = signs(input);
    const lit = lanterns(input.stage, input.minutes, input.mode);
    const buildings = BUILDINGS.map((spec) => {
      const [w, h, d] = spec.size;
      const lantern = lit ? [piece("ball", [1.2, 1.2, 1.2], [w / 2 + 0.6, h * 0.6, d / 2 + 0.6], {paper: "lamp", name: "lantern"})] : [];
      return {id: spec.id, kind: "building", label: spec.label, model: `building-${spec.art}`, pos: [...spec.offset], turn: 0, beam: sign[spec.id].signal || null,
        name: `${spec.label} · ${sign[spec.id].reading}`, pieces: [piece("box", [w, h, d], [0, h / 2, 0], {paper: spec.paper, name: "stand-in"}), ...PARTS[spec.id](spec.size, sign[spec.id]), ...lantern]};
    });
    return {citadel: true, planet: ID, plate: PLATE, landing: [...LANDING], town: [0, 0], lit, buildings, sites: [], lookouts: []};
  }

  /**
   * @param {string} id the thing's id.
   * @param {string} label its label.
   * @param {Object} look {model, pos, reading, pieces}: its model of 407 or null, [x, z] in the room, its reading and
   * the pieces beside the stand-in.
   * @returns {Object} one inspectable thing of an interior, kind object, named by its label and reading.
   */
  const thing = (id, label, look) => ({id, kind: "object", label, model: look.model, pos: look.pos, turn: 0, beam: null, name: `${label} · ${look.reading}`,
    pieces: [piece("box", [1.6, 1.4, 1.2], [0, 0.7, 0], {paper: "wood", name: "stand-in"}), ...look.pieces]});
  const at = (index, row) => [-14 + (index % 8) * 2.6, row + Math.floor(index / 8) * 3];

  /**
   * @param {Object} engine the engine room of the citadel read.
   * @returns {Object[]} a furnace per core with its flame and a machine per container, turning or standing, with the
   * sign naming those not shown (396 decision 3).
   */
  function hall(engine) {
    const furnaces = rows(engine.furnaces).map((one, index) => thing(`${ENGINE}:furnace-${one.core}`, `Furnace ${one.core}`, {model: "machine-furnace", pos: at(index, -14),
      reading: Number.isFinite(one.load) ? `${one.load} %` : "unknown", pieces: [piece("cone", [0.8, 2.4 * share(one.flame), 0], [0, 1.4 + 1.2 * share(one.flame), 0], {paper: "ember", name: "sign-flame"})]}));
    const machines = rows(engine.machines).map((one, index) => ({...thing(`${ENGINE}:machine-${index}`, `Machine ${said(one.name, UNKNOWN)}`, {model: "machine-container-machine", pos: at(index, 2),
      reading: one.turning === true ? "turning" : "standing", pieces: []}), turning: one.turning === true}));
    return [...furnaces, ...machines, ...(engine.sign ? [thing(`${ENGINE}:sign`, "Sign", {model: null, pos: [14, 14], reading: String(engine.sign), pieces: []})] : [])];
  }

  /**
   * @param {Object} engine the engine room of the citadel read.
   * @returns {Object[]} the water tank with its level and band marks, the pressure gauge, the dynamo, a silo per disk
   * with its fill and the thermometer (396 decision 3).
   */
  function gauges(engine) {
    const [tank, gauge, dynamo, heat] = [engine.tank, engine.gauge, engine.dynamo, engine.thermometer].map((part) => objectOr(part) || {});
    const level = share(tank.level);
    const marks = (Array.isArray(tank.marks) ? tank.marks : []).filter(Number.isFinite).map((mark) => piece("box", [1.6, 0.08, 0.1], [0, 3 * mark, 1.8], {paper: "lamp", name: "sign-mark"}));
    const silos = rows(engine.silos).map((silo, index) => thing(`${ENGINE}:silo-${index}`, `Silo ${said(silo.mount, UNKNOWN)}`, {model: "machine-silo", pos: [-14 + index * 4, 11],
      reading: Number.isFinite(silo.fill) ? percent(silo.fill) : "unknown", pieces: [piece("box", [1.2, 0.1 + 3 * share(silo.fill), 1.2], [0, 1.5 * share(silo.fill), 1], {paper: "haze", name: "sign-fill"})]}));
    return [
      thing(`${ENGINE}:tank`, "Water tank", {model: "machine-water-tank", pos: [10, -10], reading: Number.isFinite(tank.level) ? `RAM ${percent(tank.level)}` : "unknown",
        pieces: [piece("box", [1.4, 0.1 + 3 * level, 1.4], [0, 0.05 + 1.5 * level, 1], {paper: "water", name: "sign-level"}), ...marks]}),
      thing(`${ENGINE}:gauge`, "Pressure gauge", {model: "machine-pressure-gauge", pos: [14, -10], reading: said(gauge.label, UNKNOWN), pieces: []}),
      {...thing(`${ENGINE}:dynamo`, "Dynamo", {model: "machine-dynamo", pos: [10, -4], reading: said(dynamo.label, NO_GPU),
        pieces: Number.isFinite(dynamo.glow) ? [piece("ball", [0.4 + dynamo.glow, 0.4 + dynamo.glow, 0], [0, 2, 0], {paper: "glow", name: "sign-glow"})] : []}), turning: dynamo.speed > 0},
      ...silos,
      thing(`${ENGINE}:thermometer`, "Thermometer", {model: "machine-thermometer", pos: [15, 4], reading: said(heat.label, UNKNOWN),
        pieces: Object.hasOwn(HEATS, heat.tint) ? [piece("box", [0.2, 2, 0.2], [0, 1.4, 0.7], {signal: HEATS[heat.tint], name: "sign-mercury"})] : []}),
    ];
  }

  /**
   * @param {string} id a building id.
   * @param {Object} input as island() takes it.
   * @returns {Object|null} the interior of the building at Z3 (396 decision 6), a town of HarbourGalaxyTown drawn as a
   * cutaway room: {citadel, inside, planet, plate, landing, town, door, lit, buildings, sites, lookouts}; buildings its
   * room shell, which takes no spot, and its things: the objects of TABLE, the read engine room its hall() and
   * gauges() on a floor tinted by the thermometer; null for an unknown id.
   */
  function interior(id, input) {
    const spec = building(id);
    if (!spec) {
      return null;
    }
    const room = objectOr(input.room);
    const engine = id === ENGINE ? objectOr(room && room.engine) : null;
    const heat = objectOr(engine && engine.thermometer);
    const floor = TINTS[heat && Object.hasOwn(TINTS, heat.tint) ? heat.tint : "neutral"];
    const span = 2 * ROOM.radius - 4;
    const shell = {id: `${id}:room`, kind: "room", spot: false, label: spec.label, model: `interior-${spec.art}`, pos: [0, 0], turn: 0, beam: null, name: spec.label,
      pieces: [piece("box", [span, 0.4, span], [0, 0.2, 0], {paper: floor, name: "stand-in"}), piece("box", [span, 8, 0.4], [0, 4, -span / 2], {paper: spec.paper, name: "stand-in"}),
        piece("box", [0.4, 8, span], [-span / 2, 4, 0], {paper: spec.paper, name: "stand-in"})]};
    const things = engine ? [...hall(engine), ...gauges(engine)] : spec.objects.map((label, index) => thing(`${id}:${slug(label)}`, label, {model: OBJECT_MODELS[slug(label)] || null,
      pos: [(index - (spec.objects.length - 1) / 2) * 4, -4], reading: spec.label, pieces: []}));
    return {citadel: true, inside: id, planet: ID, plate: ROOM, landing: [...ROOM_LANDING], town: [0, 0], door: door(id), lit: lanterns(input.stage, input.minutes, input.mode),
      buildings: [shell, ...things], sites: [], lookouts: []};
  }

  /**
   * @param {Object} input as island() takes it.
   * @param {string|null} inside the building stood in at Z3, null on the island.
   * @returns {Object} interior() of that building, else island().
   */
  const drawn = (input, inside) => (building(inside) ? interior(inside, input) : island(input));

  return {ID, ENGINE, PLATE, ROOM, LANDING, ROOM_LANDING, DOOR, CAP, BUILDINGS, TABLE, building, opens, door, lanterns, beam, radio, signs, island, interior, drawn};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyCitadel;
}
