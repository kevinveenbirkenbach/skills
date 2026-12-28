from __future__ import annotations

INIT = """() => {
  performance.setResourceTimingBufferSize(5000);
  const lens = @LENS@;
  window.harbourLens = lens;
  const pass = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = String(typeof input === "string" ? input : input.url);
    const response = await pass(input, init);
    if (!url.startsWith("/api/state")) {
      return response;
    }
    const real = await response.json();
    const graph = real.graph || {};
    const merged = {...real, graph: {...graph, everyone: [...(graph.everyone || graph.nodes || []), ...lens.nodes]}, presence: {...(real.presence || {}), ...lens.presence},
      tasks: [...(real.tasks || []), ...lens.tasks], queue_jobs: lens.jobs, badges: {...(real.badges || {}), ...(lens.badges || {})}, belts: {...(real.belts || {}), ...(lens.belts || {})}};
    return new Response(JSON.stringify(merged), {status: 200, headers: {"Content-Type": "application/json"}});
  };
  const spy = window.setInterval(() => {
    if (typeof HarbourRegistry === "object") {
      window.clearInterval(spy);
      HarbourRegistry.register("event", {id: "e2e-scene", on: "scene", run: ({scene}) => {
        window.harbourSeen = scene;
      }});
      @EXTRA@
    }
  }, 5);
}"""
BROKEN = """
      const boom = (what) => () => {
        throw new Error(`e2e ${what} boom`);
      };
      HarbourRegistry.register("event", {id: "e2e-boom", on: "state", run: boom("event")});
      HarbourRegistry.register("overlay", {id: "e2e-boom", update: boom("overlay")});
      HarbourRegistry.register("layer", {id: "e2e-boom", depth: 0, draw: boom("layer")});
      HarbourRegistry.register("tween", {id: "e2e-boom", at: boom("tween")});
      HarbourRegistry.register("sprites", {id: "e2e-boom", sprites: boom("sprites")});
      HarbourRegistry.register("sprites", {id: "e2e-unbound", sprites: () => [{id: "e2e/unbound", sprite: "hills", x: 0, y: 0, w: 1, h: 1, depth: 0}]});
"""
BROKEN_IDS = ["event e2e-boom", "overlay e2e-boom", "layer e2e-boom", "tween e2e-boom", "sprites e2e-boom", "sprites e2e-unbound"]
CLOSES = """
      HarbourRegistry.register("event", {id: "e2e-close", on: "close", run: ({hidden}) => {
        window.harbourClosed = [...(window.harbourClosed || []), hidden];
      }});
"""
FRAME = """
  const painting = () => {
    if (!window.harbourPainting) {
      window.harbourPainting = {count: 0, at: 0, layer: null, cam: null, viewport: null, level: -1};
      HarbourRegistry.register("overlay", {id: "e2e-painting", update: (layer, frame) => Object.assign(window.harbourPainting,
        {count: window.harbourPainting.count + 1, at: performance.now(), layer, cam: frame.cam, viewport: frame.viewport, level: frame.level})});
      document.dispatchEvent(new Event("visibilitychange"));
    }
    return window.harbourPainting;
  };
  const paced = (paints) => painted(paints * Math.ceil(60 / HarbourPace.HOT_FPS), "the harbour paints once in so many frames");
  const redrawn = async (act) => {
    const from = painting().count;
    act();
    return e2eWaits.untilTurned(() => painting().count > from, 8000, () => painted(1));
  };
  const quiet = () => e2eWaits.until(async () => {
    const from = painting().count;
    await rest();
    await paced(4);
    return painting().layer && painting().layer.isConnected && painting().count === from && "quiet";
  }, 8000);
  const busy = async () => {
    const from = painting().count;
    await paced(4);
    return painting().count - from >= 3;
  };
"""
KIT = FRAME + """
  const screen = () => document.querySelector("#main .harbour-screen");
  const stage = () => document.querySelector("#main .harbour-stage");
  const spots = () => all("#main .harbour-spot");
  const spotOf = (id) => document.querySelector(`#main .harbour-spot[data-entity="${CSS.escape(id)}"]`);
  const frames = (count) => new Promise((resolve) => {
    let left = count;
    const tick = () => {
      left -= 1;
      if (left <= 0) {
        resolve();
      } else {
        requestAnimationFrame(tick);
      }
    };
    requestAnimationFrame(tick);
  });
  const settled = quiet;
  const ready = async () => {
    await screenShown(8000);
    const seeded = await until(() => spotOf("agent:e2e-ann") && window.harbourSeen && window.harbourSeen.entities.some((one) => one.id === "agent:e2e-ann"), 25000);
    await settled();
    return Boolean(seeded);
  };
  const levels = () => HARBOUR_SPRITES.levels;
  const levelAt = () => painting().level;
  const levelId = () => levels()[levelAt()].id;
  const scaleAt = () => painting().cam.scale;
  const viewAt = () => HarbourCamera.view(painting().cam, painting().viewport);
  const local = (node) => {
    const box = node.getBoundingClientRect();
    const frame = stage().getBoundingClientRect();
    return [box.left + box.width / 2 - frame.left, box.top + box.height / 2 - frame.top];
  };
  const at = (x, y, extra) => {
    const frame = stage().getBoundingClientRect();
    return {clientX: frame.left + x, clientY: frame.top + y, bubbles: true, cancelable: true, ...extra};
  };
  const wheel = (deltaY, x, y) => stage().dispatchEvent(new WheelEvent("wheel", at(x, y, {deltaY, deltaMode: 0})));
  const dblclick = (x, y, shiftKey) => stage().dispatchEvent(new MouseEvent("dblclick", at(x, y, {shiftKey})));
  const key = (name) => stage().dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const perPixel = -Math.log(HarbourInput.factorOf(1, 0));
  const zoomTo = (scale, x, y) => wheel(-Math.log(scale / scaleAt()) / perPixel, x, y);
  const asked = () => performance.getEntriesByType("resource").map((entry) => HarbourAtlas.parse(entry.name)).filter(Boolean).map((tile) => `${tile.level}/${tile.name}`);
  const tileKeys = (rect, level, grow) => {
    const ids = levels().map((one) => one.id);
    const entries = new Map(HARBOUR_SPRITES.sprites.map((entry) => [entry.name, entry]));
    const keys = new Set();
    for (const sprite of window.harbourSeen.sprites) {
      const entry = sprite.sprite ? entries.get(sprite.sprite) : null;
      const overlaps = sprite.x < rect.x1 + grow && sprite.x + sprite.w > rect.x0 - grow && sprite.y < rect.y1 + grow && sprite.y + sprite.h > rect.y0 - grow;
      const listed = entry ? entry.levels.map((id) => ids.indexOf(id)).filter((one) => one >= 0 && one <= level) : [];
      if (overlaps && listed.length) {
        keys.add(`${ids[Math.max(...listed)]}/${sprite.sprite}`);
      }
    }
    return [...keys];
  };
  const world = () => ({x0: 0, y0: 0, x1: window.harbourSeen.world.w, y1: window.harbourSeen.world.h});
  const centre = () => [stage().clientWidth / 2, stage().clientHeight / 2];
  const entity = (id) => window.harbourSeen.entities.find((one) => one.id === id) || null;
  const kindOf = (node) => (entity(node.dataset.entity) || {kind: null}).kind;
  const within = (node) => {
    const box = node.getBoundingClientRect();
    const frame = stage().getBoundingClientRect();
    return box.left >= frame.left - 1 && box.right <= frame.right + 1 && box.top >= frame.top - 1 && box.bottom <= frame.bottom + 1;
  };
"""
RACED = """(async () => {@HELPERS@@KIT@
  const middle = (id) => [entity(id).box.x + entity(id).box.w / 2, entity(id).box.y + entity(id).box.h / 2];
  const near = spotOf("agent:e2e-cid");
  near.focus();
  await settled();
  const before = Boolean(await until(() => within(near), 4000));
  const [nx, ny] = middle("agent:e2e-cid");
  const reach = (id) => Math.hypot(middle(id)[0] - nx, middle(id)[1] - ny);
  const far = spots().map((node) => node.dataset.entity).filter(entity).reduce((best, id) => (reach(id) > reach(best) ? id : best));
  spotOf(far).focus();
  near.focus();
  await settled();
  const inside = Boolean(await until(() => within(near), 4000));
  return {far, before, inside, focus: screen().dataset.focus};
})()"""
