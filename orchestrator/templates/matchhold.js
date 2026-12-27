const MatchHold = (() => {
  "use strict";
  const {STAMP} = typeof NeedsYou === "object" ? NeedsYou : require("./needsyou.js");
  const HOLD_WORDS = `${STAMP.symbol} ${STAMP.label}: S and W leave this card in front; Later puts it aside`;

  /**
   * @param {object|null} card the front Match card.
   * @param {Set<string>} skipped the ids of the needs-you cards the operator put aside with Later (matchView.needSkipped).
   * @param {Function} tell takes HOLD_WORDS and shows them as a notice.
   * @returns {boolean} whether S and W leave card in front (277 decision 5 over 246 decision 2): a needs-you card not
   * put aside; tell then took HOLD_WORDS.
   */
  function holdsFront(card, skipped, tell) {
    const held = Boolean(card) && card.blocked_kind === "needs_you" && !skipped.has(card.id);
    if (held) {
      tell(HOLD_WORDS);
    }
    return held;
  }

  return {HOLD_WORDS, holdsFront};
})();
if (typeof module === "object" && module.exports) {
  module.exports = MatchHold;
}
