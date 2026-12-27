const HarbourQuay = (() => {
  "use strict";
  const EDGE = 2;

  const clear = (x, w, spans) => spans.every(([a, b]) => x + w <= a || x >= b);
  const nearer = (home) => (best, x) => {
    const [d, e] = [Math.abs(x - home), Math.abs(best - home)];
    return d < e || (d === e && x > best) ? x : best;
  };

  /**
   * @param {Object[]} lots {id, x, w, by} along the quay in their default order, each a hall, the yard, a pier with its
   * slipway and shed, or a construction site: x its home, by the operator's stored offset or null.
   * @returns {Map} id to {x, displaced}: x where the lot stands, displaced x minus its home plus offset. A lot with an
   * offset stands at its home plus offset, at least EDGE; one that meets a moved lot before it in that order stands
   * right after it. Every other lot stands at its home when no moved lot covers it, right after the lot before it when
   * that lot reaches into its home; a lot a moved lot covers takes the nearest free gap, the right one on a tie. The
   * same lots give the same places.
   */
  function settle(lots) {
    const placed = new Map();
    const taken = [];
    const put = (lot, x) => {
      placed.set(lot.id, {x, displaced: x - lot.x - (lot.by === null ? 0 : lot.by)});
      taken.push([x, x + lot.w]);
    };
    let end = EDGE;
    lots.filter((lot) => lot.by !== null).map((lot) => ({lot, x: Math.max(lot.x + lot.by, EDGE)})).sort((a, b) => a.x - b.x).forEach(({lot, x}) => {
      put(lot, Math.max(x, end));
      end = Math.max(x, end) + lot.w;
    });
    const moved = [...taken];
    const covered = [];
    let last = EDGE;
    lots.filter((lot) => lot.by === null).sort((a, b) => a.x - b.x).forEach((lot) => {
      const x = Math.max(lot.x, last);
      if (clear(x, lot.w, moved)) {
        put(lot, x);
        last = x + lot.w;
      } else {
        covered.push(lot);
      }
    });
    covered.forEach((lot) => {
      const spots = [lot.x, EDGE, ...taken.flatMap(([a, b]) => [a - lot.w, b])].filter((x) => x >= EDGE && clear(x, lot.w, taken));
      put(lot, spots.reduce(nearer(lot.x)));
    });
    return placed;
  }

  return {EDGE, settle};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourQuay;
}
