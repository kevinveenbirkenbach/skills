  const HARBOUR_MOTION_HIDE = {alpha: 0, still: true};
  const HARBOUR_MOTION_LABEL = 2;
  const HARBOUR_MOTION_TEXT = 3;
  const HARBOUR_MOTION_FACES = 3;
  const HARBOUR_MOTION_DEPTH = Math.max(...HARBOUR_SPRITES.sprites.map((entry) => entry.depth)) + 1;
  const HARBOUR_MOTION_MAILBOX = HARBOUR_SPRITES.sprites.find((entry) => entry.name === "mailbox");
  const HARBOUR_MOTION_PLAY = `Play the last 24 hours at ${HarbourEngine.SPEED}×`;
  const harbourMotion = {engine: HarbourEngine.boot({classes: RADIO_CLASSES, table: HARBOUR_SPRITES, emit: HarbourRegistry.emit}), layer: null, box: null, bar: null, shown: null, detail: HarbourPace.TOP};

  const harbourMotionWall = () => Date.now() / 1000;
  const harbourMotionDetail = () => HarbourPace.detail(HarbourPace.page, performance.now());
  const harbourMotionAt = (nowMs) => HarbourEngine.view(harbourMotion.engine, nowMs / 1000, {calm: calm.matches, detail: harbourMotionDetail()});
  const harbourMotionFrozen = (view) => view.mode === HarbourEngine.REPLAY && !view.playing;

  /**
   * @returns {string} why nothing can be steered now: while the bay replays the past, no lever acts on the present (405
   * decision 7); "" while it is live.
   */
  const harbourReplaying = () => (harbourMotion.engine.clock.mode === HarbourEngine.REPLAY ? "Not during the replay: go back to live first (End)" : "");

  /**
   * @param {number} steps the steps of a minute the bay's replay goes on, back below 0.
   */
  function harbourReplayStep(steps) {
    HarbourEngine.step(harbourMotion.engine, steps, harbourMotionWall());
    harbourPaint();
  }

  function harbourReplayLive() {
    HarbourEngine.live(harbourMotion.engine);
    harbourPaint();
  }

  function harbourMotionBar() {
    const engine = harbourMotion.engine;
    const scrub = h("input", {type: "range", class: "harbour-replay-time", step: "any", ...named("Replay time", "Drag through the last 24 hours"),
      on: {input: (event) => {
        HarbourEngine.seek(engine, Number(event.target.value), harbourMotionWall());
        harbourPaint();
      }}});
    const play = iconBtn("bi-play-fill", "Play the replay", "btn small", () => {
      HarbourEngine.play(engine, !(engine.clock.mode === HarbourEngine.REPLAY && engine.clock.playing), harbourMotionWall());
      harbourPaint();
    }, HARBOUR_MOTION_PLAY);
    const back = iconBtn("bi-skip-backward", "One minute back", "btn small", () => harbourReplayStep(-1), Shortcuts.hint("harbour-replay-back", "Show the bay a minute earlier"));
    const on = iconBtn("bi-skip-forward", "One minute on", "btn small", () => harbourReplayStep(1), Shortcuts.hint("harbour-replay-on", "Show the bay a minute later, up to now"));
    const live = iconBtn("bi-record-circle", "Live", "btn small", harbourReplayLive, Shortcuts.hint("harbour-replay-live", "Back to live"));
    const shown = h("output", {class: "harbour-replay-clock"}, "Live");
    const keep = (event) => event.stopPropagation();
    const node = h("div", {class: "harbour-replay", role: "group", "aria-label": "Replay", on: {pointerdown: keep, wheel: keep, dblclick: keep, keydown: keep}},
      icon("bi-clock-history"), back, play, on, scrub, live, shown);
    return {node, scrub, play, on, live, clock: shown};
  }

  /**
   * @param {Object} input {state, harbour}: the hub state and the Harbour view drawHarbour() just read; a Harbour
   * screen the engine has not drawn into yet opens it afresh first.
   */
  function harbourMotionFeed(input) {
    const motion = harbourMotion;
    const layer = harbourView.dom.layer;
    if (motion.layer !== layer) {
      Object.assign(motion, {layer, box: h("div", {class: "harbour-motion"}), bar: harbourMotionBar()});
      layer.append(motion.box, motion.bar.node);
      HarbourEngine.reopen(motion.engine);
      HarbourPace.reset(HarbourPace.page);
    }
    const cpu = (input.harbour && input.harbour.cpu) || {};
    HarbourPace.throttle(HarbourPace.page, cpu.cpu ?? null, cpu.upper ?? null);
    if (HarbourEngine.feed(motion.engine, input, harbourMotionWall())) {
      harbourPaint();
    }
  }

  /**
   * @param {Object} scene the layout's scene {model, piers, stations, entities}.
   * @returns {Object[]} the motion's props: the slipway ship in every art per pier, a mailbox and a newspaper per worker;
   * harbourMotionStep() shows the one each moment asks for.
   */
  function harbourMotionProps(scene) {
    const table = HARBOUR_SPRITES;
    const spot = HarbourCarriers.anchors({entities: scene.entities}, table);
    const depth = (name) => table.sprites.find((entry) => entry.name === name).depth;
    const prop = (name, prefix, worker, box) => ({id: `${prefix}:${worker.key}`, sprite: name, state: `${prefix}:${worker.key}`, entity: worker.id, ...box, depth: depth(name), face: null});
    return [...scene.piers.flatMap((pier) => HarbourShip.sprites(pier, table)),
      ...spot.workers.flatMap((worker) => [prop("mailbox", "mail", worker, HarbourCarriers.mailbox(worker.box, spot.sizes.mailbox)),
        prop("newspaper", "news", worker, HarbourCarriers.newspaper(worker.box, spot.sizes.newspaper))])];
  }

  /**
   * @param {Object} sprite a scene sprite.
   * @param {number} nowMs the frame's wall clock, milliseconds.
   * @returns {Object|null} the tween step of a motion prop: a ship shows its milestone's art and sails off on a tag, a
   * newspaper lies on a bench while a newsletter stays unread; a paused replay asks for no frames.
   */
  function harbourMotionStep(sprite, nowMs) {
    const cut = sprite.state.indexOf(":");
    const [kind, key] = [sprite.state.slice(0, cut), sprite.state.slice(cut + 1)];
    if (kind !== "release" && kind !== "news") {
      return null;
    }
    const view = harbourMotionAt(nowMs);
    const ship = view.ships.get(key);
    const unread = view.news ? view.news.get(key) : 0;
    const step = kind === "news" ? (unread > 0 ? null : HARBOUR_MOTION_HIDE) : ship ? HarbourShip.look(sprite, ship) : HARBOUR_MOTION_HIDE;
    return step && !step.still && harbourMotionFrozen(view) ? {...step, still: true} : step;
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} frame the render frame; the layer paints the raised mailbox flags, the carriers under way, fading
   * trail lines instead under reduced motion, and the version flag of every ship sailing off, and asks for the next
   * frame while something moves.
   */
  function harbourMotionDraw(ctx, frame) {
    const motion = harbourMotion;
    const view = harbourMotionAt(frame.now);
    const detail = harbourMotionDetail();
    const paint = {doc: document, point: (x, y) => HarbourCamera.toScreen(frame.cam, frame.viewport, x, y), level: frame.level, colour: HarbourBrush.colours(document), paper: frame.colors.bg, detail};
    const spot = motion.engine.anchors;
    if (spot && view.mail && HarbourAtlas.levelFor(HARBOUR_MOTION_MAILBOX, frame.level, HARBOUR_SPRITES.levels)) {
      spot.workers.filter((worker) => view.mail.get(worker.key) > 0).forEach((worker) => HarbourBrush.flag(ctx, HarbourCarriers.mailbox(worker.box, spot.sizes.mailbox), {...paint, tone: RADIO_CLASSES.post.tone}));
    }
    view.items.forEach((item) => (calm.matches ? HarbourBrush.trail : HarbourBrush.carrier)(ctx, item, paint));
    view.ships.forEach((ship, repo) => {
      const sprite = ship.departure && frame.sprites.find((one) => one.id === `release:${repo}/${HarbourShip.SAILING}`);
      if (sprite) {
        const step = HarbourShip.course(ship.departure.p);
        HarbourBrush.sign(ctx, {...sprite, x: sprite.x + step.dx, y: sprite.y + step.dy}, ship.departure.version, {...paint, alpha: step.alpha});
      }
    });
    Object.assign(motion, {shown: view, detail});
    if ((view.items.length && !harbourMotionFrozen(view)) || view.playing) {
      harbourPaint();
    }
  }

  function harbourMotionMark(id, at, make) {
    const box = harbourMotion.box;
    const node = [...box.children].find((one) => one.dataset.mark === id && !one.dataset.vanishing) || box.appendChild(make());
    node.dataset.mark = id;
    node.dataset.kept = "true";
    node.style.transform = `translate(${at[0]}px, ${at[1]}px) translate(-50%, -100%)`;
  }

  function harbourMotionThread(item, button) {
    const row = (state.radio || []).find((one) => one.ts === item.ts && one.source === item.source);
    if (row) {
      openRadioRow(row, button);
    } else {
      go("radio", null);
    }
  }

  function harbourMotionLabel(item, level) {
    const row = RADIO_CLASSES[item.cls];
    const full = level >= HARBOUR_MOTION_TEXT;
    const words = full ? item.text : item.text.split("\n")[0];
    const faces = [item.source, ...item.targets.slice(0, HARBOUR_MOTION_FACES)].filter(Boolean).map((who) => face(who, false));
    const button = h("button", {type: "button", class: "harbour-carrier", "data-full": String(full), ...named(`${row.label}: ${item.route}`, `${row.label} · ${item.route}: open the message`)},
      icon(item.icon), faces, h("span", {class: "harbour-carrier-text"}, words));
    button.addEventListener("click", () => harbourMotionThread(item, button));
    return button;
  }

  /**
   * @param {Element} layer the overlay layer, which holds the motion's marks and its replay bar.
   * @param {Object} frame the overlay frame {cam, viewport, level, lit, scene}; the marks follow the frame just
   * painted: the unread counter beside every raised flag, a question mark over every ship the hub kept from before
   * its release state turned unknown, the label of every radio carrier from Z2 on at full detail, pinned to its
   * recipient under reduced motion, the replay bar and the mayday glow.
   */
  function harbourMotionMarks(layer, frame) {
    const motion = harbourMotion;
    const view = motion.shown;
    if (!view || motion.layer !== layer) {
      return;
    }
    const spot = motion.engine.anchors;
    const place = (point) => HarbourCamera.toScreen(frame.cam, frame.viewport, point.x, point.y);
    [...motion.box.children].forEach((node) => delete node.dataset.kept);
    if (spot && view.mail && HarbourAtlas.levelFor(HARBOUR_MOTION_MAILBOX, frame.level, HARBOUR_SPRITES.levels)) {
      spot.workers.filter((worker) => view.mail.get(worker.key) > 0).forEach((worker) => {
        const count = view.mail.get(worker.key);
        const box = HarbourCarriers.mailbox(worker.box, spot.sizes.mailbox);
        harbourMotionMark(`mail:${worker.key}:${count}`, place({x: box.x + box.w, y: box.y}), () => h("span", {class: "harbour-mail", role: "img", "--harbour-tone": `var(--${RADIO_CLASSES.post.tone})`,
          ...named(`${count} unread`, `${worker.names[0]}: ${count} unread ${RADIO_CLASSES.post.label.toLowerCase()}`)}, icon(RADIO_CLASSES.post.icon), String(count)));
      });
    }
    const unknown = HarbourEngine.UNKNOWN;
    const unknownRepos = view.marks.get(unknown) || [];
    (spot ? spot.piers : []).filter((pier) => unknownRepos.includes(pier.repo)).forEach((pier) => {
      harbourMotionMark(`${unknown}:${pier.repo}`, place({x: pier.box.x + pier.box.w / 2, y: pier.box.y}), () => h("span", {class: `harbour-${unknown}`, role: "img",
        ...named("Release state unknown", `${pier.repo}: the hub cannot read the release state now; the ship shows what it knew last`)}, icon("bi-question-circle")));
    });
    if (frame.level >= HARBOUR_MOTION_LABEL && motion.detail >= HarbourPace.TOP) {
      const seen = new Set();
      view.items.filter((item) => item.kind === "radio" && !seen.has(item.state) && seen.add(item.state)).forEach((item) => {
        harbourMotionMark(`${item.state}@${Math.min(frame.level, HARBOUR_MOTION_TEXT)}`, place(calm.matches ? item.pin : item), () => harbourMotionLabel(item, frame.level));
      });
    }
    [...motion.box.children].filter((node) => !node.dataset.kept).forEach((node) => vanish(node));
    const engine = motion.engine;
    const bar = motion.bar;
    const [from, to] = HarbourEngine.span(engine, harbourMotionWall());
    const replay = view.mode === HarbourEngine.REPLAY;
    Object.assign(bar.scrub, {min: String(from), max: String(to)});
    if (document.activeElement !== bar.scrub) {
      bar.scrub.value = String(replay ? view.t : to);
    }
    bar.clock.textContent = replay ? clock.format(new Date(view.t * 1000)) : "Live";
    bar.play.disabled = calm.matches;
    bar.play.querySelector("use").setAttribute("href", view.playing ? "#bi-pause-fill" : "#bi-play-fill");
    bar.play.setAttribute("aria-label", view.playing ? "Pause the replay" : "Play the replay");
    FullText.tip(bar.play, view.playing ? "Pause the replay" : HARBOUR_MOTION_PLAY);
    bar.live.disabled = !replay;
    bar.on.disabled = !replay;
    motion.box.dataset[HarbourEngine.ALARM] = view.marks.has(HarbourEngine.ALARM) ? "mayday" : "";
  }

  HarbourRegistry.register("event", {id: "motion-state", on: "state", run: harbourMotionFeed});
  HarbourRegistry.register("event", {id: "motion-scene", on: "scene", run: ({scene}) => HarbourEngine.scene(harbourMotion.engine, scene)});
  HarbourRegistry.register("sprites", {id: "motion", sprites: (model, scene) => harbourMotionProps(scene)});
  HarbourRegistry.register("tween", {id: "motion", at: harbourMotionStep});
  HarbourRegistry.register("layer", {id: "motion", depth: HARBOUR_MOTION_DEPTH, draw: harbourMotionDraw});
  HarbourRegistry.register("overlay", {id: "motion", update: harbourMotionMarks});
