  const HARBOUR_GALAXY = "galaxy";
  const GALAXY_QUALITY = "kvb-orchestrator.galaxy-quality";
  const GALAXY_TICK_MS = 1000;
  const GALAXY_PROBE_MS = 2000;
  const GALAXY_SHOW_MS = 1000;
  const GALAXY_SURFACE_BOUNDS = {radius: 200, reach: HarbourGalaxySurface.PLATE.radius};
  const GALAXY_SPOT_RADIUS = {ship: 1, surface: 3};
  const GALAXY_TIER_NAMES = {auto: "Auto", low: "Low", medium: "Medium", high: "High", ultra: "Ultra"};
  const galaxyView = {dom: null, scene: null, three: null, world: HarbourGalaxyWorld.build(null), feed: null, towns: new Map(), townsBefore: new Map(), cam: null, above: null,
    flight: null, surface: null, level: "z0", sun: null, focus: null, pending: null, handoff: null, schedule: HarbourGalaxyReads.create(HARBOUR_READ_MS), timer: 0, frame: 0,
    last: 0, drawnAt: 0, drew: false, shownAt: 0, still: 0, changed: true, pointer: null, drag: null, times: [], watcher: HarbourGalaxyTiers.watcher(),
    detected: null, tier: null, probe: null, leftAt: null, frames: 0, anyway: false, missing: false, spots: new Map(), order: null, steps: null, built: false};

  const galaxyOn = () => Boolean(galaxyView.dom && galaxyView.dom.stage.isConnected);
  const galaxyCss = (name) => window.getComputedStyle(document.documentElement).getPropertyValue(name);
  const galaxyKeys = () => HarbourGalaxyKeys.effective(Shortcuts.all());
  const galaxySize = () => ({w: galaxyView.dom.stage.clientWidth, h: galaxyView.dom.stage.clientHeight});
  const galaxyLimits = () => (galaxyView.surface ? HarbourGalaxyCamera.LIMITS.surface : HarbourGalaxyCamera.LIMITS.galaxy);
  const galaxyBounds = () => (galaxyView.surface ? GALAXY_SURFACE_BOUNDS : galaxyView.world.bounds);
  const galaxyHeat = () => (galaxyView.feed && galaxyView.feed.hud && galaxyView.feed.hud.heat) || null;
  const galaxyEffective = () => HarbourGalaxyTiers.effective(galaxyView.tier || HarbourGalaxyTiers.ORDER[0], galaxyHeat());
  const galaxyTierSpec = () => HarbourGalaxyTiers.TIERS[galaxyEffective().tier];

  /**
   * @returns {string} the quality the operator chose in this browser: Auto or a tier of HarbourGalaxyTiers.ORDER;
   * Auto until a tier was chosen (408 decision 4).
   */
  function galaxyChoice() {
    const kept = stored(GALAXY_QUALITY, HarbourGalaxyTiers.AUTO);
    return HarbourGalaxyTiers.ORDER.includes(kept) ? kept : HarbourGalaxyTiers.AUTO;
  }

  /**
   * @param {Object} THREE the three.js module.
   * @returns {Object} {load, release} over the loader of 407: load(name) a Promise of the model of that name, or of
   * null while the loader is not in or the model failed, which the registry reports; release(name) hands one load of
   * it back.
   */
  const galaxyModels = (THREE) => ({
    load: (name) => (typeof HarbourGalaxyLoader === "object"
      ? Promise.resolve().then(() => HarbourGalaxyLoader.load(THREE, name)).catch((error) => {
        HarbourRegistry.tell("model", name, error);
        return null;
      })
      : Promise.resolve(null)),
    release: (name) => {
      if (typeof HarbourGalaxyLoader === "object") {
        HarbourGalaxyLoader.release(name);
      }
    },
  });

  function galaxyTip() {
    const keys = Object.fromEntries(galaxyKeys().map((item) => [item.id, item.keys.map(Shortcuts.shownKey).join(" ")]));
    return `${keys["galaxy-forward"]} ${keys["galaxy-left"]} ${keys["galaxy-back"]} ${keys["galaxy-right"]} pan, ${keys["galaxy-rotate-left"]} and ${keys["galaxy-rotate-right"]} rotate, `
      + `the wheel, ${keys["galaxy-zoom-in"]} and ${keys["galaxy-zoom-out"]} zoom, a double-click flies one level in and with Shift one out, ${keys["galaxy-home"]} fly to the citadel, `
      + `${keys["galaxy-toggle"]} opens the map; Tab walks every spot, the context menu key opens its menu`;
  }

  function galaxyQualityBar() {
    const choice = galaxyChoice();
    const pick = h("select", {class: "galaxy-quality", "aria-label": "Galaxy quality", on: {change: (event) => galaxyChoose(event.target.value)}},
      ...[HarbourGalaxyTiers.AUTO, ...HarbourGalaxyTiers.ORDER].map((tier) => h("option", {value: tier, selected: tier === choice}, GALAXY_TIER_NAMES[tier])));
    const chip = h("span", {class: "galaxy-renderer muted", "data-renderer": ""});
    const time = h("span", {class: "galaxy-frame-time muted", "data-frame-ms": ""});
    return {bar: h("span", {class: "galaxy-quality-bar", role: "group", "aria-label": "Galaxy quality"}, icon("bi-sliders"), pick, chip, time), pick, chip, time};
  }

  /**
   * @returns {HTMLElement} the Harbour galaxy (394, 395): a three.js paper-cut galaxy over the whole page with the
   * citadel at its core, one labelled, focusable spot per sun, planet, moon, station and ship of the shown level, the
   * quality menu in the top bar and the citadel and map in the tool bar. The screen carries data-level (z0 to z3),
   * data-sun, data-planet, data-building, data-quality and data-ready.
   */
  function galaxyScreen() {
    const kept = galaxyView.dom;
    if (kept && kept.stage.isConnected) {
      PageBar.hidden("harbour", kept.quality.bar);
      PageBar.tools("harbour", kept.tools);
      galaxyView.changed = true;
      galaxyPaint();
      return kept.screen;
    }
    galaxyClose();
    const canvas = h("canvas", {class: "galaxy-canvas", "aria-hidden": "true"});
    const layer = h("div", {class: "galaxy-layer", role: "group", "aria-label": "Suns, planets, moons, stations and ships"});
    const stage = h("div", {class: "harbour-stage galaxy-stage", tabindex: "0", ...named("Harbour galaxy", galaxyTip())}, canvas, layer);
    const screen = h("section", {class: "harbour-screen harbour-galaxy", "aria-label": "Harbour galaxy", "data-panel": `harbour/${HARBOUR_GALAXY}`, "data-level": "z0",
      "data-sun": "", "data-planet": "", "data-quality": "", "data-choice": galaxyChoice(), "data-ready": "false", "data-frames": "0"});
    const quality = galaxyQualityBar();
    const home = iconBtn("bi-house-door", "Citadel", "btn small", () => galaxyHome(), "Fly to the citadel at the galaxy core (Home or H)");
    const map = h("a", {class: "btn small", href: Nav.hashOf("harbour", "bay"), ...named("Map", "The pseudo-3D harbour map, the object in focus kept (V)"), on: {click: galaxyHandOver}},
      icon("bi-map"), " Map");
    const tools = boxHead("Harbour galaxy", "filters harbour-tools", home, map);
    screen.append(...[PageBar.hidden("harbour", quality.bar), PageBar.tools("harbour", tools), stage].filter(Boolean));
    galaxyView.dom = {screen, stage, canvas, layer, quality, tools, observer: new ResizeObserver(galaxyResize)};
    galaxyView.dom.observer.observe(stage);
    galaxyAttach(stage, layer);
    galaxyView.steps = HarbourGalaxySteps.attach(stage, Date.now, () => calm.matches, vanish);
    document.addEventListener("visibilitychange", galaxyVisible);
    galaxyView.timer = window.setInterval(galaxyTick, GALAXY_TICK_MS);
    galaxyStart();
    return screen;
  }

  /**
   * @param {string} reason why the galaxy does not draw here.
   * Opens the pseudo-3D map instead and says why in one notice (395 decision 8).
   */
  function galaxyFallback(reason) {
    if (galaxyView.dom) {
      galaxyView.dom.screen.dataset.ready = "failed";
    }
    galaxyClose();
    toast("The 3D galaxy opens the map instead", [reason], false);
    go("harbour", "bay");
  }

  /**
   * @param {Object|null} THREE the three.js module, null when it did not load.
   * @returns {string} why the Harbour opens the map before WebGL starts (395 decision 8): reduced motion unless V asked
   * for the galaxy, or a missing three.js; "" when the galaxy starts.
   */
  function galaxyRefusal(THREE) {
    if (calm.matches && galaxyView.pending === null) {
      return "Reduced motion is on: V opens the galaxy on request, with jumps for flights and no idle animation.";
    }
    return THREE ? "" : "three.js did not load.";
  }

  async function galaxyStart() {
    const view = galaxyView;
    const steps = view.steps;
    steps.start("three");
    view.three = view.three || import(ISLAND_THREE).catch(() => null);
    const THREE = await view.three;
    if (!galaxyOn() || view.scene || view.steps !== steps) {
      return;
    }
    const refused = galaxyRefusal(THREE);
    if (refused) {
      steps.fail("three", refused);
      galaxyFallback(refused);
      return;
    }
    steps.finish("three");
    steps.start("renderer");
    try {
      view.scene = HarbourGalaxyScene.create(THREE, view.dom.canvas, galaxyCss, galaxyModels(THREE));
    } catch (error) {
      steps.fail("renderer", error);
      galaxyFallback(`WebGL did not start (${error && error.message ? error.message : error})`);
      return;
    }
    steps.finish("renderer");
    view.detected = HarbourGalaxyTiers.detect(view.scene.name);
    const auto = galaxyChoice() === HarbourGalaxyTiers.AUTO;
    if (view.detected === HarbourGalaxyTiers.MAP && auto && !view.anyway) {
      view.anyway = true;
      galaxyFallback(`Only the software renderer ${view.scene.name} draws here. Open the galaxy again to draw it at Low anyway, or choose a tier in its quality menu.`);
      return;
    }
    view.tier = HarbourGalaxyTiers.resolve(galaxyChoice(), view.detected);
    view.probe = auto && view.detected !== HarbourGalaxyTiers.MAP ? {start: null, frames: []} : null;
    view.cam = view.cam || HarbourGalaxyCamera.home(null);
    if (view.feed) {
      steps.start("data");
      steps.note("data", "feed kept from the last visit", 0);
      steps.finish("data");
      view.built = await steps.build(view.scene, view.world, galaxyTierSpec());
      if (!galaxyOn() || view.steps !== steps) {
        return;
      }
    }
    galaxyApply();
    view.dom.screen.dataset.ready = "true";
    galaxyQualityShow();
    if (view.feed) {
      galaxyHanded();
    }
    galaxyTick();
    galaxyPaint();
  }

  function galaxyApply() {
    const view = galaxyView;
    if (!view.scene || !view.dom) {
      return;
    }
    const effective = galaxyEffective();
    Object.assign(view.dom.screen.dataset, {quality: effective.tier, heat: String(effective.heat)});
    galaxyResize();
    view.scene.sync(view.world, HarbourGalaxyTiers.TIERS[effective.tier]);
    view.changed = true;
  }

  function galaxyResize() {
    const view = galaxyView;
    if (view.scene && view.dom) {
      view.scene.resize(view.dom.stage.clientWidth, view.dom.stage.clientHeight, window.devicePixelRatio, galaxyTierSpec());
      view.changed = true;
      galaxyPaint();
    }
  }

  /**
   * @param {string} value Auto or a tier, as the quality menu offers them.
   * Keeps the choice in this browser and draws with it: a tier at once, Auto the detected tier (408 decision 4).
   */
  function galaxyChoose(value) {
    const view = galaxyView;
    keep(GALAXY_QUALITY, value);
    view.dom.screen.dataset.choice = galaxyChoice();
    Object.assign(view, {probe: null, watcher: HarbourGalaxyTiers.watcher(), tier: HarbourGalaxyTiers.resolve(galaxyChoice(), view.detected)});
    galaxyApply();
  }

  function galaxyQualityShow() {
    const view = galaxyView;
    const median = HarbourGalaxyTiers.median(view.times);
    const {chip, time} = view.dom.quality;
    chip.textContent = view.scene && view.scene.name ? view.scene.name : "renderer unnamed";
    chip.dataset.renderer = chip.textContent;
    time.textContent = median ? `${median.toFixed(1)} ms a frame` : "no frame yet";
    time.dataset.frameMs = median.toFixed(1);
  }

  /**
   * @param {string} tier the tier to draw with now.
   * @param {boolean} notice whether to say so: a step-down while drawing does, the probe's start tier does not.
   */
  function galaxyStep(tier, notice) {
    const view = galaxyView;
    if (tier === view.tier) {
      return;
    }
    view.tier = tier;
    galaxyApply();
    if (notice) {
      toast("Galaxy quality stepped down", [`Frames took a quarter longer than the budget for five seconds; the galaxy now draws at ${GALAXY_TIER_NAMES[tier]}.`], false);
    }
  }

  /**
   * @param {number} now the frame time.
   * @param {number} spent milliseconds since the frame before, both drawn.
   * Keeps the frame times for the quality menu and, on Auto without heat, runs the start probe and the step-down
   * watcher of 408 decisions 5 and 6.
   */
  function galaxyMeasure(now, spent) {
    const view = galaxyView;
    view.times = [...view.times.slice(-59), spent];
    if (now - view.shownAt >= GALAXY_SHOW_MS) {
      view.shownAt = now;
      galaxyQualityShow();
    }
    if (galaxyChoice() !== HarbourGalaxyTiers.AUTO || galaxyEffective().heat) {
      return;
    }
    if (view.probe) {
      view.probe.start = view.probe.start === null ? now : view.probe.start;
      view.probe.frames.push(spent);
      if (now - view.probe.start >= GALAXY_PROBE_MS) {
        const start = HarbourGalaxyTiers.probe(view.tier, view.probe.frames);
        view.probe = null;
        galaxyStep(start, false);
      }
      return;
    }
    const next = HarbourGalaxyTiers.watch(view.watcher, view.tier, now, spent);
    if (next.notice) {
      galaxyStep(next.tier, true);
    }
  }

  async function galaxyTick() {
    const view = galaxyView;
    if (!galaxyOn()) {
      galaxyClose();
      return;
    }
    const now = Date.now();
    if (view.scene && view.leftAt !== null && HarbourGalaxyTiers.releaseDue(view.leftAt, now)) {
      view.scene.release();
      view.leftAt = null;
    }
    if (!view.scene || !HarbourGalaxyReads.due(view.schedule, now, document.hidden)) {
      return;
    }
    HarbourGalaxyReads.begin(view.schedule, now);
    const requests = HarbourGalaxyReads.plan(view.level, view.surface ? view.surface.id : null);
    const steps = view.steps;
    steps.start("data");
    const answers = await Promise.all(requests.map((request) => steps.read(getJson, request)));
    HarbourGalaxyReads.end(view.schedule);
    for (const [index, request] of requests.entries()) {
      await galaxyTake(request, answers[index]);
    }
  }

  /**
   * @param {Object} request a request of HarbourGalaxyReads.plan() or surface().
   * @param {Object} answer getJson()'s answer.
   * Takes a read in: the feed rebuilds the world, a surface the town stood on; a failed read leaves the last one
   * drawn and says once why.
   */
  async function galaxyTake(request, answer) {
    const view = galaxyView;
    if (!galaxyOn() || !view.scene) {
      return;
    }
    if (!answer.ok || !answer.data) {
      view.steps?.fail("data", answer.status ? `${request.url} answered ${answer.status}` : `${request.url} got no answer`);
      view.dom.screen.dataset[request.kind === "galaxy" ? "feed" : "surfaceRead"] = String(answer.status);
      if (!view.missing) {
        view.missing = true;
        toast(request.kind === "galaxy" ? "The galaxy feed did not answer" : "The surface did not answer", fail(answer), false);
      }
      return;
    }
    if (request.kind === "galaxy") {
      const before = galaxyEffective().tier;
      view.feed = answer.data;
      view.world = HarbourGalaxyWorld.build(answer.data);
      view.dom.screen.dataset.feed = "200";
      view.steps?.finish("data");
      if (!view.built && view.steps) {
        view.built = await view.steps.build(view.scene, view.world, galaxyTierSpec());
      }
      if (!galaxyOn() || !view.scene) {
        return;
      }
      if (galaxyEffective().tier === before) {
        view.scene.sync(view.world, galaxyTierSpec());
      } else {
        galaxyApply();
      }
      galaxyCitadelSigns();
      galaxyHanded();
    } else if (view.surface && request.url === HarbourGalaxyReads.surface(view.surface.id).url) {
      view.townsBefore.set(view.surface.id, view.towns.get(view.surface.id) || null);
      view.towns.set(view.surface.id, answer.data);
      galaxyTown();
    }
    view.changed = true;
    galaxyPaint();
  }

  function galaxyLevel() {
    const view = galaxyView;
    const inside = view.surface ? view.surface.inside || "" : "";
    const next = view.surface ? {level: inside ? "z3" : "z2", sun: view.sun}
      : HarbourGalaxyCamera.levelOf(view.cam, (point, reach) => HarbourGalaxyWorld.nearest(view.world, point, "sun", reach), HarbourGalaxyOrrery.extent());
    if (next.level !== view.level || next.sun !== view.sun) {
      Object.assign(view, next);
      Object.assign(view.dom.screen.dataset, {level: next.level, sun: next.sun || ""});
    }
    if (view.dom.screen.dataset.building !== inside) {
      view.dom.screen.dataset.building = inside;
    }
  }

  /**
   * @returns {Object[]} the spots of the shown level {id, kind, name, pos, radius}: the bodies of HarbourGalaxyWorld.spots()
   * in the galaxy, the buildings and sites of the town on a surface.
   */
  function galaxySpotList() {
    const view = galaxyView;
    if (view.surface) {
      return view.scene.spots().map((one) => ({...one, radius: GALAXY_SPOT_RADIUS.surface}));
    }
    return HarbourGalaxyWorld.spots(view.world, {level: view.level, sun: view.sun}).map((body) => ({id: body.id, kind: body.kind, name: body.name, pos: body.pos,
      radius: body.kind === "ship" ? GALAXY_SPOT_RADIUS.ship : body.radius}));
  }

  /**
   * @param {HTMLElement} node a spot or a slip.
   * @param {number[]} pos [x, y, z] of its object.
   * @param {number} radius the object's radius.
   * @param {Object} size the stage {w, h}.
   * @returns {Object} the object's place on the stage {x, y, px, shown}, the node moved over it.
   */
  function galaxyPin(node, pos, radius, size) {
    const centre = HarbourGalaxyCamera.project(galaxyView.cam, pos, size);
    const rim = HarbourGalaxyCamera.project(galaxyView.cam, [pos[0], pos[1] + radius, pos[2]], size);
    const px = Math.max(18, Math.min(160, 2 * Math.hypot(rim.x - centre.x, rim.y - centre.y)));
    const shown = centre.ahead && centre.x > -px && centre.y > -px && centre.x < size.w + px && centre.y < size.h + px;
    node.hidden = !shown;
    node.style.width = `${px.toFixed(1)}px`;
    node.style.height = node.style.width;
    node.style.transform = `translate(${(centre.x - px / 2).toFixed(1)}px, ${(centre.y - px / 2).toFixed(1)}px)`;
    return {x: centre.x, y: centre.y, px, shown};
  }

  function galaxySpots() {
    const view = galaxyView;
    const size = galaxySize();
    const list = galaxySpotList();
    const wanted = new Set(list.map((one) => one.id));
    [...view.spots.keys()].filter((id) => !wanted.has(id)).forEach((id) => {
      vanish(view.spots.get(id));
      view.spots.delete(id);
    });
    for (const one of list) {
      if (!view.spots.has(one.id)) {
        view.spots.set(one.id, view.dom.layer.appendChild(h("button", {type: "button", class: "galaxy-spot", "data-id": one.id, "data-kind": one.kind,
          "aria-keyshortcuts": "Shift+F10"})));
      }
      const node = view.spots.get(one.id);
      if (node.getAttribute("aria-label") !== one.name) {
        node.setAttribute("aria-label", one.name);
        node.dataset.tip = one.name;
      }
      node.dataset.focused = String(view.focus === one.id);
      galaxyPin(node, one.pos, one.radius, size);
    }
  }

  function galaxyPaint() {
    if (!galaxyView.frame && !document.hidden && galaxyView.scene) {
      galaxyView.frame = window.requestAnimationFrame(galaxyFrame);
    }
  }

  function galaxyVisible() {
    Object.assign(galaxyView, {drew: false, last: 0, changed: true});
    if (!document.hidden) {
      galaxyPaint();
      galaxyTick();
    }
  }

  /**
   * @param {number} now the frame time of requestAnimationFrame.
   * Moves the camera along a flight or an edge pan, draws a frame when the tier asks for one (408 decisions 9 and
   * 10) and places the spots and the open order over their objects; an idle, unchanged scene asks for no next frame.
   */
  function galaxyFrame(now) {
    const view = galaxyView;
    view.frame = 0;
    if (!galaxyOn() || !view.scene || document.hidden) {
      return;
    }
    const step = view.last ? Math.min(100, now - view.last) : 0;
    view.last = now;
    const moving = galaxyAdvance(now, step) || Boolean(view.probe);
    const effective = galaxyEffective();
    const wanted = HarbourGalaxyTiers.draws(now, view.still, view.changed, moving);
    if (wanted && now - view.drawnAt >= effective.interval) {
      const spent = view.drew ? now - view.drawnAt : null;
      view.scene.frame({cam: view.cam, now, calm: calm.matches});
      Object.assign(view, {drawnAt: now, drew: true, changed: false, frames: view.frames + 1});
      view.dom.screen.dataset.frames = String(view.frames);
      view.steps.finish("frame");
      galaxyLevel();
      galaxySpots();
      galaxyOrderPlace();
      if (spent !== null && !effective.heat) {
        galaxyMeasure(now, spent);
      }
    } else {
      view.drew = false;
    }
    if (wanted) {
      galaxyPaint();
    }
  }

  function galaxyDraw() {
    if (!galaxyOn()) {
      galaxyClose();
    } else {
      galaxyCitadelSigns();
    }
  }

  function galaxyClose() {
    const view = galaxyView;
    if (!view.dom) {
      return;
    }
    view.dom.observer.disconnect();
    window.cancelAnimationFrame(view.frame);
    window.clearInterval(view.timer);
    document.removeEventListener("visibilitychange", galaxyVisible);
    galaxyOrderClose();
    view.steps.dispose();
    if (view.scene) {
      view.scene.dispose();
    }
    Object.assign(view, {dom: null, scene: null, steps: null, built: false, frame: 0, timer: 0, flight: null, cam: view.surface ? view.above : view.cam, surface: null, leftAt: null, spots: new Map(),
      towns: new Map(), townsBefore: new Map(), drew: false, last: 0, pointer: null, drag: null, probe: null, level: "z0", sun: null, changed: true});
  }
