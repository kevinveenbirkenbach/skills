const MatchSize = (() => {
  "use strict";
  const MODES = {
    normal: {icon: "bi-square", word: "Normal", hint: "the card at most 960 px wide, the deck strip and the buttons under it"},
    wide: {icon: "bi-arrows-angle-expand", word: "Wide", hint: "the card over the whole Match area"},
    full: {icon: "bi-fullscreen", word: "Full", hint: "the card fills the room between the top navigation and the bottom bar, the deck on a rail left, the buttons on a rail right"},
  };
  const ORDER = ["normal", "wide", "full"];

  /**
   * @param {boolean} home whether the deck is the Home Match tile, which never shows the card full size (354).
   * @returns {string[]} the modes the size button cycles through in order (393 decision 3).
   */
  const order = (home) => (home ? ORDER.slice(0, 2) : ORDER);

  /**
   * @param {boolean} wide the stored full-width flag (035).
   * @param {boolean} full the stored full-size flag (354).
   * @param {boolean} home whether the deck is the Home Match tile.
   * @returns {string} the mode the deck shows: full wins over wide when both are stored; the tile reads only wide.
   */
  function modeOf(wide, full, home) {
    if (full && !home) {
      return "full";
    }
    return wide ? "wide" : "normal";
  }

  /**
   * @param {string} mode a modeOf() result.
   * @param {boolean} home whether the deck is the Home Match tile.
   * @returns {string} the mode one click or Shift+F turns it into: Normal, Wide, Full, then Normal again.
   */
  function next(mode, home) {
    const modes = order(home);
    return modes[(modes.indexOf(mode) + 1) % modes.length];
  }

  /**
   * @param {string} mode the mode to keep.
   * @returns {Object} {wide, full}: the two stored flags of that mode, so a browser that kept them before reads the
   * same mode back.
   */
  const flags = (mode) => ({wide: mode !== "normal", full: mode === "full"});

  /**
   * @param {string} mode the mode the deck shows.
   * @param {boolean} home whether the deck is the Home Match tile.
   * @returns {Object} {icon, label, tip, dots} of the size button: the icon and the label of the current mode, a tip
   * naming the current and the next mode, and one {mode, on} dot per mode of the cycle, the current one on.
   */
  function face(mode, home) {
    const [now, then] = [MODES[mode], MODES[next(mode, home)]];
    return {icon: now.icon, label: `Size: ${now.word}`, tip: `Size: ${now.word}, ${now.hint}. Next: ${then.word}, ${then.hint}`,
      dots: order(home).map((one) => ({mode: one, on: one === mode}))};
  }

  return {MODES, order, modeOf, next, flags, face};
})();
if (typeof module === "object" && module.exports) {
  module.exports = MatchSize;
}
