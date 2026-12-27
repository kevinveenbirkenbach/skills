const Grow = (() => {
  "use strict";
  const LINE = [1, 8];

  /**
   * @param inner - the field's content height in px, its padding left out, measured while it is as low as it goes.
   * @param lineHeight - its line height in px; 0 or NaN when unknown.
   * @param text - its text.
   * @returns the lines the text takes as the field wraps it: 0 without text, else inner over lineHeight, else, without a
   * line height, its line breaks plus one.
   */
  function lines(inner, lineHeight, text) {
    if (!text) {
      return 0;
    }
    return lineHeight > 0 ? Math.max(1, Math.round(inner / lineHeight)) : text.split("\n").length;
  }

  /**
   * @param count - the lines the text takes.
   * @param bounds - [fewest, most] rows of the field.
   * @returns the rows the field shows: count within bounds; past the most the field scrolls inside.
   */
  function rows(count, bounds) {
    return Math.min(bounds[1], Math.max(bounds[0], count));
  }

  return {LINE, lines, rows};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Grow;
}
