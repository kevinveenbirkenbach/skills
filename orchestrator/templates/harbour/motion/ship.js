const HarbourShip = (() => {
  "use strict";
  const STAGES = ["ship-keel", "ship-ribs", "ship-hull", "ship-masts", "ship-sails"];
  const SAILING = "ship-sailing";
  const HULL_FRAMED = 2;
  const HULL_PLANKED = 3;
  const GREEN = "green";
  const SAIL_S = 8;
  const SLIDE = 0.25;
  const SINK = 4;
  const DRIFT = 48;
  const FADE = 0.3;
  const UNKNOWN_ALPHA = 0.45;

  const list = (value) => (Array.isArray(value) ? value : []);
  const ease = (p) => p * p * (3 - 2 * p);

  /**
   * @param {string|null} milestone keel, hull, masts, sails or null.
   * @param {number} merged the pull requests merged into the next release.
   * @returns {string|null} the ship art of the milestone: the hull shows its ribs until HULL_PLANKED merges plank it.
   */
  function spriteOf(milestone, merged) {
    const art = {keel: "ship-keel", hull: merged >= HULL_PLANKED ? "ship-hull" : "ship-ribs", masts: "ship-masts", sails: "ship-sails"};
    return milestone ? art[milestone] : null;
  }

  /**
   * @param {Object|undefined} release one repository's entry of the Harbour view's releases: merged [seconds], changelog
   * [seconds], gates [[seconds, ok]], ci {state, ts} of the default branch or null while unknown, tags [[seconds,
   * version]], each list by time.
   * @param {number} t the moment, seconds.
   * @returns {Object} {milestone, sprite, merged, changelog, gate, ci, tag}: the next release's ship at t, built from
   * what happened after the last tag at or before t (tag {ts, version} or null); each milestone needs the one before
   * it: keel the first merged pull request, hull HULL_FRAMED of them, masts the changelog written, sails the last gate
   * green and the default branch's CI green as known at t; an empty slipway (milestone null) holds nothing to release.
   */
  function stage(release, t) {
    const entry = release || {};
    const tags = list(entry.tags).filter((tag) => tag[0] <= t);
    const last = tags.length ? tags[tags.length - 1] : null;
    const tag = last ? {ts: last[0], version: String(last[1] || "")} : null;
    const after = (ts) => ts <= t && (!tag || ts > tag.ts);
    const merged = list(entry.merged).filter(after).length;
    const changelog = list(entry.changelog).some(after);
    const gates = list(entry.gates).filter((gate) => after(gate[0]));
    const gate = gates.length > 0 && gates[gates.length - 1][1] === true;
    const ci = Boolean(entry.ci) && entry.ci.state === GREEN && typeof entry.ci.ts === "number" && entry.ci.ts <= t;
    const reached = [merged > 0, merged >= HULL_FRAMED, changelog, gate && ci];
    const climbed = reached.findIndex((holds) => !holds);
    const milestone = [null, "keel", "hull", "masts", "sails"][climbed < 0 ? reached.length : climbed];
    return {milestone, sprite: spriteOf(milestone, merged), merged, changelog, gate, ci, tag};
  }

  /**
   * @param {Object|null} tag stage()'s tag.
   * @param {number} start the second the tag's motion began.
   * @param {number} t the moment, seconds.
   * @param {number} span the seconds of the moment's clock the sail-off lasts, SAIL_S at least.
   * @returns {Object|null} {version, p} while the tagged ship sails off with the version on its flag, p the share of
   * span done; null before the tag and once it sailed.
   */
  function departure(tag, start, t, span) {
    const lasts = Math.max(SAIL_S, span);
    if (!tag || t < start || t >= start + lasts) {
      return null;
    }
    return {version: tag.version, p: (t - start) / lasts};
  }

  /**
   * @param {number} p the departure's share done, 0 to 1.
   * @returns {Object} {dx, dy, alpha}: the sailing ship's offset from its slipway in world units: it slides SINK units
   * down into the water over the first SLIDE share, then sails DRIFT units out to the right and fades over the last
   * FADE share.
   */
  function course(p) {
    const slide = ease(Math.min(1, p / SLIDE));
    const sail = ease(Math.max(0, (p - SLIDE) / (1 - SLIDE)));
    return {dx: DRIFT * sail, dy: SINK * slide, alpha: p <= 1 - FADE ? 1 : Math.max(0, (1 - p) / FADE)};
  }

  /**
   * @param {Object} pier a layout pier {repo, slipway {x, y, w, h}}.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} one sprite per ship art, scaled together into the slipway with the keel on its floor and
   * centred on it, each bound to release:<repo> and lit with the pier.
   */
  function sprites(pier, table) {
    const index = new Map(table.sprites.map((entry) => [entry.name, entry]));
    const names = [...STAGES, SAILING];
    const widest = Math.max(...names.map((name) => index.get(name).world[0]));
    const tallest = Math.max(...names.map((name) => index.get(name).world[1]));
    const slip = pier.slipway;
    const k = Math.min(slip.w / widest, slip.h / tallest);
    const state = `release:${pier.repo}`;
    return names.map((name) => {
      const entry = index.get(name);
      const [w, h] = [entry.world[0] * k, entry.world[1] * k];
      return {id: `${state}/${name}`, sprite: name, state, entity: `repo:${pier.repo}`, x: slip.x + (slip.w - w) / 2, y: slip.y + slip.h - h, w, h, depth: entry.depth, face: null, repo: pier.repo};
    });
  }

  /**
   * @param {Object} sprite one of sprites()'s sprites.
   * @param {Object} view {stage, departure, unknown} of its repository at the moment, unknown while the hub does not
   * know the release state and the ship is the last one it knew.
   * @returns {Object|null} its tween step: null for the art of the current milestone, faded to UNKNOWN_ALPHA while
   * unknown, the course() while the tagged ship sails off, otherwise hidden without asking for frames.
   */
  function look(sprite, view) {
    if (sprite.sprite === SAILING && view.departure) {
      return course(view.departure.p);
    }
    if (sprite.sprite !== view.stage.sprite) {
      return {alpha: 0, still: true};
    }
    return view.unknown ? {alpha: UNKNOWN_ALPHA, still: true} : null;
  }

  return {STAGES, SAILING, HULL_FRAMED, HULL_PLANKED, SAIL_S, UNKNOWN_ALPHA, stage, departure, course, sprites, look};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourShip;
}
