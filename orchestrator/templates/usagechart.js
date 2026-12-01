const UsageChart = (() => {
  "use strict";
  const R = typeof Resources === "undefined" ? require("./resources.js") : Resources;
  const TOP = 10;
  const CHARTS = [["table", "Table only"], ["bars", "Bars"], ["pie", "Pie"], ["timeline", "Timeline"]];
  const UNITS = [["tokens", "Tokens"], ["dollars", "$"]];
  const PARTS = [["input", "Input", ["input"]], ["output", "Output", ["output"]], ["cache", "Cache", ["cache_read", "cache_write"]]];
  const SPANS = {hour: 3600, day: 86400};
  const STEPS = 5000;
  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const amount = (value) => (finite(value) && value > 0 ? value : 0);
  const summed = (parts) => PARTS.reduce((sum, [name]) => sum + parts[name], 0);

  /**
   * @param row - an /api/usage row.
   * @param cost - its entry of the response's parts: the estimated USD per count, or null for an unknown price.
   * @param unit - "tokens" or "dollars".
   * @returns {input, output, cache}: the row's tokens or estimated USD of each part, 0 where no price is known.
   */
  function split(row, cost, unit) {
    const source = unit === "dollars" ? cost || {} : row;
    return Object.fromEntries(PARTS.map(([name, , counts]) => [name, counts.reduce((sum, count) => sum + amount(source[count]), 0)]));
  }

  /**
   * @param data - an /api/usage response: {rows, parts}.
   * @param unit - "tokens" or "dollars".
   * @param limit - how many groups keep a place of their own.
   * @returns {groups, total}: groups the limit largest rows by value, ties in the response's order, each {key, rest:
   * false, value, parts, priced, count: 1}, then while more rows exist one {key: null, rest: true, ...} summing the
   * others, count their number; priced false where a row lacks a known price in dollars; total the sum of values.
   */
  function ranked(data, unit, limit = TOP) {
    const costs = Array.isArray(data.parts) ? data.parts : [];
    const all = data.rows.map((row, index) => {
      const parts = split(row, costs[index] || null, unit);
      return {key: row.key, rest: false, value: summed(parts), parts, priced: unit !== "dollars" || row.cost !== null, count: 1, at: index};
    });
    const order = [...all].sort((a, b) => b.value - a.value || a.at - b.at).map(({at, ...group}) => group);
    const groups = order.slice(0, limit);
    const others = order.slice(limit);
    if (others.length) {
      const parts = Object.fromEntries(PARTS.map(([name]) => [name, others.reduce((sum, group) => sum + group.parts[name], 0)]));
      groups.push({key: null, rest: true, value: summed(parts), parts, priced: others.every((group) => group.priced), count: others.length});
    }
    return {groups, total: groups.reduce((sum, group) => sum + group.value, 0)};
  }

  /**
   * @param groups - ranked() groups.
   * @returns the groups with share, their percent of the sum to one decimal (0 while the sum is 0), and from and to,
   * the fractions of the full turn their slice spans, in order.
   */
  function slices(groups) {
    const total = groups.reduce((sum, group) => sum + group.value, 0);
    let at = 0;
    return groups.map((group) => {
      const width = total > 0 ? group.value / total : 0;
      const slice = {...group, share: total > 0 ? Math.round((1000 * group.value) / total) / 10 : 0, from: at, to: at + width};
      at += width;
      return slice;
    });
  }

  /**
   * @param data - an /api/usage response: {group, since, until, timeline: {bucket, points: [[t, key, tokens, cost]]}}.
   * @param unit - "tokens" or "dollars".
   * @param keys - the group keys that get a band of their own, the largest first; every other key falls into one rest
   * band; ignored for the hour and day groups, whose one band holds every step.
   * @param hidden - whether a band, {key, rest}, is switched off; a hidden band is left out of the stack.
   * @returns {bucket, times, bands, top}: times every step start from the one holding since to the one holding until,
   * at most STEPS; bands [{key, rest, values, lower, upper, total}] stacked in order, the first at the bottom, values
   * per step, lower and upper the band's edges, the rest band only while it holds a value, and for the hour and day
   * groups the one band {key: null, rest: false}; top the highest upper edge, at least 0.
   */
  function timeline(data, unit, keys, hidden) {
    const bucket = data.timeline.bucket;
    const start = Math.floor(data.since / bucket) * bucket;
    const count = Math.max(1, Math.min(Math.floor((data.until - start) / bucket) + 1, STEPS));
    const times = Array.from({length: count}, (_, at) => start + at * bucket);
    const index = new Map(times.map((t, at) => [t, at]));
    const single = Object.hasOwn(SPANS, data.group);
    const listed = [...(single ? [] : keys.map((key) => ({key, rest: false}))), {key: null, rest: !single}];
    const fallback = listed[listed.length - 1];
    const slot = new Map(listed.slice(0, -1).map((band) => [band.key, band]));
    const values = new Map(listed.map((band) => [band, times.map(() => 0)]));
    for (const [t, key, tokens, cost] of data.timeline.points) {
      if (index.has(t)) {
        values.get(slot.get(key) || fallback)[index.get(t)] += amount(unit === "dollars" ? cost : tokens);
      }
    }
    const base = times.map(() => 0);
    const bands = listed.filter((band) => (!band.rest || values.get(band).some((value) => value > 0)) && !hidden(band)).map((band) => {
      const own = values.get(band);
      const lower = [...base];
      own.forEach((value, at) => {
        base[at] += value;
      });
      return {key: band.key, rest: band.rest, values: own, lower, upper: [...base], total: own.reduce((sum, value) => sum + value, 0)};
    });
    return {bucket, times, bands, top: Math.max(0, ...base)};
  }

  /**
   * @param value - a number of the unit.
   * @param unit - "tokens" or "dollars".
   * @returns tokens compact as Resources.compact writes them, dollars as $ with two decimals, or four below a cent.
   */
  function format(value, unit) {
    if (unit !== "dollars") {
      return R.compact(value);
    }
    return `$${value > 0 && value < 0.01 ? value.toFixed(4) : value.toFixed(2)}`;
  }

  return {TOP, CHARTS, UNITS, PARTS, SPANS, STEPS, split, ranked, slices, timeline, format};
})();
if (typeof module === "object" && module.exports) {
  module.exports = UsageChart;
}
