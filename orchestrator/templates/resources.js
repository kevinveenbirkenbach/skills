const Resources = (() => {
  "use strict";
  const IDLE = 30;
  const SATURATED = 90;
  const CALM = 50;
  const BLOCKED = 600;
  const GAP = 1800;
  const STEP = 60;
  const HOUR = 3600;
  const COUNTS = ["input", "output", "cache_read", "cache_write"];
  const ZONES = [{kind: "idle", from: 0, to: IDLE}, {kind: "saturated", from: SATURATED, to: 100}];
  const COUNT_UNITS = [[1e12, "T"], [1e9, "B"], [1e6, "M"], [1e3, "k"]];
  const ROUNDS_UP = 0.99995;
  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const share = (part, whole) => (finite(part) && finite(whole) && whole > 0 ? Math.round((1000 * part) / whole) / 10 : null);
  const listOf = (row, key) => (Array.isArray(row[key]) ? row[key].filter((item) => item && typeof item === "object") : []);
  const timed = (samples) => samples.filter((row) => row && finite(row.t));
  const panel = () => (typeof MachinePanel === "object" ? MachinePanel : require("./machine.js"));

  function series(samples, pick) {
    const found = new Map();
    for (const row of timed(samples)) {
      for (const [name, kind, value] of pick(row)) {
        const key = `${kind}\u0000${name}`;
        if (!found.has(key)) {
          found.set(key, {name: String(name), kind, points: []});
        }
        found.get(key).points.push([row.t, finite(value) ? value : null]);
      }
    }
    return [...found.values()];
  }

  function lines(samples) {
    return {
      disks: series(samples, (row) => listOf(row, "disks").map((disk) => [disk.mount, "disk", share(disk.used, disk.total)])),
      host: series(samples, (row) => [["CPU", "host", row.cpu], ["RAM", "host", row.ram], ["Swap", "host", row.swap]]),
      gpu: series(samples, (row) => listOf(row, "gpus").flatMap((gpu) => [[gpu.name, "util", gpu.asleep ? null : gpu.util], [gpu.name, "vram", gpu.asleep ? null : share(gpu.vram_used, gpu.vram_total)]])),
    };
  }

  /**
   * @param samples - sampler rows.
   * @returns every percent line of lines() on one axis: the disks, then CPU, RAM and swap, then each GPU and its VRAM.
   */
  function hardware(samples) {
    const found = lines(samples);
    return [...found.disks, ...found.host, ...found.gpu];
  }

  /**
   * @param samples - sampler rows.
   * @returns the Machine gauges' chart lines, MachinePanel.lines() of the samples: clock, temperature and throughput,
   * each on the percent axis as its share of the gauge's full scale.
   */
  function machine(samples) {
    return panel().lines(samples);
  }

  function segments(points) {
    const found = [];
    let current = [];
    let last = null;
    for (const [t, value] of points) {
      if (current.length && (value === null || t - last > GAP)) {
        found.push(current);
        current = [];
      }
      if (value !== null) {
        current.push([t, value]);
      }
      last = t;
    }
    if (current.length) {
      found.push(current);
    }
    return found;
  }

  function spans(samples, test, value) {
    const rows = timed(samples);
    const found = [];
    let open = null;
    rows.forEach((row, index) => {
      if (open && index && row.t - rows[index - 1].t > GAP) {
        found.push(open);
        open = null;
      }
      if (!test(row)) {
        if (open) {
          found.push(open);
        }
        open = null;
        return;
      }
      const next = rows[index + 1];
      const end = row.t + (next && next.t - row.t <= GAP ? next.t - row.t : STEP);
      const peak = value(row);
      open = open ? {from: open.from, to: end, peak: Math.max(open.peak, peak)} : {from: row.t, to: end, peak};
    });
    if (open) {
      found.push(open);
    }
    return found;
  }

  function waits(samples) {
    const waiting = (row) => (row.queue && finite(row.queue.waiting) ? row.queue.waiting : 0);
    return spans(samples, (row) => waiting(row) > 0 && finite(row.cpu) && finite(row.ram) && row.cpu < CALM && row.ram < CALM, waiting);
  }

  function headOf(row) {
    const head = row.queue && row.queue.head;
    if (!head || typeof head !== "object" || typeof head.id !== "string" || !finite(head.waited_s)) {
      return null;
    }
    return {id: head.id, waited: head.waited_s, reason: typeof head.reason === "string" ? head.reason : ""};
  }

  const hungOf = (row) => (row.queue && Array.isArray(row.queue.hung) ? row.queue.hung.filter((id) => typeof id === "string") : []);
  const jobsOf = (row) => (row.queue && row.queue.jobs && typeof row.queue.jobs === "object" ? Object.entries(row.queue.jobs) : []);
  const textOf = (value, key) => (value && typeof value === "object" && typeof value[key] === "string" ? value[key] : "");
  const ownerOf = (value) => ({agent: textOf(value, "agent"), task: textOf(value, "task"), ...(textOf(value, "title") ? {title: textOf(value, "title")} : {})});

  function headSteps(rows) {
    const found = [];
    for (const row of rows) {
      const head = headOf(row);
      if (!head) {
        continue;
      }
      const last = found[found.length - 1];
      if (last && last.id === head.id && last.reason === head.reason) {
        last.to = row.t;
      } else {
        found.push({id: head.id, reason: head.reason, from: row.t, to: row.t});
      }
    }
    return found;
  }

  /**
   * @param samples - sampler rows.
   * @param test - whether a row belongs to a span.
   * @param value - the number of a row its span's peak is the largest of.
   * @param more - the extra keys of a span from the rows in it.
   * @returns spans() of test and value, each with more() of its rows, steps (per run of one head with one reason
   * its id, reason and first and last row time), hung, every id suspect hung in it, once, and jobs, {id: {agent,
   * task}} of each step and hung id the queue named an owner for, the last row naming it winning.
   */
  function queueSpans(samples, test, value, more) {
    const rows = timed(samples).filter(test);
    return spans(samples, test, value).map((span) => {
      const inside = rows.filter((row) => row.t === span.from || (row.t > span.from && row.t < span.to));
      const steps = headSteps(inside);
      const hung = [...new Set(inside.flatMap(hungOf))];
      const owners = new Map(inside.flatMap(jobsOf));
      const jobs = Object.fromEntries([...new Set([...steps.map((step) => step.id), ...hung])].filter((id) => owners.has(id)).map((id) => [id, ownerOf(owners.get(id))]));
      return {...span, ...more(inside), steps, hung, jobs};
    });
  }

  /**
   * @param mark - a blocked or hung mark of blocked() or hung().
   * @param live - the rows of the queue now, each {id, status, ...}; anything else counts as an empty queue.
   * @returns {heads, hung}: heads one row per step, {id, reason, from, to, agent, task, job}, job the row of live that
   * still waits under that id on the last step of the id, else null; hung one row per hung id, {id, agent, task};
   * agent and task "" where the mark names no owner; a row also carries title (130), the mark's or else the live
   * row's, when either names one, and command, the live row's cmd, when the live row has the title.
   */
  function queueRows(mark, live) {
    const titled = (id) => {
      const row = Array.isArray(live) ? live.find((job) => job && job.id === id && textOf(job, "title")) : null;
      return row ? {title: row.title, ...(textOf(row, "cmd") ? {command: row.cmd} : {})} : {};
    };
    const owner = (id) => ({...titled(id), ...ownerOf(mark.jobs && Object.hasOwn(mark.jobs, id) ? mark.jobs[id] : null)});
    const waiting = (id) => (Array.isArray(live) && live.find((job) => job && job.id === id && job.status === "waiting")) || null;
    const last = (id) => mark.steps.findLastIndex((step) => step.id === id);
    return {
      heads: mark.steps.map((step, index) => ({...step, ...owner(step.id), job: last(step.id) === index ? waiting(step.id) : null})),
      hung: mark.hung.map((id) => ({id, ...owner(id)})),
    };
  }

  /**
   * @param samples - sampler rows.
   * @returns queueSpans() where the queue head had waited at least BLOCKED seconds, peak the longest wait in
   * seconds, head and reason those of the span's last row.
   */
  function blocked(samples) {
    const waited = (row) => {
      const head = headOf(row);
      return head === null ? 0 : head.waited;
    };
    return queueSpans(samples, (row) => waited(row) >= BLOCKED, waited, (inside) => {
      const last = headOf(inside[inside.length - 1]);
      return {head: last.id, reason: last.reason};
    });
  }

  /**
   * @param samples - sampler rows.
   * @returns queueSpans() where the queue listed an active job as suspect hung, peak the most such jobs at once.
   */
  function hung(samples) {
    return queueSpans(samples, (row) => hungOf(row).length > 0, (row) => hungOf(row).length, () => ({}));
  }

  function gpuSpans(samples, test) {
    const names = [...new Set(timed(samples).flatMap((row) => listOf(row, "gpus").filter(test).map((gpu) => String(gpu.name))))];
    return names.map((name) => ({name, spans: spans(samples, (row) => listOf(row, "gpus").some((gpu) => String(gpu.name) === name && test(gpu)), () => 1)}));
  }

  const asleep = (samples) => gpuSpans(samples, (gpu) => gpu.asleep === true);
  const unread = (gpu) => gpu.asleep !== true && !finite(gpu.util) && !finite(gpu.vram_used);

  /**
   * @param samples - sampler rows.
   * @returns gpuSpans() of every awake GPU without a reading, each span with causes: the distinct nvidia-smi error
   * lines (gpu.error) its rows recorded, in order; empty when none did.
   */
  function unknown(samples) {
    const rows = timed(samples);
    return gpuSpans(samples, unread).map(({name, spans: found}) => ({name, spans: found.map((span) => ({...span, causes: [...new Set(rows
      .filter((row) => row.t >= span.from && row.t < span.to)
      .flatMap((row) => listOf(row, "gpus").filter((gpu) => String(gpu.name) === name && unread(gpu) && typeof gpu.error === "string" && gpu.error !== "").map((gpu) => gpu.error)))]}))}));
  }

  function stack(tokens) {
    const totals = new Map();
    const hours = new Map();
    for (const row of tokens) {
      if (!row || !finite(row.t) || typeof row.agent !== "string") {
        continue;
      }
      const counts = COUNTS.map((name) => (finite(row[name]) && row[name] > 0 ? row[name] : 0));
      const sum = counts.reduce((total, value) => total + value, 0);
      if (!totals.has(row.agent)) {
        totals.set(row.agent, 0);
      }
      totals.set(row.agent, totals.get(row.agent) + sum);
      if (!hours.has(row.t)) {
        hours.set(row.t, new Map());
      }
      const hour = hours.get(row.t);
      if (!hour.has(row.agent)) {
        hour.set(row.agent, {agent: row.agent, total: 0, models: [], ...Object.fromEntries(COUNTS.map((name) => [name, 0]))});
      }
      const entry = hour.get(row.agent);
      COUNTS.forEach((name, index) => {
        entry[name] += counts[index];
      });
      entry.total += sum;
      if (typeof row.model === "string" && !entry.models.includes(row.model)) {
        entry.models.push(row.model);
      }
    }
    const agents = [...totals].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([agent]) => agent);
    const bars = [...hours.keys()].sort((a, b) => a - b).map((t) => {
      let base = 0;
      const parts = agents.filter((agent) => hours.get(t).has(agent)).map((agent) => {
        const entry = hours.get(t).get(agent);
        const part = {...entry, from: base, to: base + entry.total};
        base += entry.total;
        return part;
      });
      return {t, total: base, parts};
    });
    return {agents, totals: Object.fromEntries(totals), bars, top: Math.max(0, ...bars.map((bar) => bar.total))};
  }

  /**
   * @param tokens - token rows as stack() takes them.
   * @returns {agents, lines: [{agent, points: [[t, sum]]}], top}: per agent its running sum, 0 at the first hour's
   * start and then at the end of every hour any agent spent in, so a line never decreases; top is the largest sum.
   */
  function accumulate(tokens) {
    const {agents, bars} = stack(tokens);
    const sums = new Map(agents.map((agent) => [agent, 0]));
    const found = new Map(agents.map((agent) => [agent, bars.length ? [[bars[0].t, 0]] : []]));
    for (const bar of bars) {
      for (const part of bar.parts) {
        sums.set(part.agent, sums.get(part.agent) + part.total);
      }
      for (const agent of agents) {
        found.get(agent).push([bar.t + HOUR, sums.get(agent)]);
      }
    }
    return {agents, lines: agents.map((agent) => ({agent, points: found.get(agent)})), top: Math.max(0, ...sums.values())};
  }

  /**
   * @param points - Plan.burn() points of the window.
   * @returns {top, done, scope}: the largest scope in the window and the done and scope series as [t, percent of
   * that scope]; both stay 0 while the scope is empty.
   */
  function burnup(points) {
    const top = Math.max(0, ...points.map((point) => point.scope));
    const percent = (value) => (top > 0 ? (100 * value) / top : 0);
    return {top, done: points.map((point) => [point.t, percent(point.done)]), scope: points.map((point) => [point.t, percent(point.scope)])};
  }

  /**
   * @param value - a count.
   * @returns the count with one decimal in the largest of k, M, B and T it reaches once rounded to that decimal,
   * else as a whole number.
   */
  function compact(value) {
    const unit = COUNT_UNITS.find(([size]) => value >= size * ROUNDS_UP);
    return unit ? `${(value / unit[0]).toFixed(1)}${unit[1]}` : String(Math.round(value));
  }

  /**
   * @param moment - {day, time}: day 0 for Sunday to 6 for Saturday, time HH:MM, both local.
   * @param now - epoch milliseconds.
   * @returns the epoch milliseconds of the latest local moment at or before now; days step by the calendar, so a DST
   * change keeps the wall clock time.
   */
  function lastMoment(moment, now) {
    const [hours, minutes] = moment.time.split(":").map(Number);
    const at = new Date(now);
    at.setHours(hours, minutes, 0, 0);
    at.setDate(at.getDate() - ((at.getDay() - moment.day + 7) % 7));
    if (at.getTime() > now) {
      at.setDate(at.getDate() - 7);
    }
    return at.getTime();
  }

  function nextMoment(moment, now) {
    const at = new Date(lastMoment(moment, now));
    at.setDate(at.getDate() + 7);
    return at.getTime();
  }

  /**
   * @param entry - one account's usage from /api/accounts: {total, hours: [[t, tokens]]}, t in epoch seconds.
   * @param reset - the account's weekly reset {day, time}, or null for the unassigned tokens.
   * @param now - epoch milliseconds.
   * @returns {since, today, total}: tokens of the hours from the last reset (null without a reset), from local
   * midnight, and of all rows; an hour counts once its start is at or after the bound.
   */
  function accountUsage(entry, reset, now) {
    const midnight = new Date(now);
    midnight.setHours(0, 0, 0, 0);
    const from = (bound) => entry.hours.filter(([t]) => t * 1000 >= bound).reduce((sum, [, tokens]) => sum + tokens, 0);
    return {since: reset ? from(lastMoment(reset, now)) : null, today: from(midnight.getTime()), total: entry.total};
  }

  /**
   * @param order - every panel kind in the order the switch steps through.
   * @param picked - the panels the Panels menu picked.
   * @param current - the panel the switch last showed, perhaps no longer picked.
   * @returns the picked panel the switch shows: current while it is picked, else the first picked one after it in
   * order, wrapping around; the first picked one when order lacks current; null while none is picked.
   */
  function shownPanel(order, picked, current) {
    const list = order.filter((kind) => picked.includes(kind));
    const at = order.indexOf(current);
    if (!list.length || list.includes(current)) {
      return list.length ? current : null;
    }
    return at < 0 ? list[0] : [...order.slice(at + 1), ...order.slice(0, at)].find((kind) => list.includes(kind));
  }

  /**
   * @param order - every panel kind in the order the switch steps through.
   * @param picked - the panels the Panels menu picked.
   * @param current - the panel the switch last showed.
   * @param delta - -1 for the previous picked panel, 1 for the next, 0 for the one shown.
   * @returns {kind, index, count}: the picked panel delta steps away from shownPanel(), wrapping around at either
   * end, its place from 1 among the picked ones and their count; kind null and both 0 while none is picked.
   */
  function stepPanel(order, picked, current, delta) {
    const list = order.filter((kind) => picked.includes(kind));
    if (!list.length) {
      return {kind: null, index: 0, count: 0};
    }
    const at = (((list.indexOf(shownPanel(order, picked, current)) + delta) % list.length) + list.length) % list.length;
    return {kind: list[at], index: at + 1, count: list.length};
  }

  return {IDLE, SATURATED, CALM, BLOCKED, GAP, HOUR, COUNTS, ZONES, lines, hardware, machine, segments, spans, waits, blocked, hung, queueRows, asleep, unknown, stack, accumulate, burnup, compact, lastMoment, nextMoment, accountUsage, shownPanel, stepPanel};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Resources;
}
