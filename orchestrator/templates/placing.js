const Placing = (() => {
  "use strict";
  const LAYERS = {circle: "the order of the circles", agent: "the order of the agents", prio: "its prio", wsjf: "its WSJF", name: "first in, first out", after: "the task it comes after"};
  const SHOWN = 3;
  const MINUTE = 60;

  /**
   * @param {Object|null} place {layer, text} of a task or of the task of a queue job (380), null without one.
   * @returns {string} the rank of its circle and its agent and which layer placed it, "" without a place.
   */
  const words = (place) => (place ? `${place.text}; placed by ${LAYERS[place.layer] || place.layer}` : "");

  /**
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {Object[]} the waiting jobs past the limit, the longest wait first.
   */
  const late = (jobs) => (jobs || []).filter((job) => job.status === "waiting" && job.waits_past_minutes && !job.jump).sort((a, b) => b.waited_s - a.waited_s);

  const title = (jobs) => `${jobs.length} job${jobs.length === 1 ? " waits" : "s wait"} longer than ${jobs[0].waits_past_minutes} min`;

  /**
   * @param {Object} job a job of late().
   * @param {string} blocker what it waits for, in words.
   * @returns {string} the line of the warning: the job, its wait and its blocker.
   */
  const line = (job, blocker) => `${job.id} has waited ${Math.floor(job.waited_s / MINUTE)} min: ${blocker}`;

  /**
   * @param {Object[]} circles the circles of the page, each with its id.
   * @param {string[]} ranked the order the operator signed.
   * @returns {string[]} every circle once: the ranked ones first, then the others as the page lists them.
   */
  function order(circles, ranked) {
    const there = circles.map((circle) => circle.id);
    return [...ranked.filter((id) => there.includes(id)), ...there.filter((id) => !ranked.includes(id))];
  }

  /**
   * @param {string[]} ids an order.
   * @param {string} id the circle that moves.
   * @param {number} by -1 up, 1 down.
   * @returns {string[]} the order after it, the same one at an end.
   */
  function moved(ids, id, by) {
    const at = ids.indexOf(id);
    const to = at + by;
    if (at < 0 || to < 0 || to >= ids.length) {
      return ids;
    }
    const after = [...ids];
    [after[at], after[to]] = [after[to], after[at]];
    return after;
  }

  return {SHOWN, words, late, title, line, order, moved};
})();
if (typeof module === "object") {
  module.exports = Placing;
}
