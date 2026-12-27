const FlowTime = (() => {
  "use strict";
  const UNITS = [[86400, "d"], [3600, "h"], [60, "min"], [1, "s"]];
  const KINDS = [
    {id: "queue", label: "Queue jobs", colour: "var(--accent)"},
    {id: "task", label: "Register tasks", colour: "var(--ok)"},
    {id: "row", label: "Operator rows", colour: "var(--warn)"},
    {id: "decision", label: "Decision cards", colour: "var(--bad)"},
    {id: "commit", label: "Commit cards", colour: "var(--violet)"},
    {id: "pr", label: "Pull requests", colour: "var(--info)"},
    {id: "run", label: "Subagent runs", colour: "var(--teal)"},
  ];
  const OPERATOR_KINDS = ["row", "decision", "commit"];
  const LINES = ["p50", "p85", "p95"];

  const finite = (value) => typeof value === "number" && Number.isFinite(value);

  /**
   * @param seconds - a duration.
   * @returns {string} it in the largest unit it fills at least once, one decimal below ten of that unit, "–" for no
   * number or a negative one.
   */
  function span(seconds) {
    if (!finite(seconds) || seconds < 0) {
      return "–";
    }
    const [size, unit] = UNITS.find(([size]) => seconds >= size) || UNITS[UNITS.length - 1];
    const value = seconds / size;
    return `${value < 10 && size > 1 ? value.toFixed(1).replace(/\.0$/, "") : Math.round(value)} ${unit}`;
  }

  /**
   * @param flow - state.flow_today: the hub's flowtime.summary() of today's finished queue jobs, null while none.
   * @returns {Object|null} the flow time of the queue clock's centre (316 decision 8): {p50, split, n}; p50 today's
   * median flow time, split "wait X | work Y" of the medians, n the jobs it counts; null without a finished job.
   */
  function centre(flow) {
    if (!flow || !flow.flow || !finite(flow.flow.p50)) {
      return null;
    }
    const median = (measure) => span(flow[measure] && flow[measure].p50);
    return {p50: span(flow.flow.p50), split: `wait ${median("wait")} | work ${median("work")}`, n: flow.n};
  }

  /**
   * @param record - a flow record of /api/flow.
   * @param now - epoch seconds.
   * @returns {number|null} how long an open record has waited on the operator so far: since it entered while it has no
   * start; null once it started or ended, or for a kind that does not wait on the operator.
   */
  function waiting(record, now) {
    if (!record || !OPERATOR_KINDS.includes(record.kind) || record.done !== null || record.started !== null) {
      return null;
    }
    return Math.max(0, now - record.entered);
  }

  /**
   * @param records - flow records of /api/flow.
   * @param now - epoch seconds.
   * @returns {Object[]} the open records that wait on the operator, the longest waiting first, each with wait, the
   * seconds waiting() counts.
   */
  function slowest(records, now) {
    return records.map((record) => ({...record, wait: waiting(record, now)})).filter((record) => record.wait !== null)
      .sort((a, b) => b.wait - a.wait);
  }

  /**
   * @param records - flow records.
   * @param kinds - the kind ids the filter keeps.
   * @returns {Object[]} the records of those kinds.
   */
  const ofKinds = (records, kinds) => records.filter((record) => kinds.includes(record.kind));

  /**
   * @param kinds - kind ids.
   * @param range - [from, to] epoch seconds, either null for the hub's default.
   * @param agent - an agent name, "" or null for every agent.
   * @returns {string} the /api/flow query of them.
   */
  function query(kinds, range, agent) {
    const parts = [];
    if (kinds && kinds.length && kinds.length < KINDS.length) {
      parts.push(`kinds=${encodeURIComponent(kinds.join(","))}`);
    }
    if (range && finite(range[0])) {
      parts.push(`from=${range[0]}`);
    }
    if (range && finite(range[1])) {
      parts.push(`to=${range[1]}`);
    }
    if (agent) {
      parts.push(`agent=${encodeURIComponent(agent)}`);
    }
    return `/api/flow${parts.length ? `?${parts.join("&")}` : ""}`;
  }

  const MODES = [["burn", "Burndown and burnup"], ["flow", "Flow"], ["flowtime", "Flow time"]];
  const BANDS = [["done", "Done", "var(--ok)"], ["running", "Running", "var(--accent)"], ["queued", "Queued", "var(--warn)"]];

  /**
   * @param value - a stored burn chart mode.
   * @returns {string} it when it names one of MODES, else "burn".
   */
  const mode = (value) => (MODES.some(([id]) => id === value) ? value : MODES[0][0]);

  /**
   * @param value - stored kind ids.
   * @returns {string[]} the known ones in KINDS order, every kind when none is left.
   */
  function kindsOf(value) {
    const known = KINDS.map((kind) => kind.id).filter((id) => Array.isArray(value) && value.includes(id));
    return known.length ? known : KINDS.map((kind) => kind.id);
  }

  /**
   * @param scope - the burn chart scope: "all", "filter", "agent:<name>" or "line:<office>".
   * @param holders - {office: agent} of the line holders.
   * @returns {string} the agent the flow records are limited to, "" for every agent.
   */
  function scopeAgent(scope, holders) {
    const text = String(scope || "");
    if (text.startsWith("agent:")) {
      return text.slice(6);
    }
    return text.startsWith("line:") ? (holders || {})[text.slice(5)] || "" : "";
  }

  /**
   * @param bands - /api/flow bands: [{t, queued, running, done}].
   * @returns {Object[]} per point the stacked edges {t, done, running, queued}: done from 0, running on top of done,
   * queued on top of both.
   */
  function stacked(bands) {
    return (bands || []).map((point) => ({t: point.t, done: point.done, running: point.done + point.running, queued: point.done + point.running + point.queued}));
  }

  /**
   * @param records - flow records of /api/flow.
   * @returns {Object[]} the finished ones (a flow time), oldest finish first, each with tip "title: flow (wait X | work Y)".
   */
  function dots(records) {
    return (records || []).filter((record) => finite(record.flow) && finite(record.done)).sort((a, b) => a.done - b.done)
      .map((record) => ({...record, tip: `${record.title}: ${span(record.flow)} (wait ${span(record.wait)} | work ${span(record.work)})`}));
  }

  /**
   * @param summary - the summary of /api/flow over the operator kinds, null before it arrived.
   * @returns {string} the head of the "waits on you" tile: p50 and p85 answer time of the finished rows and cards.
   */
  function answers(summary) {
    const flow = summary && summary.all ? summary.all.flow : null;
    return flow && finite(flow.p50) ? `You answer in p50 ${span(flow.p50)} · p85 ${span(flow.p85)} (${flow.n} answered)` : "No answered rows or cards in the window yet";
  }

  /**
   * @param summary - the summary of /api/flow limited to one agent.
   * @returns {string} that agent's median flow time and flow efficiency of its finished items.
   */
  function profile(summary) {
    const all = summary && summary.all;
    if (!all || !all.flow || !finite(all.flow.p50)) {
      return "No finished items in the window";
    }
    const efficiency = finite(all.efficiency) ? ` · flow efficiency ${Math.round(all.efficiency * 100)} %` : "";
    return `Median flow time ${span(all.flow.p50)}${efficiency} (${all.n} finished)`;
  }

  const MATCH_KINDS = {command: "row", decision: "decision", commit: "commit"};

  /**
   * @param cards - the Match cards the deck deals.
   * @returns {string[]} their flow kinds in OPERATOR_KINDS order: a command card is an operator row, a decision or
   * commit card its own kind; other cards have no flow record.
   */
  function matchKinds(cards) {
    const found = new Set((cards || []).map((card) => MATCH_KINDS[card && card.kind]).filter(Boolean));
    return OPERATOR_KINDS.filter((kind) => found.has(kind));
  }

  /**
   * @param summary - the /api/flow summary over the shown kinds, null before it arrived.
   * @returns {string} the Match deck head's answer time (333 decision 4): "you answer in p50 X", "" without an answered
   * item.
   */
  function deckAnswer(summary) {
    const flow = summary && summary.all ? summary.all.flow : null;
    return flow && finite(flow.p50) ? `you answer in p50 ${span(flow.p50)}` : "";
  }

  return {UNITS, KINDS, OPERATOR_KINDS, LINES, MODES, BANDS, span, centre, waiting, slowest, ofKinds, query, mode, kindsOf, scopeAgent, stacked, dots, answers, profile, matchKinds, deckAnswer};
})();
if (typeof module === "object" && module.exports) {
  module.exports = FlowTime;
}
