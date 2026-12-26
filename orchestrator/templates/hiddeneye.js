const HiddenEye = (() => {
  "use strict";
  const EYE = "eye";
  const COUNT = "count";
  const UNHIDE = "Unhide";
  const HIDE_AGAIN = "Hide again";
  const NOTHING = "Nothing hidden";

  /**
   * @param {number} hidden how many cards the page hides by hand now.
   * @param {boolean} only whether the page shows only its hidden cards.
   * @param {number} filtered how many cards the page's active filters hide now (266).
   * @param {boolean} revealed whether the eye shows every card while the filters stay set (266).
   * @returns {Object} the hidden eye of 221 and 266: name "hidden" (a slashed eye and the count of the cards hidden by
   * hand and by the filters, tooltip Unhide), "only" (the same with the count pressed while only the hidden cards
   * show), "shown" (an open pressed eye with the same count while every card shows, tooltip Hide again) or "none" (a
   * plain grey eye without a count, tooltip Nothing hidden, only while neither hides a card); icon, tip, label (the
   * eye's accessible name), count (its text, "" without one), countLabel, pressed (the count's) and revealed (the
   * eye's).
   */
  function look(hidden, only, filtered, revealed) {
    const total = hidden + filtered;
    if (!(total > 0)) {
      return {name: "none", icon: "bi-eye", tip: NOTHING, label: NOTHING, count: "", countLabel: "", pressed: false, revealed: false};
    }
    if (revealed) {
      return {name: "shown", icon: "bi-eye", tip: HIDE_AGAIN, label: HIDE_AGAIN, count: String(total),
        countLabel: `${total} hidden, every card shows: show only these`, pressed: false, revealed: true};
    }
    const shown = Boolean(only);
    return {name: shown ? "only" : "hidden", icon: "bi-eye-slash", tip: UNHIDE, label: UNHIDE, count: String(total),
      countLabel: shown ? `${total} hidden, shown alone: back to every card` : `${total} hidden: show only these`, pressed: shown, revealed: false};
  }

  /**
   * @param {string} target EYE or COUNT, the part clicked.
   * @param {number} hidden how many cards the page hides by hand now.
   * @param {boolean} only whether the page shows only its hidden cards.
   * @param {number} filtered how many cards the page's active filters hide now.
   * @param {boolean} revealed whether every card shows while the filters stay set.
   * @returns {Object} {reveal, only}: the eye switches between every card and the filtered deck without touching a
   * filter, the count switches the hidden-only view; either ends the other view; with nothing hidden neither click
   * changes anything.
   */
  function click(target, hidden, only, filtered, revealed) {
    if (![EYE, COUNT].includes(target)) {
      throw new Error(`a hidden eye click hits ${EYE} or ${COUNT}, not ${target}`);
    }
    if (!(hidden + filtered > 0)) {
      return {reveal: false, only: false};
    }
    return target === EYE ? {reveal: !revealed, only: false} : {reveal: false, only: !only};
  }

  return {EYE, COUNT, UNHIDE, HIDE_AGAIN, NOTHING, look, click};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HiddenEye;
}
