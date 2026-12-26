const StripFields = (() => {
  "use strict";
  const DAY = 86400;
  const GAP = 8;
  const STEADY = 0.05;
  const SHORTEST = 60;
  const SPANS = [[DAY, "d"], [3600, "h"], [60, "min"]];
  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const share = (part, whole) => (finite(part) && finite(whole) && whole > 0 ? (100 * part) / whole : null);
  const clamp = (value, low, high) => Math.max(low, Math.min(value, high));
  const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
  const awake = (row) => (Array.isArray(row.gpus) ? row.gpus.filter((gpu) => gpu && gpu.asleep !== true && finite(gpu.vram_used) && finite(gpu.vram_total) && gpu.vram_total > 0) : []);
  const disks = (row) => (Array.isArray(row.disks) ? row.disks.map((disk) => (disk ? share(disk.used, disk.total) : null)).filter(finite) : []);
  const GAUGES = {
    cpu: (row) => row.cpu,
    ram: (row) => row.ram,
    swap: (row) => row.swap,
    vram: (row) => {
      const gpus = awake(row);
      return gpus.length ? share(gpus.reduce((sum, gpu) => sum + gpu.vram_used, 0), gpus.reduce((sum, gpu) => sum + gpu.vram_total, 0)) : null;
    },
    disk: (row) => (disks(row).length ? Math.max(...disks(row)) : null),
  };

  /**
   * @param id - a strip metric: cpu, ram, swap, vram or disk; any other id has no samples.
   * @param samples - sampler rows of /api/resources.
   * @returns [[t, percent]] in time order, the way /api/rates gauges a row: vram over every awake GPU with a reading
   * together, disk the fullest mount; a row without a reading is left out.
   */
  function series(id, samples) {
    if (!Object.hasOwn(GAUGES, id) || !Array.isArray(samples)) {
      return [];
    }
    return samples.filter((row) => row && finite(row.t)).map((row) => [row.t, GAUGES[id](row)]).filter(([, value]) => finite(value)).sort((a, b) => a[0] - b[0]);
  }

  /**
   * @param seconds - a duration.
   * @returns it rounded in the largest of d, h and min it reaches, at least 1 min.
   */
  function spanText(seconds) {
    const [size, unit] = SPANS.find(([step]) => seconds >= step) || SPANS[SPANS.length - 1];
    return `${Math.max(Math.round(seconds / size), 1)} ${unit}`;
  }

  /**
   * @param points - [[t, value]] in time order.
   * @param options - {high, scale}: high the level from which a value counts as high, null for none; scale the size a
   * change is judged against, such as 100 for a percent, else the largest value.
   * @returns {phrase, high, since}: phrase "high for <span>" while the last value is high, since the seconds of that
   * trailing high run; else rising, falling or steady from the mean of the last third against the first third, a
   * change under STEADY of the scale reading steady; phrase null without a sample.
   */
  function reading(points, options) {
    const values = (points || []).filter(([t, value]) => finite(t) && finite(value));
    if (!values.length) {
      return {phrase: null, high: false, since: null};
    }
    const high = finite(options.high) ? options.high : null;
    const last = values[values.length - 1];
    if (high !== null && last[1] >= high) {
      const begin = values.findLastIndex(([, value]) => value < high) + 1;
      const since = Math.max(last[0] - values[begin][0], SHORTEST);
      return {phrase: `high for ${spanText(since)}`, high: true, since};
    }
    const third = Math.ceil(values.length / 3);
    const change = mean(values.slice(-third).map(([, value]) => value)) - mean(values.slice(0, third).map(([, value]) => value));
    const scale = finite(options.scale) && options.scale > 0 ? options.scale : Math.max(...values.map(([, value]) => Math.abs(value)), 1);
    const phrase = values.length < 2 || Math.abs(change) < STEADY * scale ? "steady" : change > 0 ? "rising" : "falling";
    return {phrase, high: false, since: null};
  }

  /**
   * @param label - the metric's name, such as CPU.
   * @param value - the value its strip field shows, such as 91 %.
   * @param points - its samples of the last 24 h, [[t, value]] in time order.
   * @param options - as reading() takes them.
   * @returns the one plain sentence of its popover, such as "CPU 91 %, high for 2 h" or "Tokens 1.2M/h, rising".
   */
  function sentence(label, value, points, options) {
    const found = reading(points, options);
    return `${label} ${value}, ${found.phrase === null ? "no samples in the last 24 h" : found.phrase}`;
  }

  /**
   * @param anchor - the field's viewport box {left, top, width, height}.
   * @param size - the popover's natural {width, height}.
   * @param view - the window's {width, height}.
   * @returns {left, top, width, height, up, end}: the popover above the field when more room lies above it, else
   * below, its right edge on the field's when the field sits in the right half (end), else its left edge, always
   * GAP inside the window; width and height cap it to the window, null when it fits.
   */
  function place(anchor, size, view) {
    const width = Math.min(size.width, view.width - 2 * GAP);
    const height = Math.min(size.height, view.height - 2 * GAP);
    const up = anchor.top >= view.height - (anchor.top + anchor.height);
    const end = anchor.left + anchor.width / 2 > view.width / 2;
    const left = clamp(end ? anchor.left + anchor.width - width : anchor.left, GAP, view.width - width - GAP);
    const top = clamp(up ? anchor.top - GAP - height : anchor.top + anchor.height + GAP, GAP, view.height - height - GAP);
    return {left, top, width: width < size.width ? width : null, height: height < size.height ? height : null, up, end};
  }

  return {DAY, GAP, STEADY, series, spanText, reading, sentence, place};
})();
if (typeof module === "object" && module.exports) {
  module.exports = StripFields;
}
