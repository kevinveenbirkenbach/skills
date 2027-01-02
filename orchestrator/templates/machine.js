const MachinePanel = (() => {
  "use strict";
  const PERCENT = 100;
  const GAUGES = [
    {id: "temp", key: "temp_c", name: "CPU temperature", icon: "bi-thermometer-half", unit: "°C", per: 1, digits: 0, max: 110, scale: null, chart: true, home: true,
      tip: "CPU temperature: the hottest coretemp package sensor, /sys/class/hwmon/*/temp1_input, in °C; beside it the median, the second hottest and the max of its Core N inputs, which the queue's thermal gate reads"},
    {id: "throttle", key: "throttle_pct", name: "Throttled", icon: "bi-fire", unit: "%", per: 1, digits: 0, max: PERCENT, scale: null, chart: false, home: true,
      tip: "Throttled: share of the last 15 minutes the package was throttled, from /sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_total_time_ms, in %"},
    {id: "load", key: "cpu", name: "CPU load", icon: "bi-cpu", unit: "%", per: 1, digits: 0, max: PERCENT, scale: null, chart: false, home: true,
      tip: "CPU load: busy share of all cores since the last sample, from /proc/stat, in %"},
    {id: "clock", key: "clock_mhz", name: "CPU clock", icon: "bi-soundwave", unit: "GHz", per: 1000, digits: 1, max: null, scale: "clock_max_mhz", chart: true, home: false,
      tip: "CPU clock: mean of /sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq over the online cores, in GHz; full at the largest cpufreq/cpuinfo_max_freq"},
    {id: "throughput", key: "throughput_pct", name: "Throughput", icon: "bi-lightning-charge", unit: "%", per: 1, digits: 0, max: PERCENT, scale: null, chart: true, home: false,
      tip: "Throughput: each online core's busy share since the last sample (/proc/stat) times its clock (cpufreq/scaling_cur_freq) over the sum of their cpufreq/cpuinfo_max_freq, in %"},
  ];
  const CAP_MARK = "the dashed line marks the package upper of the queue's hold step, the cap of a config that still sets one; it turns red while the hold step holds";
  const OWN_SCALE = "the dash-dotted line shows it as a share of its own full scale, which the idle and saturated bands of CPU, RAM and swap do not judge:";
  const LINE = "machine";
  const BANDS = [
    {metric: "cpu", name: "CPU band", icon: "bi-speedometer", tip: "CPU band: below the lower % the queue grants more jobs, above the upper % none; saved to limits.json"},
    {metric: "ram", name: "RAM band", icon: "bi-memory", tip: "RAM band: below the lower % the queue grants more jobs, above the upper % none; saved to limits.json"},
  ];
  const EDGES = ["lower", "upper"];
  const THERMAL = {key: "load_limits.thermal", name: "Thermal steps", icon: "bi-thermometer-high",
    tip: "Thermal steps: hold (no job starts) and light (only light kinds start) each start once a value reaches its upper and end once every value is at or under its lower, each value the median of the last polls readings, second the second hottest core; queue config load_limits.thermal, °C, within the bounds of thermal.json"};
  const STEPS = ["hold", "light"];
  const SIDES = ["upper", "lower"];
  const METRICS = ["package", "min", "median", "second", "max"];
  const CORES = ["median", "second", "max"];
  const FALLBACK = "core inputs missing: package decides";
  const POLLS = "polls";
  const NICE = {key: "load_limits.held_nice", name: "Jobs nachrangig", icon: "bi-arrow-down-circle",
    tip: "Jobs nachrangig: queue jobs run under nice 10 and idle ionice and yield to your sessions; queue config load_limits.held_nice"};
  const EPP = {name: "Energy preference", icon: "bi-battery-half", tip: "Energy preference: energy_performance_preference of the CPU, set as root by the set_epp script (requirement 307)",
    missing: "Energy preference: not installed yet; the set_epp script of requirement 307 sets it once installed"};
  const LIMITS = [
    {id: "watches", key: "inotify_watches", max: "inotify_watches_max", name: "inotify watches", icon: "bi-eye",
      tip: "inotify watches: the inotify lines of /proc/<pid>/fdinfo/<fd> over every anon_inode:inotify fd of your processes, against fs.inotify.max_user_watches; the hub's path units fail once it is full"},
    {id: "instances", key: "inotify_instances", max: "inotify_instances_max", name: "inotify instances", icon: "bi-collection",
      tip: "inotify instances: the anon_inode:inotify fds of your processes, against fs.inotify.max_user_instances"},
  ];
  const INOTIFY = {name: "inotify watch limit", icon: "bi-eye",
    tip: "inotify watch limit: fs.inotify.max_user_watches, about 1 KB of kernel memory per watch, set as root with 8192 instances by the set_inotify script (requirement 418), which restarts the hub's failed path units",
    missing: "inotify watch limit: not installed yet; the set_inotify script of requirement 418 sets it once installed"};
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
   * @param {Object} data the /api/machine answer.
   * @returns {number|null} the package upper of the queue's hold step in °C, the cap of a config that still sets one,
   * null without one.
   */
  function holdMark(data) {
    const hold = data.thermal && data.thermal.steps ? data.thermal.steps.hold : null;
    const mark = hold && hold.upper ? hold.upper.package : null;
    return finite(mark) ? mark : null;
  }

  /**
   * @param {Object} gauge an entry of GAUGES.
   * @param {Object} data the /api/machine answer.
   * @returns {Object} {value, share, text, hot, cap}: the reading or null, its share of full() from 0 to 1 (0 without
   * a reading or a full scale), its text in the gauge's unit (the reading over per, with digits decimals; "–" without
   * one), hot whether the queue's hold step holds (temperature only), cap the share of holdMark() or null.
   */
  function reading(gauge, data) {
    const value = finite(data[gauge.key]) ? data[gauge.key] : null;
    const top = full(gauge, data);
    const mark = gauge.id === "temp" && top !== null ? holdMark(data) : null;
    const share = value === null || top === null ? 0 : Math.min(1, Math.max(0, value / top));
    return {value, share, text: value === null ? "–" : `${(value / gauge.per).toFixed(gauge.digits)} ${gauge.unit}`,
      hot: gauge.id === "temp" && Boolean(data.thermal) && data.thermal.step === "none", cap: mark === null ? null : Math.min(1, mark / top)};
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @returns {string} "median <m> · second <s> · max <x> °C", the CORES readings of the queue's thermal gate the temperature gauge
   * shows beside the package, each whole; FALLBACK while core inputs are missing and the package decides; "" without
   * either.
   */
  function cores(data) {
    if (data.thermal && data.thermal.fallback) {
      return FALLBACK;
    }
    const shown = CORES.filter((name) => finite(data[`temp_${name}_c`])).map((name) => `${name} ${Math.round(data[`temp_${name}_c`])}`);
    return shown.length ? `${shown.join(" · ")} °C` : "";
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
   * @returns {string} "<name> <watches>" of its inotify_holders, the processes holding the most watches, joined by
   * ", "; "" without one.
   */
  function holders(data) {
    const found = Array.isArray(data.inotify_holders) ? data.inotify_holders : [];
    return found.filter((one) => one && typeof one.name === "string" && finite(one.watches)).map((one) => `${one.name} ${one.watches}`).join(", ");
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @returns {string} "Outside the queue: <name> <cpu> %, …" of its busiest, the programs that take the most processor
   * time there; "" without one.
   */
  function outsiders(data) {
    const found = (Array.isArray(data.busiest) ? data.busiest : []).filter((one) => one && typeof one.name === "string" && finite(one.cpu));
    return found.length ? `Outside the queue: ${found.map((one) => `${one.name} ${Math.round(one.cpu)} %`).join(", ")}` : "";
  }

  /**
   * @param {Object} limit an entry of LIMITS.
   * @param {Object} data the /api/machine answer.
   * @returns {Object} {used, max, share, text, tip}: the count and the kernel limit or null each, the count's share of
   * the limit from 0 to 1 (0 without both), text "<used> / <max> · <percent> %" ("–" without both) and the tooltip, the
   * watch gauge's naming the holders().
   */
  function limitReading(limit, data) {
    const used = finite(data[limit.key]) ? data[limit.key] : null;
    const max = finite(data[limit.max]) && data[limit.max] > 0 ? data[limit.max] : null;
    const known = used !== null && max !== null;
    const held = limit.id === "watches" ? holders(data) : "";
    return {used, max, share: known ? Math.min(1, used / max) : 0, text: known ? `${used} / ${max} · ${Math.round((used / max) * PERCENT)} %` : "–",
      tip: held ? `${limit.tip}; top holders: ${held}` : limit.tip};
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @returns {Object} the readings a poll refreshes while the controls stage a change: every GAUGES and LIMITS count and
   * the inotify holders and the busiest programs, never a limit a control starts from.
   */
  function live(data) {
    return Object.fromEntries([...GAUGES.map((gauge) => gauge.key), ...LIMITS.map((limit) => limit.key), "inotify_holders", "busiest"].map((key) => [key, data[key]]));
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @returns {number[]} the watch limits the dropdown offers: the set_inotify schema's inotify_choices, and the limit
   * in force where the schema lacks it, ascending.
   */
  function watchChoices(data) {
    const choices = Array.isArray(data.inotify_choices) ? data.inotify_choices.filter(finite) : [];
    const current = finite(data.inotify_watches_max) && !choices.includes(data.inotify_watches_max) ? [data.inotify_watches_max] : [];
    return [...choices, ...current].sort((a, b) => a - b);
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @returns {Object} the values the controls start from: cpu and ram {lower, upper} (null without limits in force),
   * steps a copy of the queue's thermal steps {hold, light} of {upper, lower} {metric: °C} maps and polls (both null
   * without a thermal gate in the feed), nice true unless held_nice is 0, epp the current preference, inotify the watch
   * limit in force or null.
   */
  function initial(data) {
    const bands = data.bands || {};
    const gate = data.thermal && data.thermal.steps ? data.thermal : null;
    const steps = gate ? Object.fromEntries(STEPS.map((step) => [step, Object.fromEntries(SIDES.map((side) => [side, {...gate.steps[step][side]}]))])) : null;
    return {cpu: bands.cpu || null, ram: bands.ram || null, steps, polls: gate ? gate.polls : null, nice: data.held_nice !== 0, epp: data.epp || null,
      inotify: finite(data.inotify_watches_max) ? data.inotify_watches_max : null};
  }

  /**
   * @param {Object} data the /api/machine answer.
   * @param {string} name "temp_c" for a step value, POLLS for polls.
   * @returns {number[]|null} [low, high] of that bound the feed carries from thermal.json, null without it.
   */
  function bound(data, name) {
    const found = data.thermal && data.thermal.bounds ? data.thermal.bounds[name] : null;
    return Array.isArray(found) && found.length === 2 && found.every(finite) ? found : null;
  }

  /**
   * @param {Object} now the controls' values in initial() shape.
   * @param {Object} data the /api/machine answer whose bounds hold every value.
   * @param {string[]} path [step, side, metric] of a step value or [POLLS].
   * @param {string} text the input's value.
   * @returns {Object|null} now with that value, null for text that is no whole number inside its bound() or for a
   * lower at or over the upper of its step and metric.
   */
  function thermalSet(now, data, path, text) {
    const value = Number(text);
    const range = bound(data, path[0] === POLLS ? POLLS : "temp_c");
    if (!now.steps || range === null || String(text).trim() === "" || !Number.isInteger(value) || value < range[0] || value > range[1]) {
      return null;
    }
    if (path[0] === POLLS) {
      return {...now, polls: value};
    }
    const [step, side, metric] = path;
    const sides = {...now.steps[step], [side]: {...now.steps[step][side], [metric]: value}};
    const [upper, lower] = [sides.upper[metric], sides.lower[metric]];
    return finite(upper) && finite(lower) && lower >= upper ? null : {...now, steps: {...now.steps, [step]: sides}};
  }

  /**
   * @param {Object} before initial() of the data.
   * @param {Object} now the controls' values in initial() shape.
   * @returns {Object} {`load_limits.thermal.<step>.<side>.<metric>` or `load_limits.thermal.polls`: plain number text}
   * of every value now changed, raised uppers first, then the lowers, then lowered uppers and polls; signed() sends them
   * in one `config set`, which the queue checks as a whole.
   */
  function thermalConfig(before, now) {
    if (!now.steps || !before.steps) {
      return {};
    }
    const moved = STEPS.flatMap((step) => SIDES.flatMap((side) => METRICS.filter((metric) => finite(now.steps[step][side][metric]) && now.steps[step][side][metric] !== before.steps[step][side][metric])
      .map((metric) => ({path: [step, side, metric], from: before.steps[step][side][metric], to: now.steps[step][side][metric]}))));
    const rank = (one) => (one.path[1] === "lower" ? 1 : !finite(one.from) || one.to > one.from ? 0 : 2);
    const ordered = [...moved].sort((a, b) => rank(a) - rank(b)).map((one) => [`${THERMAL.key}.${one.path.join(".")}`, String(one.to)]);
    return Object.fromEntries([...ordered, ...(finite(now.polls) && now.polls !== before.polls ? [[`${THERMAL.key}.${POLLS}`, String(now.polls)]] : [])]);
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
   * @returns {Object|null} {limits, base, config, epp, inotify} of the save, null while nothing changed: limits the
   * whole limits object with the moved bands (null when no band moved), base the data.base of the limits.json it was
   * built on, which the hub refuses with 409 once another save replaced the file (null without limits), config {key:
   * plain number text} of the changed step values and polls (thermalConfig()) and toggle, epp the new preference or
   * null, inotify the new watch limit or null.
   */
  function changes(data, now) {
    const before = initial(data);
    const moved = new Set(BANDS.filter(({metric}) => now[metric] && before[metric] && (now[metric].lower !== before[metric].lower || now[metric].upper !== before[metric].upper)).map(({metric}) => metric));
    const limits = moved.size && data.limits ? Object.fromEntries(Object.entries(data.limits).map(([metric, levels]) => [metric, moved.has(metric) ? {...levels, lower: now[metric].lower, upper: now[metric].upper} : levels])) : null;
    const config = {...thermalConfig(before, now), ...(now.nice !== before.nice ? {[NICE.key]: now.nice ? "1" : "0"} : {})};
    const epp = now.epp && now.epp !== before.epp ? now.epp : null;
    const inotify = finite(now.inotify) && now.inotify !== before.inotify ? now.inotify : null;
    return limits || Object.keys(config).length || epp || inotify ? {limits, base: limits ? data.base : null, config, epp, inotify} : null;
  }

  /**
   * @param {Object} data the /api/machine answer now was staged against.
   * @param {Object} now the controls' values in initial() shape.
   * @returns {Object} the staged values a limits conflict leaves alone: steps, polls, nice, epp and inotify where now
   * moved them from data, never a band.
   */
  function unbanded(data, now) {
    const before = initial(data);
    return Object.fromEntries(["steps", POLLS, "nice", "epp", "inotify"].filter((key) => JSON.stringify(now[key]) !== JSON.stringify(before[key])).map((key) => [key, now[key]]));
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
   * `config set` item of every THERMAL value together, which the queue checks as one change, then one per other key.
   */
  function signed(change, looser) {
    const entries = Object.entries(change.config);
    const thermal = entries.filter(([key]) => key.startsWith(`${THERMAL.key}.`)).flat();
    return [...(change.limits && looser ? [{kind: "limits", limits: change.limits}] : []),
      ...(thermal.length ? [{kind: "queue", argv: ["config", "set", ...thermal]}] : []),
      ...entries.filter(([key]) => !key.startsWith(`${THERMAL.key}.`)).map(([key, value]) => ({kind: "queue", argv: ["config", "set", key, value]}))];
  }

  return {PERCENT, GAUGES, CAP_MARK, BANDS, EDGES, THERMAL, STEPS, SIDES, METRICS, FALLBACK, POLLS, NICE, EPP, LIMITS, INOTIFY, full, holdMark, reading, cores, lines, holders,
    outsiders, limitReading, live, watchChoices, initial, bound, thermalSet, thermalConfig, top, bounds, moved, keyed, pointed, nearest, changes, unbanded, rebuild, signed};
})();
if (typeof module === "object" && module.exports) {
  module.exports = MachinePanel;
}
