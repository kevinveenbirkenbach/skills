const DataGrid = (() => {
  "use strict";

  const shown = (value) => (value === null || value === undefined ? "" : String(value));

  function parsed(value) {
    if (typeof value !== "string" || !/^\s*[[{]/.test(value)) {
      return value;
    }
    try {
      return JSON.parse(value);
    } catch {
      return value;
    }
  }

  /**
   * @param {string[]} columns the table's column names.
   * @param {Array} row one cell per column, null for an absent value.
   * @returns {object} the row as one object: absent cells left out, a cell holding JSON text parsed.
   */
  function rowObject(columns, row) {
    return Object.fromEntries(columns.map((column, at) => [column, row[at]]).filter(([, value]) => value !== null && value !== undefined).map(([column, value]) => [column, parsed(value)]));
  }

  const rowJson = (columns, row) => JSON.stringify(rowObject(columns, row), null, 2);

  const CHIP_FIELDS = ["id", "job", "code", "status"];
  const TIME_COLUMN = /(^|_)(ts|at|time|created|started|finished|changed|updated|expires)$/;
  const MINUTE = 60;
  const HOUR = 3600;

  /**
   * @param {string} db the store.
   * @param {string} table its table.
   * @param {Object} view {offset, q, filters, key}: filters per column name; key a row the page must reach, "" for none.
   * @returns {string} the /api/data route of that page (268), searched and filtered on the server over every row.
   */
  function pageRoute(db, table, view) {
    const params = new URLSearchParams({db, table});
    const put = (name, value) => (String(value || "").trim() ? params.set(name, String(value).trim()) : null);
    put("offset", view.offset ? String(view.offset) : "");
    put("q", view.q);
    Object.entries(view.filters || {}).forEach(([column, text]) => put(`f.${column}`, text));
    put("key", view.key);
    return `/api/data?${params}`;
  }

  /**
   * @param {string} hash a location hash.
   * @returns {Object|null} {store, table, key} of #data/<store>/<table>/<key> (268), each part URI-decoded, the key
   * keeping any further slash; null for any other hash.
   */
  function deepLink(hash) {
    const parts = String(hash).replace(/^#/, "").split("?")[0].split("/");
    if (parts.length < 4 || parts[0] !== "data") {
      return null;
    }
    try {
      const [store, table, ...key] = parts.slice(1).map(decodeURIComponent);
      return store && table && key.join("/") ? {store, table, key: key.join("/")} : null;
    } catch {
      return null;
    }
  }

  const linkTo = (store, table, key) => `#data/${[store, table, key].map(encodeURIComponent).join("/")}`;

  /**
   * @param {string[]} loaded the keys of the rows shown, newest first.
   * @param {string[]} keys the keys of the newest page fetched again.
   * @returns {number} how many rows of that page are new: those ahead of the first shown key; 0 while nothing is shown.
   */
  function fresh(loaded, keys) {
    if (!loaded.length) {
      return 0;
    }
    const known = new Set(loaded);
    const first = keys.findIndex((key) => known.has(key));
    return first < 0 ? keys.length : first;
  }

  /**
   * @param {Object} table {keys, rows} shown.
   * @param {Object} page {keys, rows} fetched.
   * @param {number} [head] put the page's first head rows ahead of the table instead of its new rows behind it.
   * @returns {Object} {keys, rows} without a row twice: a row that slid onto the next page shows once.
   */
  function merged(table, page, head) {
    if (head !== undefined) {
      return {keys: [...page.keys.slice(0, head), ...table.keys], rows: [...page.rows.slice(0, head), ...table.rows]};
    }
    const known = new Set(table.keys);
    const kept = page.keys.map((key, at) => [key, at]).filter(([key]) => !known.has(key));
    return {keys: [...table.keys, ...kept.map(([key]) => key)], rows: [...table.rows, ...kept.map(([, at]) => page.rows[at])]};
  }

  /**
   * @param {number} pending the new rows the pill counts so far.
   * @param {number} added the rows that just arrived.
   * @param {boolean} atTop whether the table sits at its first row.
   * @returns {number} the new count: 0 at the top, where new rows show in place, else pending plus added.
   */
  const follow = (pending, added, atTop) => (atTop ? 0 : pending + added);

  /**
   * @param {number} count follow().
   * @returns {string} the pill text, N new ↑, "" for none.
   */
  const pill = (count) => (count > 0 ? `${count} new ↑` : "");

  /**
   * @param {number} scrollTop the table's scroll offset before new rows went in on top.
   * @param {number} before the offset of the first visible row before.
   * @param {number} after its offset after.
   * @param {boolean} atTop whether the table sat at its first row.
   * @returns {number} the scroll offset that keeps that row where it was; 0 at the top, which shows the new rows.
   */
  const keptScroll = (scrollTop, before, after, atTop) => (atTop ? 0 : scrollTop + (after - before));

  /**
   * @param {string} column a column name.
   * @param {*} value its cell.
   * @returns {boolean} whether the cell is a moment: a time column holding epoch seconds.
   */
  const isTime = (column, value) => typeof value === "number" && value > 1e9 && value < 1e10 && TIME_COLUMN.test(column);

  const pad = (number) => String(number).padStart(2, "0");

  /**
   * @param {number} ts epoch seconds.
   * @param {number} now epoch seconds.
   * @returns {string} the readable time (268): just now, N min ago within the hour, the local HH:MM:SS today, else the
   * local date and time.
   */
  function clock(ts, now) {
    const ago = now - ts;
    if (ago >= 0 && ago < MINUTE) {
      return "just now";
    }
    if (ago >= 0 && ago < HOUR) {
      return `${Math.floor(ago / MINUTE)} min ago`;
    }
    const at = new Date(ts * 1000);
    const today = new Date(now * 1000);
    const time = `${pad(at.getHours())}:${pad(at.getMinutes())}:${pad(at.getSeconds())}`;
    return at.toDateString() === today.toDateString() ? time : `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())} ${time}`;
  }

  /**
   * @param {*} value a cell.
   * @returns {Array|null} [[field, text]] of the main fields id, job, code and status of a JSON object cell, the item
   * short form (268); null for any other cell or an object without them, which keeps its cut text.
   */
  function chips(value) {
    const found = parsed(value);
    if (!found || typeof found !== "object" || Array.isArray(found)) {
      return null;
    }
    const picked = CHIP_FIELDS.filter((name) => ["string", "number", "boolean"].includes(typeof found[name])).map((name) => [name, String(found[name])]);
    return picked.length ? picked : null;
  }

  /**
   * @param {number} headBottom where the top bar ends.
   * @param {number} dockTop where the bottom bar starts.
   * @param {number} boxTop where the box starts.
   * @param {number} least the smallest height.
   * @returns {number} the box height that leaves below it the margin it has above it (268).
   */
  const boxHeight = (headBottom, dockTop, boxTop, least) => Math.max(Math.floor(dockTop - boxTop - Math.max(boxTop - headBottom, 0)), least);

  return {shown, rowObject, rowJson, pageRoute, deepLink, linkTo, fresh, merged, follow, pill, keptScroll, isTime, clock, chips, boxHeight};
})();
if (typeof module === "object" && module.exports) {
  module.exports = DataGrid;
}
