const MachinePanel = (() => {
  "use strict";
  const PERCENT = 100;
  const GAUGES = [
    {id: "temp", key: "temp_c", name: "CPU temperature", icon: "bi-thermometer-half", unit: "°C", per: 1, digits: 0, max: 110, scale: null, chart: true, home: true,
      tip: "CPU temperature: the hottest coretemp package sensor, /sys/class/hwmon/*/temp1_input, in °C"},
    {id: "throttle", key: "throttle_pct", name: "Throttled", icon: "bi-fire", unit: "%", per: 1, digits: 0, max: PERCENT, scale: null, chart: false, home: true,
      tip: "Throttled: share of the last 15 minutes the package was throttled, from /sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_total_time_ms, in %"},
    {id: "load", key: "cpu", name: "CPU load", icon: "bi-cpu", unit: "%", per: 1, digits: 0, max: PERCENT, scale: null, chart: false, home: true,
      tip: "CPU load: busy share of all cores since the last sample, from /proc/stat, in %"},
    {id: "clock", key: "clock_mhz", name: "CPU clock", icon: "bi-soundwave", unit: "GHz", per: 1000, digits: 1, max: null, scale: "clock_max_mhz", chart: true, home: false,
      tip: "CPU clock: mean of /sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq over the online cores, in GHz; full at the largest cpufreq/cpuinfo_max_freq"},
    {id: "throughput", key: "throughput_pct", name: "Throughput", icon: "bi-lightning-charge", unit: "%", per: 1, digits: 0, max: PERCENT, scale: null, chart: true, home: false,
      tip: "Throughput: each online core's busy share since the last sample (/proc/stat) times its clock (cpufreq/scaling_cur_freq) over the sum of their cpufreq/cpuinfo_max_freq, in %"},
  ];
  const CAP_MARK = "the dashed line marks the cap";
  const OWN_SCALE = "the dash-dotted line shows it as a share of its own full scale, which the idle and saturated bands of CPU, RAM and swap do not judge:";
  const LINE = "machine";
  const BANDS = [
    {metric: "cpu", name: "CPU band", icon: "bi-speedometer", tip: "CPU band: below the lower % the queue grants more jobs, above the upper % none; saved to limits.json"},
    {metric: "ram", name: "RAM band", icon: "bi-memory", tip: "RAM band: below the lower % the queue grants more jobs, above the upper % none; saved to limits.json"},
  ];
  const EDGES = ["lower", "upper"];
  const CAP = {key: "load_limits.temp_cap_c", min: 60, max: 100, step: 1, fallback: 85, name: "Temperature cap", icon: "bi-thermometer-high",
    tip: "Temperature cap: while the CPU package sits at or above it, no further heavy job starts beside a running one; queue config load_limits.temp_cap_c, °C"};
  const NICE = {key: "load_limits.held_nice", name: "Jobs nachrangig", icon: "bi-arrow-down-circle",
    tip: "Jobs nachrangig: queue jobs run under nice 10 and idle ionice and yield to your sessions; queue config load_limits.held_nice"};
  const EPP = {name: "Energy preference", icon: "bi-battery-half", tip: "Energy preference: energy_performance_preference of the CPU, set as root by the set_epp script (requirement 307)",
    missing: "Energy preference: not installed yet; the set_epp script of requirement 307 sets it once installed"};
  const BAND_STEP = 1;
  const BAND_PAGE = 10;
  const BAND_KEYS = {ArrowLeft: -BAND_STEP, ArrowDown: -BAND_STEP, ArrowRight: BAND_STEP, ArrowUp: BAND_STEP, PageDown: -BAND_PAGE, PageUp: BAND_PAGE};

  const finite = (value) => typeof value === "number" && Number.isFinite(value);

  /**
   * @param {Object} gauge an entry of GAUGES.
   * @param {Object} data the /api/machine answer or a sampler row.
   * @returns {number|null} the reading the gauge shows full: its max, or for a gauge with a scale key that key's
   * positive number in data (the host's largest cpuinfo_max_freq for the clock), null without one.
   */
  function full(gauge, data) {
    if (gauge.scale === null) {
      return gauge.max;
    }
    return finite(data[gauge.scale]) && data[gauge.scale] > 0 ? data[gauge.scale] : null;
  }

  /**
   * @param {Object} gauge an entry of GAUGES.
   * @param {Object} data the /api/machine answer.
   * @returns {Object} {value, share, text, hot, cap}: the reading or null, its share of full() from 0 to 1 (0 without
   * a reading or a full scale), its text in the gauge's unit (the reading over per, with digits decimals; "–" without
   * one), hot whether it reaches the cap (temperature only), cap the cap's share or null.
   */
  function reading(gauge, data) {
    const value = finite(data[gauge.key]) ? data[gauge.key] : null;
    const top = full(gauge, data);
    const cap = gauge.id === "temp" && finite(data.temp_cap_c) && top !== null ? data.temp_cap_c : null;
    const share = value === null || top === null ? 0 : Math.min(1, Math.max(0, value / top));
    return {value, share, text: value === null ? "–" : `${(value / gauge.per).toFixed(gauge.digits)} ${gauge.unit}`, hot: cap !== null && value !== null && value >= cap,
      cap: cap === null ? null : Math.min(1, cap / top)};
  }

  /**
   * @param {Object[]} samples sampler rows.
   * @returns {Object[]} one Resources chart line per GAUGES entry with chart set that a row reads with its full scale,
   * in GAUGES order: {name, kind, key, points, label, tone, meaning}; points [t, the reading's share of full() in
   * percent, null where the row lacks either], so the line stands where the gauge fills; label the name and the newest
   * reading, meaning the gauge's tooltip and OWN_SCALE with the newest full scale.
   */
  function lines(samples) {
    const rows = samples.filter((row) => row && finite(row.t));
    return GAUGES.filter((gauge) => gauge.chart).flatMap((gauge) => {
      const drawn = (row) => finite(row[gauge.key]) && full(gauge, row) !== null;
      const read = rows.filter(drawn);
      if (!read.length) {
        return [];
      }
      const newest = read[read.length - 1];
      const scale = reading(gauge, {[gauge.key]: full(gauge, newest)}).text;
      return [{name: gauge.name, kind: LINE, key: gauge.id, points: rows.map((row) => [row.t, drawn(row) ? reading(gauge, row).share * PERCENT : null]),
        label: `${gauge.name} ${reading(gauge, newest).text}`, tone: `res-${gauge.id} k-${LINE}`, meaning: `${gauge.tip}; ${OWN_SCALE} ${scale}`}];
    });
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @returns {Object} the values the controls start from: cpu and ram {lower, upper} (null without limits in force),
   * cap the temperature cap (CAP.fallback without one), nice true unless held_nice is 0, epp the current preference.
   */
  function initial(data) {
    const bands = data.bands || {};
    return {cpu: bands.cpu || null, ram: bands.ram || null, cap: finite(data.temp_cap_c) ? data.temp_cap_c : CAP.fallback,
      nice: data.held_nice !== 0, epp: data.epp || null};
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @param {string} metric a BANDS metric.
   * @returns {number} the highest whole upper edge below the metric's stop level: a plain percent stop as it stands,
   * a GB free or cores stop as the effective percent the hub resolved it to (data.stops); 100 while neither is known.
   */
  function top(data, metric) {
    const level = data.limits && data.limits[metric] ? data.limits[metric].stop : null;
    const stop = finite(level) ? level : data.stops ? data.stops[metric] : null;
    return finite(stop) ? Math.min(PERCENT, Math.ceil(stop) - BAND_STEP) : PERCENT;
  }

  /**
   * @param {Object} band {lower, upper}.
   * @param {string} edge "lower" or "upper", a thumb of the band.
   * @param {number} ceiling top() of the band's metric.
   * @returns {Object} {min, max} the thumb may take: the lower thumb from 1 to BAND_STEP below the upper one, the upper
   * thumb from BAND_STEP above the lower one to ceiling.
   */
  function bounds(band, edge, ceiling) {
    return edge === "lower" ? {min: 1, max: Math.min(ceiling, band.upper) - BAND_STEP} : {min: band.lower + BAND_STEP, max: ceiling};
  }

  /**
   * @param {Object} band {lower, upper}.
   * @param {string} edge "lower" or "upper", the thumb moved.
   * @param {number} value its new position.
   * @param {number} ceiling top() of the band's metric.
   * @returns {Object} the band with that thumb at value, rounded and held inside bounds(), so the lower thumb never
   * passes the upper one and the other thumb stays where it is.
   */
  function moved(band, edge, value, ceiling) {
    const {min, max} = bounds(band, edge, ceiling);
    return {...band, [edge]: Math.min(max, Math.max(min, Math.round(value)))};
  }

  /**
   * @param {Object} band {lower, upper}.
   * @param {string} edge "lower" or "upper", the focused thumb.
   * @param {string} key a KeyboardEvent key.
   * @param {number} ceiling top() of the band's metric.
   * @returns {Object|null} the band after the key: the arrows step BAND_STEP, Page Up and Down BAND_PAGE, Home and End
   * the thumb's own bounds(), each through moved(); null for any other key.
   */
  function keyed(band, edge, key, ceiling) {
    const {min, max} = bounds(band, edge, ceiling);
    const target = key === "Home" ? min : key === "End" ? max : Object.hasOwn(BAND_KEYS, key) ? band[edge] + BAND_KEYS[key] : null;
    return target === null ? null : moved(band, edge, target, ceiling);
  }

  /**
   * @param {number} fraction where the pointer sits along the track, 0 at its left end and 1 at its right.
   * @returns {number} that place as a whole percent from 0 to 100.
   */
  function pointed(fraction) {
    return Math.round(Math.min(1, Math.max(0, fraction)) * PERCENT);
  }

  /**
   * @param {Object} band {lower, upper}.
   * @param {number} value a pointed() percent.
   * @returns {string} the thumb a press there takes: the nearer one, on a tie the lower one below it and else the
   * upper one.
   */
  function nearest(band, value) {
    const below = Math.abs(value - band.lower);
    const above = Math.abs(value - band.upper);
    return below < above || (below === above && value < band.lower) ? "lower" : "upper";
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @param {Object} now the controls' values in initial() shape.
   * @returns {Object|null} {limits, base, config, epp} of the save, null while nothing changed: limits the whole limits
   * object with the moved bands (null when no band moved), base the data.base of the limits.json it was built on,
   * which the hub refuses with 409 once another save replaced the file (null without limits), config {key: plain
   * number text} of the changed cap and toggle, epp the new preference or null.
   */
  function changes(data, now) {
    const before = initial(data);
    const moved = new Set(BANDS.filter(({metric}) => now[metric] && before[metric] && (now[metric].lower !== before[metric].lower || now[metric].upper !== before[metric].upper)).map(({metric}) => metric));
    const limits = moved.size && data.limits ? Object.fromEntries(Object.entries(data.limits).map(([metric, levels]) => [metric, moved.has(metric) ? {...levels, lower: now[metric].lower, upper: now[metric].upper} : levels])) : null;
    const config = {...(now.cap !== before.cap ? {[CAP.key]: String(now.cap)} : {}), ...(now.nice !== before.nice ? {[NICE.key]: now.nice ? "1" : "0"} : {})};
    const epp = now.epp && now.epp !== before.epp ? now.epp : null;
    return limits || Object.keys(config).length || epp ? {limits, base: limits ? data.base : null, config, epp} : null;
  }

  /**
   * @param {Object} data the /api/machine answer now was staged against.
   * @param {Object} now the controls' values in initial() shape.
   * @returns {Object} the staged values a limits conflict leaves alone: cap, nice and epp where now moved them from
   * data, never a band.
   */
  function unbanded(data, now) {
    const before = initial(data);
    return Object.fromEntries(["cap", "nice", "epp"].filter((key) => now[key] !== before[key]).map((key) => [key, now[key]]));
  }

  /**
   * @param {Object|null} drawn the data the controls were last built from, null before the first build and after a
   * save.
   * @param {Object} data the data to show.
   * @param {Object|null} now the controls' values in initial() shape.
   * @returns {boolean} whether the controls show data: always on the first build, for new data only while now stages
   * nothing against drawn, so a poll never moves a thumb the operator set and a change saved elsewhere still shows.
   */
  function rebuild(drawn, data, now) {
    return drawn === null || (drawn !== data && (!now || changes(drawn, now) === null));
  }

  /**
   * @param {Object} change changes() of a save.
   * @param {boolean} looser whether the new limits loosen those in force (Limits.loosened()).
   * @returns {Object[]} the items the hub signs for it, in its order: the limits item for a looser band, then one queue
   * `config set` item per config key.
   */
  function signed(change, looser) {
    return [...(change.limits && looser ? [{kind: "limits", limits: change.limits}] : []),
      ...Object.entries(change.config).map(([key, value]) => ({kind: "queue", argv: ["config", "set", key, value]}))];
  }

  return {PERCENT, GAUGES, CAP_MARK, BANDS, EDGES, CAP, NICE, EPP, full, reading, lines, initial, top, bounds, moved, keyed, pointed, nearest, changes, unbanded, rebuild, signed};
})();
if (typeof module === "object" && module.exports) {
  module.exports = MachinePanel;
}
