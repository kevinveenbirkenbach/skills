  const HARBOUR_VIEW = "/api/harbour";
  const HARBOUR_READ_MS = 15000;
  const HARBOUR_OPENS = {
    "station:lighthouse": ["radio", null], "station:harbour-office": ["match", null], "station:noticeboard": ["tasks", null],
    "station:forge": ["resources", "machine"], "station:warehouse": ["resources", "machine"], "station:signal-mast": ["resources", "machine"],
    "station:inspection-shed": ["tasks", "queue"], "queue:railway": ["tasks", "queue"], "station:customs-gate": ["leaks", null],
    "station:break-room": ["agents", null], "station:bunkhouse": ["agents", null], "station:guest-pier": ["agents", null],
  };
  const HARBOUR_JOBS = ["crate", "boom"];
  const HARBOUR_AIMS = {[Nav.HARBOUR_QUEUE]: {id: "queue:railway", level: 1}};
  const HARBOUR_MODEL = {id: "model"};
  const HARBOUR_LAYOUT = {id: "layout"};
  const HARBOUR_DRESS = {id: "dress"};
  const HARBOUR_EXTRAS = ["entities", "sprites"];
  const HARBOUR_FILTERS = [
    ["principal", "Spotlight one principal; the rest dims", "Everyone"],
    ["repo", "Only one repository's pier, crew and crates", "Every repository"],
    ["type", "Only one kind of thing", "Every kind"],
  ];
  const harbourView = {dom: null, cam: null, scene: null, sig: "", read: null, readAt: 0, reading: false, filters: {...HarbourFilters.EMPTY}, stored: {},
    store: null, frame: 0, flight: null, spots: new Map(), size: {w: 0, h: 0}, level: -1, aim: null};
  HarbourRegistry.onError((title, lines) => toast(title, lines, false));

  const harbourEntity = (id) => (harbourView.scene ? harbourView.scene.entities.find((entity) => entity.id === id) || null : null);
  const harbourJob = (entity) => entity.id.slice(entity.id.indexOf(":") + 1);
  const harbourContext = () => ({viewport: harbourView.size, world: harbourView.scene.world, levels: HARBOUR_SPRITES.levels});

  /**
   * @param {Object} entity a scene entity.
   * @param {Element} node its spot.
   * Opens what the entity stands for: a principal (an entity with the model's figure, agent or human) opens its card,
   * a crate or a boom its queue job, a station the page it stands for; a pier and every entity a registered
   * contributor added go to the "open" event {entity, node}, so a later phase gives them a pointer and keyboard action.
   */
  function harbourOpen(entity, node) {
    if (entity.figure) {
      openAgent(entity.principals[0], () => node);
    } else if (HARBOUR_JOBS.includes(entity.kind)) {
      openQueueJob(harbourJob(entity));
    } else if (Object.hasOwn(HARBOUR_OPENS, entity.id)) {
      go(...HARBOUR_OPENS[entity.id]);
    } else {
      HarbourRegistry.emit("open", {entity, node});
    }
  }

  const harbourDecorate = (entity) => (entity.figure === HarbourModel.FIGURES.human ? ringedFace(entity.principals[0], false, {px: AvatarBadge.CHIP}) : null);

  /**
   * @param {Object} next the camera wanted.
   * @param {boolean} fly glide there over HarbourCamera.FLIGHT_MS; under reduced motion it jumps.
   */
  function harbourMove(next, fly) {
    const view = harbourView;
    if (!view.scene || !view.size.w) {
      return;
    }
    const target = HarbourCamera.clamp(next, view.scene.world, view.size, HARBOUR_SPRITES.max);
    view.flight = fly && !calm.matches ? {from: view.cam, to: target, start: performance.now()} : null;
    if (!view.flight) {
      view.cam = target;
    }
    harbourPaint();
  }

  const harbourLive = (run) => (...args) => (harbourView.cam && harbourView.scene ? run(harbourView.cam, ...args) : undefined);
  const harbourOps = {
    pan: harbourLive((cam, dx, dy) => harbourMove({x: cam.x - dx / cam.scale, y: cam.y - dy / cam.scale, scale: cam.scale}, false)),
    zoom: harbourLive((cam, factor, x, y) => harbourMove(HarbourCamera.zoomAt(cam, factor, x, y, harbourView.size), false)),
    jump: harbourLive((cam, x, y, up) => harbourMove(HarbourCamera.jump(cam, x, y, harbourContext(), up), true)),
    fit: harbourLive(() => harbourMove(HarbourCamera.fit(harbourView.scene.world, harbourView.size), true)),
    step: (minutes) => harbourReplayStep(minutes),
    live: () => harbourReplayLive(),
  };

  /**
   * @param {Object} entity a scene entity.
   * Flies the camera onto it, at least as close as the level that draws its sprite, and marks it as the focus.
   */
  function harbourFly(entity) {
    const view = harbourView;
    if (!view.cam) {
      return;
    }
    const levels = HARBOUR_SPRITES.levels;
    const scale = Math.max(view.cam.scale, HarbourCamera.homeOf(levels, entity.level, HarbourCamera.fitScale(view.scene.world, view.size)));
    view.dom.screen.dataset.focus = entity.id;
    harbourMove(HarbourCamera.frame(entity.box, scale), true);
    HarbourRegistry.emit("focus", {entity});
  }

  /**
   * @param {Object} entity the entity whose spot took the focus.
   * Brings a spot the Tab walk reached into view: when its box lies outside the stage or its sprite is too fine for the
   * level of the camera the view comes to rest at, the end of a running flight included, the camera flies to it.
   */
  function harbourReach(entity) {
    const view = harbourView;
    const cam = view.flight ? view.flight.to : view.cam;
    const box = HarbourOverlay.spotBox(entity, cam, view.size);
    const outside = box.x < 0 || box.y < 0 || box.x + box.w > view.size.w || box.y + box.h > view.size.h;
    if (outside || entity.level > HarbourCamera.levelOf(HARBOUR_SPRITES.levels, cam.scale)) {
      harbourFly(entity);
    } else {
      view.dom.screen.dataset.focus = entity.id;
      HarbourRegistry.emit("focus", {entity});
    }
  }

  /**
   * @param {string} text what the operator typed into the search.
   * Flies to the entity HarbourFilters.search() finds and hands its spot the focus; a toast says when nothing matches.
   */
  function harbourFind(text) {
    const found = harbourView.scene ? HarbourFilters.search(harbourView.scene.entities, text) : null;
    if (!found) {
      toast("Not in the harbour", [String(text || "").trim() || "Type a name first."], false);
      return;
    }
    harbourFly(found);
    const node = harbourView.spots.get(found.id);
    if (node) {
      node.focus({preventScroll: true});
    }
  }

  function harbourFilter(key, value) {
    harbourView.filters = {...harbourView.filters, [key]: value};
    const toggle = harbourView.dom && harbourView.dom.problems;
    if (toggle) {
      toggle.setAttribute("aria-pressed", String(harbourView.filters.problems));
    }
    HarbourRegistry.emit("filter", {filters: harbourView.filters});
    harbourPaint();
  }

  function harbourOptions() {
    const view = harbourView;
    const found = HarbourFilters.options(view.scene.entities);
    const lists = {principal: found.principals, repo: found.repos.map((repo) => [repo, repo]), type: found.types};
    for (const [key, , none] of HARBOUR_FILTERS) {
      const select = view.dom.selects[key];
      const wanted = [["", none], ...lists[key]];
      const sig = JSON.stringify(wanted);
      if (select.dataset.sig !== sig) {
        select.dataset.sig = sig;
        select.replaceChildren(...wanted.map(([value, label]) => h("option", {value}, label)));
      }
      const kept = wanted.some(([value]) => value === view.filters[key]) ? view.filters[key] : "";
      select.value = kept;
      if (kept !== view.filters[key]) {
        view.filters = {...view.filters, [key]: kept};
      }
    }
  }

  function harbourTools() {
    const view = harbourView;
    const selects = Object.fromEntries(HARBOUR_FILTERS.map(([key, hint]) => [key, h("select", {class: "field small", ...named(hint), on: {change: (event) => harbourFilter(key, event.target.value)}})]));
    const problems = h("button", {type: "button", class: "btn small icon-only", "aria-pressed": "false", ...named("Problems only", "Problems only: light only what is stuck, held or halted"),
      on: {click: () => harbourFilter("problems", !view.filters.problems)}}, icon("bi-exclamation-triangle"));
    const search = h("input", {type: "search", class: "field small", placeholder: "Find …", "data-no-history": "a name to fly to", ...named("Find and fly to", "Find a station, worker, pier or crate; Enter flies there"),
      on: {keydown: (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          harbourFind(event.target.value);
        }
      }}});
    const level = h("span", {class: "pill harbour-level", "aria-live": "polite", "data-tip": "Zoom level"}, "Z0");
    const centre = () => [view.size.w / 2, view.size.h / 2];
    const stepOf = (factor) => () => harbourOps.zoom(factor, ...centre());
    const full = () => (document.fullscreenElement ? document.exitFullscreen() : view.dom.stage.requestFullscreen()).catch(() => null);
    const added = [];
    HarbourRegistry.emit("tools", {tools: added});
    Object.assign(view.dom, {selects, problems, search, level});
    return [...Object.values(selects), problems, search, iconBtn("bi-search", "Find", "btn small", () => harbourFind(search.value), "Find: fly to the first match"),
      iconBtn("bi-zoom-out", "Zoom out", "btn small", stepOf(1 / HarbourCamera.STEP), Shortcuts.hint("harbour-zoom-out", "Zoom out")), level,
      iconBtn("bi-zoom-in", "Zoom in", "btn small", stepOf(HarbourCamera.STEP), Shortcuts.hint("harbour-zoom-in", "Zoom in")),
      iconBtn("bi-aspect-ratio", "Show the whole bay", "btn small", harbourOps.fit, Shortcuts.hint("harbour-fit", "Show the whole bay")),
      iconBtn("bi-arrows-fullscreen", "Fullscreen", "btn small", full, "Fullscreen on or off"), ...added];
  }

  /**
   * @returns {boolean} whether the canvas, the stage size or the camera changed, which asks for a frame; a resize that
   * leaves all three as they were draws nothing.
   */
  function harbourResize() {
    const view = harbourView;
    const {stage, canvas} = view.dom;
    const dpr = window.devicePixelRatio || 1;
    const before = JSON.stringify([view.size, view.cam]);
    view.size = {w: stage.clientWidth, h: stage.clientHeight};
    const [width, height] = [Math.max(1, Math.round(view.size.w * dpr)), Math.max(1, Math.round(view.size.h * dpr))];
    const cleared = canvas.width !== width || canvas.height !== height;
    if (cleared) {
      Object.assign(canvas, {width, height});
    }
    if (view.scene && view.size.w) {
      view.cam = HarbourCamera.clamp(view.cam || HarbourCamera.fit(view.scene.world, view.size), view.scene.world, view.size, HARBOUR_SPRITES.max);
    }
    const aimed = view.aim && view.cam ? harbourEntity(view.aim.id) : null;
    if (aimed) {
      harbourFly({...aimed, level: Math.max(aimed.level, view.aim.level)});
      view.aim = null;
    }
    const changed = cleared || JSON.stringify([view.size, view.cam]) !== before;
    if (changed) {
      harbourPaint();
    }
    return changed;
  }

  function harbourVisible() {
    if (document.hidden) {
      HarbourRegistry.emit("close", {hidden: true});
    } else {
      harbourPaint();
    }
  }

  /**
   * @param {boolean} left whether the operator left the Harbour, told to the "close" event; false while the Harbour
   * only builds its screen again.
   */
  function harbourClose(left) {
    const view = harbourView;
    if (!view.dom) {
      return;
    }
    view.dom.observer.disconnect();
    view.dom.detach();
    window.cancelAnimationFrame(view.frame);
    document.removeEventListener("visibilitychange", harbourVisible);
    Object.assign(view, {dom: null, frame: 0, flight: null, spots: new Map(), sig: "", level: -1});
    if (left) {
      HarbourRegistry.emit("close", {hidden: false});
    }
  }

  const harbourStageTip = () => {
    const keys = (...ids) => ids.map((id) => Shortcuts.shown(id)).join(" ");
    return `Drag or ${keys("harbour-left", "harbour-right", "harbour-up", "harbour-down")} to move, wheel, pinch, ${keys("harbour-zoom-in")} and ${keys("harbour-zoom-out")} to zoom, `
      + `double-click for the next level, ${keys("harbour-fit")} for the bay; Tab walks every station, worker and crate`;
  };

  /**
   * @returns {HTMLElement} the Harbour (317): a canvas over the whole page with the yard as the hub state draws it, the
   * DOM overlay of one labelled, focusable spot per station, pier, worker, human, crate and boom above it, and the
   * filters, the search and the zoom in the page's tool bar. Coming from another screen it opens on the whole bay; the
   * #harbour/queue view (the third mode of Tasks › Queue, decision 21) flies to the crane queue; the #harbour/island
   * view is the three.js island of islandScreen() (346), the citadel's old home; the #harbour/galaxy view is the 3D
   * galaxy of galaxyScreen() (394, 395), which V toggles with this map, the object in focus kept on both sides.
   */
  function harbourScreen() {
    const entering = drawn.screen !== "harbour";
    const shown = Nav.route(window.location.hash).view;
    if (shown === HARBOUR_GALAXY) {
      harbourClose(true);
      islandClose();
      return galaxyScreen();
    }
    galaxyClose();
    if (shown === HARBOUR_ISLAND) {
      harbourClose(true);
      return islandScreen();
    }
    islandClose();
    harbourClose(false);
    if (entering) {
      harbourView.cam = null;
    }
    harbourView.aim = HARBOUR_AIMS[shown] || galaxyHandoff();
    const canvas = h("canvas", {class: "harbour-canvas", "aria-hidden": "true"});
    const layer = h("div", {class: "harbour-layer", role: "group", "aria-label": "Stations, piers, workers and crates"});
    const stage = h("div", {class: "harbour-stage", tabindex: "0", ...named("Harbour picture", harbourStageTip()), on: {keydown: galaxyFromBay}}, canvas, layer);
    const screen = h("section", {class: "harbour-screen", "aria-label": "Harbour", "data-focus": "", "data-panel": shown ? `harbour/${shown}` : null});
    harbourView.dom = {screen, stage, canvas, layer, ctx: canvas.getContext("2d")};
    harbourView.store = harbourView.store || HarbourAtlas.store();
    screen.append(...[PageBar.tools("harbour", boxHead("Harbour", "filters harbour-tools", ...harbourTools())), stage].filter(Boolean));
    layer.addEventListener("click", (event) => {
      const node = event.target.closest(".harbour-spot");
      const entity = node ? harbourEntity(node.dataset.entity) : null;
      if (entity) {
        harbourOpen(entity, node);
      }
    });
    layer.addEventListener("focusin", (event) => {
      const node = event.target.closest(".harbour-spot");
      const entity = node ? harbourEntity(node.dataset.entity) : null;
      if (entity && harbourView.cam) {
        harbourReach(entity);
      }
    });
    harbourView.dom.detach = HarbourInput.attach(stage, harbourOps);
    harbourView.dom.observer = new ResizeObserver(harbourResize);
    harbourView.dom.observer.observe(stage);
    document.addEventListener("visibilitychange", harbourVisible);
    window.setTimeout(drawHarbour, 0);
    return screen;
  }

  async function harbourRead() {
    const view = harbourView;
    view.reading = true;
    const result = await getJson(HARBOUR_VIEW);
    view.reading = false;
    view.readAt = Date.now();
    if (result.ok && result.data) {
      view.read = result.data;
      view.stored = HarbourSteer.stored(result.data);
      drawHarbour();
    }
  }

  /**
   * @param {Object} input {state, harbour} the scene is built from.
   * @returns {Object[]} every registered entities and sprites contributor for HarbourLayout.place(): its call handed
   * input as third argument, and sig its sig(input), which joins the scene signature.
   */
  function harbourExtras(input) {
    return HARBOUR_EXTRAS.flatMap((kind) => HarbourRegistry.entries(kind).map((entry) => ({id: entry.id, [kind]: (model, scene) => entry[kind](model, scene, input),
      sig: entry.sig ? HarbourRegistry.guard(kind, entry, () => entry.sig(input), null) : null})));
  }

  function drawHarbour() {
    if (galaxyView.dom) {
      galaxyDraw();
      return;
    }
    if (islandView.dom) {
      islandDraw();
      return;
    }
    const view = harbourView;
    if (!view.dom || !view.dom.stage.isConnected) {
      if (view.dom && ui.screen !== "harbour") {
        harbourClose(true);
      }
      return;
    }
    if (!view.reading && Date.now() - view.readAt > HARBOUR_READ_MS) {
      harbourRead();
    }
    if (!view.read) {
      return;
    }
    const input = {state, harbour: view.read};
    HarbourRegistry.emit("state", input);
    const model = HarbourRegistry.guard("scene", HARBOUR_MODEL, () => HarbourModel.build(input), null);
    const extras = harbourExtras(input);
    const sig = model ? JSON.stringify([model, view.stored, extras.map((extra) => [extra.id, extra.sig])]) : "";
    const scene = model && sig !== view.sig
      ? HarbourRegistry.guard("scene", HARBOUR_LAYOUT, () => HarbourLayout.place(model, HARBOUR_SPRITES, view.stored, extras, HarbourRegistry.guard), null) : null;
    if (scene) {
      view.sig = sig;
      view.scene = scene;
      harbourOptions();
      view.spots = HarbourOverlay.sync(view.dom.layer, view.scene.entities, vanish);
      HarbourRegistry.emit("scene", {scene: view.scene, state});
      harbourResize();
      harbourPaint();
    }
    HarbourRegistry.guard("overlay", HARBOUR_DRESS, harbourDress, null);
  }

  function harbourDress() {
    const view = harbourView;
    if (!view.scene) {
      return;
    }
    HarbourOverlay.dress(view.spots, view.scene.entities, harbourDecorate, vanish);
    view.dom.layer.querySelectorAll(":scope > .harbour-faces > .harbour-face:not([data-vanishing])").forEach((node) => {
      const entity = harbourEntity(node.dataset.entity);
      const fresh = entity ? harbourDecorate(entity) : null;
      if (fresh && (node.firstElementChild ? node.firstElementChild.outerHTML : "") !== fresh.outerHTML) {
        node.replaceChildren(fresh);
      }
    });
  }

  function harbourPaint() {
    if (!harbourView.frame && !document.hidden) {
      harbourView.frame = window.requestAnimationFrame(harbourFrame);
    }
  }

  function harbourFrame(now) {
    const view = harbourView;
    view.frame = 0;
    if (!view.dom || !view.scene || !view.cam || !view.size.w) {
      return;
    }
    if (!HarbourPace.due(HarbourPace.page, now, document.hidden)) {
      harbourPaint();
      return;
    }
    if (view.flight) {
      const t = (now - view.flight.start) / HarbourCamera.FLIGHT_MS;
      view.cam = HarbourCamera.mix(view.flight.from, view.flight.to, t);
      view.flight = t >= 1 ? null : view.flight;
    }
    const {cam, size, scene, dom} = view;
    const levels = HARBOUR_SPRITES.levels;
    const level = HarbourCamera.levelOf(levels, cam.scale);
    const lit = HarbourFilters.lit(scene.entities, view.filters);
    const rect = HarbourCamera.view(cam, size);
    view.store.want(HarbourAtlas.tiles(scene.sprites, rect, level, HARBOUR_SPRITES), harbourPaint);
    const css = getComputedStyle(document.documentElement);
    const colors = {bg: css.getPropertyValue("--bg").trim(), bad: css.getPropertyValue("--bad").trim()};
    const result = HarbourRender.draw({ctx: dom.ctx, cam, viewport: size, dpr: dom.canvas.width / size.w, level, table: HARBOUR_SPRITES, sprites: scene.sprites, image: view.store.image, lit, colors, now: Date.now()});
    const frame = {cam, viewport: size, level, lit, scene};
    HarbourOverlay.place(view.spots, scene.entities, frame);
    HarbourRegistry.entries("overlay").forEach((entry) => HarbourRegistry.guard("overlay", entry, () => entry.update(dom.layer, frame), null));
    if (level !== view.level) {
      view.level = level;
      dom.level.textContent = levels[level].id;
      FullText.tip(dom.level, `Zoom level: ${levels[level].label}`);
      HarbourRegistry.emit("camera", {cam, level});
    }
    HarbourPace.took(HarbourPace.page, now, performance.now());
    if (view.flight || result.moving) {
      harbourPaint();
    }
  }

  /**
   * @param {Element} layer the overlay layer.
   * @param {Object} frame the overlay frame {cam, viewport, level, lit, scene}.
   * Puts every human's avatar, ringedFace() with the rings and the belt of 310 and 311, on the face disc of its figure
   * while the level draws the figure; harbourDress() swaps one whose markup changed.
   */
  function harbourFaces(layer, frame) {
    const box = layer.querySelector(":scope > .harbour-faces") || layer.insertBefore(h("div", {class: "harbour-faces", "aria-hidden": "true"}), layer.firstChild);
    box.inert = true;
    const kept = new Map([...box.children].filter((node) => !node.dataset.vanishing).map((node) => [node.dataset.entity, node]));
    for (const entity of frame.scene.entities.filter((one) => one.avatar)) {
      const node = kept.get(entity.id) || box.appendChild(h("span", {class: "harbour-face", "data-entity": entity.id}, harbourDecorate(entity)));
      kept.delete(entity.id);
      const [x, y] = HarbourCamera.toScreen(frame.cam, frame.viewport, entity.avatar.x, entity.avatar.y);
      const size = 2 * entity.avatar.r * frame.cam.scale;
      const hidden = entity.level > frame.level;
      if (node.hidden !== hidden) {
        node.hidden = hidden;
      }
      node.style.transform = `translate(${(x - size / 2).toFixed(1)}px, ${(y - size / 2).toFixed(1)}px)`;
      node.style.width = `${size.toFixed(1)}px`;
      node.style.height = node.style.width;
      node.style.opacity = !frame.lit || frame.lit.has(entity.id) ? "" : String(HarbourRender.DIM);
    }
    kept.forEach((node) => vanish(node));
  }

  HarbourRegistry.register("overlay", {id: "faces", update: harbourFaces});
