const HarbourCamera = (() => {
  "use strict";
  const MARGIN = 0.96;
  const FLIGHT_MS = 450;
  const STEP = 1.25;

  /**
   * @param {Object} world {w, h} in world units.
   * @param {Object} viewport {w, h} in CSS pixels.
   * @returns {number} the scale, CSS pixels per world unit, that shows the whole bay.
   */
  const fitScale = (world, viewport) => MARGIN * Math.min(viewport.w / world.w, viewport.h / world.h);

  /**
   * @param {Object} world {w, h}.
   * @param {Object} viewport {w, h}.
   * @returns {Object} the camera {x, y, scale} on the whole bay: its centre at the world's centre.
   */
  const fit = (world, viewport) => ({x: world.w / 2, y: world.h / 2, scale: fitScale(world, viewport)});

  /**
   * @param {Object[]} levels sprites.json levels, each {id, from, home}.
   * @param {number} scale a camera scale.
   * @returns {number} the index of the zoom level the scale lies in: the last one whose from it reaches.
   */
  const levelOf = (levels, scale) => levels.reduce((found, level, at) => (scale >= level.from ? at : found), 0);

  /**
   * @param {Object[]} levels sprites.json levels.
   * @param {number} at a level index.
   * @param {number} fitted fitScale() of the bay, the home of Z0.
   * @returns {number} the scale a jump to that level lands on.
   */
  const homeOf = (levels, at, fitted) => (levels[at].home === null ? Math.min(fitted, levels[Math.min(1, levels.length - 1)].from * MARGIN) : levels[at].home);

  /**
   * @param {Object} cam {x, y, scale}.
   * @param {Object} world {w, h}.
   * @param {Object} viewport {w, h}.
   * @param {number} max the deepest scale, sprites.json max.
   * @returns {Object} cam with its scale between the bay and max and its centre kept inside the world; an axis the view
   * overfills centres on the world.
   */
  function clamp(cam, world, viewport, max) {
    const scale = Math.min(max, Math.max(Math.min(fitScale(world, viewport), max), cam.scale));
    const axis = (centre, span, size) => (span >= size ? size / 2 : Math.min(size - span / 2, Math.max(span / 2, centre)));
    return {x: axis(cam.x, viewport.w / scale, world.w), y: axis(cam.y, viewport.h / scale, world.h), scale};
  }

  /**
   * @param {Object} cam {x, y, scale}.
   * @param {Object} viewport {w, h}.
   * @returns {Object} the world rectangle the camera shows: {x0, y0, x1, y1}.
   */
  function view(cam, viewport) {
    const [hw, hh] = [viewport.w / 2 / cam.scale, viewport.h / 2 / cam.scale];
    return {x0: cam.x - hw, y0: cam.y - hh, x1: cam.x + hw, y1: cam.y + hh};
  }

  const toScreen = (cam, viewport, x, y) => [(x - cam.x) * cam.scale + viewport.w / 2, (y - cam.y) * cam.scale + viewport.h / 2];
  const toWorld = (cam, viewport, sx, sy) => [cam.x + (sx - viewport.w / 2) / cam.scale, cam.y + (sy - viewport.h / 2) / cam.scale];

  /**
   * @param {Object} cam {x, y, scale}.
   * @param {number} factor the scale change, above 1 closer.
   * @param {number} sx the screen x the zoom keeps in place, CSS pixels from the viewport's left.
   * @param {number} sy the screen y it keeps in place.
   * @param {Object} viewport {w, h}.
   * @returns {Object} the camera after the zoom; clamp() it.
   */
  function zoomAt(cam, factor, sx, sy, viewport) {
    const [wx, wy] = toWorld(cam, viewport, sx, sy);
    const scale = cam.scale * factor;
    return {x: wx - (sx - viewport.w / 2) / scale, y: wy - (sy - viewport.h / 2) / scale, scale};
  }

  /**
   * @param {Object} cam {x, y, scale}.
   * @param {number} sx the double-clicked screen x.
   * @param {number} sy the double-clicked screen y.
   * @param {Object} context {viewport, world, levels}.
   * @param {boolean} up one level out instead of in.
   * @returns {Object} the camera one level deeper (or higher) centred on the clicked point; Z3 and Z0 stay where they
   * are; clamp() it.
   */
  function jump(cam, sx, sy, context, up) {
    const {viewport, world, levels} = context;
    const at = levelOf(levels, cam.scale);
    const next = Math.min(levels.length - 1, Math.max(0, at + (up ? -1 : 1)));
    if (next === at) {
      return cam;
    }
    const [x, y] = toWorld(cam, viewport, sx, sy);
    return {x, y, scale: homeOf(levels, next, fitScale(world, viewport))};
  }

  /**
   * @param {Object} box a world box {x, y, w, h}.
   * @param {number} scale the scale to show it at.
   * @returns {Object} the camera centred on the box at scale.
   */
  const frame = (box, scale) => ({x: box.x + box.w / 2, y: box.y + box.h / 2, scale});

  /**
   * @param {Object} from the camera a flight starts at.
   * @param {Object} to the camera it ends at.
   * @param {number} t the flight's share done, 0 to 1.
   * @returns {Object} the camera between them: centre linear, scale geometric, eased in and out.
   */
  function mix(from, to, t) {
    const k = t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t);
    return {x: from.x + (to.x - from.x) * k, y: from.y + (to.y - from.y) * k, scale: from.scale * Math.pow(to.scale / from.scale, k)};
  }

  /**
   * @param {Object} box a world box {x, y, w, h}.
   * @param {Object} rect a view() rectangle.
   * @returns {boolean} whether any part of the box shows.
   */
  const meets = (box, rect) => box.x < rect.x1 && box.x + box.w > rect.x0 && box.y < rect.y1 && box.y + box.h > rect.y0;

  return {FLIGHT_MS, STEP, fitScale, fit, levelOf, homeOf, clamp, view, toScreen, zoomAt, jump, frame, mix, meets};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourCamera;
}
