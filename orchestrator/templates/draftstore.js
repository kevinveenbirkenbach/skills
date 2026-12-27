const DraftStore = (() => {
  "use strict";
  const KEPT = 100;
  const SIZE = 1000000;
  const LIFE_MS = 30 * 86400000;
  const GONE_MS = 3600000;
  const sizeOf = (row) => JSON.stringify(row).length;
  const isText = (value) => typeof value === "string";
  const everyOne = (list, good) => Array.isArray(list) && list.every((one) => Boolean(one) && good(one));
  const FITS = {
    composer: (value) => [value.text, value.channel, value.to].every(isText),
    other: isText,
    sheet: (value) => [value.text, value.from].every(isText),
    line: (value) => everyOne(value.marks, (mark) => Number.isFinite(mark.id)) && everyOne(value.drafts, (draft) => isText(draft.text)),
  };

  /**
   * @param {string} key an entry's key.
   * @returns {string} its place: composer, other, sheet, line or card.
   */
  const placeOf = (key) => key.split(":", 1)[0];

  /**
   * @param {Object} row an entry with a key and a value.
   * @returns {boolean} whether its value has the shape its place takes; a card's is judged when its card is there.
   */
  const shaped = (row) => !Object.hasOwn(FITS, placeOf(row.key)) || FITS[placeOf(row.key)](row.value);

  /**
   * @param {Object[]} rows entries {key, at, value, gone}, newest first.
   * @returns {Object[]} the newest KEPT of them that fit into SIZE characters together; one too large on its own is left
   * out and spares the others.
   */
  function bounded(rows) {
    let left = SIZE;
    return rows.slice(0, KEPT).filter((row) => {
      const size = sizeOf(row);
      const fits = size <= left;
      left -= fits ? size : 0;
      return fits;
    });
  }

  /**
   * @param {*} raw what the browser kept, any shape.
   * @param {number} now the current time in ms.
   * @returns {Object[]} its entries that fit their place and are younger than LIFE_MS, each {key, at, value} and gone,
   * since when its card is off the deck (swept()), absent while it is there.
   */
  const valid = (raw, now) => (Array.isArray(raw) ? raw : []).filter((row) => row && typeof row.key === "string" && Number.isFinite(row.at) && now - row.at < LIFE_MS && row.value && shaped(row));

  /**
   * @param {Object[]} rows valid() entries.
   * @param {string} key the entry's key.
   * @param {*} value what the operator typed or picked there; undefined deletes the entry.
   * @param {number} now the current time in ms.
   * @returns {Object[]} the entries with that one newest, bounded().
   */
  function put(rows, key, value, now) {
    const others = rows.filter((row) => row.key !== key);
    return value === undefined ? others : bounded([{key, at: now, value}, ...others]);
  }

  /**
   * @param {Object[]} rows valid() entries.
   * @param {function(string): boolean} here whether the card of a key is still open.
   * @param {number} now the current time in ms.
   * @returns {Object[]} rows without those whose card is off the deck for GONE_MS, so a card that is only missing for a
   * moment keeps its text; rows itself while nothing changed.
   */
  function swept(rows, here, now) {
    const next = rows.map((row) => {
      if (!here(row.key)) {
        return row.gone ? row : {...row, gone: now};
      }
      const {gone, ...kept} = row;
      return gone ? kept : row;
    }).filter((row) => !row.gone || now - row.gone < GONE_MS);
    return next.length === rows.length && next.every((row, index) => row === rows[index]) ? rows : next;
  }

  return {KEPT, SIZE, LIFE_MS, GONE_MS, placeOf, valid, put, swept};
})();
if (typeof module === "object" && module.exports) {
  module.exports = DraftStore;
}
