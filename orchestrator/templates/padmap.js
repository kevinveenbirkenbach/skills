const PadMap = (() => {
  "use strict";
  const DIRECTIONS = {"pad:Up": [0, -1], "pad:Down": [0, 1], "pad:Left": [-1, 0], "pad:Right": [1, 0]};
  const ACROSS_WEIGHT = 2;
  const SCROLL_DEAD_ZONE = 0.2;
  const SCROLL_PX = 24;

  /**
   * @param {object} box {left, top, width, height}.
   * @returns {Array<number>} its centre [x, y].
   */
  const centre = (box) => [box.left + box.width / 2, box.top + box.height / 2];

  /**
   * @param {object} from {left, top, width, height}: the focused control, or origin() without one.
   * @param {Array<object>} boxes the focusable controls' boxes.
   * @param {string} key a D-pad button: pad:Up, pad:Down, pad:Left or pad:Right.
   * @returns {number} the index of the nearest box whose centre lies that way, at most ACROSS_WEIGHT times as far
   * across the direction as along it, by the distance along plus ACROSS_WEIGHT times the distance across; -1 for none or
   * another key.
   */
  function nearest(from, boxes, key) {
    const direction = DIRECTIONS[key];
    if (!direction) {
      return -1;
    }
    const [fx, fy] = centre(from);
    let best = -1;
    let score = Infinity;
    boxes.forEach((box, index) => {
      const [x, y] = centre(box);
      const along = (x - fx) * direction[0] + (y - fy) * direction[1];
      const across = Math.abs((x - fx) * direction[1] - (y - fy) * direction[0]);
      if (along > 1 && across <= along * ACROSS_WEIGHT && along + ACROSS_WEIGHT * across < score) {
        best = index;
        score = along + ACROSS_WEIGHT * across;
      }
    });
    return best;
  }

  /**
   * @param {string} key a D-pad button.
   * @param {number} width the viewport's width.
   * @param {number} height the viewport's height.
   * @returns {object} the box the first D-pad press starts from while nothing has the focus: the middle of the edge
   * opposite the direction, so pad:Right finds the leftmost control first.
   */
  function origin(key, width, height) {
    const [dx, dy] = DIRECTIONS[key] || [0, 0];
    return {left: dx > 0 ? 0 : dx < 0 ? width : width / 2, top: dy > 0 ? 0 : dy < 0 ? height : height / 2, width: 0, height: 0};
  }

  /**
   * @param {number} axis a stick axis, -1 to 1.
   * @returns {number} the pixels one frame scrolls by, 0 inside SCROLL_DEAD_ZONE, growing with the tilt.
   */
  const scrollStep = (axis) => (Math.abs(axis) < SCROLL_DEAD_ZONE ? 0 : Math.round(axis * Math.abs(axis) * SCROLL_PX));

  /**
   * @param {Array<object>} table the effective shortcut table.
   * @returns {Array<Array<string>>} [button, labels] per pad button the table binds, labels of every action joined by
   * " · ", in button order of the table.
   */
  function rows(table) {
    const found = new Map();
    for (const item of table) {
      for (const key of item.keys.filter((one) => one.startsWith("pad:"))) {
        found.set(key, [...(found.get(key) || []), item.label]);
      }
    }
    return [...found].map(([key, labels]) => [key, labels.join(" · ")]);
  }

  return {DIRECTIONS, nearest, origin, scrollStep, rows};
})();
if (typeof module === "object" && module.exports) {
  module.exports = PadMap;
}
