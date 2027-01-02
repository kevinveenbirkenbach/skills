const ControlsOverview = (() => {
  "use strict";

  const HINTS = {
    tools: "MCP servers, plugins and switches of every settings file",
    rules: "Allow, ask and deny rules, GitHub skips, the hub's own rules and the load limits",
    schedules: "Timers of the skills, the hub, Claude Code and the system",
    models: "Which model and effort each purpose runs on, per harness",
    agents: "Model, effort and compact size per agent, per type of helper and for cloud agents",
    notes: "Every version of the agents' notes, the way back and the encrypted copies",
    circles: "Who shares notes with whom, and the notes that could reach every agent",
    diffs: "When a card shows its diff, per card kind",
    keys: "Key and gamepad bindings of every action",
    machine: "Energy preference",
    strip: "Which fields the status strip shows, the unit of its counts and the account chip",
  };
  const plural = (count, one, many) => `${count} ${count === 1 ? one : many}`;

  /**
   * @param {object} input what the page already holds: rules (state.rules), schedules (rows), diffs (settings.diffs),
   * each optional.
   * @returns {object<string, string>} per Controls tab one status line; a tab whose data is not loaded gets its hint.
   */
  function summaries(input) {
    const found = {...HINTS};
    if (Array.isArray(input.rules)) {
      found.rules = plural(input.rules.length, "rule", "rules");
    }
    if (Array.isArray(input.schedules)) {
      found.schedules = plural(input.schedules.length, "timer", "timers");
    }
    if (input.diffs && typeof input.diffs === "object") {
      const modes = Object.entries(input.diffs).filter(([key]) => key !== "threshold").map(([, mode]) => mode);
      const same = modes.length && modes.every((mode) => mode === modes[0]);
      found.diffs = `${same ? `all ${modes[0]}` : "mixed modes"} · fold above ${input.diffs.threshold} lines`;
    }
    return found;
  }

  return {HINTS, summaries};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ControlsOverview;
}
