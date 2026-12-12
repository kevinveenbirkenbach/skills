  const HARBOUR_REST_POLE = 0.12;
  const HARBOUR_REST_INK = "muted";

  /**
   * @param {string} tone a pill tone of HarbourLayout.CI_TONES.
   * @returns {Function} (ctx, box) => void: paints a pennant of that tone on a pole along the left edge of box, box in
   * screen pixels, in the colours of the current theme.
   */
  function harbourRestPennant(tone) {
    return (ctx, box) => {
      const colour = HarbourBrush.colours(document);
      ctx.save();
      ctx.fillStyle = colour(HARBOUR_REST_INK);
      ctx.fillRect(box.x, box.y, Math.max(1, box.w * HARBOUR_REST_POLE), box.h);
      ctx.fillStyle = colour(tone);
      ctx.beginPath();
      ctx.moveTo(box.x, box.y);
      ctx.lineTo(box.x + box.w, box.y + box.h / 4);
      ctx.lineTo(box.x, box.y + box.h / 2);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    };
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} box the mark's box in screen pixels.
   * @param {Object} colors the frame's colours {bg, bad}.
   * Paints a question mark on a paper disc: a reading the hub cannot read now.
   */
  function harbourRestQuery(ctx, box, colors) {
    const ink = HarbourBrush.colours(document)(HARBOUR_REST_INK);
    const [x, y, r] = [box.x + box.w / 2, box.y + box.h / 2, Math.min(box.w, box.h) / 2];
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.fillStyle = colors.bg;
    ctx.fill();
    ctx.lineWidth = Math.max(1, r / 6);
    ctx.strokeStyle = ink;
    ctx.stroke();
    ctx.fillStyle = ink;
    ctx.font = `bold ${Math.max(1, Math.round(r * 1.3))}px sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("?", x, y);
    ctx.restore();
  }

  const HARBOUR_BENCH_MS = 60000;
  const HARBOUR_BENCH_LEVEL = HARBOUR_SPRITES.levels.findIndex((level) => level.id === "Z3");
  const harbourBench = {known: new Map(), asked: new Map()};

  /**
   * @param {string} key an agent's session key.
   * @param {string} agent its name as the usage rows carry it.
   * Reads the tools and skills the agent used in the last hour (HarbourBench.queries()) and repaints when its lit
   * tools changed; an answer that fails counts as none used.
   */
  async function harbourBenchRead(key, agent) {
    harbourBench.asked.set(key, Date.now());
    const answers = await Promise.all(HarbourBench.queries(agent, Date.now() / 1000).map((url) => getJson(url)));
    const found = HarbourBench.lit(...answers.map((result) => (result.ok ? result.data : null)));
    const before = harbourBench.known.get(key);
    harbourBench.known.set(key, found);
    if (!before || [...before.lit].sort().join() !== [...found.lit].sort().join()) {
      harbourPaint();
    }
  }

  /**
   * Asks for the usage of every agent whose tool board lies in view while the camera stands at the workbench level,
   * each at most once per HARBOUR_BENCH_MS; nothing at a coarser level, so only the visible area loads this data.
   */
  function harbourBenchLook() {
    const view = harbourView;
    if (!view.scene || !view.cam || view.level < HARBOUR_BENCH_LEVEL) {
      return;
    }
    const rect = HarbourCamera.view(view.cam, view.size);
    const now = Date.now();
    view.scene.entities.filter((one) => one.id.startsWith("tools:") && HarbourCamera.meets(one.box, rect) && now - (harbourBench.asked.get(one.principals[0]) || 0) > HARBOUR_BENCH_MS)
      .forEach((one) => {
        const worker = harbourEntity(one.owner);
        harbourBenchRead(one.principals[0], worker ? worker.label : one.principals[0]);
      });
  }

  /**
   * @param {Object} payload the Harbour's "open" event {entity, node}.
   * Opens the Leaks page for the coast guard, the Match deck for a workpiece and the task sheet of an entity with a
   * task: a notebook, a ticker or a pilot cutter; leaves every other entity alone.
   */
  function harbourRestOpen({entity}) {
    if (entity.id === HarbourLayout.GUARD) {
      go("leaks", null);
    } else if (entity.id.startsWith("diff:")) {
      go("match", null);
    } else if (typeof entity.task === "string" && entity.task) {
      openTaskOf(entity.task);
    }
  }

  new Set(Object.values(HarbourLayout.CI_TONES)).forEach((tone) => HarbourRegistry.register("paint", {id: `${HarbourLayout.PENNANT}-${tone}`, draw: harbourRestPennant(tone)}));
  HarbourRegistry.register("paint", {id: HarbourLayout.QUERY, draw: harbourRestQuery});
  HarbourRegistry.register("event", {id: "rest-open", on: "open", run: harbourRestOpen});
  HarbourRegistry.register("entities", {id: "bench", entities: (model, scene) => HarbourBench.entities(model, scene, HARBOUR_SPRITES)});
  HarbourRegistry.register("sprites", {id: "bench", sprites: (model, scene) => HarbourBench.sprites(model, scene, HARBOUR_SPRITES)});
  HarbourRegistry.register("tween", {id: "bench-tools", at: (sprite) => HarbourBench.look(sprite, harbourBench.known)});
  ["camera", "state"].forEach((name) => HarbourRegistry.register("event", {id: `bench-${name}`, on: name, run: harbourBenchLook}));
