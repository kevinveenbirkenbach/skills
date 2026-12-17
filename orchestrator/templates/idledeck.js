const IdleDeck = (() => {
  "use strict";
  const SLOTS = {
    pause: {glyph: "⏸", word: "Pause", hint: "Pause: the deck stops on this card until ▶; the fill shows the time to the next card"},
    play: {glyph: "▶", word: "Play", hint: "Play: the deck moves on again"},
  };

  /**
   * @param {boolean} idle whether the deck idles: two or more cards and none that needs action.
   * @param {boolean} paused whether the operator stopped its rotation.
   * @param {boolean} calm whether reduced motion holds, under which the deck never rotates.
   * @returns {string} what the Later slot holds (280): a SLOTS key, pause while the idle deck rotates, play while it is
   * paused; later, the Later button, for every other deck and under reduced motion.
   */
  function slot(idle, paused, calm) {
    if (!idle || calm) {
      return "later";
    }
    return paused ? "play" : "pause";
  }

  /**
   * @param {number} since when (epoch ms) the front card's wait began: it came to the front, or ▶ restarted it.
   * @param {number} now the time now (epoch ms).
   * @param {number} span how long (ms) the wait lasts until the next card follows.
   * @param {?number} [frozen] when (epoch ms) the operator paused the deck; the fill then stays at that moment's.
   * @returns {number} the fill of the ⏸ circle from 0 (the wait just began) to 1 (the next card follows).
   */
  function fill(since, now, span, frozen) {
    if (!(span > 0)) {
      return 0;
    }
    const at = Number.isFinite(frozen) ? frozen : now;
    return Math.min(1, Math.max(0, (at - since) / span));
  }

  const RUNNER = {glyph: "bi-person-walking", pose: "bi-person-standing", period: 1400, hint: "its job runs"};
  const RUNNING_ROWS = new Set(["runs", "needs"]);
  const RUNNING_JOBS = new Set(["queued", "running"]);

  /**
   * @param {string} released the ReleaseStates.rowState() name of the shown card's released row, "" without one.
   * @param {?Object} job the hub job of the shown card's row, null without one.
   * @returns {boolean} whether a job of the shown card runs (295): its released row runs or needs the operator, or its
   * job is queued or running.
   */
  const runs = (released, job) => RUNNING_ROWS.has(released) || Boolean(job && RUNNING_JOBS.has(job.status));

  /**
   * @param {boolean} running runs() of the shown card.
   * @returns {string[]} the icons on Accept's face (295, 393 decision 6): ✓ alone, or while a job runs the walking
   * and the standing person and no ✓, which the stylesheet swaps in steps, each pose half of RUNNER.period ms, and
   * under reduced motion holds on the walking one; Accept itself stays in its slot either way.
   */
  const acceptGlyphs = (running) => (running ? [RUNNER.glyph, RUNNER.pose] : ["bi-check-lg"]);

  return {SLOTS, RUNNER, slot, fill, runs, acceptGlyphs};
})();
if (typeof module === "object" && module.exports) {
  module.exports = IdleDeck;
}
