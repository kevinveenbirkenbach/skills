  const HARBOUR_TOUR_CAPTIONED = HarbourLayout.TAGS.station;
  const HARBOUR_TOUR_PRESSED = "button, summary, [role=\"button\"]";
  const HARBOUR_TOUR_SPACE = "Space";
  const HARBOUR_TOUR_KEEP = ["pointerdown", "wheel", "dblclick"];
  const harbourTour = {run: null, timer: 0, stage: null, dom: null, tools: null, back: null, saved: null, replayed: false, mark: null, from: null};

  const harbourPresenting = () => Boolean(harbourView.dom && harbourView.dom.screen.dataset.present === "on");
  const harbourTourHere = () => Boolean(harbourView.dom && ui.screen === "harbour" && harbourTour.stage === harbourView.dom.stage);
  const harbourTourSetup = () => ({levels: HARBOUR_SPRITES.levels, viewport: harbourView.size});

  /**
   * @returns {HTMLElement[]} the tours and the presentation tool of the Harbour's tool bar, kept for the next mount.
   */
  function harbourTourTools() {
    const tools = {
      tours: iconBtn("bi-play-circle", "Guided tours", "btn small", () => harbourTourMenu(tools.tours)),
      present: iconBtn("bi-display", "Presentation mode", "btn small", () => harbourPresent(!harbourPresenting())),
    };
    FullText.tip(tools.tours, Shortcuts.hint("harbour-tours", `Guided tours: ${HarbourTour.TOURS.length} short walks through the harbour`));
    FullText.tip(tools.present, Shortcuts.hint("harbour-present", "Presentation mode: controls hidden, larger labels, the legend"));
    tools.tours.setAttribute("aria-haspopup", "menu");
    tools.present.setAttribute("aria-pressed", "false");
    harbourTour.tools = tools;
    return [tools.tours, tools.present];
  }

  function harbourTourMount() {
    const stage = harbourView.dom.stage;
    if (harbourTour.stage === stage || !harbourTour.tools) {
      return;
    }
    harbourTourStop(false);
    harbourTour.stage = stage;
    const keep = Object.fromEntries(HARBOUR_TOUR_KEEP.map((name) => [name, (event) => event.stopPropagation()]));
    const back = iconBtn("bi-chevron-left", "Step before", "btn small", () => harbourTourGo(-1), Shortcuts.hint("tour-back", "The step before"));
    const pause = iconBtn("bi-pause-fill", "Pause the tour", "btn small", harbourTourToggle, Shortcuts.hint("tour-pause", "Pause the tour"));
    const next = iconBtn("bi-chevron-right", "Next step", "btn small", () => harbourTourGo(1), Shortcuts.hint("tour-next", "The next step"));
    const close = iconBtn("bi-x-lg", "Leave the tour", "btn small", () => harbourTourEnd(true), Shortcuts.hint("tour-leave", "Leave the tour; the camera flies back"));
    const title = h("span", {class: "harbour-tour-title"});
    const marks = h("span", {class: "harbour-tour-marks", "aria-hidden": "true"});
    const count = h("span", {class: "harbour-tour-count"});
    const caption = h("p", {class: "harbour-tour-caption", role: "status", "aria-live": "polite", "aria-atomic": "true"});
    const bar = h("section", {class: "harbour-tour", "aria-label": "Guided tour", hidden: true, on: keep}, h("div", {class: "harbour-tour-head"}, icon("bi-signpost-split"), title, marks, count),
      caption, h("div", {class: "harbour-tour-controls", role: "group", "aria-label": "Tour controls"}, back, pause, next, close));
    const legend = h("aside", {class: "harbour-legend", "aria-label": "Legend", hidden: true, on: keep});
    const captions = h("div", {class: "harbour-captions", hidden: true});
    stage.append(captions, bar, legend);
    harbourTour.dom = {captions, bar, legend, ...harbourTour.tools, back, pause, next, title, marks, count, caption, notes: new Map()};
  }

  /**
   * @param {Object} scene the scene the overlay just synced.
   * Gives every captioned station its caption node, read out as the description of its spot at every level.
   */
  function harbourTourNotes(scene) {
    const dom = harbourTour.dom;
    scene.entities.filter((entity) => entity.kind === "station" && HarbourCaptions.of(entity.id)).sort((a, b) => a.box.x - b.box.x).forEach((entity, at) => {
      if (!dom.notes.has(entity.id)) {
        const note = h("p", {class: "harbour-caption", id: `harbour-caption-${entity.id.split(":")[1]}`}, HarbourCaptions.of(entity.id));
        dom.notes.set(entity.id, note);
        dom.captions.append(note);
      }
      dom.notes.get(entity.id).dataset.row = String(at % 2);
      const spot = harbourView.spots.get(entity.id);
      if (spot) {
        spot.setAttribute("aria-describedby", dom.notes.get(entity.id).id);
      }
    });
  }

  /**
   * @param {Element} layer the overlay layer.
   * @param {Object} frame the overlay frame {cam, viewport, level, lit, scene}.
   * Shows the station captions only at the pier level (decision 12), each under its station, every other one a line
   * lower; a station a filter dims dims its caption.
   */
  function harbourTourOverlay(layer, frame) {
    const dom = harbourTour.dom;
    if (!dom || !harbourView.dom || harbourTour.stage !== harbourView.dom.stage) {
      return;
    }
    const shown = frame.level === HARBOUR_TOUR_CAPTIONED;
    dom.captions.hidden = !shown;
    if (!shown) {
      return;
    }
    frame.scene.entities.filter((entity) => dom.notes.has(entity.id)).forEach((entity) => {
      const note = dom.notes.get(entity.id);
      const box = HarbourOverlay.spotBox(entity, frame.cam, frame.viewport);
      note.style.transform = `translate(${(box.x + box.w / 2).toFixed(1)}px, ${(box.y + box.h).toFixed(1)}px) translateX(-50%)`;
      note.dataset.lit = String(!frame.lit || frame.lit.has(entity.id));
    });
  }

  function harbourTourLegend() {
    const tables = {kinds: Object.keys(HarbourLayout.TAGS), shifts: HarbourModel.PLACES, ship: [...HarbourShip.STAGES, HarbourShip.SAILING], classes: RADIO_CLASSES, carriers: Object.keys(HarbourCarriers.SECONDS),
      marks: [...HarbourEngine.MARKS, HarbourLayout.QUERY]};
    const rows = HarbourLegend.rows(tables);
    const leave = iconBtn("bi-x-lg", "Leave presentation mode", "btn small ghost", () => harbourPresent(false), Shortcuts.hint("harbour-present", "Leave presentation mode"));
    const row = (entry) => [h("dt", {"--harbour-tone": entry.tone ? `var(--${entry.tone})` : null}, entry.icon ? icon(entry.icon) : null, h("span", {}, entry.label)), h("dd", {}, entry.text)];
    const groups = HarbourLegend.SECTIONS.map(([id, title]) => [title, rows.filter((entry) => entry.section === id)]).filter(([, list]) => list.length)
      .map(([title, list]) => h("section", {class: "harbour-legend-group"}, h("h3", {class: "harbour-legend-title"}, title), h("dl", {class: "harbour-legend-rows"}, list.map(row))));
    harbourTour.dom.legend.replaceChildren(h("div", {class: "harbour-legend-head"}, icon("bi-info-circle"), h("h2", {class: "harbour-legend-name"}, "Legend"), leave), ...groups);
  }

  /**
   * @param {boolean} on presentation mode on or off.
   * Either way every open menu closes first, the tours menu whose entry toggled it and the tool bar's "+N" menu
   * included, and gives the focus back to what it hangs on. On, the Harbour fills the screen without its controls or
   * the hub's frame, its labels grow and the legend shows; tours stay usable. Off restores all of it, and the focus
   * returns to the element that had it when presentation mode began (the opener of the menu whose entry began it), or
   * to the "+N" menu that folds that element away, else to the presentation tool, else to the stage.
   */
  function harbourPresent(on) {
    const dom = harbourView.dom;
    const own = harbourTour.dom;
    if (!dom || !own || on === harbourPresenting()) {
      return;
    }
    const opener = ctxMenu.node && ctxMenu.node.contains(document.activeElement) ? ctxMenu.back : document.activeElement;
    closeMenus(null);
    if (on) {
      harbourTour.from = opener;
    }
    dom.screen.dataset.present = on ? "on" : "";
    own.present.setAttribute("aria-pressed", String(on));
    own.legend.hidden = !on;
    if (on) {
      harbourTourLegend();
      if (!own.bar.contains(document.activeElement)) {
        dom.stage.focus({preventScroll: true});
      }
      return;
    }
    const from = harbourTour.from;
    harbourTour.from = null;
    const folded = (node) => {
      const fold = node && node.isConnected ? node.closest("details:not([open])") : null;
      return fold ? fold.querySelector(":scope > summary") : node;
    };
    const back = [from, own.present].map(folded).find((node) => node && node !== document.body && node.isConnected && node.checkVisibility()) || dom.stage;
    back.focus({preventScroll: true});
  }

  function harbourTourMark(target) {
    const node = target ? harbourView.spots.get(target) || null : null;
    if (harbourTour.mark && harbourTour.mark !== node) {
      delete harbourTour.mark.dataset.tour;
    }
    if (node) {
      node.dataset.tour = "on";
    }
    harbourTour.mark = node;
  }

  function harbourTourDraw() {
    const dom = harbourTour.dom;
    const run = harbourTour.run;
    const step = run ? HarbourTour.current(run) : null;
    if (!dom || !harbourView.dom) {
      return;
    }
    dom.bar.hidden = !step;
    harbourTourMark(step ? step.target : null);
    if (!step) {
      return;
    }
    const count = run.steps.length;
    dom.bar.setAttribute("aria-label", `Guided tour: ${run.title}`);
    dom.title.textContent = run.title;
    dom.count.textContent = `${run.at + 1}/${count}`;
    FullText.tip(dom.count, `Step ${run.at + 1} of ${count}`);
    dom.marks.replaceChildren(...run.steps.map((one, at) => h("span", {class: "harbour-tour-mark", "data-state": at < run.at ? "done" : at === run.at ? "now" : "next"})));
    if (dom.caption.textContent !== step.caption) {
      dom.caption.textContent = step.caption;
    }
    dom.back.disabled = run.at === 0;
    dom.pause.disabled = run.calm;
    dom.pause.querySelector("use").setAttribute("href", run.playing ? "#bi-pause-fill" : "#bi-play-fill");
    const word = run.playing ? "Pause the tour" : "Play the tour";
    dom.pause.setAttribute("aria-label", word);
    FullText.tip(dom.pause, Shortcuts.hint("tour-pause", word));
  }

  /**
   * @param {Object} step the step being shown.
   * A step of the day tour drives the motion engine's replay through its own interface: it seeks to the moment the
   * step shows now (HarbourTour.moment()) and plays on at the step's speed while the tour plays, or turns the replay
   * live again.
   */
  function harbourTourReplay(step) {
    const replay = step.replay;
    if (!replay) {
      return;
    }
    const engine = harbourMotion.engine;
    const wall = harbourMotionWall();
    harbourTour.replayed = true;
    if (replay.live) {
      HarbourEngine.live(engine);
    } else {
      HarbourEngine.seek(engine, HarbourTour.moment(harbourTour.run, performance.now()), wall);
      HarbourEngine.play(engine, replay.play && harbourTour.run.playing, wall, replay.speed);
    }
    harbourPaint();
  }

  /**
   * @param {boolean} left whether the tour ends because the operator left the Harbour, which opens live again.
   */
  function harbourTourClock(left) {
    const [saved, replayed] = [harbourTour.saved, harbourTour.replayed];
    Object.assign(harbourTour, {saved: null, replayed: false});
    if (!replayed) {
      return;
    }
    const engine = harbourMotion.engine;
    const back = HarbourTour.restored(saved, left);
    if (!back || back.mode === HarbourEngine.LIVE) {
      HarbourEngine.live(engine);
    } else {
      const wall = harbourMotionWall();
      HarbourEngine.seek(engine, back.at, wall);
      HarbourEngine.play(engine, back.playing, wall, back.speed);
    }
    harbourPaint();
  }

  function harbourTourSchedule() {
    window.clearTimeout(harbourTour.timer);
    const due = harbourTour.run ? HarbourTour.due(harbourTour.run) : null;
    harbourTour.timer = due === null ? 0 : window.setTimeout(() => harbourTourGo(1), Math.max(0, due - performance.now()));
  }

  function harbourTourShow() {
    const run = harbourTour.run;
    if (!run) {
      return;
    }
    if (run.ended || !harbourView.scene) {
      harbourTourEnd(true);
      return;
    }
    const shot = HarbourTour.shot(run, harbourView.scene, harbourTourSetup());
    harbourMove(shot.cam, shot.fly);
    harbourTourReplay(shot.step);
    harbourTourDraw();
    harbourTourSchedule();
  }

  /**
   * @param {number} delta 1 for the next step, -1 for the one before; next on the last step ends the tour.
   */
  function harbourTourGo(delta) {
    if (!harbourTour.run) {
      return;
    }
    if (!harbourTourHere()) {
      harbourTourStop(true);
      return;
    }
    harbourTour.run = HarbourTour.go(harbourTour.run, delta, performance.now());
    harbourTourShow();
  }

  function harbourTourToggle() {
    const run = harbourTour.run;
    if (!run || run.ended) {
      return;
    }
    const now = performance.now();
    harbourTour.run = HarbourTour.toggle(run, now);
    const replay = HarbourTour.current(harbourTour.run).replay;
    if (replay && replay.play) {
      const [engine, wall] = [harbourMotion.engine, harbourMotionWall()];
      HarbourEngine.seek(engine, HarbourTour.moment(harbourTour.run, now), wall);
      HarbourEngine.play(engine, harbourTour.run.playing, wall, replay.speed);
      harbourPaint();
    }
    harbourTourDraw();
    harbourTourSchedule();
  }

  /**
   * @param {string} id the id of an entry of HarbourTour.TOURS.
   * Starts the tour on the scene as it is; a tour started over another keeps the first one's camera to return to. A
   * tour only moves the camera and the replay clock: it changes no hub state and signs nothing.
   */
  function harbourTourStart(id) {
    const view = harbourView;
    const tour = HarbourTour.TOURS.find((one) => one.id === id);
    if (!tour || !harbourTourHere() || !view.scene || !view.cam) {
      return;
    }
    const engine = harbourMotion.engine;
    const wall = harbourMotionWall();
    const was = harbourTour.run;
    window.clearTimeout(harbourTour.timer);
    harbourTourClock(false);
    harbourTour.saved = {...engine.clock};
    const context = {history: engine.history, span: HarbourEngine.span(engine, wall), classes: RADIO_CLASSES, format: (seconds) => clock.format(new Date(seconds * 1000))};
    harbourTour.run = HarbourTour.start(tour, view.scene, context, {cam: was ? was.home : view.cam, calm: calm.matches, now: performance.now()});
    harbourTourShow();
    if (harbourTour.run) {
      harbourTour.dom.next.focus({preventScroll: true});
    }
  }

  /**
   * @param {boolean} back fly the camera back to where the tour started, jumping under reduced motion.
   * Leaves the tour: the replay clock returns to what it was and the focus to where the tour was opened from.
   */
  function harbourTourEnd(back) {
    const run = harbourTour.run;
    window.clearTimeout(harbourTour.timer);
    harbourTour.timer = 0;
    if (!run) {
      return;
    }
    const focused = Boolean(harbourTour.dom && harbourTour.dom.bar.contains(document.activeElement));
    harbourTour.run = null;
    if (back && harbourView.scene) {
      const home = HarbourTour.leave(run);
      harbourMove(home.cam, home.fly);
    }
    harbourTourClock(false);
    harbourTourDraw();
    const origin = harbourTour.back;
    const target = origin && origin.isConnected && origin.checkVisibility() ? origin : harbourView.dom ? harbourView.dom.stage : null;
    if (focused && target) {
      target.focus({preventScroll: true});
    }
  }

  /**
   * @param {boolean} left whether the operator left the Harbour, as harbourTourClock() takes it.
   */
  function harbourTourStop(left) {
    window.clearTimeout(harbourTour.timer);
    harbourTour.timer = 0;
    if (harbourTour.run) {
      harbourTour.run = null;
      harbourTourClock(left);
    }
    harbourTour.mark = null;
  }

  /**
   * @param {Object} payload the "close" event {hidden}: hidden true while only the tab is hidden, which pauses a
   * playing tour with the rest of its step kept; false once the operator left the Harbour, which ends the tour without
   * returning the replay clock to the one from before it.
   */
  function harbourTourClose({hidden}) {
    if (hidden) {
      if (harbourTour.run && harbourTour.run.playing) {
        harbourTourToggle();
      }
      return;
    }
    harbourTourStop(true);
    harbourTour.from = null;
  }

  /**
   * @param {Element|null} anchor what the menu hangs on and gives the focus back to: the tours button, else the stage.
   * Opens the hub's context menu with every tour of HarbourTour.TOURS and presentation mode; arrows and Enter pick,
   * typing filters, any other key closes it.
   */
  function harbourTourMenu(anchor) {
    if (!harbourTourHere()) {
      return;
    }
    const stage = harbourView.dom.stage;
    const from = anchor && anchor.isConnected && anchor.checkVisibility() ? anchor : stage;
    harbourTour.back = from;
    const box = from.getBoundingClientRect();
    const tours = HarbourTour.TOURS.map((tour) => ({label: tour.title, hint: tour.hint, run: () => harbourTourStart(tour.id)}));
    const present = {label: "Presentation mode", hint: "Controls hidden, larger labels, the legend", key: "harbour-present", checked: harbourPresenting, run: () => harbourPresent(!harbourPresenting())};
    harbourMenuShow(from, {x: box.left, y: from === stage ? box.top : box.bottom}, [{scope: "harbour-tours", title: "Guided tours", items: tours}, {scope: "harbour-present", title: "Presentation", items: [present]}]);
  }

  const HARBOUR_TOUR_RUNS = {next: () => harbourTourGo(1), back: () => harbourTourGo(-1), pause: () => harbourTourToggle(), leave: () => harbourTourEnd(true)};
  const HARBOUR_TOUR_MODES = {tours: () => harbourTourMenu(harbourTour.dom ? harbourTour.dom.tours : null), present: () => harbourPresent(!harbourPresenting())};

  /**
   * @param {KeyboardEvent} event a key on the page.
   * @returns {Function|null} what the key does on the Harbour, read from Shortcuts.TABLE: while a tour runs, a tour key
   * steps, pauses or leaves it; without a tour its leave key ends presentation mode; a Harbour key opens the tours or
   * toggles presentation mode. null off the Harbour, for a key typed into a field, for Space on a focused button, and
   * while a menu, sheet, palette or popup is open.
   */
  function harbourTourAction(event) {
    const chord = Shortcuts.chordOf(event);
    const target = event.target instanceof Element ? event.target : null;
    const owned = target && (target.closest(HarbourInput.TYPING) || (chord === HARBOUR_TOUR_SPACE && target.closest(HARBOUR_TOUR_PRESSED)));
    if (!chord || event.isComposing || !harbourTourHere() || owned || overlayOpen() || menuOpen() || popupDialog().open) {
      return null;
    }
    const move = Shortcuts.moves("tour", "tour")[chord];
    if (move && harbourTour.run) {
      return HARBOUR_TOUR_RUNS[move];
    }
    if (move === "leave" && harbourPresenting()) {
      return () => harbourPresent(false);
    }
    const mode = Shortcuts.moves("harbour", "harbour")[chord];
    return mode ? HARBOUR_TOUR_MODES[mode] : null;
  }

  function harbourTourKey(event) {
    const run = event.defaultPrevented ? null : harbourTourAction(event);
    if (run) {
      event.preventDefault();
      event.stopPropagation();
      run();
    }
  }

  function harbourTourKeyUp(event) {
    if (harbourTourAction(event)) {
      event.preventDefault();
      event.stopPropagation();
    }
  }

  /**
   * @param {Object} scene the scene the Harbour just built.
   * Mounts the tour parts on a new stage, captions its stations, and plans a running tour again on the new scene; the
   * camera flies again only when the step or its target changed.
   */
  function harbourTourScene(scene) {
    if (!harbourView.dom) {
      return;
    }
    harbourTourMount();
    harbourTourNotes(scene);
    const run = harbourTour.run;
    if (!run) {
      return;
    }
    const before = HarbourTour.current(run);
    harbourTour.run = HarbourTour.replan(run, scene, performance.now());
    const after = HarbourTour.current(harbourTour.run);
    if (!before || !after || before.id !== after.id || before.target !== after.target) {
      harbourTourShow();
    } else {
      harbourTourDraw();
    }
  }

  HarbourRegistry.register("event", {id: "tour-tools", on: "tools", run: ({tools}) => tools.push(...harbourTourTools())});
  HarbourRegistry.register("event", {id: "tour-scene", on: "scene", run: ({scene}) => harbourTourScene(scene)});
  HarbourRegistry.register("event", {id: "tour-close", on: "close", run: harbourTourClose});
  HarbourRegistry.register("overlay", {id: "tour", update: harbourTourOverlay});
  window.addEventListener("keydown", harbourTourKey, true);
  window.addEventListener("keyup", harbourTourKeyUp, true);
