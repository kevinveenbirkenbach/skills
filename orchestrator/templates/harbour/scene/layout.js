const HarbourLayout = (() => {
  "use strict";
  const DECK = 24;
  const FLOOR = 0.3;
  const GAP = 2;
  const EDGE = HarbourQuay.EDGE;
  const HEIGHT = 48;
  const SCENE_PPU = 26;
  const SCENE_PX = {horizon: -100, hills: -78, crest: 4, feet: 2, crate: 2, pierDeck: 360, pierWater: 386, boats: 440, near: 442};
  const GUEST_X = 2;
  const GUESTS_ROW = 6;
  const YARD = 12;
  const PIER_PITCH = 30;
  const SHIP_AT = 0.47;
  const SHED_GAP = 0.5;
  const BENCHES = 3;
  const BENCH_STEP = 2.8;
  const ROW = 1.5;
  const SLOT_STEP = 3.5;
  const CRATE_LIFT = 0.9;
  const QUEUE_DEPTH = 3;
  const WHARF_DEPTH = 2;
  const DECK_SURFACE = {"pier": 0, "pier-construction": 1, "guest-pier": 0};
  const LAYOUT = "layout";
  const STOP_STATE = "memory:stop";
  const MATCH_STATE = "match:waiting";
  const GROUND = [["hills", "hills", 0, 0.35, false, LAYOUT], ["water-far", "horizon", 0.5, 0.22, true, LAYOUT], ["quay-wall", "deck", 1, 0, true, LAYOUT],
    ["water-far", "crest", 1.5, 0, true, LAYOUT], ["rail-track", "railFoot", 2, 0, false, "queue:railway"], ["water-far", "pierWater", 2.5, 0, true, LAYOUT],
    ["water-near", "near", 3.5, 0, true, LAYOUT]];
  const POSES = {working: "agent.edit", building: "agent.build", unreachable: "agent.blocked", idle: "agent", drained: "agent.night", suspended: "agent.night", mayday: "agent.mayday",
    phone: "agent.call", carry: "agent.move", read: "agent.read"};
  const HELPERS = {working: "subagent.work", other: "subagent"};
  const TAGS = {pier: 0, station: 1, railway: 1, operator: 1, boom: 1, worker: 2, apprentice: 2, guest: 2, person: 2, crate: 2, boat: 1, bench: 3, review: 3, island: 0};
  const BINDS = {
    layout: [LAYOUT], queue: ["queue", "job", "hold", "review"], repository: ["repo"], sidetree: ["repo"], release: ["release"], agent: ["agent", "guest", "tools"], subagent: ["subagent"],
    operator: ["operator", "station"], external: ["guest", "station"], match: ["match"], radio: ["station", "mail", "news", "bench"], memory: ["station"], agents: ["station"],
    machine: ["station"], security: ["station"], gates: ["station"], requirements: ["station"], issues: ["station"], tasks: ["station"], person: ["person"], decor: [LAYOUT, "repo"],
    ci: ["pilot"], hotfix: ["cutter"], alerts: ["guard"], task: ["notebook"], job: ["ticker"], commit: ["operator"], deploy: ["island"], dependabot: ["barge"], tool: ["tools"],
    diff: ["diff"],
  };
  const OWNERS = {release: "repo", mail: "agent", news: "agent", bench: "agent"};
  const CI_TONES = {green: "ok", red: "bad", pending: "warn"};
  const PENNANT = "pennant";
  const QUERY = "query";
  const GUARD = "guard:leaks";
  const ROWBOATS = 4;
  const ROWBOAT_STEP = 3.6;
  const BAY_X = GUEST_X + ROWBOATS * ROWBOAT_STEP + 1;
  const BAY_STEP = 7.5;
  const CUTTER_X = 15.5;
  const CUTTER_STEP = 1.5;
  const CRATE_STEP = 2.3;
  const BOAT = {depth: 3.4};
  const YARD_LOT = "yard";
  const ASSIGN = "assign";
  const OPEN = "open";
  const PILE_LARGE = 10;
  const BARGE_X = 6;
  const ISLANDS = ["island-a", "island-b", "island-c"];
  const ISLAND_X = 24;
  const ISLAND_STEP = 18;
  const ISLAND_DEPTH = 0.6;
  const ISLAND_HAZE = 0.3;

  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const cut = (id) => [id.slice(0, Math.max(0, id.indexOf(":"))), id.slice(id.indexOf(":") + 1)];

  /**
   * @param {Function} entryOf (name) => its sprites.json entry.
   * @returns {Object} the scene's rows in world y, after PROCESSING.md "Scenes", whose preview SCENE_PX gives in pixels
   * from the quay deck at SCENE_PPU pixels a unit: deck the quay deck; horizon the far water's crest; hills their foot;
   * crest the water's crest SCENE_PX.crest above the quay wall's foot; railFoot the trestle's feet SCENE_PX.feet above
   * that crest; rail the line the crane and the wagons stand on; pierDeck; pierWater the crest over the pier posts;
   * boats the boats' waterline; near the crest of the near water.
   */
  function rows(entryOf) {
    const px = (name) => DECK + SCENE_PX[name] / SCENE_PPU;
    const quay = entryOf("quay-wall");
    const track = entryOf("rail-track");
    const crest = DECK + (1 - quay.surfaces[0]) * quay.world[1] - SCENE_PX.crest / SCENE_PPU;
    const railFoot = crest - SCENE_PX.feet / SCENE_PPU;
    return {deck: DECK, horizon: px("horizon"), hills: px("hills"), crest, railFoot, rail: railFoot - (1 - track.surfaces[1]) * track.world[1],
      pierDeck: px("pierDeck"), pierWater: px("pierWater"), boats: px("boats"), near: px("near")};
  }

  /**
   * @param {Object} model HarbourModel.build().
   * @param {Object[]} entities the scene's entities.
   * @param {Map} index sprites.json entries by name.
   * @returns {Function} (sprite) => whether it is bound (decision 16): its state is a real state id of the scene (an
   * entity's id; the layout, the memory STOP or the waiting Match cards while the model holds them; or a kind of
   * OWNERS whose key names an entity of the kind it belongs to, release:alpha the release of repo:alpha, mail:ann the
   * mailbox of agent:ann), and of a kind the binds of its sprites.json entry allow (BINDS by the part of binds before
   * its first dot); a paint or a name sprites.json lacks is held to the first.
   */
  function binding(model, entities, index) {
    const ids = new Set([...entities.map((one) => one.id), LAYOUT, ...(model.memory.stop ? [STOP_STATE] : []), ...(model.match > 0 ? [MATCH_STATE] : [])]);
    const real = (state) => {
      const [kind, key] = cut(state);
      return ids.has(state) || (Object.hasOwn(OWNERS, kind) && ids.has(`${OWNERS[kind]}:${key}`));
    };
    return (sprite) => {
      if (typeof sprite.state !== "string" || !real(sprite.state)) {
        return false;
      }
      const entry = typeof sprite.sprite === "string" ? index.get(sprite.sprite) : null;
      return !entry || (BINDS[String(entry.binds).split(".")[0]] || []).includes(sprite.state === LAYOUT ? LAYOUT : cut(sprite.state)[0]);
    };
  }

  /**
   * @param {Object[]} sprites sprites to add to a scene.
   * @param {Function} fits binding()'s check.
   * @returns {Object[]} sprites; throws naming every one fits() refuses, so no sprite reaches the canvas unbound.
   */
  function bound(sprites, fits) {
    const loose = sprites.filter((sprite) => !fits(sprite));
    if (loose.length) {
      throw new Error(`unbound harbour sprites: ${loose.map((sprite) => sprite.id || sprite.sprite || "?").join(", ")}`);
    }
    return sprites;
  }

  /**
   * @param {string[]} repos the repositories that get a pier or a construction site.
   * @param {string[]} [order] the hub's stored pier order (/api/harbour piers.order): every repository in the order the
   * hub first saw it.
   * @returns {Map} repository to its quay slot: its place in order, so a repository keeps its slot once seen and a gone
   * one leaves a gap; one the order lacks yet follows after the last stored slot, sorted, so a new pier extends the
   * quay and moves no other.
   */
  function slots(repos, order = []) {
    const known = new Map(order.map((repo, at) => [repo, at]));
    const fresh = [...new Set(repos.filter((repo) => !known.has(repo)))].sort();
    return new Map(repos.map((repo) => [repo, known.has(repo) ? known.get(repo) : order.length + fresh.indexOf(repo)]));
  }

  /**
   * @param {Object} model HarbourModel.build().
   * @param {Object} table the parsed sprites.json: {levels, sprites}.
   * @param {Object} [stored] harbourView.stored {order, piers, halls}: the quay order (slots(), null for a freed slot)
   * and this operator's offsets in world units by repository and by hall, each added to the default spot.
   * @param {Object[]} [extras] registered contributors {id, entities(model, scene)?, sprites(model, scene)?}: every
   * one's entities join first ({id, kind, label, box} each, the rest as entity() defaults them), then every one's
   * sprites, each held to binding().
   * @param {Function} [run] (kind, extra, call, fallback) => call()'s result: wraps each contributor call, kind
   * "entities" or "sprites"; HarbourRegistry.guard drops a contributor that throws or brings an unbound sprite and
   * tells it once, the default lets it throw.
   * @returns {Object} {world: {w, h}, sprites, entities, piers}: sprites {id, sprite|paint, state, entity, x, y, w, h,
   * depth, face, haze?} sorted by depth, every one bound (binding()), face the Faces key of an agent figure, haze how
   * far the far rows fade into the sky; entities {id, kind, label, box, repo, principals, problem, actions, tag, level}
   * the overlay, filters and search walk, a station's with hall, a hall's and a standing pier's with displaced
   * (HarbourQuay.settle()), a principal's with the model's figure (agent or human), a human's with avatar {x, y, r},
   * the face disc its avatar covers, a repository of model.building a pier entity with building true over a
   * construction site, a pier's boat and a worker's bench entity with owner the id of that pier or worker; piers {repo,
   * x, slipway, shed} for the ships of F2: the slipway on the pier deck below the rail, the shed on the quay beside it,
   * BENCHES benches a floor up to the floors that fit below the world's top, then more benches a floor and shed beside
   * shed. The rows follow rows(): stations along the quay, the yard and then one slot of PIER_PITCH per repository,
   * placed by HarbourQuay.settle(), the crane at the design office; every sprite's foot on its row, a figure's pose the sprites.json entry whose binds POSES names for its shift, mayday
   * while its mayday is under way, building while its job runs on the crane, else its model activity (phone, carry,
   * read) over its shift. The forge burns a small fire, a large one above the CPU band; the warehouse stacks
   * model.memory.crates crate stacks; either shows the QUERY paint while its reading is unknown. Every pier has a pilot
   * boat entity (kind boat) flying the PENNANT paint of its CI tone, QUERY while unknown, and a pilot cutter entity per
   * open hotfix of its repository; the bay holds the GUARD coast guard while credential leaks stay open and the cutters
   * of hotfixes without a pier. A bench worker's bench holds a radio and a telephone, a ticker entity (kind bench, task
   * the job's task) while model.workers row says so, and a notebook entity for its order; the operator's desk the seal
   * stamp while commits wait. Throws when a sprite of its own is unbound.
   */
  function place(model, table, stored = {}, extras = [], run = (kind, extra, call) => call()) {
    const index = new Map(table.sprites.map((entry) => [entry.name, entry]));
    const levelOf = (name) => table.levels.findIndex((level) => level.id === index.get(name).levels[0]);
    const size = (name) => index.get(name).world;
    const sprites = [];
    const entities = [];
    const add = (name, x, y, state, entity, part, extra = {}) => {
      const [w, h] = size(name);
      const made = {id: `${state}/${name}${part === undefined ? "" : `/${part}`}`, sprite: name, state, entity, x, y, w, h, depth: index.get(name).depth, face: null, ...extra};
      sprites.push(made);
      return made;
    };
    const paint = (kind, box, state, entity) => sprites.push({id: `${state}/${kind}`, sprite: null, paint: kind, state, entity, ...box, depth: 4, face: null});
    const entity = (id, kind, label, box, facets = {}) => {
      const made = {id, kind, label, box, repo: "", principals: [], problem: false, actions: [OPEN], tag: TAGS[kind], level: 0, ...facets};
      entities.push(made);
      return made;
    };
    const standing = (name, x, baseline) => [x, baseline - size(name)[1]];
    const disc = (name, x, y) => {
      const face = index.get(name).face;
      const [w, h] = size(name);
      return face ? {x: x + face[0] * w, y: y + face[1] * h, r: face[2] * Math.min(w, h)} : null;
    };
    const line = rows((name) => index.get(name));
    const floor = line.deck + FLOOR;
    const decked = (name) => line.pierDeck - index.get(name).surfaces[DECK_SURFACE[name]] * size(name)[1];
    const poseOf = (binds) => table.sprites.find((entry) => entry.binds === binds).name;
    const busy = new Set(model.queue.running.map(({job}) => job && job.session).filter(Boolean));
    const figureOf = (one) => poseOf(POSES[one.mayday ? "mayday" : one.shift === "working" && busy.has(one.key) ? "building" : one.activity || one.shift]);
    const query = (box, id) => paint(QUERY, {x: box.x + box.w / 2 - 0.8, y: box.y + 0.6, w: 1.6, h: 1.6}, id, id);
    const offset = (moved, name) => (moved && finite(moved[name]) ? moved[name] : null);

    const homes = new Map();
    let quayEnd = EDGE;
    for (const station of model.stations) {
      homes.set(station.sprite, quayEnd);
      quayEnd += size(station.sprite)[0] + GAP;
    }
    const piersFrom = quayEnd + YARD;
    const building = model.building || [];
    const quay = slots([...model.repos, ...building], stored.order);
    const hulls = table.sprites.filter((entry) => entry.group === "ship");
    const [shipW, shipH] = [Math.max(...hulls.map((entry) => entry.world[0])), Math.max(...hulls.map((entry) => entry.world[1]))];
    const [pierW, pierH] = size("pier");
    const [shedW, shedH] = size("workshop-shed");
    const tallest = Math.max(1, Math.floor(floor / shedH));
    const crewOf = (repo) => model.workers.filter((one) => one.place === "bench" && one.repo === repo);
    const sheds = new Map(model.repos.map((repo) => {
      const count = crewOf(repo).length;
      const floors = Math.min(tallest, Math.max(1, Math.ceil(count / BENCHES)));
      const row = Math.max(BENCHES, Math.ceil(count / floors));
      return [repo, {floors, row, wide: Math.ceil(row / BENCHES)}];
    }));
    const slip = SHIP_AT * pierW - shipW / 2;
    const front = Math.min(0, slip);
    const home = (repo) => piersFrom + quay.get(repo) * PIER_PITCH;
    const lots = [...model.stations.map((station) => ({id: station.id, x: homes.get(station.sprite), w: size(station.sprite)[0], by: offset(stored.halls, station.sprite)})),
      {id: YARD_LOT, x: quayEnd, w: YARD, by: null}, ...building.map((repo) => ({id: `repo:${repo}`, x: home(repo), w: size("pier-construction")[0], by: offset(stored.piers, repo)})),
      ...model.repos.map((repo) => ({id: `repo:${repo}`, x: home(repo) + front, w: Math.max(pierW + SHED_GAP + shedW * sheds.get(repo).wide, slip + shipW) - front,
        by: offset(stored.piers, repo)}))];
    const lotX = HarbourQuay.settle(lots);
    const stations = new Map();
    for (const station of model.stations) {
      const [w, h] = size(station.sprite);
      const box = {x: lotX.get(station.id).x, y: floor - h, w, h};
      stations.set(station.sprite, box);
      add(station.sprite, box.x, box.y, station.id, station.id);
      entity(station.id, "station", station.label, box, {hall: station.sprite, level: levelOf(station.sprite), displaced: lotX.get(station.id).displaced});
    }
    const dock = model.guestPier;
    const guestPier = {x: GUEST_X, y: decked(dock.sprite), w: size(dock.sprite)[0], h: size(dock.sprite)[1]};
    add(dock.sprite, guestPier.x, guestPier.y, dock.id, dock.id, undefined, {depth: WHARF_DEPTH});
    entity(dock.id, "station", dock.label, guestPier, {level: levelOf(dock.sprite)});

    const stop = model.memory.stop;
    const mast = stations.get("signal-mast");
    if (stop) {
      paint("ball", {x: mast.x + mast.w / 2 - 0.8, y: mast.y + 0.6, w: 1.6, h: 1.6}, "memory:stop", "station:signal-mast");
      entities.find((one) => one.id === "station:signal-mast").problem = true;
    }
    const forge = entities.find((one) => one.id === "station:forge");
    if (model.forge.heat === null) {
      query(forge.box, forge.id);
    } else {
      const fire = model.forge.heat === "above" ? "fire-large" : "fire-small";
      add(fire, forge.box.x + forge.box.w / 2 - size(fire)[0] / 2, floor - size(fire)[1], forge.id, forge.id);
      forge.problem = model.forge.heat === "above";
    }
    const store = entities.find((one) => one.id === "station:warehouse");
    if (!model.memory.crates) {
      query(store.box, store.id);
    }
    for (let at = 0; at < model.memory.crates; at += 1) {
      add("crate-stack", store.box.x + 0.2 + at * CRATE_STEP, floor - size("crate-stack")[1], store.id, store.id, at);
    }
    store.problem = stop;

    const workersById = new Map(model.workers.map((worker) => [worker.key, worker]));
    const repoOfSession = (session) => (workersById.get(session) || {}).repo || "";
    const [craneW, craneH] = size("crane");
    const crane = {x: stations.get("design-office").x, y: line.rail - craneH, w: craneW, h: craneH};
    add("crane", crane.x, crane.y, "queue:railway", "queue:railway");
    add("lever", crane.x - size("lever")[0] - 0.2, line.rail - size("lever")[1], "queue:railway", "queue:railway");
    entity("queue:railway", "railway", stop ? "Crane queue: halted by the memory STOP" : "Crane queue", crane, {problem: stop});
    if (stop) {
      paint("lamp", {x: crane.x + 1.2, y: crane.y + 1.6, w: 1.2, h: 1.2}, "memory:stop", "queue:railway");
    }
    const jobFacets = (job, problem) => ({repo: repoOfSession(job.session), principals: [job.session].filter(Boolean), problem, level: levelOf("crate")});
    const headline = (job) => QueueTab.headline(job).headline;
    model.queue.running.forEach(({id, job}, at) => {
      const [x, y] = [crane.x + craneW / 2 - 0.6 - at * 1.4, crane.y + 2.5];
      const crate = add("crate", x, y, id, id);
      entity(id, "crate", `Running: ${headline(job)}`, {x, y, w: crate.w, h: crate.h}, jobFacets(job, false));
    });
    let cursor = crane.x + craneW + 0.5;
    for (const {id, slot, job, held} of model.queue.waiting) {
      const [wagonW, wagonH] = size("wagon");
      add("wagon", cursor, line.rail - wagonH, id, id);
      const bed = line.rail - wagonH + index.get("wagon").surfaces[0] * wagonH + SCENE_PX.crate / SCENE_PPU;
      const crate = add("crate", cursor + CRATE_LIFT, bed - size("crate")[1], id, id, undefined, {slot, depth: QUEUE_DEPTH});
      entity(id, "crate", `Slot ${slot + 1}: ${headline(job)}`, {x: crate.x, y: crate.y, w: crate.w, h: crate.h}, {...jobFacets(job, held || stop), slot});
      cursor += Math.max(SLOT_STEP, wagonW + 0.5);
      const hold = model.queue.holds.find((one) => one.job.id === job.id);
      if (hold) {
        const [boomW, boomH] = size("boom");
        const boom = add("boom", cursor, line.rail - boomH, hold.id, hold.id, undefined, {depth: QUEUE_DEPTH});
        entity(hold.id, "boom", `Hold: barrier after ${headline(job)}`, {x: boom.x, y: boom.y, w: boomW, h: boomH}, {...jobFacets(job, true), slot});
        cursor += boomW + 0.5;
      }
    }
    const railEnd = cursor;

    const figures = new Map();
    const alarmed = (one) => one.shift === "unreachable" || Boolean(one.mayday);
    const named = (task, title) => (title === task ? task : `${task}: ${title}`);
    const worker = (one, name, x, baseline) => {
      const [fx, fy] = standing(name, x, baseline);
      const figure = add(name, fx, fy, one.id, one.id, undefined, {face: one.key});
      figures.set(one.id, figure);
      entity(one.id, "worker", one.label, {x: fx, y: fy, w: figure.w, h: figure.h}, {repo: one.repo, principals: [one.key], problem: alarmed(one), actions: [OPEN, ASSIGN],
        shift: one.shift, place: one.place, level: levelOf(name), figure: one.figure, note: one.note});
      return figure;
    };
    const gear = (one, name, x, baseline, label, facets) => {
      const id = `${name}:${one.key}`;
      const [w, h] = size(name);
      add(name, x, baseline - h, id, id);
      entity(id, "bench", label, {x, y: baseline - h, w, h}, {repo: one.repo, principals: [one.key], level: levelOf(name), owner: one.id, ...facets});
    };
    const benches = [];
    const bench = (one, bx, floorY, part) => {
      const top = floorY - size("workbench")[1];
      benches.push({key: one.key, id: one.id, x: bx, top, floor: floorY});
      add("workbench", bx, top, one.id, one.id, part);
      add("radio-set", bx + 0.95, top - size("radio-set")[1], `bench:${one.key}`, one.id);
      add("telephone", bx + 1.55, top - size("telephone")[1], `bench:${one.key}`, one.id);
      if (one.row) {
        gear(one, "ticker", bx + 1.6, top - 1.4, `${one.row.failed ? "Row failed" : "Row running"}: ${one.row.line || "no output yet"}`, {problem: one.row.failed, task: one.row.task});
      }
      if (one.order) {
        const {task, title, met, total} = one.order;
        const results = total === null ? "key results unknown" : total === 0 ? "no key results" : `${met} of ${total} key results met`;
        gear(one, "notebook", bx + 1.98, floorY, `${named(task, title)} · ${results}`, {task});
      }
      worker(one, figureOf(one), bx + 0.65, floorY);
    };
    const cutter = (one, x, owner) => {
      const [w, h] = size("pilot-cutter");
      add("pilot-cutter", x, line.boats - h, one.id, one.id, undefined, BOAT);
      entity(one.id, "boat", `Hotfix ${named(one.task, one.title)}`, {x, y: line.boats - h, w, h}, {repo: one.repo, task: one.task, problem: true, level: levelOf("pilot-cutter"), owner});
    };

    const piers = [];
    building.forEach((repo) => {
      const id = `repo:${repo}`;
      const [w, h] = size("pier-construction");
      const site = add("pier-construction", lotX.get(id).x, decked("pier-construction"), id, id, undefined, {depth: WHARF_DEPTH});
      entity(id, "pier", `${repo}: construction site while its operator row runs`, {x: site.x, y: site.y, w, h}, {repo, building: true, level: levelOf("pier-construction")});
    });
    model.repos.forEach((repo) => {
      const id = `repo:${repo}`;
      const x = lotX.get(id).x - front;
      const pier = add("pier", x, decked("pier"), id, id, undefined, {depth: WHARF_DEPTH});
      const crew = crewOf(repo);
      const {floors, row, wide} = sheds.get(repo);
      const shedX = x + pierW + SHED_GAP;
      for (let part = 0; part < floors * wide; part += 1) {
        add("workshop-shed", shedX + (part % wide) * shedW, floor - shedH * (Math.floor(part / wide) + 1), id, id, part);
      }
      crew.forEach((one, place) => bench(one, shedX + Math.floor((place % row) / BENCHES) * shedW + 0.4 + (place % row % BENCHES) * BENCH_STEP,
        floor - Math.floor(place / row) * shedH));
      add("lantern", x + pierW - 1.2, line.pierDeck - size("lantern")[1], id, id);
      add("barrel", x + pierW - 2.2, line.pierDeck - size("barrel")[1], id, id);
      add("rope-coil", x + pierW - 3.0, line.pierDeck - size("rope-coil")[1], id, id);
      entity(id, "pier", repo, {x, y: pier.y, w: pierW, h: pierH}, {repo, principals: crew.map((one) => one.key), problem: crew.some(alarmed), level: levelOf("pier"),
        displaced: lotX.get(id).displaced});
      piers.push({repo, x, slipway: {x: x + slip, y: line.pierDeck - shipH, w: shipW, h: shipH}, shed: {x: shedX, y: floor - shedH * floors, w: shedW * wide, h: shedH * floors}});
      const pilot = `pilot:${repo}`;
      const [bw, bh] = size("pilot-boat");
      const boat = {x: x + 0.5, y: line.boats - bh, w: bw, h: bh};
      const ci = model.ci[repo];
      add("pilot-boat", boat.x, boat.y, pilot, pilot, undefined, BOAT);
      if (ci) {
        paint(`${PENNANT}-${CI_TONES[ci]}`, {x: boat.x + bw / 2, y: boat.y - 1.2, w: 0.9, h: 1.2}, pilot, pilot);
      } else {
        query({x: boat.x, y: boat.y - 2.2, w: bw, h: bh}, pilot);
      }
      entity(pilot, "boat", `${repo}: CI ${ci || "unknown"}`, boat, {repo, problem: ci === "red", level: levelOf("pilot-boat"), owner: id});
      model.hotfixes.filter((one) => one.repo === repo).forEach((one, at) => cutter(one, x + CUTTER_X + at * CUTTER_STEP, id));
    });
    const [guardW, guardH] = size("coast-guard");
    if (model.alerts) {
      add("coast-guard", BAY_X, line.boats - guardH, GUARD, GUARD, undefined, BOAT);
      entity(GUARD, "boat", `Coast guard: ${model.alerts} credential ${model.alerts === 1 ? "leak" : "leaks"} open`, {x: BAY_X, y: line.boats - guardH, w: guardW, h: guardH},
        {problem: true, level: levelOf("coast-guard")});
    }
    model.hotfixes.filter((one) => !model.repos.includes(one.repo)).forEach((one, at) => cutter(one, BAY_X + guardW + 1 + at * BAY_STEP, null));
    for (const barge of model.barges || []) {
      const [w, h] = size("supply-barge");
      const box = {x: piers.find((one) => one.repo === barge.repo).x + BARGE_X, y: line.boats - h, w, h};
      add("supply-barge", box.x, box.y, barge.id, barge.id, undefined, BOAT);
      entity(barge.id, "boat", `${barge.repo}: ${barge.count} Dependabot ${barge.count === 1 ? "update waits" : "updates wait"}`, box, {repo: barge.repo, level: levelOf("supply-barge"),
        owner: `repo:${barge.repo}`});
    }
    (model.islands || []).forEach((one, at) => {
      const [w, h] = size(ISLANDS[at]);
      const box = {x: ISLAND_X + at * ISLAND_STEP, y: line.horizon - h, w, h};
      add(ISLANDS[at], box.x, box.y, one.id, one.id, undefined, {depth: ISLAND_DEPTH, haze: ISLAND_HAZE});
      entity(one.id, "island", `${one.repo}: last deploy ${one.ok ? "passed" : "failed"}`, box, {repo: one.repo, problem: !one.ok, level: levelOf(ISLANDS[at])});
    });
    const loose = model.workers.filter((one) => one.place === "bench" && !model.repos.includes(one.repo));
    const perRow = Math.floor(YARD / BENCH_STEP);
    loose.forEach((one, place) => bench(one, lotX.get(YARD_LOT).x + (place % perRow) * BENCH_STEP, floor - Math.floor(place / perRow) * ROW, "yard"));

    const room = stations.get("break-room");
    model.workers.filter((one) => one.place === "break").forEach((one, at) => worker(one, figureOf(one), room.x + 0.7 + (at % 6) * 1.15, floor - Math.floor(at / 6) * ROW));
    const bunks = stations.get("bunkhouse");
    model.workers.filter((one) => one.place === "night").forEach((one, at) => worker(one, figureOf(one), bunks.x + 0.5 + (at % 3) * 2.4, floor - Math.floor(at / 3) * 1.3));

    const helpers = new Map();
    for (const one of model.apprentices) {
      const parent = figures.get(one.parent);
      const parentEntity = entities.find((other) => other.id === one.parent);
      const at = helpers.get(one.parent) || 0;
      helpers.set(one.parent, at + 1);
      const name = poseOf(parentEntity.shift === "working" ? HELPERS.working : HELPERS.other);
      const [x, y] = standing(name, parent.x + parent.w + 0.05 + at * 0.6, parent.y + parent.h);
      const figure = add(name, x, y, one.id, one.id, undefined, {face: one.key});
      entity(one.id, "apprentice", one.label, {x, y, w: figure.w, h: figure.h}, {repo: parentEntity.repo, principals: [one.key, parentEntity.principals[0]], parent: one.parent, level: levelOf(name),
        figure: one.figure});
    }

    const office = stations.get("harbour-office");
    (model.people || []).forEach((one, at) => {
      const [fx, fy] = standing("human-worker", office.x + office.w - 1 - (at % GUESTS_ROW) * 1.1, floor - Math.floor(at / GUESTS_ROW) * ROW);
      const figure = add("human-worker", fx, fy, one.id, one.id);
      entity(one.id, "person", one.label, {x: fx, y: fy, w: figure.w, h: figure.h}, {principals: [one.key], level: levelOf("human-worker"), avatar: disc("human-worker", fx, fy),
        figure: one.figure});
    });

    if (model.operator) {
      const desk = office;
      const id = model.operator.id;
      const [fx, fy] = standing("human-master", desk.x + 3, floor);
      const figure = add("human-master", fx, fy, id, id);
      const [deskX, deskY] = standing("desk", desk.x + 4.2, floor);
      add("desk", deskX, deskY, id, id);
      if (model.match > 0) {
        const pile = model.match >= PILE_LARGE ? "card-pile-large" : "card-pile-small";
        add(pile, deskX + 2.4, deskY - size(pile)[1], "match:waiting", id);
      }
      if (model.commits > 0) {
        add("seal-stamp", deskX + 0.9, deskY - size("seal-stamp")[1], id, id);
      }
      const cards = model.match ? ` · ${model.match} Match ${model.match === 1 ? "card" : "cards"} waiting` : "";
      const seals = model.commits ? ` · ${model.commits} ${model.commits === 1 ? "commit waits" : "commits wait"} for the seal` : "";
      entity(id, "operator", `${model.operator.label}${cards}${seals}`, {x: fx, y: fy, w: figure.w, h: figure.h}, {principals: [model.operator.key], level: levelOf("human-master"),
        avatar: disc("human-master", fx, fy), figure: model.operator.figure});
    }

    model.guests.forEach((one, at) => {
      const agent = one.figure === "agent";
      const name = agent ? poseOf(POSES.idle) : "human-guest";
      const [fx, fy] = standing(name, GUEST_X + 0.8 + (at % GUESTS_ROW) * 1.25, line.pierDeck + FLOOR - Math.floor(at / GUESTS_ROW) * ROW);
      const figure = add(name, fx, fy, one.id, one.id, undefined, agent ? {face: one.key} : {});
      add("rowboat", GUEST_X + (at % ROWBOATS) * ROWBOAT_STEP, line.boats - size("rowboat")[1] + Math.floor(at / ROWBOATS) * ROW, one.id, one.id);
      entity(one.id, "guest", one.label, {x: fx, y: fy, w: figure.w, h: figure.h}, {principals: [one.key], level: levelOf(name), figure: one.figure, ...(agent ? {} : {avatar: disc(name, fx, fy)})});
    });

    const width = Math.ceil(Math.max(railEnd, GUEST_X + guestPier.w, ...lots.map((lot) => lotX.get(lot.id).x + lot.w)) + EDGE);
    for (const [name, at, depth, haze, crest, state] of GROUND) {
      const [step, h] = size(name);
      const y = crest ? line[at] - index.get(name).surfaces[0] * h : line[at] - h;
      for (let x = 0, part = 0; x < width; x += step, part += 1) {
        add(name, x, y, state, null, `${at}.${part}`, {depth, ...(haze ? {haze} : {})});
      }
    }
    const scene = {model, piers, stations, entities, benches};
    const fresh = (one, list) => typeof one.id === "string" && !entities.some((other) => other.id === one.id) && list.filter((other) => other.id === one.id).length === 1;
    const adopt = (list) => list.map((one) => {
      const box = one.box || {};
      const made = {repo: "", principals: [], problem: false, actions: [OPEN], tag: TAGS[one.kind], level: 0, ...one};
      if (!fresh(one, list) || typeof one.kind !== "string" || typeof one.label !== "string" || ![box.x, box.y, box.w, box.h].every(finite) || !Array.isArray(made.principals) || !Array.isArray(made.actions)) {
        throw new Error(`harbour entity ${String(one.id)} needs a fresh id, a kind, a label, a box and principals and actions as lists`);
      }
      return made;
    });
    for (const extra of extras.filter((one) => one.entities)) {
      entities.push(...run("entities", extra, () => adopt(extra.entities(model, scene)), []));
    }
    const fits = binding(model, entities, index);
    bound(sprites, fits);
    for (const extra of extras.filter((one) => one.sprites)) {
      sprites.push(...run("sprites", extra, () => bound(extra.sprites(model, scene), fits), []));
    }
    const ordered = sprites.map((sprite, at) => [sprite, at]).sort(([a, i], [b, j]) => a.depth - b.depth || i - j).map(([sprite]) => sprite);
    return {world: {w: width, h: HEIGHT}, sprites: ordered, entities, piers, benches};
  }

  return {ASSIGN, TAGS, GROUND, CI_TONES, PENNANT, QUERY, GUARD, rows, slots, place};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourLayout;
}
