const ScoreRing = (() => {
  "use strict";
  const FADE_MS = 3000;
  const EDGE_PX = 8;
  const METRICS = {
    fix: ["🎯", "Fix", true], break: ["💥", "Break", false], security: ["🛡️", "Security", true], tokens: ["💸", "Tokens", null], speed: ["⏱️", "Speed", null],
    coverage: ["📉", "Coverage", true], legal: ["⚖️", "Legal", true],
  };
  const CHIPS = {fix: "fix", break: "break", security: "security", efficiency: "tokens", tokens: "tokens", speed: "speed", velocity: "speed", legal: "legal"};

  /**
   * @param {number|null} value 0 to 100, or null for none.
   * @returns {string} the CSS colour: red at 0, yellow at 50, green at 100, graded between; grey for none.
   */
  function tone(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) {
      return "hsl(0 0% 60%)";
    }
    const clamped = Math.min(100, Math.max(0, Number(value)));
    return `hsl(${Math.round(clamped * 1.2)} 75% 45%)`;
  }

  /**
   * @param {string} metric a METRICS key.
   * @param {number} value its 0 to 100 value.
   * @returns {number} how good the value is from 0 to 100: break counts down, tokens and speed at or under 100 % of today count as 100.
   */
  function goodness(metric, value) {
    const higher = (METRICS[metric] || [])[2];
    return higher === false ? 100 - value : higher === null ? Math.min(100, 10000 / Math.max(value, 1)) : value;
  }

  /**
   * @param {Object} scores an option's scores: metric to {value, reason, source}.
   * @returns {Array} one point per metric in METRICS order: {metric, emoji, label, value, good, reason, source}.
   */
  function subsOf(scores) {
    return Object.keys(METRICS).filter((metric) => scores && scores[metric]).map((metric) => {
      const [emoji, label] = METRICS[metric];
      const entry = scores[metric];
      return {metric, emoji, label, value: entry.value, good: goodness(metric, entry.value), reason: entry.reason || "", source: entry.source || ""};
    });
  }

  /**
   * @param {Array} chips a commit card's metric chips {id, emoji, label, value}.
   * @returns {Object} overall, a number or null, and subs: the ring of its score block: the score chip as overall, each known metric as a point without a reason.
   */
  function fromChips(chips) {
    const number = (chip) => Number.parseFloat(String(chip.value));
    const total = (chips || []).find((chip) => chip.id === "score");
    const subs = (chips || []).filter((chip) => CHIPS[chip.id] && Number.isFinite(number(chip))).map((chip) => {
      const metric = CHIPS[chip.id];
      return {metric, emoji: chip.emoji, label: chip.label, value: number(chip), good: goodness(metric, number(chip)), reason: "", source: "score block"};
    });
    return {overall: total && Number.isFinite(number(total)) ? number(total) : null, subs};
  }

  return {FADE_MS, EDGE_PX, METRICS, tone, goodness, subsOf, fromChips};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ScoreRing;
}
