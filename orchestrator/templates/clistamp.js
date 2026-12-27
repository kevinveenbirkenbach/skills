const CliStamp = (() => {
  "use strict";
  const STATES = {running: "RUNNING", queued: "QUEUED"};

  /**
   * @param {?number} since the CLI mark's start in epoch seconds.
   * @param {number} now the time now in epoch seconds.
   * @returns {?number} the whole minutes since then, never below 0; null without a start.
   */
  const minutes = (since, now) => (Number.isFinite(since) ? Math.max(0, Math.floor((now - since) / 60)) : null);

  /**
   * @param {Object} item an inbox item or a Match card with blocked_by, cli_state and cli_since (263).
   * @param {number} now the time now in epoch seconds.
   * @returns {?Object} {state, word, note, label} while a CLI mark holds it: state running or queued, word RUNNING or
   * QUEUED, note "in CLI · N min" and label the full sentence for a tooltip and a screen reader; null otherwise.
   */
  function of(item, now) {
    if (!item || item.blocked_by !== "cli" || !Object.hasOwn(STATES, item.cli_state)) {
      return null;
    }
    const age = minutes(item.cli_since, now);
    const note = age === null ? "in CLI" : `in CLI · ${age} min`;
    const label = `${STATES[item.cli_state]} in CLI${age === null ? "" : ` for ${age} min`}: a terminal runs it, so the hub refuses its release`;
    return {state: item.cli_state, word: STATES[item.cli_state], note, label};
  }

  return {STATES, minutes, of};
})();
if (typeof module === "object" && module.exports) {
  module.exports = CliStamp;
}
