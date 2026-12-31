  const HARBOUR_ISLAND = "island";
  const ISLAND_THREE = "/vendor/three.module.js";
  const islandView = {dom: null, diorama: null, three: null, camera: HarbourIsland.CAMERAS[0].id, zoom: 1, frame: 0, pace: HarbourPace.create(), detail: HarbourPace.TOP, failed: false, faces: new Map(), spots: new Map()};

  const islandOn = () => Boolean(islandView.dom && islandView.dom.stage.isConnected);

  /**
   * @param {string} id a camera id of HarbourIsland.CAMERAS.
   */
  function islandCamera(id) {
    islandView.camera = id;
    if (islandView.dom) {
      islandView.dom.cams.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.camera === id)));
      islandView.dom.screen.dataset.camera = id;
    }
    islandPaint();
  }

  /**
   * @param {number} factor multiplies the zoom, clamped to HarbourIsland.ZOOM.
   */
  function islandZoom(factor) {
    islandView.zoom = HarbourIsland.clampZoom(islandView.zoom * factor);
    if (islandView.dom) {
      islandView.dom.screen.dataset.zoom = islandView.zoom.toFixed(3);
    }
    islandPaint();
  }

  function islandBar() {
    const cams = HarbourIsland.CAMERAS.map((spec) => h("button", {type: "button", class: "btn small", "data-camera": spec.id, "aria-pressed": "false",
      ...named(`Camera ${spec.key}: ${spec.label}`, `${spec.label} (key ${spec.key})`), on: {click: () => islandCamera(spec.id)}}, spec.key));
    const full = () => (document.fullscreenElement ? document.exitFullscreen() : islandView.dom.stage.requestFullscreen()).catch(() => null);
    const bar = h("span", {class: "island-cams", role: "group", "aria-label": "Island camera"}, ...cams,
      iconBtn("bi-zoom-out", "Zoom out", "btn small", () => islandZoom(1 / HarbourIsland.ZOOM.step), "Zoom out (-)"),
      iconBtn("bi-zoom-in", "Zoom in", "btn small", () => islandZoom(HarbourIsland.ZOOM.step), "Zoom in (+)"),
      iconBtn("bi-arrows-fullscreen", "Fullscreen", "btn small", full, "Fullscreen on or off"));
    return {bar, cams};
  }

  /**
   * @param {KeyboardEvent} event a key pressed on the island stage: 1, 2 and 3 pick the cameras, + and - zoom.
   */
  function islandKey(event) {
    const spec = HarbourIsland.CAMERAS.find((one) => one.key === event.key);
    const zoom = {"+": HarbourIsland.ZOOM.step, "=": HarbourIsland.ZOOM.step, "-": 1 / HarbourIsland.ZOOM.step}[event.key];
    if (event.ctrlKey || event.metaKey || event.altKey || (!spec && !zoom)) {
      return;
    }
    event.preventDefault();
    if (spec) {
      islandCamera(spec.id);
    } else {
      islandZoom(zoom);
    }
  }

  /**
   * @returns {HTMLElement} the Harbour island (346): a three.js paper-cut island floating in the sky, its sea fading
   * into the stars, a conveyor of repository crates round it, one ship per running process kind, and the principals as
   * pose sprites; full-bleed between the bars, the cameras and zoom in the top bar, a way back to the map in the dock.
   */
  function islandScreen() {
    islandClose();
    const canvas = h("canvas", {class: "island-canvas", "aria-hidden": "true"});
    const layer = h("div", {class: "island-layer", role: "group", "aria-label": "Principals on the island"});
    const stage = h("div", {class: "harbour-stage", tabindex: "0", ...named("Harbour island", "Keys 1, 2 and 3 pick the camera, + and - zoom; Tab walks every principal"),
      on: {keydown: islandKey}}, canvas, layer);
    const screen = h("section", {class: "harbour-screen harbour-island", "aria-label": "Harbour island", "data-panel": `harbour/${HARBOUR_ISLAND}`, "data-camera": islandView.camera,
      "data-zoom": islandView.zoom.toFixed(3), "data-ready": "false", "data-detail": String(HarbourPace.TOP)});
    const {bar, cams} = islandBar();
    const back = h("a", {class: "btn small", href: Nav.hashOf("harbour", "bay"), ...named("Map", "The flat harbour map")}, icon("bi-map"), " Map");
    screen.append(...[PageBar.hidden("harbour", bar), PageBar.tools("harbour", boxHead("Harbour island", "filters harbour-tools", back)), stage].filter(Boolean));
    islandView.dom = {screen, stage, canvas, layer, cams, observer: new ResizeObserver(islandResize)};
    islandView.dom.observer.observe(stage);
    islandCamera(islandView.camera);
    document.addEventListener("visibilitychange", islandPaint);
    systemCalm.addEventListener("change", islandPaint);
    HarbourPace.reset(islandView.pace);
    islandView.detail = HarbourPace.TOP;
    islandStart();
    return screen;
  }

  async function islandStart() {
    islandView.three = islandView.three || import(ISLAND_THREE).catch(() => null);
    const THREE = await islandView.three;
    const dom = islandView.dom;
    if (!dom || !islandOn() || islandView.diorama) {
      return;
    }
    try {
      islandView.diorama = HarbourDiorama.create(THREE, dom.canvas, HARBOUR_POSES, islandPaint);
    } catch {
      islandView.failed = true;
      dom.stage.append(h("p", {class: "island-note muted"}, "The 3D island needs WebGL; the map shows the same harbour."));
      dom.screen.dataset.ready = "failed";
      return;
    }
    islandResize();
    drawHarbour();
    dom.screen.dataset.ready = "true";
    islandPaint();
  }

  function islandFit() {
    const {stage} = islandView.dom;
    islandView.diorama.resize(stage.clientWidth, stage.clientHeight, (window.devicePixelRatio || 1) / (islandView.detail < HarbourPace.TOP ? 2 : 1));
  }

  function islandResize() {
    if (islandView.dom && islandView.diorama) {
      islandFit();
      islandPaint();
    }
  }

  /**
   * @param {number} now the animation frame's time, milliseconds; a level that changed takes hold before the frame draws.
   * @returns {boolean} whether the island stands still: under reduced motion and at the lowest detail level.
   */
  function islandStill(now) {
    const detail = HarbourPace.detail(islandView.pace, now);
    if (islandView.detail !== detail) {
      islandView.detail = detail;
      islandView.dom.screen.dataset.detail = String(detail);
      islandFit();
    }
    return calm.matches || detail === 0;
  }

  function islandDraw() {
    if (!islandOn()) {
      islandClose();
      return;
    }
    if (!harbourView.reading && Date.now() - harbourView.readAt > HARBOUR_READ_MS) {
      harbourRead();
    }
    if (!islandView.diorama) {
      return;
    }
    const cpu = (harbourView.read && harbourView.read.cpu) || {};
    HarbourPace.throttle(islandView.pace, cpu.cpu ?? null, cpu.upper ?? null);
    const model = HarbourModel.build({state, harbour: harbourView.read || {}});
    const actors = HarbourFigure.actorsOf(model, state);
    islandView.diorama.sync({actors, repos: model.repos, running: model.queue.running});
    islandSpots(actors);
    islandPaint();
  }

  /**
   * @param {Object[]} actors HarbourFigure.actorsOf().
   */
  function islandSpots(actors) {
    const {layer} = islandView.dom;
    const wanted = new Set(actors.map((actor) => actor.id));
    actors.forEach((actor) => {
      if (!islandView.spots.has(actor.id)) {
        const spot = h("button", {type: "button", class: "island-spot", "data-entity": actor.id, "aria-label": actor.label, "data-tip": actor.label});
        spot.addEventListener("click", () => openAgent(actor.key, () => spot));
        islandView.spots.set(actor.id, layer.appendChild(spot));
        const disc = h("span", {class: "island-face", "data-entity": actor.id, "aria-hidden": "true"}, face(actor.key, false));
        disc.hidden = true;
        islandView.faces.set(actor.id, layer.insertBefore(disc, layer.firstChild));
      }
    });
    [islandView.spots, islandView.faces].forEach((map) => [...map.keys()].filter((id) => !wanted.has(id)).forEach((id) => {
      vanish(map.get(id));
      map.delete(id);
    }));
  }

  function islandPaint() {
    if (!islandView.frame && !document.hidden && islandView.diorama) {
      islandView.frame = window.requestAnimationFrame(islandFrame);
    }
  }

  function islandFrame(now) {
    islandView.frame = 0;
    if (!islandOn() || !islandView.diorama) {
      return;
    }
    if (!HarbourPace.due(islandView.pace, now, document.hidden)) {
      islandPaint();
      return;
    }
    const still = islandStill(now);
    const spots = islandView.diorama.frame({now, camera: islandView.camera, zoom: islandView.zoom, calm: still, effects: islandView.detail >= HarbourPace.TOP});
    const drawn = String(spots.filter((spot) => spot.drawn).length);
    if (islandView.dom.screen.dataset.drawn !== drawn) {
      islandView.dom.screen.dataset.drawn = drawn;
    }
    for (const spot of spots) {
      const node = islandView.spots.get(spot.id);
      const disc = islandView.faces.get(spot.id);
      if (node) {
        const height = Math.max(24, spot.y - spot.top);
        node.hidden = !spot.shown;
        node.style.width = `${(height * 0.6).toFixed(1)}px`;
        node.style.height = `${height.toFixed(1)}px`;
        node.style.transform = `translate(${(spot.x - height * 0.3).toFixed(1)}px, ${spot.top.toFixed(1)}px)`;
      }
      if (disc) {
        disc.hidden = !spot.face || !spot.shown;
        if (spot.face) {
          Object.assign(disc.dataset, {sprite: spot.face.sprite, px: spot.face.px.toFixed(2)});
          disc.style.width = `${spot.face.size.toFixed(2)}px`;
          disc.style.height = disc.style.width;
          disc.style.transform = `translate(${(spot.face.x - spot.face.size / 2).toFixed(1)}px, ${(spot.face.y - spot.face.size / 2).toFixed(1)}px)`;
        }
      }
    }
    HarbourPace.took(islandView.pace, now, performance.now());
    if (!still) {
      islandPaint();
    }
  }

  function islandClose() {
    const dom = islandView.dom;
    if (!dom) {
      return;
    }
    dom.observer.disconnect();
    window.cancelAnimationFrame(islandView.frame);
    document.removeEventListener("visibilitychange", islandPaint);
    systemCalm.removeEventListener("change", islandPaint);
    if (islandView.diorama) {
      islandView.diorama.dispose();
    }
    Object.assign(islandView, {dom: null, diorama: null, frame: 0, failed: false, faces: new Map(), spots: new Map()});
  }
