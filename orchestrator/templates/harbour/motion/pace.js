const HarbourPace = (() => {
  "use strict";
  const FPS = 30;
  const HOT_FPS = 10;
  const STEP_MS = 1000 / FPS;
  const SLACK_MS = 4;
  const BUDGET_MS = STEP_MS;
  const OVER = 2;
  const RISE_MS = 10000;
  const TOP = 2;

  /**
   * @returns {Object} a frame pacer: last the time its frame clock stands at, step the milliseconds per frame, streak
   * the frames in a row over budget, floor the detail level its last drop left, since when that drop happened; all
   * times in milliseconds.
   */
  const create = () => ({last: -Infinity, step: STEP_MS, streak: 0, floor: TOP, since: -Infinity});

  /**
   * @param {Object} pacer create()'s pacer, emptied again.
   */
  function reset(pacer) {
    Object.assign(pacer, create());
  }

  /**
   * @param {Object} pacer create()'s pacer.
   * @param {number|null} cpu the hub's newest CPU percent, null when unknown.
   * @param {number|null} upper the upper edge of the hub's CPU band, null when no band is in force.
   * @returns {number} the frames a second the pacer allows now: HOT_FPS while the CPU stands above the band's upper
   * edge, FPS otherwise, an unknown CPU or band included.
   */
  function throttle(pacer, cpu, upper) {
    const hot = typeof cpu === "number" && typeof upper === "number" && cpu > upper;
    pacer.step = 1000 / (hot ? HOT_FPS : FPS);
    return hot ? HOT_FPS : FPS;
  }

  /**
   * @param {Object} pacer create()'s pacer.
   * @param {number} now the moment, milliseconds.
   * @returns {number} the detail level now: 2 the full picture, 1 carriers as plain dots without trails or labels and
   * the 3D island at half the resolution without effects, 0 no motion at all; it climbs back one step per RISE_MS
   * without a drop.
   */
  const detail = (pacer, now) => Math.min(TOP, pacer.floor + Math.max(0, Math.floor((now - pacer.since) / RISE_MS)));

  /**
   * @param {Object} pacer create()'s pacer.
   * @param {number} now the animation frame's time, milliseconds.
   * @param {boolean} hidden whether the tab is hidden.
   * @returns {boolean} whether this frame draws: never in a hidden tab, else once the frame clock lags now by a step
   * less SLACK_MS; a drawn frame advances the clock by one step, so no display rate draws more frames a second than
   * the step allows, and after a pause of two steps the clock restarts at now.
   */
  function due(pacer, now, hidden) {
    if (hidden || now - pacer.last < pacer.step - SLACK_MS) {
      return false;
    }
    pacer.last = now - pacer.last > 2 * pacer.step ? now : pacer.last + pacer.step;
    return true;
  }

  /**
   * @param {Object} pacer create()'s pacer.
   * @param {number} start when the frame began, milliseconds.
   * @param {number} end when its drawing finished.
   * @returns {number} the detail level after the frame: OVER frames in a row longer than BUDGET_MS lower it one step,
   * down to 0.
   */
  function took(pacer, start, end) {
    pacer.streak = end - start > BUDGET_MS ? pacer.streak + 1 : 0;
    if (pacer.streak >= OVER) {
      pacer.floor = Math.max(0, detail(pacer, end) - 1);
      pacer.since = end;
      pacer.streak = 0;
    }
    return detail(pacer, end);
  }

  const page = create();

  return {FPS, HOT_FPS, STEP_MS, BUDGET_MS, OVER, RISE_MS, TOP, create, reset, throttle, detail, due, took, page};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourPace;
}
