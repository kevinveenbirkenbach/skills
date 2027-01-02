  const GALAXY_LEVEL_OUT = 1.8;
  const GALAXY_LAND_REACH = 3;

  /**
   * @param {HTMLElement} stage the galaxy's stage.
   * @param {HTMLElement} layer its spot layer.
   */
  function galaxyAttach(stage, layer) {
    stage.addEventListener("keydown", galaxyKey);
    stage.addEventListener("wheel", galaxyWheel, {passive: false});
    stage.addEventListener("pointerdown", galaxyGrab);
    stage.addEventListener("pointermove", galaxyPointer);
    stage.addEventListener("pointerup", galaxyDrop);
    stage.addEventListener("pointerleave", galaxyAway);
    stage.addEventListener("dblclick", galaxyDouble);
    stage.addEventListener("contextmenu", galaxyMenuEvent);
    layer.addEventListener("click", galaxySpotClick);
  }

  const galaxyLocal = (event) => {
    const box = galaxyView.dom.stage.getBoundingClientRect();
    return {x: event.clientX - box.left, y: event.clientY - box.top};
  };

  /**
   * @param {Object} next the camera wanted, kept inside the limits and bounds of the shown level.
   */
  function galaxyMove(next) {
    const view = galaxyView;
    Object.assign(view, {cam: HarbourGalaxyCamera.clampTo(next, galaxyLimits(), galaxyBounds()), flight: null, still: performance.now(), changed: true});
    galaxyPaint();
  }

  /**
   * @param {Object} to the camera to end on.
   * @param {Function|null} then runs once the flight ended; under reduced motion the flight is one jump.
   */
  function galaxyFly(to, then) {
    const view = galaxyView;
    const goal = HarbourGalaxyCamera.clampTo(to, galaxyLimits(), galaxyBounds());
    const now = performance.now();
    Object.assign(view, {flight: {from: view.cam || goal, to: goal, start: now, then}, still: now, changed: true});
    galaxyPaint();
  }

  /**
   * @param {number} now the frame time.
   * @param {number} step milliseconds since the frame before.
   * @returns {boolean} whether the camera moved: along a flight, or toward the edge the pointer rests at.
   */
  function galaxyAdvance(now, step) {
    const view = galaxyView;
    const C = HarbourGalaxyCamera;
    if (view.flight) {
      const {from, to, start, then} = view.flight;
      const t = calm.matches ? 1 : (now - start) / C.FLIGHT_MS;
      view.cam = t >= 1 ? to : C.mix(from, to, t);
      if (t >= 1) {
        view.flight = null;
        if (then) {
          then();
        }
      }
      return true;
    }
    const [along, across] = view.drag || view.order ? [0, 0] : C.edge(view.pointer, galaxySize());
    if (!along && !across) {
      return false;
    }
    const share = (C.EDGE.share * step) / (1000 / 60);
    view.cam = C.clampTo(C.pan(view.cam, along * share, across * share), galaxyLimits(), galaxyBounds());
    view.still = now;
    return true;
  }

  /**
   * @param {KeyboardEvent} event a key on the stage: the galaxy entries of HarbourGalaxyKeys with the operator's own
   * bindings; none while an order or a card is open over the world (399), inside a deck or while a lead key waits. The
   * menu key opens the galaxy's entries of the focused body, as a right-click on it does, and not the page's own menu.
   */
  function galaxyKey(event) {
    const view = galaxyView;
    if (!view.cam || view.order || event.target.closest(".galaxy-order") || (keyLead.chord && Date.now() - keyLead.at < KEY_LEAD_MS)) {
      return;
    }
    if (event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey)) {
      event.stopPropagation();
      galaxyMenuEvent(event);
      return;
    }
    const move = HarbourGalaxyKeys.moveOf(event, galaxyKeys(), "strategy", Shortcuts.chordOf);
    if (!move) {
      return;
    }
    event.preventDefault();
    const C = HarbourGalaxyCamera;
    if (Object.hasOwn(C.PANS, move)) {
      galaxyMove(C.pan(view.cam, ...C.PANS[move]));
    } else if (move === "rotate-left" || move === "rotate-right") {
      galaxyMove(C.rotate(view.cam, move === "rotate-left" ? -1 : 1));
    } else if (move === "in" || move === "out") {
      galaxyMove(C.zoomAt(view.cam, move === "in" ? C.STEP : 1 / C.STEP, null, galaxyLimits(), galaxyBounds()));
    } else if (move === "home") {
      galaxyHome();
    } else {
      galaxyToBay();
    }
  }

  /**
   * @param {WheelEvent} event a wheel turn on the stage: one STEP about the ground under the pointer; over a deck it scrolls the deck.
   */
  function galaxyWheel(event) {
    const view = galaxyView;
    if (!view.cam || view.order || event.target.closest(".galaxy-order")) {
      return;
    }
    event.preventDefault();
    const at = galaxyLocal(event);
    const C = HarbourGalaxyCamera;
    galaxyMove(C.zoomAt(view.cam, event.deltaY < 0 ? C.STEP : 1 / C.STEP, C.groundAt(view.cam, at.x, at.y, galaxySize()), galaxyLimits(), galaxyBounds()));
  }

  function galaxyGrab(event) {
    const view = galaxyView;
    if (!view.cam || event.button !== 0 || event.target.closest(".galaxy-spot, .galaxy-order")) {
      return;
    }
    const at = galaxyLocal(event);
    const ground = HarbourGalaxyCamera.groundAt(view.cam, at.x, at.y, galaxySize());
    view.drag = ground ? {ground} : null;
  }

  function galaxyPointer(event) {
    const view = galaxyView;
    view.pointer = galaxyLocal(event);
    if (!view.drag || !view.cam) {
      galaxyPaint();
      return;
    }
    const ground = HarbourGalaxyCamera.groundAt(view.cam, view.pointer.x, view.pointer.y, galaxySize());
    if (ground) {
      galaxyMove({...view.cam, target: [0, 1].map((axis) => view.cam.target[axis] + view.drag.ground[axis] - ground[axis])});
    }
  }

  function galaxyDrop() {
    galaxyView.drag = null;
  }

  function galaxyAway() {
    Object.assign(galaxyView, {pointer: null, drag: null});
  }

  /**
   * @param {string} id a body or ship of the world.
   * @param {boolean} deeper whether to go one level in: a planet or the citadel lands; a sun always opens its system.
   * Selects the object, marks it as the focus the map keeps (395 decision 8) and flies to it; a focus the map handed
   * over that still waits for the scene (galaxyHanded()) is dropped.
   */
  function galaxySelect(id, deeper) {
    const view = galaxyView;
    const C = HarbourGalaxyCamera;
    const body = view.world.bodies.get(id) || view.world.ships.find((ship) => ship.id === id) || null;
    if (!body || !view.cam) {
      return;
    }
    Object.assign(view, {focus: id, pending: null});
    view.dom.screen.dataset.focus = id;
    if (body.kind === "citadel" && !deeper) {
      galaxyHome();
    } else if (((body.kind === "planet" && !body.building) || body.kind === "citadel") && deeper) {
      galaxyLand(body);
    } else {
      galaxyLeave();
      galaxyFly(C.focus(view.cam, body.pos, body.kind === "sun" ? C.LEVELS.sunDistance : C.LEVELS.planetDistance), body.kind === "station" ? () => galaxyDockOpen(body) : null);
    }
  }

  /**
   * @param {Object} body the planet to stand on.
   * Flies down to the planet, then stands on its surface at the landing place facing the town (397 decision 9) and
   * reads the surface at once; the read cycle keeps it fresh from then on.
   */
  function galaxyLand(body) {
    const view = galaxyView;
    const C = HarbourGalaxyCamera;
    view.above = C.clampTo(C.focus(view.cam, body.pos, C.LEVELS.planetDistance), C.LIMITS.galaxy, view.world.bounds);
    galaxyFly(view.above, () => {
      if (!galaxyOn()) {
        return;
      }
      view.surface = {id: body.id, body, town: null};
      view.dom.screen.dataset.planet = body.id;
      view.leftAt = null;
      galaxyTown();
      view.cam = C.clampTo(C.landing(view.surface.town.landing, view.surface.town.town), C.LIMITS.surface, GALAXY_SURFACE_BOUNDS);
      view.changed = true;
      galaxyLevel();
      const request = HarbourGalaxyReads.surface(body.id);
      getJson(request.url).then((answer) => galaxyTake(request, answer));
    });
  }

  function galaxyLeave() {
    const view = galaxyView;
    if (!view.surface) {
      return;
    }
    const {body} = view.surface;
    view.surface = null;
    view.scene.leave();
    view.leftAt = Date.now();
    view.dom.screen.dataset.planet = "";
    view.cam = view.above || HarbourGalaxyCamera.focus(HarbourGalaxyCamera.home(null), body.pos, HarbourGalaxyCamera.LEVELS.planetDistance);
    view.changed = true;
    galaxyResize();
    galaxyLevel();
  }

  function galaxyHome() {
    const view = galaxyView;
    galaxyLeave();
    view.focus = HarbourGalaxyWorld.CITADEL;
    if (view.dom) {
      view.dom.screen.dataset.focus = view.focus;
    }
    galaxyFly(HarbourGalaxyCamera.home(view.cam), null);
  }

  /**
   * @param {number[]} ground [x, z] double-clicked on the orbit plane.
   * Goes one level in there: at Z0 into the system of the sun nearest to it, at Z1 onto the planet under it, else one
   * zoom step closer about it.
   */
  function galaxyIn(ground) {
    const view = galaxyView;
    const C = HarbourGalaxyCamera;
    const sun = view.level === "z0" ? HarbourGalaxyWorld.nearest(view.world, ground, "sun", HarbourGalaxyOrrery.extent()) : null;
    const planet = view.level === "z1" ? HarbourGalaxyWorld.nearest(view.world, ground, "planet", GALAXY_LAND_REACH * HarbourGalaxyOrrery.PLANET.max) : null;
    if (sun || planet) {
      galaxySelect((sun || planet).id, true);
    } else {
      galaxyFly(C.zoomAt(view.cam, C.STEP * C.STEP, ground, galaxyLimits(), galaxyBounds()), null);
    }
  }

  function galaxyOut() {
    const view = galaxyView;
    if (view.surface && view.surface.inside) {
      galaxyExit();
    } else if (view.surface) {
      galaxyLeave();
    } else if (view.level === "z1") {
      galaxyFly({...view.cam, distance: HarbourGalaxyCamera.LEVELS.z1 * GALAXY_LEVEL_OUT}, null);
    } else {
      galaxyHome();
    }
  }

  /**
   * @param {MouseEvent} event a double-click on the stage: one level in, with Shift one out (395 decision 2).
   */
  function galaxyDouble(event) {
    const view = galaxyView;
    if (!view.cam || view.order || event.target.closest(".galaxy-order")) {
      return;
    }
    event.preventDefault();
    const spot = event.target.closest(".galaxy-spot");
    if (event.shiftKey) {
      galaxyOut();
    } else if (spot) {
      galaxySpot(spot.dataset.id, true);
    } else if (!view.surface) {
      const at = galaxyLocal(event);
      const ground = HarbourGalaxyCamera.groundAt(view.cam, at.x, at.y, galaxySize());
      if (ground) {
        galaxyIn(ground);
      }
    }
  }

  function galaxySpotClick(event) {
    const spot = event.target.closest(".galaxy-spot");
    if (spot && !galaxyView.order) {
      galaxySpot(spot.dataset.id, false);
    }
  }

  /**
   * @param {MouseEvent} event a right-click or the context menu key; on a body, or anywhere while standing on a
   * planet, it opens the galaxy's entries (401 build order), elsewhere the page's own menu.
   */
  function galaxyMenuEvent(event) {
    const view = galaxyView;
    const spot = event.target.closest(".galaxy-spot");
    const id = spot && view.world.bodies.has(spot.dataset.id) ? spot.dataset.id : view.surface ? view.surface.id : null;
    const body = id && view.cam ? view.world.bodies.get(id) || null : null;
    if (!body || event.target.closest(".galaxy-order")) {
      return;
    }
    event.preventDefault();
    const anchor = spot || view.dom.stage;
    const box = anchor.getBoundingClientRect();
    galaxyMenu(body, anchor, spot ? spot.dataset.id : null, event.clientX || event.clientY ? {x: event.clientX, y: event.clientY} : {x: box.left, y: box.bottom});
  }

  /**
   * @param {Object} body the body the menu is for.
   * @param {HTMLElement} anchor what the focus returns to when the menu closes.
   * @param {string|null} thing the id of the spot the click hit, null for the stage itself.
   * @param {Object} at {x, y} the viewport point the menu opens at.
   */
  function galaxyMenu(body, anchor, thing, at) {
    const view = galaxyView;
    const planet = body.kind === "planet" ? body : body.kind === "moon" ? view.world.bodies.get(body.planet) || null : null;
    const site = view.surface && view.surface.town ? view.surface.town.sites.find((one) => one.id === thing) || null : null;
    const levers = HarbourGalaxyLevers.entries(body, site).map((entry) => ({...entry, run: () => galaxyLever(entry, anchor)}));
    const items = [
      planet && !planet.building ? {label: "Build order", hint: "Order a requirement here: a title and a few sentences of intent; its Match card carries the signature", icon: "bi-hammer",
        run: () => galaxyOrderOpen(planet, view.surface ? view.surface.id : body.id)} : null,
      ...levers,
      body.kind === "planet" && !body.building && !view.surface ? {label: "Land", hint: "Stand on its surface (double-click)", icon: "bi-box-arrow-in-down", run: () => galaxySelect(body.id, true)} : null,
      view.surface ? {label: "Take off", hint: "Back to the sun system (Shift and double-click)", icon: "bi-box-arrow-up", run: galaxyLeave} : null,
      HarbourGalaxyWorld.mapFocus(view.world, body.id) ? {label: "On the map", hint: "Its pier on the pseudo-3D map (V)", icon: "bi-map", run: () => {
        view.focus = body.id;
        galaxyToBay();
      }} : null,
    ].filter(Boolean);
    window.setTimeout(() => {
      closeMenus(null);
      ctxMenu.back = anchor;
      ctxShow([{scope: "harbour", title: body.name, items}], at);
    }, 0);
  }

  /**
   * @param {Object} entry an entry of HarbourGalaxyLevers.entries().
   * @param {HTMLElement} anchor what a popup it opens hangs on.
   * @returns {Promise<void>|undefined} the run of its twin in Row mode; nothing changes before the passkey there.
   */
  function galaxyLever(entry, anchor) {
    const runs = {
      planet: () => harbourNewPier(anchor, {start: entry.start, known: galaxyView.world.planets.map((one) => one.id), added: () => Object.assign(galaxyView.schedule, {last: null})}),
      agent: () => openAgentStart(entry.task, entry.repo),
      row: () => openItem(requestItems().find((item) => item.id === entry.task)),
    };
    return runs[entry.key]();
  }

  function galaxyHandOver() {
    const view = galaxyView;
    const id = view.surface ? view.surface.id : view.focus;
    view.handoff = id ? HarbourGalaxyWorld.mapFocus(view.world, id) : null;
  }

  function galaxyToBay() {
    galaxyHandOver();
    go("harbour", "bay");
  }

  /**
   * @returns {Object|null} the aim the map flies to on opening, taken once: {id, level} of the pier of the object the
   * galaxy had in focus; null for none.
   */
  function galaxyHandoff() {
    const id = galaxyView.handoff;
    galaxyView.handoff = null;
    return id ? {id, level: 0} : null;
  }

  /**
   * @param {KeyboardEvent} event a key on the map's stage: the galaxy's toggle key opens the galaxy with the map's
   * focus kept, its pier's planet or else the citadel.
   */
  function galaxyFromBay(event) {
    if (HarbourGalaxyKeys.moveOf(event, galaxyKeys(), "strategy", Shortcuts.chordOf) !== "toggle") {
      return;
    }
    event.preventDefault();
    galaxyView.pending = harbourView.dom ? harbourView.dom.screen.dataset.focus || "" : "";
    go("harbour", HARBOUR_GALAXY);
  }

  function galaxyHanded() {
    const view = galaxyView;
    if (view.pending === null || !view.scene) {
      return;
    }
    const id = HarbourGalaxyWorld.galaxyFocus(view.world, view.pending);
    view.pending = null;
    galaxySelect(id, false);
  }
