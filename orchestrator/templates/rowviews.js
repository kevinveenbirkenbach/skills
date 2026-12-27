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
   * @param {number[]} heights the height of each entry in order, in pixels.
   * @param {number} room the height one column has.
   * @param {number} gap the pixels between two entries of a column.
   * @param {number} across how many columns one page has side by side.
   * @param {number} start the index of an entry a page begins with.
   * @returns {number[][][]} the pages in order, each the pack() columns it fills. The entries from start on fill pages
   * of their own, so the page that begins there holds the same entries whatever comes in before them.
   */
  function pages(heights, room, gap, across, start) {
    const columns = (from, to) => pack(heights.slice(from, to), room, gap).map(([first, last]) => [first + from, last + from]);
    const sheets = (packed) => Array.from({length: Math.ceil(packed.length / across)}, (_, at) => packed.slice(at * across, (at + 1) * across));
    return [...(start > 0 ? sheets(columns(0, start)) : []), ...sheets(columns(start, heights.length))];
  }

  /**
   * @param {number[][]} page one of pages().
   * @returns {number[]} [first, last) of the entries it holds.
   */
  const span = (page) => [page[0][0], page[page.length - 1][1]];

  /**
   * @param {string[]} shown the keys a page showed last.
   * @param {string[]} keys the key of every entry now, in order.
   * @returns {number} the index of the first of shown that is still there, -1 for none.
   */
  function anchorOf(shown, keys) {
    const index = new Map(keys.map((key, at) => [key, at]));
    const found = shown.find((key) => index.has(key));
    return found === undefined ? -1 : index.get(found);
  }

  /**
   * @param {Object} kept {away, first}: whether the operator turned away from the first page, and the index of the
   * first entry the page showed last.
   * @param {number} anchor anchorOf() the entries it showed last.
   * @param {number} must the index of an entry the page has to hold, -1 for none.
   * @param {Function} paged (start) => pages() with a page that begins at start.
   * @returns {Object} {pages, page, away}: the pages and the index of the one to show. Off the first page it begins
   * with its anchor, so an entry that comes in before it moves nothing. The first page takes a new entry in at its
   * top, unless that would push out the entry it has to hold: then it stays as well.
   */
  function place(kept, anchor, must, paged) {
    const from = (start) => {
      const found = paged(start);
      return {pages: found, page: found.findIndex((page) => span(page)[0] === start), away: kept.away && start > 0};
    };
    const holding = (found, at) => found.findIndex((page) => at < span(page)[1]);
    const top = from(0);
    const holds = ({pages: found, page}) => must < 0 || (must >= span(found[page])[0] && must < span(found[page])[1]);
    const there = anchor > 0 ? from(anchor) : top;
    const wanted = (kept.away && anchor >= 0 ? [there] : kept.away ? [] : [top, there]).find(holds);
    if (top.pages.length === 1 || wanted) {
      return top.pages.length === 1 ? top : wanted;
    }
    const base = kept.away && must >= anchor ? there : top;
    const page = holding(base.pages, must < 0 ? Math.min(kept.first, span(top.pages[top.pages.length - 1])[1] - 1) : must);
    return {pages: base.pages, page, away: page > 0};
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
   * @param {Object[]} rows entries newest first, each with who, the key of the agent or actor it belongs to.
   * @returns {Object[]} {who, rows} per agent or actor, the one of the newest entry first, each with its entries
   * newest first.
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
   * @param {Object[]} found groups().
   * @param {string[]} order the who of the groups as they stood before.
   * @returns {Object[]} the groups in that order, the new ones before them.
   */
  const steady = (found, order) => [...found.filter((group) => !order.includes(group.who)), ...order.flatMap((who) => found.filter((group) => group.who === who))];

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

  return {VIEWS, START, viewOf, step, pack, pages, span, anchorOf, place, median, across, groups, steady, marks};
})();
if (typeof module === "object" && module.exports) {
  module.exports = RowViews;
}
