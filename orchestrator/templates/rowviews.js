const RowViews = (() => {
  "use strict";
  const VIEWS = [
    ["lines", "Lines", "bi-list"], ["split", "List and content", "bi-layout-split"], ["cards", "Cards", "bi-grid"],
    ["grouped", "Grouped", "bi-person-lines-fill"], ["columns", "Columns", "bi-layout-three-columns"], ["timeline", "Timeline", "bi-bar-chart-steps"],
  ];
  const START = VIEWS[0][0];
  const FIT = 0.5;

  /**
   * @param {*} value a stored view.
   * @returns {string} value when it is one of VIEWS, else START: a view another hub version stored reads as Lines.
   */
  const viewOf = (value) => (VIEWS.some(([id]) => id === value) ? value : START);

  /**
   * @param {*} view a stored view.
   * @param {number} by 1 for the next view, -1 for the one before.
   * @returns {string} the view that many steps on, around the ends.
   */
  const step = (view, by) => VIEWS[(VIEWS.findIndex(([id]) => id === viewOf(view)) + by + VIEWS.length) % VIEWS.length][0];

  /**
   * @param {number[]} heights the height of each entry in order, in pixels.
   * @param {number} room the height one page has.
   * @param {number} gap the pixels between two entries.
   * @returns {number[][]} [start, end) of each page: a page ends where the room left under its last entry is smaller
   * than the next entry needs, and holds at least one entry, so an entry taller than the room gets a page of its own.
   */
  function pack(heights, room, gap) {
    const bounds = [];
    let start = 0;
    while (start < heights.length) {
      let [end, used] = [start + 1, heights[start]];
      while (end < heights.length && used + gap + heights[end] <= room + FIT) {
        used += gap + heights[end];
        end += 1;
      }
      bounds.push([start, end]);
      start = end;
    }
    return bounds.length ? bounds : [[0, 0]];
  }

  /**
   * @param {number[][]} bounds pack()'s pages.
   * @param {number} at the index of an entry.
   * @returns {number} the page that holds it; the last page for an index past the end, the first for one before it.
   */
  function pageOf(bounds, at) {
    const found = bounds.findIndex(([, end]) => at < end);
    return found < 0 ? bounds.length - 1 : found;
  }

  /**
   * @param {number[]} values measured heights.
   * @returns {number} their median, 0 for none: the height an entry not yet measured counts as, which one opened
   * entry among many lines does not move.
   */
  function median(values) {
    if (!values.length) {
      return 0;
    }
    const sorted = [...values].sort((one, two) => one - two);
    const middle = sorted.length >> 1;
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  }

  /**
   * @param {number} width the pixels a row of entries has.
   * @param {number} least the least width of one entry.
   * @param {number} gap the pixels between two entries.
   * @returns {number} how many entries of at least that width fit side by side, at least one.
   */
  const across = (width, least, gap) => Math.max(1, Math.floor((width + gap) / (least + gap)));

  /**
   * @param {Object[]} rows entries newest first, each with who, the sender, agent or actor it belongs to.
   * @returns {Object[]} {who, rows} per sender, the sender of the newest entry first, each with its entries newest
   * first.
   */
  function groups(rows) {
    const found = new Map();
    rows.forEach((row) => {
      if (!found.has(row.who)) {
        found.set(row.who, []);
      }
      found.get(row.who).push(row);
    });
    return [...found].map(([who, own]) => ({who, rows: own}));
  }

  /**
   * @param {number[]} stamps the times of one lane's entries in seconds, in any order.
   * @param {number[]} range [from, to] in seconds, the time the lane spans.
   * @param {number} width the lane's width in pixels.
   * @param {number} size the width of one mark in pixels.
   * @returns {Object[]} {x, at} per mark from left to right: x is its left edge and at the indexes of the entries it
   * stands for, the oldest first. A mark that would overlap the one before joins it, so no two marks overlap and
   * one mark may count several entries; a time outside the range sits on the nearer edge.
   */
  function marks(stamps, range, width, size) {
    const [from, to] = range;
    const span = Math.max(to - from, 1);
    const reach = Math.max(width - size, 0);
    const placed = stamps.map((ts, at) => ({at, ts, x: Math.min(Math.max((ts - from) / span, 0), 1) * reach})).sort((one, two) => one.x - two.x || one.ts - two.ts);
    const found = [];
    placed.forEach((one) => {
      const last = found[found.length - 1];
      if (last && one.x < last.x + size) {
        last.at.push(one.at);
      } else {
        found.push({x: one.x, at: [one.at]});
      }
    });
    return found;
  }

  return {VIEWS, START, viewOf, step, pack, pageOf, median, across, groups, marks};
})();
if (typeof module === "object" && module.exports) {
  module.exports = RowViews;
}
