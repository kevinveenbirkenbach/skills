  const HARBOUR_ART_SOUND = "harbour.sound";
  const HARBOUR_ART_FRAME_MS = 100;
  const HARBOUR_ART_GLOW_PX = 64;
  const HARBOUR_ART_GLOW_DEPTH = 4.5;
  const HARBOUR_ART_WEATHER_DEPTH = 4.6;
  const HARBOUR_ART_LAST_DEPTH = 1e9;
  const HARBOUR_ART_CHIMNEY = [0.78, 0.04];
  const HARBOUR_ART_MASTS = new Set(["ship-masts", "ship-sails", "ship-sailing", "signal-mast"]);
  const HARBOUR_ART_COLOURS = {pennant: "#c8463c", rain: "rgba(205, 215, 235, 0.45)", snow: "rgba(245, 248, 255, 0.8)", smoke: "120, 120, 124"};
  const HARBOUR_ART_SAILS = new Set(["ship-sails", "ship-sailing"]);
  const HARBOUR_ART_ENTRIES = new Map(HARBOUR_SPRITES.sprites.map((entry) => [entry.name, entry]));
  const HARBOUR_ART_ROWS = HarbourLayout.rows((name) => HARBOUR_ART_ENTRIES.get(name));
  const harbourArt = {tint: null, weather: null, engine: HarbourSynth.create(), wanted: false, facts: null, timer: 0, turn: 0, turnMode: null, layer: null, button: null, credit: null, glow: null};

  const harbourArtRgb = (rgb) => `rgb(${rgb.join(", ")})`;
  const harbourArtHex = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
  const harbourArtPoint = (frame, x, y) => HarbourCamera.toScreen(frame.cam, frame.viewport, x, y);

  function harbourArtWanted() {
    try {
      return ViewStore.get(HARBOUR_ART_SOUND) === true;
    } catch {
      return false;
    }
  }

  function harbourArtLater() {
    if (!harbourArt.timer) {
      harbourArt.timer = window.setTimeout(() => {
        harbourArt.timer = 0;
        harbourPaint();
      }, HARBOUR_ART_FRAME_MS);
    }
  }

  function harbourArtWeatherNow() {
    try {
      return HarbourWeather.read(window.weather && window.weather.state);
    } catch {
      return null;
    }
  }

  function harbourArtTurn(now, mode) {
    if (harbourArt.turn) {
      if (harbourArt.turnMode === mode) {
        return;
      }
      window.clearTimeout(harbourArt.turn);
    }
    const wait = HarbourTint.change(now, mode);
    harbourArt.turnMode = mode;
    harbourArt.turn = wait === null ? 0 : window.setTimeout(() => {
      harbourArt.turn = 0;
      harbourPaint();
    }, wait);
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} frame the render frame.
   * Sets the tint of this moment (HarbourTint.at(): local time and theme) for every picture of the frame and asks for
   * a repaint when the next tint step begins, then reads the weather layer's state, none when it throws, and paints
   * the sky: nothing over a cleared canvas while Cosmos draws the sky behind the page, else a plain gradient by time
   * from the top of the world to the horizon. No sun, moon or stars.
   */
  function harbourArtSky(ctx, frame) {
    const now = new Date();
    const mode = document.documentElement.dataset.mode;
    const tint = HarbourTint.at(HarbourTint.minutesOf(now), mode);
    harbourArt.tint = tint;
    harbourView.store.light(tint);
    harbourArtTurn(now, mode);
    harbourArt.weather = harbourArtWeatherNow();
    const cosmos = Boolean(window.cosmos);
    harbourView.dom.stage.style.background = cosmos ? "transparent" : "";
    ctx.clearRect(0, 0, frame.viewport.w, frame.viewport.h);
    if (cosmos) {
      return;
    }
    const [, top] = harbourArtPoint(frame, 0, 0);
    const [, horizon] = harbourArtPoint(frame, 0, HARBOUR_ART_ROWS.horizon);
    const sky = ctx.createLinearGradient(0, top, 0, Math.max(top + 1, horizon));
    sky.addColorStop(0, harbourArtRgb(tint.sky[0]));
    sky.addColorStop(1, harbourArtRgb(tint.sky[1]));
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, frame.viewport.w, frame.viewport.h);
  }

  /**
   * @param {number} depth the depth of a water row of HarbourLayout.GROUND.
   * @returns {Function} the layer that paints the row's deep water: the strip's deep colour, tinted and hazed like the
   * strip, flat from where its deep fill starts to the bottom of the view, dimmed like the ground under a filter.
   */
  function harbourArtDeep(depth) {
    return (ctx, frame) => {
      const sprite = frame.sprites.find((one) => one.depth === depth && one.sprite && HARBOUR_ART_ENTRIES.get(one.sprite).deep);
      if (!sprite || !harbourArt.tint) {
        return;
      }
      const deep = HARBOUR_ART_ENTRIES.get(sprite.sprite).deep;
      const from = Math.max(0, Math.floor(harbourArtPoint(frame, 0, sprite.y + deep.from * sprite.h)[1]));
      if (from >= frame.viewport.h) {
        return;
      }
      ctx.globalAlpha = frame.lit ? HarbourRender.GROUND_DIM : 1;
      ctx.fillStyle = harbourArtRgb(HarbourTint.colour(harbourArtHex(deep.colour), harbourArt.tint, sprite.haze || 0, harbourArt.tint.sky[1]));
      ctx.fillRect(0, from, frame.viewport.w, frame.viewport.h - from);
    };
  }

  function harbourArtGlowSprite() {
    if (!harbourArt.glow) {
      const size = HARBOUR_ART_GLOW_PX;
      const canvas = Object.assign(document.createElement("canvas"), {width: size, height: size});
      const ctx = canvas.getContext("2d");
      const glow = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
      const colour = HarbourTint.GLOW.colour.join(", ");
      [[0, 1], [0.33, 0.6], [0.66, 0.11], [1, 0]].forEach(([at, alpha]) => glow.addColorStop(at, `rgba(${colour}, ${alpha})`));
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, size, size);
      harbourArt.glow = canvas;
    }
    return harbourArt.glow;
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} frame the render frame with seen, the pictures painted.
   * Adds a soft glow around every lamp of a painted picture, sigma HarbourTint.GLOW.sigma times the lamp's radius and
   * never under GLOW.least pixels, as strong as the night is deep; nothing by day.
   */
  function harbourArtGlow(ctx, frame) {
    const tint = harbourArt.tint;
    if (!tint || tint.glow <= 0) {
      return;
    }
    const sprite = harbourArtGlowSprite();
    ctx.globalCompositeOperation = "lighter";
    for (const {entry, box, alpha} of frame.seen) {
      if (!entry.lamps || alpha <= 0) {
        continue;
      }
      ctx.globalAlpha = tint.glow * alpha;
      for (const [x, y, r] of entry.lamps) {
        const reach = 3 * Math.max(HarbourTint.GLOW.least, HarbourTint.GLOW.sigma * r * box.h);
        ctx.drawImage(sprite, box.x + x * box.w - reach, box.y + y * box.h - reach, 2 * reach, 2 * reach);
      }
    }
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} frame the render frame with seen and rect.
   * Draws the weather of window.weather where the Harbour shows it: smoke from the forge and pennants on every mast top,
   * leaning with the mast, blown by the wind, and rain, snow and fog over the bay below the horizon, never in the sky; still under reduced
   * motion, else redrawn every HARBOUR_ART_FRAME_MS while something moves. Nothing without the weather layer.
   */
  function harbourArtWeather(ctx, frame) {
    const weather = harbourArt.weather;
    if (!weather) {
      return;
    }
    const now = calm.matches ? 0 : frame.now;
    const scale = frame.cam.scale;
    for (const {sprite, entry, box, alpha, skew} of frame.seen) {
      if (alpha <= 0) {
        continue;
      }
      ctx.globalAlpha = alpha;
      if (sprite.sprite === "forge") {
        const [cx, cy] = [box.x + HARBOUR_ART_CHIMNEY[0] * box.w, box.y + HARBOUR_ART_CHIMNEY[1] * box.h];
        HarbourWeather.smoke(weather, now).forEach((puff) => {
          ctx.fillStyle = `rgba(${HARBOUR_ART_COLOURS.smoke}, ${puff.alpha})`;
          ctx.beginPath();
          ctx.arc(cx + puff.dx * scale, cy + puff.dy * scale, puff.r * scale, 0, 2 * Math.PI);
          ctx.fill();
        });
      } else if (HARBOUR_ART_MASTS.has(sprite.sprite)) {
        const [mx, my] = HarbourRender.leaned(skew, box.y + box.h, box.x + entry.anchor[0] * box.w, box.y);
        ctx.fillStyle = HARBOUR_ART_COLOURS.pennant;
        ctx.beginPath();
        HarbourWeather.pennant(weather, now).forEach(([x, y], at) => ctx[at ? "lineTo" : "moveTo"](mx + x * scale, my + y * scale));
        ctx.closePath();
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
    const bay = {x0: frame.rect.x0, y0: Math.max(frame.rect.y0, HARBOUR_ART_ROWS.horizon), x1: frame.rect.x1, y1: frame.rect.y1};
    if (bay.y1 > bay.y0) {
      const [, top] = harbourArtPoint(frame, 0, bay.y0);
      ctx.globalAlpha = HarbourWeather.fog(weather);
      ctx.fillStyle = harbourArtRgb(harbourArt.tint.sky[1]);
      ctx.fillRect(0, top, frame.viewport.w, frame.viewport.h - top);
      ctx.globalAlpha = 1;
      ctx.lineWidth = 1;
      HarbourWeather.streaks(weather, bay, now).forEach((streak) => {
        const [x0, y0] = harbourArtPoint(frame, streak.x0, streak.y0);
        const [x1, y1] = harbourArtPoint(frame, streak.x1, streak.y1);
        ctx.strokeStyle = streak.snow ? HARBOUR_ART_COLOURS.snow : HARBOUR_ART_COLOURS.rain;
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      });
    }
    if (HarbourWeather.moving(weather) && !calm.matches) {
      harbourArtLater();
    }
  }

  function harbourArtRing(found) {
    const view = harbourView;
    if (!found.length || !view.scene || !view.cam || !harbourArt.engine.on) {
      return;
    }
    const rect = HarbourCamera.view(view.cam, view.size);
    found.forEach((trigger) => HarbourSynth.play(harbourArt.engine, trigger.cue, HarbourCues.audible(HarbourCues.place(trigger, view.scene), rect)));
  }

  /**
   * @param {Object} input {state, harbour}: the hub state and the Harbour view.
   * Sounds every call (crackle) and mayday (siren) of the state's radio since the last state (HarbourCues.triggers())
   * where the view shows it; nothing while the sound is off.
   */
  function harbourArtHear(input) {
    const state = input.state || {};
    const facts = HarbourCues.facts(HarbourFeed.radio(state.radio, RADIO_CLASSES), state.until);
    const found = HarbourCues.triggers(harbourArt.facts, facts);
    harbourArt.facts = facts;
    harbourArtRing(found);
  }

  /**
   * @param {string} name a registry event of the motion engine: sailed or ci.
   * @returns {Function} its event entry's run: HarbourCues.rung()'s bell or foghorn where the view shows it, nothing
   * for any other payload or while the sound is off.
   */
  const harbourArtHeard = (name) => (payload) => harbourArtRing([HarbourCues.rung(name, payload)].filter(Boolean));

  function harbourArtToggle() {
    const next = !harbourArt.engine.on;
    harbourArt.wanted = next;
    HarbourSynth.on(harbourArt.engine, next);
    ViewStore.set(HARBOUR_ART_SOUND, next);
    harbourPaint();
  }

  function harbourArtWake() {
    if (harbourArt.wanted && !harbourArt.engine.on) {
      HarbourSynth.on(harbourArt.engine, true);
    }
  }

  /**
   * @param {Object} payload the close event's {hidden}: true when the browser hid the tab, false when the Harbour was
   * left.
   * Fades the sound out and suspends it and forgets the radio heard, so the next state only sets the baseline; leaving
   * the Harbour also releases the decoded and tinted pictures.
   */
  function harbourArtClose(payload) {
    harbourArt.facts = null;
    if (harbourArt.engine.on) {
      HarbourSynth.on(harbourArt.engine, false);
    }
    if (!(payload && payload.hidden) && harbourView.store) {
      harbourView.store.release();
    }
  }

  /**
   * @param {Element} layer the overlay layer.
   * @param {Object} frame the overlay frame {cam, viewport, level, lit, scene}.
   * Keeps the sound switch and the weather provider's credit in the stage: the switch shows whether the Harbour
   * sounds, muted until the operator turns it on, the choice kept in the view store; a stored "on" waits for the first
   * press in the stage. After the registry's "close" event the next frame shown resumes the sound while the stored
   * switch is on. While on, the ambience follows the view.
   */
  function harbourArtMarks(layer, frame) {
    const art = harbourArt;
    if (art.layer !== layer) {
      const keep = (event) => event.stopPropagation();
      art.layer = layer;
      art.wanted = harbourArtWanted();
      art.button = iconBtn("bi-volume-mute", "Sound off", "btn small harbour-sound", harbourArtToggle, "Harbour sound is off: switch it on");
      art.credit = h("span", {class: "harbour-credit"});
      layer.append(h("div", {class: "harbour-art", role: "group", "aria-label": "Sound and weather", on: {pointerdown: keep, wheel: keep, dblclick: keep, keydown: keep}}, art.button, art.credit));
      harbourView.dom.stage.addEventListener("pointerdown", harbourArtWake);
      harbourView.dom.stage.addEventListener("keydown", harbourArtWake);
    }
    if (art.wanted && !art.engine.on && art.engine.ctx) {
      HarbourSynth.on(art.engine, true);
    }
    const on = art.engine.on;
    art.button.setAttribute("aria-pressed", String(on));
    art.button.setAttribute("aria-label", on ? "Sound on" : "Sound off");
    art.button.querySelector("use").setAttribute("href", on ? "#bi-volume-up" : "#bi-volume-mute");
    FullText.tip(art.button, on ? "Harbour sound is on: mute it" : "Harbour sound is off: switch it on");
    art.credit.textContent = art.weather ? art.weather.credit : "";
    art.credit.hidden = !art.credit.textContent;
    if (on) {
      HarbourSynth.ambience(art.engine, HarbourCues.ambience(frame.scene, HarbourCamera.view(frame.cam, frame.viewport), art.weather));
    }
  }

  HarbourRegistry.register("layer", {id: "art-sky", depth: -1, draw: harbourArtSky});
  HarbourLayout.GROUND.filter(([name]) => HARBOUR_ART_ENTRIES.get(name).deep).forEach(([name, row, depth]) => {
    HarbourRegistry.register("layer", {id: `art-deep-${row}`, depth, draw: harbourArtDeep(depth)});
  });
  HarbourRegistry.register("layer", {id: "art-glow", depth: HARBOUR_ART_GLOW_DEPTH, draw: harbourArtGlow});
  HarbourRegistry.register("layer", {id: "art-weather", depth: HARBOUR_ART_WEATHER_DEPTH, draw: harbourArtWeather});
  HarbourRegistry.register("layer", {id: "art-tint", depth: HARBOUR_ART_LAST_DEPTH, draw: () => harbourView.store.behind() && harbourPaint()});
  HarbourRegistry.register("tween", {id: "art-wind", at: (sprite) => (HARBOUR_ART_SAILS.has(sprite.sprite) && harbourArt.weather ? {skew: HarbourWeather.lean(harbourArt.weather), still: true} : null)});
  HarbourRegistry.register("event", {id: "art-sound", on: "state", run: harbourArtHear});
  ["sailed", "ci"].forEach((name) => HarbourRegistry.register("event", {id: `art-${name}`, on: name, run: harbourArtHeard(name)}));
  HarbourRegistry.register("event", {id: "art-close", on: "close", run: harbourArtClose});
  HarbourRegistry.register("overlay", {id: "art", update: harbourArtMarks});
  HarbourWeather.listen(document, () => harbourPaint());
