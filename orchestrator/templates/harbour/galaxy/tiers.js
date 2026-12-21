const HarbourGalaxyTiers = (() => {
  "use strict";
  const ORDER = ["low", "medium", "high", "ultra"];
  const AUTO = "auto";
  const MAP = "map";
  const SHADOWS = ["none", "blob", "map", "soft"];
  const TIERS = {
    low: {pixelRatio: 1, shadows: "none", edges: false, figures: 4, near: 8, triangles: 150000, texture: 512, budget: 33.4},
    medium: {pixelRatio: 1.5, shadows: "blob", edges: false, figures: 8, near: 15, triangles: 400000, texture: 1024, budget: 22.2},
    high: {pixelRatio: 2, shadows: "map", edges: true, figures: 16, near: 30, triangles: 1200000, texture: 1024, budget: 16.7},
    ultra: {pixelRatio: Infinity, shadows: "soft", edges: true, figures: 32, near: 50, triangles: 2500000, texture: 1024, budget: 16.7},
  };
  const BUDGETS = {building: 20000, interior: 30000, station: 25000, figure: 15000, ship: 12000, machine: 8000, kit: 3000};
  const LODS = [1, 0.5, 0.15];
  const SOFTWARE = /swiftshader|llvmpipe|softpipe|software|basic render|offscreen/i;
  const NVIDIA = /\b(?:rtx|gtx)\b/i;
  const INTEL = /\b(?:iris|uhd)\b/i;
  const STEP_DOWN = {windowMs: 5000, over: 1.25};
  const HEAT = {margin: 5, fps: 30};
  const IDLE_MS = 10000;
  const QUIET_TIERS = ["low", "medium"];
  const RELEASE_MS = 60000;

  const finite = (value) => typeof value === "number" && Number.isFinite(value);

  /**
   * @param {string} tier a tier of ORDER.
   * @returns {string} the tier one below, low for low.
   */
  const down = (tier) => ORDER[Math.max(0, ORDER.indexOf(tier) - 1)];

  /**
   * @param {number[]} values frame times in milliseconds.
   * @returns {number} their median, 0 for none.
   */
  function median(values) {
    const sorted = values.filter(finite).sort((a, b) => a - b);
    if (!sorted.length) {
      return 0;
    }
    const middle = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  }

  /**
   * @param {string|null} renderer the WebGL renderer's name as the context reports it, null when it reports none.
   * @returns {string} the tier detection starts on (408 decision 5): MAP for a software renderer, which opens the
   * pseudo-3D map instead, high for an NVIDIA RTX or GTX, low for an Intel Iris or UHD, medium for any other hardware
   * renderer and an unnamed one; ultra never.
   */
  function detect(renderer) {
    const name = typeof renderer === "string" ? renderer : "";
    if (SOFTWARE.test(name)) {
      return MAP;
    }
    return NVIDIA.test(name) ? "high" : INTEL.test(name) ? "low" : "medium";
  }

  /**
   * @param {string} tier the detected tier.
   * @param {number[]} frames the frame times of the two-second probe scene, milliseconds.
   * @returns {string} the tier to start on: one lower when the probe's median exceeds the tier's budget.
   */
  const probe = (tier, frames) => (median(frames) > TIERS[tier].budget ? down(tier) : tier);

  /**
   * @param {string} stored the choice kept in this browser: AUTO or a tier of ORDER.
   * @param {string} detected detect()'s tier after the probe; MAP for a software renderer.
   * @returns {string} the tier to draw with: a manual choice wins, AUTO takes the detected tier, low when detection
   * found only software and the operator opened the galaxy anyway.
   */
  const resolve = (stored, detected) => (ORDER.includes(stored) ? stored : ORDER.includes(detected) ? detected : "low");

  /**
   * @returns {Object} a step-down watcher {start, frames}: no window begun.
   */
  const watcher = () => ({start: null, frames: []});

  /**
   * @param {Object} span watcher()'s watcher.
   * @param {string} tier the tier drawing now.
   * @param {number} now the frame's time, milliseconds.
   * @param {number} frameMs how long the frame took.
   * @returns {Object} {tier, notice}: once a window of STEP_DOWN.windowMs closes, a median above the tier's budget
   * by STEP_DOWN.over steps one tier down with notice true; otherwise the tier stays and nothing is said. It never
   * steps up (408 decision 6).
   */
  function watch(span, tier, now, frameMs) {
    if (span.start === null) {
      span.start = now;
    }
    span.frames.push(frameMs);
    if (now - span.start < STEP_DOWN.windowMs) {
      return {tier, notice: false};
    }
    const slow = median(span.frames) > STEP_DOWN.over * TIERS[tier].budget;
    Object.assign(span, {start: now, frames: []});
    return slow && tier !== ORDER[0] ? {tier: down(tier), notice: true} : {tier, notice: false};
  }

  /**
   * @param {Object|null} reading the heat reading {held, temp, cap}: whether the queue's thermal admission holds jobs,
   * the package temperature and its cap in °C; null while the hub serves none.
   * @returns {boolean} whether heat comes first now: the admission holds or the temperature is within HEAT.margin of
   * its cap (408 decision 9).
   */
  const heated = (reading) => Boolean(reading) && (reading.held === true || (finite(reading.temp) && finite(reading.cap) && reading.temp >= reading.cap - HEAT.margin));

  /**
   * @param {string} chosen the tier chosen by hand or by detection.
   * @param {Object|null} reading heated()'s reading.
   * @returns {Object} {tier, interval, heat}: under heat one tier below the chosen one and at least 1000 / HEAT.fps
   * milliseconds between frames; else the chosen tier without a cap.
   */
  function effective(chosen, reading) {
    const hot = heated(reading);
    return {tier: hot ? down(chosen) : chosen, interval: hot ? 1000 / HEAT.fps : 0, heat: hot};
  }

  /**
   * @param {string} tier the effective tier.
   * @param {number} now the frame's time, milliseconds.
   * @param {number} still when the last input or change came.
   * @param {boolean} changed whether the feed or the view changed since the last frame.
   * @param {boolean} moving whether a flight, a pan or an animation is under way.
   * @returns {boolean} whether to draw: low and medium draw only on change once nothing moved and no input came for
   * IDLE_MS (408 decision 10); high and ultra always.
   */
  const draws = (tier, now, still, changed, moving) => changed || moving || !QUIET_TIERS.includes(tier) || now - still < IDLE_MS;

  /**
   * @param {string|null} renderer the renderer's name.
   * @param {string[]} gpus the graphics chips the machine reading names.
   * @returns {boolean} whether the quality menu offers the PRIME operator row: the page draws on an Intel chip while
   * the machine has an NVIDIA one (408 decision 8).
   */
  const primeOffer = (renderer, gpus) => /intel/i.test(String(renderer || "")) && (Array.isArray(gpus) ? gpus : []).some((gpu) => /nvidia/i.test(String(gpu)));

  /**
   * @param {number|null} leftAt when the operator left a surface, null while standing on it.
   * @param {number} now the clock, milliseconds.
   * @returns {boolean} whether the surface's models are to be released: a minute after leaving (408 decision 11).
   */
  const releaseDue = (leftAt, now) => finite(leftAt) && now - leftAt >= RELEASE_MS;

  return {ORDER, AUTO, MAP, SHADOWS, TIERS, BUDGETS, LODS, STEP_DOWN, HEAT, IDLE_MS, RELEASE_MS, down, median, detect, probe, resolve, watcher, watch, heated, effective, draws, primeOffer, releaseDue};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyTiers;
}
