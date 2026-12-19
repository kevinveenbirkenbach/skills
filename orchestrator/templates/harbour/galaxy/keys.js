const HarbourGalaxyKeys = (() => {
  "use strict";
  const PAGE = "harbour";
  const KIND = "galaxy";
  const EVERY = "every";
  const MODES = ["strategy"];
  const TYPING = "input, select, textarea, [contenteditable]";
  const entry = (id, keys, mode, move, label) => ({id, page: PAGE, keys, label, kind: KIND, mode, move});
  const ENTRIES = [
    entry("galaxy-forward", ["w", "ArrowUp"], "strategy", "forward", "Galaxy: pan forward along the view"),
    entry("galaxy-back", ["s", "ArrowDown"], "strategy", "back", "Galaxy: pan back"),
    entry("galaxy-left", ["a", "ArrowLeft"], "strategy", "left", "Galaxy: pan left"),
    entry("galaxy-right", ["d", "ArrowRight"], "strategy", "right", "Galaxy: pan right"),
    entry("galaxy-rotate-left", ["q"], "strategy", "rotate-left", "Galaxy: rotate left about the point looked at"),
    entry("galaxy-rotate-right", ["e"], "strategy", "rotate-right", "Galaxy: rotate right about the point looked at"),
    entry("galaxy-zoom-in", ["+", "="], "strategy", "in", "Galaxy: zoom in"),
    entry("galaxy-zoom-out", ["-"], "strategy", "out", "Galaxy: zoom out"),
    entry("galaxy-home", ["h", "Home"], EVERY, "home", "Galaxy: fly to the citadel"),
    entry("galaxy-toggle", ["v"], EVERY, "toggle", "Galaxy: the pseudo-3D map or the full 3D galaxy"),
  ];

  /**
   * @param {Object[]} bound the shortcut table in force with the operator's own bindings (Shortcuts.all()), [] when
   * none is loaded.
   * @returns {Object[]} ENTRIES, each with the keys of the bound entry of the same id where the operator bound one, so
   * a rebinding moves the action to the new key and off the default (395 decision 11).
   */
  function effective(bound) {
    const own = new Map((Array.isArray(bound) ? bound : []).filter((item) => item && item.page === PAGE && Array.isArray(item.keys)).map((item) => [item.id, item.keys]));
    return ENTRIES.map((item) => (own.has(item.id) ? {...item, keys: [...own.get(item.id)]} : item));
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

  return {PAGE, KIND, EVERY, MODES, ENTRIES, effective, moves, moveOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyKeys;
}
