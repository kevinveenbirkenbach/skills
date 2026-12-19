const HarbourGalaxyKeys = (() => {
  "use strict";
  const PAGE = "harbour";
  const KIND = "galaxy";
  const EVERY = "every";
  const MODES = ["strategy"];
  const TYPING = "input, select, textarea, [contenteditable]";

  /**
   * @param {Object[]} bound the shortcut table in force with the operator's own bindings (Shortcuts.all()), the one
   * source of the galaxy's keys (395 decision 13).
   * @returns {Object[]} its Harbour entries of kind galaxy, so a rebinding moves the action to the new key and off the
   * default (395 decision 11); none for a table that is not a list.
   */
  function effective(bound) {
    return (Array.isArray(bound) ? bound : []).filter((item) => item && item.page === PAGE && item.kind === KIND && Array.isArray(item.keys));
  }

  /**
   * @param {Object[]} entries effective()'s entries.
   * @param {string} mode a mode of MODES.
   * @returns {Object} {chord: move} of the entries acting in that mode, those of every mode included.
   */
  const moves = (entries, mode) => Object.fromEntries(entries.filter((item) => item.mode === mode || item.mode === EVERY).flatMap((item) => item.keys.map((key) => [key, item.move])));

  /**
   * @param {Object} event a keydown {key, ctrlKey, metaKey, altKey, shiftKey, target}.
   * @param {Object[]} entries effective()'s entries.
   * @param {string} mode the mode the galaxy is in.
   * @param {Function} chordOf Shortcuts.chordOf, which writes the event's chord as the table does.
   * @returns {string|null} the move the key asks for; null for a chord with Ctrl, Alt or Meta, a key typed into a
   * field, or a chord no entry of the mode takes.
   */
  function moveOf(event, entries, mode, chordOf) {
    const typing = event.target && typeof event.target.closest === "function" && event.target.closest(TYPING);
    if (event.ctrlKey || event.metaKey || event.altKey || typing) {
      return null;
    }
    const found = moves(entries, mode)[chordOf(event)];
    return typeof found === "string" ? found : null;
  }

  return {PAGE, KIND, EVERY, MODES, effective, moves, moveOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyKeys;
}
