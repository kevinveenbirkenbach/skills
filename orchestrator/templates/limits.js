const Limits = (() => {
  "use strict";
  const METRICS = ["cpu", "ram", "swap", "disk", "psi"];
  const LEVELS = ["lower", "upper", "stop", "mayday"];
  const TARGETED = ["cpu", "ram"];
  const NAMES = {cpu: "CPU", ram: "RAM", swap: "Swap", disk: "Disk", psi: "PSI"};
  const LEVEL_NAMES = {lower: "lower", upper: "upper", stop: "STOP", mayday: "MAYDAY"};
  const ORDER = "lower < upper < STOP < MAYDAY";
  const SHOWN = [...LEVELS, "target"];
  const SHOWN_NAMES = {...LEVEL_NAMES, target: "target"};
  const MEANINGS = {
    lower: "the floor of the band: while CPU and RAM sit below it the queue starts the next job, and the live target climbs 2 points per poll while memory pressure stays calm",
    upper: "the queue starts no job whose footprint would lift the load above it; for RAM, swap, PSI and disk the watch warns above it, and a load above it drops the live target",
    stop: "above it the live guard holds every new job and the watch calls stop; for disk it is the floor below which the queue starts nothing",
    mayday: "the last alarm: above it the watch raises MAYDAY, for disk the critical alarm",
    target: "the live AIMD target between lower and upper, read only: the queue admits a job only while the load plus its footprint stays within it; it climbs 2 points per calm poll and drops to the middle of lower and itself on overload, rising PSI or swap-out",
  };
  const MEASURES = {
    cpu: "the share of CPU time spent busy, over all cores",
    ram: "the share of RAM in use, 100 less MemAvailable",
    swap: "the share of swap in use",
    disk: "the used share of a disk; the limits apply to the disk the watch guards",
    psi: "the memory pressure stall, PSI some avg10: the share of the last 10 seconds in which some task waited for memory",
  };
  const PERCENT = "percent";
  const FREE = "GB";
  const CORES = "cores";
  const UNITS = {cpu: [PERCENT, CORES], ram: [PERCENT, FREE], swap: [PERCENT, FREE], disk: [PERCENT, FREE], psi: [PERCENT]};
  const UNIT_NAMES = {[PERCENT]: "%", [FREE]: "GB free", [CORES]: "cores"};
  const FIELDS = ["value", "unit"];
  const EXACT = 2 ** 53;
  const number = (value) => typeof value === "number" && Number.isFinite(value);
  const percent = (value) => number(value) && value >= 0 && value <= 100;
  const plain = (value) => Boolean(value) && typeof value === "object" && !Array.isArray(value);
  const exactly = (value, keys) => plain(value) && Object.keys(value).length === keys.length && keys.every((key) => Object.hasOwn(value, key));
  const tenth = (value) => Math.round(value * 10) / 10;

  /**
   * @param level - a level as limits.json holds it: a bare percent or {value, unit}.
   * @returns it as {value, unit}, a bare value as a percent.
   */
  function entryOf(level) {
    return plain(level) ? {value: level.value, unit: level.unit} : {value: level, unit: PERCENT};
  }

  /**
   * @param value - a number in unit.
   * @param unit - one of the UNITS of its metric.
   * @returns the level limits.json stores: a percent stays a bare number, any other unit {value, unit}.
   */
  function levelOf(value, unit) {
    return unit === PERCENT ? value : {value, unit};
  }

  /**
   * @param a - a level.
   * @param b - a level.
   * @returns whether both hold the same value in the same unit.
   */
  function same(a, b) {
    const [x, y] = [entryOf(a), entryOf(b)];
    return x.value === y.value && x.unit === y.unit;
  }

  /**
   * @param metric - one of METRICS.
   * @param level - a level.
   * @returns why it is neither a percent from 0 to 100 nor {value, unit} of a unit of UNITS[metric] with a value up to
   * 2^53, the same rules as kvb-org-organize limits.py level_fault(); null when it is one.
   */
  function levelFault(metric, level) {
    if (!plain(level)) {
      return percent(level) ? null : `${NAMES[metric]} holds a value that is no percent from 0 to 100`;
    }
    if (!exactly(level, FIELDS)) {
      return `${NAMES[metric]} holds a level that is no object of exactly ${FIELDS.join(", ")}`;
    }
    if (!UNITS[metric].includes(level.unit)) {
      return `${NAMES[metric]} holds a level whose unit is not one of ${UNITS[metric].join(", ")}`;
    }
    if (level.unit === PERCENT) {
      return percent(level.value) ? null : `${NAMES[metric]} holds a value that is no percent from 0 to 100`;
    }
    if (!number(level.value) || level.value < 0) {
      return `${NAMES[metric]} holds a value in ${level.unit} that is no number from 0 up`;
    }
    return level.value <= EXACT ? null : `${NAMES[metric]} holds ${level.value} ${level.unit}, above 2^53, which a browser cannot hold exactly`;
  }

  /**
   * @param metric - one of METRICS.
   * @param level - a valid level.
   * @param totals - {cpu, ram, swap, disk} of the hub: cores and GB, each null when unknown.
   * @returns the level as a percent of the metric's current total, as limits.py share(): GB free as the used share
   * left over, cores as the busy share of all; null for an absolute level whose total is unknown or zero.
   */
  function share(metric, level, totals) {
    const {value, unit} = entryOf(level);
    if (unit === PERCENT) {
      return value;
    }
    const total = totals ? totals[metric] : null;
    if (!number(total) || total <= 0) {
      return null;
    }
    return unit === CORES ? 100 * value / total : 100 * (1 - value / total);
  }

  /**
   * @param metric - one of METRICS.
   * @param shared - a percent of the metric's current total.
   * @param unit - one of UNITS[metric].
   * @param totals - the hub's totals.
   * @returns the level at that percent in unit, its value rounded to a tenth; null when unit needs a total that is
   * unknown.
   */
  function inUnit(metric, shared, unit, totals) {
    if (unit === PERCENT) {
      return shared;
    }
    const total = totals ? totals[metric] : null;
    if (!number(total) || total <= 0) {
      return null;
    }
    return levelOf(tenth(unit === CORES ? total * shared / 100 : total * (1 - shared / 100)), unit);
  }

  /**
   * @param metric - one of METRICS.
   * @param level - a valid level.
   * @param unit - one of UNITS[metric].
   * @param totals - the hub's totals.
   * @returns the level switched to unit at the current total, a percent rounded to a tenth; the level itself in its
   * own unit; null while a total it needs is unknown.
   */
  function converted(metric, level, unit, totals) {
    if (entryOf(level).unit === unit) {
      return level;
    }
    const shared = share(metric, level, totals);
    return shared === null ? null : inUnit(metric, unit === PERCENT ? tenth(shared) : shared, unit, totals);
  }

  /**
   * @param level - a level.
   * @returns it as words, like `90 %`, `20 GB free` or `4 cores`.
   */
  function shown(level) {
    const {value, unit} = entryOf(level);
    return `${value} ${UNIT_NAMES[unit] || unit}`;
  }

  /**
   * @param metric - one of METRICS.
   * @param values - its valid levels in LEVELS order.
   * @param totals - the hub's totals.
   * @returns the values the order check compares, as limits.py order_fault(): percents of the current total; or a
   * string naming why they reach beyond the total or hold an absolute level whose total is unknown.
   */
  function ordered(metric, values, totals) {
    const shares = values.map((level) => share(metric, level, totals));
    if (!shares.includes(null)) {
      return shares.every(percent) ? shares : `${NAMES[metric]} holds a level beyond its current total`;
    }
    const units = new Set(values.map((level) => entryOf(level).unit));
    return `${NAMES[metric]} holds a level in ${[...units].filter((unit) => unit !== PERCENT).sort().join(" and ")} while its current total is unknown`;
  }

  /**
   * @param limits - a limits object as the page would save it.
   * @param totals - the hub's totals, null when none is known.
   * @returns why it is no limits object, the same rules as kvb-org-organize limits.py problem(): exactly METRICS, each
   * with exactly LEVELS, every level valid by levelFault(), lower < upper < STOP < MAYDAY in percent of the current
   * total; null when it is one.
   */
  function problem(limits, totals) {
    if (!exactly(limits, METRICS)) {
      return `the limits are no object of exactly ${METRICS.join(", ")}`;
    }
    for (const metric of METRICS) {
      const levels = limits[metric];
      if (!exactly(levels, LEVELS)) {
        return `${NAMES[metric]} holds not exactly ${LEVELS.join(", ")}`;
      }
      const values = LEVELS.map((level) => levels[level]);
      const fault = values.map((level) => levelFault(metric, level)).find(Boolean);
      if (fault) {
        return fault;
      }
      const compared = ordered(metric, values, totals);
      if (typeof compared === "string") {
        return compared;
      }
      if (!compared.every((value, index) => index === 0 || compared[index - 1] < value)) {
        return `${NAMES[metric]} breaks ${ORDER}: ${values.map(shown).join(" / ")}`;
      }
    }
    return null;
  }

  /**
   * @param metric - one of METRICS.
   * @param next - a valid level about to replace was.
   * @param was - the valid level in force.
   * @param totals - the hub's totals.
   * @returns whether next is looser, as limits.py looser(): a higher percent of the current total; without that total
   * a lower GB free in the same unit, and any change of unit.
   */
  function looser(metric, next, was, totals) {
    const [to, from] = [share(metric, next, totals), share(metric, was, totals)];
    if (to !== null && from !== null) {
      return to > from;
    }
    const [a, b] = [entryOf(next), entryOf(was)];
    if (a.unit !== b.unit) {
      return true;
    }
    return a.unit === FREE ? a.value < b.value : a.value > b.value;
  }

  /**
   * @param next - valid limits the page would save.
   * @param held - the limits in force, null while the queue config applies.
   * @returns every value of next looser than the one in force by looser() over no totals, as the hub decides it, as
   * {metric, level, from, to}, from null while none is in force: a higher lower or upper admits more load, a higher STOP
   * or MAYDAY raises an alarm threshold, compared in the unit both share, and a change of unit counts as looser, so
   * each needs the passkey; an empty list means every value stays or tightens.
   */
  function loosened(next, held) {
    return METRICS.flatMap((metric) => LEVELS.map((level) => ({metric, level, from: held ? held[metric][level] : null, to: next[metric][level]})))
      .filter((change) => change.from === null || looser(change.metric, change.to, change.from, null));
  }

  /**
   * @param limits - valid limits.
   * @param metric - one of METRICS.
   * @param level - one of LEVELS.
   * @param value - the new value.
   * @returns a copy of limits with only that value changed.
   */
  function withValue(limits, metric, level, value) {
    return {...limits, [metric]: {...limits[metric], [level]: value}};
  }

  /**
   * @param limits - the limits in force, or null.
   * @param profiles - {name: limits} of the hub.
   * @returns the name of the profile holding exactly these values, null for none.
   */
  function profileOf(limits, profiles) {
    if (!limits) {
      return null;
    }
    const found = Object.entries(profiles).find(([, values]) => METRICS.every((metric) => LEVELS.every((level) => same(values[metric][level], limits[metric][level]))));
    return found ? found[0] : null;
  }

  /**
   * @param change - one entry of loosened().
   * @returns it as words, like `CPU upper 90 → 95 %`, or `Disk STOP 5 % → 20 GB free` across a unit switch.
   */
  function said(change) {
    const words = `${NAMES[change.metric]} ${LEVEL_NAMES[change.level]}`;
    if (change.from === null) {
      return `${words} unset → ${shown(change.to)}`;
    }
    const [from, to] = [entryOf(change.from), entryOf(change.to)];
    return from.unit === to.unit ? `${words} ${from.value} → ${shown(change.to)}` : `${words} ${shown(change.from)} → ${shown(change.to)}`;
  }

  /**
   * @param level - one of SHOWN.
   * @returns what the level means and does, led by its name, for the tooltips of its lines, its menu entry and its
   * matrix column.
   */
  function meaning(level) {
    return `${SHOWN_NAMES[level]}: ${MEANINGS[level]}`;
  }

  /**
   * @param metric - one of METRICS.
   * @returns what the metric measures, led by its name, for the tooltips of its menu entry, its matrix row head and
   * its series chips.
   */
  function measures(metric) {
    return `${NAMES[metric]}: ${MEASURES[metric]}`;
  }

  /**
   * @param y - a y in the chart's coordinates.
   * @param top - the y of 100 %.
   * @param bottom - the y of 0 %.
   * @returns the whole percent from 0 to 100 at y, the inverse of pixelOf(); a y beyond either edge gives that edge.
   */
  function valueAt(y, top, bottom) {
    return Math.min(100, Math.max(0, Math.round((1 - (y - top) / (bottom - top)) * 100)));
  }

  /**
   * @param value - a percent.
   * @param top - the y of 100 %.
   * @param bottom - the y of 0 %.
   * @returns the y of value on the chart.
   */
  function pixelOf(value, top, bottom) {
    return top + (1 - value / 100) * (bottom - top);
  }

  /**
   * @param base - valid limits the staged values apply to.
   * @param staged - {"<metric>.<level>": value} of the moved lines.
   * @returns a copy of base with every staged value in place.
   */
  function applied(base, staged) {
    return Object.entries(staged).reduce((limits, [key, value]) => {
      const [metric, level] = key.split(".");
      return withValue(limits, metric, level, value);
    }, base);
  }

  /**
   * @param next - limits with the staged values in place.
   * @param staged - {"<metric>.<level>": level} of the moved lines.
   * @param totals - the hub's totals.
   * @returns the first order break of next as {metric, level, words}, level the staged line of the broken pair (its
   * upper one when neither or both are staged) and words naming it, compared in percent of the current total; a
   * staged level levelFault() refuses breaks first, then one ordered() cannot compare; null without a break.
   */
  function orderBreak(next, staged, totals) {
    for (const metric of METRICS) {
      const bad = LEVELS.find((level) => Object.hasOwn(staged, `${metric}.${level}`) && levelFault(metric, next[metric][level]));
      if (bad) {
        const unit = entryOf(next[metric][bad]).unit;
        return {metric, level: bad, words: `${NAMES[metric]} ${LEVEL_NAMES[bad]} is no ${unit === PERCENT ? "percent from 0 to 100" : `number of ${UNIT_NAMES[unit] || unit} from 0 up`}`};
      }
    }
    for (const metric of METRICS) {
      const values = LEVELS.map((level) => next[metric][level]);
      const compared = ordered(metric, values, totals);
      if (typeof compared === "string") {
        const level = LEVELS.find((entry) => Object.hasOwn(staged, `${metric}.${entry}`)) || LEVELS[0];
        return {metric, level, words: compared};
      }
      const index = compared.findIndex((value, at) => at > 0 && !(compared[at - 1] < value));
      if (index > 0) {
        const [low, high] = [LEVELS[index - 1], LEVELS[index]];
        const level = !Object.hasOwn(staged, `${metric}.${high}`) && Object.hasOwn(staged, `${metric}.${low}`) ? low : high;
        const words = level === low ? `must stay below ${LEVEL_NAMES[high]} ${shown(values[index])}` : `must stay above ${LEVEL_NAMES[low]} ${shown(values[index - 1])}`;
        return {metric, level, words: `${NAMES[metric]} ${LEVEL_NAMES[level]} ${shown(next[metric][level])} breaks ${ORDER}: it ${words}`};
      }
    }
    return null;
  }

  /**
   * @param base - valid limits the lines show: those in force, or a profile while none is.
   * @param held - the limits in force, null while the queue config applies.
   * @param staged - {"<metric>.<level>": level} of the moved lines.
   * @param totals - the hub's totals.
   * @returns {next, changes, loose, broken}: next the limits Save would send; changes every staged level apart from
   * base as {metric, level, from, to, kind}, kind looser by looser() and tighter otherwise; loose loosened() of next
   * against held, so one passkey signature covers the whole batch once it is not empty; broken orderBreak(), which
   * blocks Save.
   */
  function review(base, held, staged, totals) {
    const next = applied(base, staged);
    const changes = METRICS.flatMap((metric) => LEVELS.filter((level) => Object.hasOwn(staged, `${metric}.${level}`) && !same(staged[`${metric}.${level}`], base[metric][level]))
      .map((level) => ({metric, level, from: base[metric][level], to: next[metric][level], kind: !levelFault(metric, next[metric][level]) && looser(metric, next[metric][level], base[metric][level], totals) ? "looser" : "tighter"})));
    const broken = orderBreak(next, staged, totals);
    return {next, changes, loose: broken ? [] : loosened(next, held), broken};
  }

  return {METRICS, LEVELS, TARGETED, NAMES, LEVEL_NAMES, ORDER, SHOWN, SHOWN_NAMES, MEASURES, PERCENT, UNITS, UNIT_NAMES, entryOf, levelOf, same, share, inUnit, converted, shown, problem, looser, loosened, withValue, profileOf, said, meaning, measures, valueAt, pixelOf, applied, review};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Limits;
}
