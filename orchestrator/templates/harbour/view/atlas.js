const HarbourAtlas = (() => {
  "use strict";
  const ROUTE = "/harbour/atlas";
  const LAMPS = "lamps";
  const URL_PATTERN = /^\/harbour\/atlas\/(z\d)\/([a-z0-9-]+)(?:\.lamps)?\.[0-9a-f]+\.[a-z]+$/;
  const PIXELS = 16e6;
  const BUDGET_MS = 8;

  /**
   * @param {Object} entry a sprites.json sprite.
   * @param {number} level the camera's level index.
   * @param {Object[]} levels sprites.json levels.
   * @returns {string|null} the level id of the art the sprite shows at that level: the finest it lists at or above
   * it; null while the sprite is too fine to show, as a worker on the bay.
   */
  function levelFor(entry, level, levels) {
    const listed = entry.levels.map((id) => levels.findIndex((one) => one.id === id)).filter((at) => at >= 0 && at <= level);
    return listed.length ? levels[Math.max(...listed)].id : null;
  }

  /**
   * @param {Object} entry a sprites.json sprite.
   * @param {string} levelId a level id such as Z1.
   * @param {boolean} lamps its lamp layer instead of its art.
   * @param {string} format the table's picture format, table.art.format.
   * @returns {string|null} the picture's URL on the hub with its content hash; null when the table lists no such
   * picture.
   */
  function url(entry, levelId, lamps, format) {
    const art = (entry.art || {})[levelId];
    const hash = art && art[lamps ? LAMPS : "hash"];
    return hash ? `${ROUTE}/${levelId.toLowerCase()}/${entry.name}${lamps ? `.${LAMPS}` : ""}.${hash}.${format}` : null;
  }

  /**
   * @param {string} address a requested URL or path.
   * @returns {Object|null} {level, name} of an atlas picture or lamp layer URL, level as an id such as Z1; null for any
   * other URL.
   */
  function parse(address) {
    const found = URL_PATTERN.exec(new URL(address, "http://hub").pathname);
    return found ? {level: found[1].toUpperCase(), name: found[2]} : null;
  }

  /**
   * @param {Object[]} sprites the scene's sprites.
   * @param {Object} rect the camera's view() rectangle.
   * @param {number} level the camera's level index.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} {key, url, lamps, name, level} once per picture a sprite inside rect may show at that level, in
   * sprite order: url its art, lamps its lamp layer or null, url null when the table lists no picture for it; the
   * run-time painted sprites need none. The list only offers the pictures; store() fetches one when a frame first
   * draws it.
   */
  function tiles(sprites, rect, level, table) {
    const index = new Map(table.sprites.map((entry) => [entry.name, entry]));
    const found = new Map();
    for (const sprite of sprites) {
      const entry = sprite.sprite && index.get(sprite.sprite);
      const shown = entry && HarbourCamera.meets(sprite, rect) ? levelFor(entry, level, table.levels) : null;
      const key = `${shown}/${sprite.sprite}`;
      if (shown && !found.has(key)) {
        found.set(key, {key, url: url(entry, shown, false, table.art.format), lamps: url(entry, shown, true, table.art.format), name: sprite.sprite, level: shown});
      }
    }
    return [...found.values()];
  }

  /**
   * @param {string} address a picture URL.
   * @returns {Promise} the decoded picture, from the hub's own route: fetched, then drawn from a blob URL.
   */
  async function fetched(address) {
    const response = await fetch(address, {cache: "default"});
    if (!response.ok) {
      throw new Error(`${address}: ${response.status}`);
    }
    const link = URL.createObjectURL(await response.blob());
    try {
      const image = new Image();
      image.src = link;
      await image.decode();
      return image;
    } finally {
      URL.revokeObjectURL(link);
    }
  }

  /**
   * @param {number} width pixels.
   * @param {number} height pixels.
   * @returns {HTMLCanvasElement} a blank canvas of that size.
   */
  const canvasOf = (width, height) => Object.assign(document.createElement("canvas"), {width, height});

  /**
   * @param {Function} [source] (url) => Promise of a drawable picture; fetched() when left out, a fake in a probe.
   * @param {Function} [make] (width, height) => a canvas; canvasOf() when left out.
   * @param {Function} [clock] () => milliseconds, for the tint budget.
   * @returns {Object} a picture store: want(list, ready) offers tiles()'s list, and the first image() of an offered key
   * loads its picture and lamp layer; ready() is called as each lands, a picture the list or the hub lacks told once
   * through HarbourRegistry.tell; light(tint) starts a frame with HarbourTint.at()'s tint and opens its budget;
   * image(key, haze) the picture tinted and hazed, cached by tint and haze: a frame tints for BUDGET_MS at most, then
   * shows the last tint of a picture, or nothing, and behind() says so; image() is the raw picture while no tint is
   * set; failed() the keys whose load failed; release() lets every decoded and tinted picture go, forgets the failed
   * keys and drops each load still under way when it lands, so the next draw loads again. The decoded and the
   * tinted pictures each keep to PIXELS pixels, least recently drawn out first, beyond it only by the pictures drawn in
   * the current frame; a decoded picture let go loads again when drawn again.
   */
  function store(source = fetched, make = canvasOf, clock = () => performance.now()) {
    const offered = new Map();
    const loaded = new Map();
    const asked = new Set();
    const broken = new Set();
    const tinted = new Map();
    const latest = new Map();
    const light = {tint: null, haze: [0, 0, 0], spent: 0, behind: false, frame: 0};
    const held = new Map([[loaded, 0], [tinted, 0]]);
    const lost = (key, why) => {
      broken.add(key);
      HarbourRegistry.tell("picture", key, why);
    };
    const touch = (cache, id) => {
      const entry = cache.get(id);
      cache.delete(id);
      cache.set(id, Object.assign(entry, {frame: light.frame}));
      return entry;
    };
    const keep = (cache, id, entry, gone) => {
      cache.set(id, {...entry, frame: light.frame});
      held.set(cache, held.get(cache) + entry.pixels);
      for (const [old, kept] of cache) {
        if (held.get(cache) <= PIXELS || kept.frame === light.frame) {
          break;
        }
        cache.delete(old);
        held.set(cache, held.get(cache) - kept.pixels);
        gone(old, kept);
      }
    };
    let released = 0;
    const load = (tile) => {
      const round = released;
      asked.add(tile.key);
      if (!tile.url) {
        lost(tile.key, "the atlas list has no picture for it");
        return;
      }
      Promise.all([source(tile.url), tile.lamps ? source(tile.lamps) : null]).then(([art, lamps]) => {
        if (round !== released) {
          return;
        }
        const pixels = art.width * art.height * (lamps ? 2 : 1);
        keep(loaded, tile.key, {art, lamps, pixels}, (key) => asked.delete(key));
        tile.ready(tile);
      }, (error) => {
        if (round === released) {
          lost(tile.key, error);
        }
      });
    };
    const paint = (pair, haze) => {
      const {width, height} = pair.art;
      const canvas = make(width, height);
      const ctx = canvas.getContext("2d", {willReadFrequently: true});
      let lamps = null;
      if (pair.lamps) {
        ctx.drawImage(pair.lamps, 0, 0, width, height);
        lamps = ctx.getImageData(0, 0, width, height).data;
        ctx.clearRect(0, 0, width, height);
      }
      ctx.drawImage(pair.art, 0, 0);
      const art = ctx.getImageData(0, 0, width, height);
      HarbourTint.pixels(art.data, lamps, light.tint, haze, light.haze);
      ctx.putImageData(art, 0, 0);
      return canvas;
    };
    const forget = (id, entry) => {
      if (latest.get(entry.slot) === entry.canvas) {
        latest.delete(entry.slot);
      }
    };
    return {
      image(key, haze = 0) {
        if (!loaded.has(key)) {
          if (offered.has(key) && !asked.has(key)) {
            load(offered.get(key));
          }
          return null;
        }
        const pair = touch(loaded, key);
        if (!light.tint) {
          return pair.art;
        }
        const slot = `${key}|${haze}`;
        const id = `${slot}|${light.tint.key}`;
        if (tinted.has(id)) {
          return touch(tinted, id).canvas;
        }
        if (light.spent >= BUDGET_MS) {
          light.behind = true;
          return latest.get(slot) || null;
        }
        const start = clock();
        const canvas = paint(pair, haze);
        light.spent += clock() - start;
        latest.set(slot, canvas);
        keep(tinted, id, {canvas, slot, pixels: canvas.width * canvas.height}, forget);
        return canvas;
      },
      want(list, ready) {
        list.filter((tile) => !offered.has(tile.key)).forEach((tile) => offered.set(tile.key, {...tile, ready}));
      },
      light(tint) {
        Object.assign(light, {tint, haze: tint ? tint.sky[1] : [0, 0, 0], spent: 0, behind: false, frame: light.frame + 1});
      },
      behind: () => light.behind,
      failed: () => [...broken],
      release() {
        released += 1;
        [asked, broken, loaded, tinted, latest].forEach((cache) => cache.clear());
        held.set(loaded, 0);
        held.set(tinted, 0);
      },
    };
  }

  return {ROUTE, PIXELS, BUDGET_MS, levelFor, url, parse, tiles, fetched, store};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourAtlas;
}
