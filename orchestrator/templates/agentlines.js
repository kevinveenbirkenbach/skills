const AgentLines = (() => {
  "use strict";
  const KIND = "agent-settings";
  const STEP = 10000;
  const NEXT = "next start";
  const NOW = "at once";
  const FIELDS = ["model", "effort", "compact"];
  const DEFAULTS = {model: "Claude Code's own", effort: "that of the model", compact: "Claude Code chooses"};
  const PROGRAM = "python3 ~/.local/share/kvb-orchestrator/client/agentlines.py start";
  const DOCS = "https://code.claude.com/docs/en/";
  const SOURCES = {
    agent: `${DOCS}model-config#set-the-auto-compact-window`,
    helper: `${DOCS}sub-agents#subagent-auto-compact-window`,
    cloud: `${DOCS}cloud-environments#set-environment-variables`,
  };
  const WHY = {
    hub: "Every agent the hub starts, as each has a new name; a line with the exact name counts first",
    cloud: "Every lane of a cloud round that names no model or effort of its own",
    helper: "A type of helper is a work class of Rules › Routing; a change here is a change there",
  };
  const NO_SIZE = {helper: "as its session", cloud: "on claude.ai"};
  const SIZE_HINTS = {
    helper: "A helper compacts at the size of the session that starts it. Only a definition file of a subagent can lower it, and this hub starts its helpers without one.",
    cloud: "The size of a cloud agent is the variable CLAUDE_CODE_AUTO_COMPACT_WINDOW of its cloud environment. Only you can set it, on claude.ai in the settings of the environment.",
  };
  const QUOTE = "'";
  const UNMEASURED = "not measured";

  const tokens = (count) => `${Math.round(count).toLocaleString("en")} tokens`;
  const seconds = (count) => (count < 60 ? `${Math.round(count)} s` : count < 3600 ? `${Math.round(count / 60)} min` : `${(count / 3600).toFixed(1)} h`);
  const dollars = (cost, unpriced) => `${unpriced ? "at least " : ""}$${cost.toFixed(2)}`;
  const filled = (line) => Object.fromEntries(FIELDS.filter((key) => line && line[key]).map((key) => [key, line[key]]));
  const same = (one, two) => FIELDS.every((key) => (filled(one)[key] || "") === (filled(two)[key] || ""));

  /**
   * @param {Object} table what the hub sent per name.
   * @param {string} name an agent's, which may be the name of something every object has, as constructor.
   * @returns {Object|undefined} what the hub sent for it.
   */
  const held = (table, name) => (Object.hasOwn(table, name) ? table[name] : undefined);

  /**
   * @param {string} kind agent, hub or cloud.
   * @param {string} name the agent, "all" for the other two.
   * @param {Object} line {model, effort, compact}, a value left out or empty for the default.
   * @returns {string[]} the arguments of agentlines.py that set exactly that line, or clear it when nothing is left.
   */
  function argv(kind, name, line) {
    const set = Object.entries(filled(line));
    return set.length ? ["set", kind, name, ...set.flatMap(([key, value]) => [`--${key}`, String(value)])] : ["clear", kind, name];
  }

  /**
   * @param {number} value what the slider holds.
   * @param {number[]} sizes the smallest and the largest size a line may name.
   * @returns {number|null} the size it means, null for its lowest notch, which stands for the default.
   */
  const sizeOf = (value, sizes) => (value < sizes[0] ? null : value);
  const notch = (compact, sizes) => compact || sizes[0] - STEP;
  const sizeText = (compact) => (compact ? tokens(compact) : `default: ${DEFAULTS.compact}`);

  /**
   * @param {Object} view the /api/agent-settings answer.
   * @param {string[]} names the agents the page knows.
   * @returns {Object[]} one {kind, name, label} per line of the table: every agent known, signed or measured, then the
   * agents started from the hub and the cloud agents.
   */
  function rows(view, names) {
    const agents = [...new Set([...names, ...Object.keys(view.lines.agent), ...Object.keys(view.agents)])];
    return [...agents.map((name) => ({kind: "agent", name, label: name})), {kind: "hub", name: "all", label: "Agents started from the hub"}, {kind: "cloud", name: "all", label: "Cloud agents"}];
  }

  /**
   * @param {string} key compact or effort.
   * @param {Object|null} found {file, value, read}: the settings file that beats a line.
   * @returns {string} what the page says about it, "" for none.
   */
  function beaten(key, found) {
    if (!found) {
      return "";
    }
    if (!found.read) {
      return `${found.file} cannot be read, so what it sets is not known`;
    }
    const value = !found.value ? "a value this page does not show" : key === "compact" ? tokens(Number(found.value)) : found.value;
    return `${found.file} sets ${value}, which beats the line`;
  }

  /**
   * @param {Object} view the /api/agent-settings answer.
   * @param {Object} row one of rows().
   * @returns {Object} per compact and effort the settings file that beats the row's line, {} for an agent the hub or
   * the cloud starts, which reads no settings file of this computer.
   */
  function beatenBy(view, row) {
    const fact = held(view.agents, row.name);
    return row.kind === "agent" ? (fact && fact.beaten) || view.beaten || {} : {};
  }

  /**
   * @param {Object} view the /api/agent-settings answer.
   * @param {Object} row one of rows().
   * @returns {Object} beatenBy() without the files that beat every line, which the page names once above the table.
   */
  function beatenHere(view, row) {
    const everywhere = Object.values(view.beaten || {}).filter(Boolean).map((found) => found.file);
    return Object.fromEntries(Object.entries(beatenBy(view, row)).filter(([, found]) => found && !everywhere.includes(found.file)));
  }

  /**
   * @param {Object} view the /api/agent-settings answer.
   * @param {Object} row one of rows().
   * @returns {Object} {model, effort, compact}: the value in force. For an agent it is measured: model and effort of
   * its last answer, the size of the settings file that wins, else the one it was started with, which no file names.
   */
  function inForce(view, row) {
    const line = held(view.lines[row.kind], row.name) || {};
    if (row.kind !== "agent") {
      const size = row.kind === "cloud" ? NO_SIZE.cloud : line.compact ? tokens(line.compact) : DEFAULTS.compact;
      return {model: line.model || DEFAULTS.model, effort: line.effort || DEFAULTS.effort, compact: size};
    }
    const fact = held(view.agents, row.name) || {};
    const file = beatenBy(view, row).compact;
    const size = !file ? "the size it was started with" : file.value ? tokens(Number(file.value)) : `as ${file.file} says`;
    return {model: fact.model || UNMEASURED, effort: fact.effort || UNMEASURED, compact: size};
  }

  const forceText = (force) => (force.model === UNMEASURED ? [UNMEASURED, force.compact] : [force.model, force.effort, force.compact]).join(" · ");

  /**
   * @param {Object|undefined} fact the agent's last measured day.
   * @returns {string} what it cost and how long it paused for its compactions, "" without a measurement.
   */
  function measured(fact) {
    if (!fact) {
      return "";
    }
    const pauses = fact.pauses ? `${fact.pauses} ${fact.pauses === 1 ? "pause" : "pauses"} of ${seconds(fact.paused / fact.pauses)}` : "no pause";
    return `${fact.day}: ${dollars(fact.cost, fact.unpriced)}, ${pauses}`;
  }

  /**
   * @param {string} name an agent.
   * @returns {string} the command that starts Claude Code in a terminal with its line, the name quoted for the shell.
   */
  const command = (name) => `${PROGRAM} ${QUOTE}${name.split(QUOTE).join(`${QUOTE}"${QUOTE}"${QUOTE}`)}${QUOTE}`;

  /**
   * @param {Object} models the /api/models answer.
   * @param {Object} classes the cells the operator set, settings.routing.general.classes.
   * @returns {Object[]} per type of helper {name, tier, effort, tiers, efforts, defaults}: the cell's own tier and effort,
   * "" where it follows the matrix, what each may be as [value, label], none for an effort the occasion sets, and the
   * defaults in words.
   */
  function helpers(models, classes) {
    const label = (tier) => `${models.claude_tiers[models.hub_tiers[tier]] || NO_SIZE.helper} (${tier})`;
    return Object.entries(models.defaults).filter(([, cell]) => Object.hasOwn(models.hub_tiers, cell.tier)).map(([name, cell]) => {
      const own = classes[name] || {};
      const efforts = models.efforts.includes(cell.effort) ? models.efforts.map((effort) => [effort, effort]) : [];
      return {name, tier: own.tier || "", effort: own.effort || "", tiers: Object.keys(models.hub_tiers).map((tier) => [tier, label(tier)]), efforts, defaults: {tier: label(cell.tier), effort: cell.effort}};
    });
  }

  /**
   * @param {Object} found the measured day of an agent.
   * @returns {Object} its cells on the daily page, in words.
   */
  const cellsOf = (found) => ({
    steps: found.steps, tokens: found.tokens, cost: dollars(found.cost, found.unpriced), pauses: found.pauses ? `${found.pauses} · ${seconds(found.paused)}` : "0", stood: seconds(found.stood), failures: found.failures,
    model: [found.model, found.effort].filter(Boolean).join(" · "),
  });

  /**
   * @param {Object} data the /api/agent-days answer.
   * @returns {Object[]} one {day, agent, finished, cells} per line of the daily page, the newest day first; a day without
   * a measurement is one line without agent and cells, an agent that only finished work has cells null.
   */
  function daily(data) {
    const line = (day) => ({agent, measured: found, finished}) => ({day, agent, finished, cells: found && cellsOf(found)});
    return data.days.flatMap(({day, agents}) => (agents === null ? [{day, agent: "", finished: 0, cells: null}] : agents.map(line(day))));
  }

  return {KIND, STEP, NEXT, NOW, FIELDS, DEFAULTS, SOURCES, WHY, NO_SIZE, SIZE_HINTS, argv, sizeOf, notch, sizeText, rows, beaten, beatenBy, beatenHere, inForce, forceText, measured, command, helpers, daily, same, filled, held, tokens};
})();

if (typeof module === "object" && module.exports) {
  module.exports = AgentLines;
}
