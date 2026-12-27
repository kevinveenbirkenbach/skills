const AgentMode = (() => {
  const GLYPHS = {green: "bi-shield-check", orange: "bi-shield-exclamation", red: "bi-shield-slash", none: "bi-shield"};
  const PROBES = {
    blocked: "probe blocked: its write outside the allowlist failed",
    writable: "probe writable: its write outside the allowlist went through",
    pending: "probe pending: not run yet",
    none: "no report: no hook beat for 10 minutes",
  };
  const WORST = {
    green: "Every agent runs guarded",
    orange: "At least one agent runs partly guarded or unknown",
    red: "At least one agent runs free",
    none: "No agent runs",
  };

  /**
   * @param {Object} view the state's agent_modes: {agents: [{agent, session, mode, probe, tone}], worst}.
   * @returns {Map<string, Object>} each row under its session id and its agent name; an agent with several sessions keeps
   * its worst row under its name.
   */
  function index(view) {
    const rank = {green: 0, orange: 1, red: 2};
    const found = new Map();
    for (const row of (view && view.agents) || []) {
      found.set(row.session, row);
      const held = found.get(row.agent);
      if (!held || rank[row.tone] > rank[held.tone]) {
        found.set(row.agent, row);
      }
    }
    return found;
  }

  /**
   * @param {Map<string, Object>} rows index().
   * @param {string[]} keys the names and ids an agent goes by, the first known one wins.
   * @returns {Object|null} that agent's row.
   */
  const find = (rows, keys) => keys.map((key) => rows.get(key)).find(Boolean) || null;

  /**
   * @param {Object} row one agent_modes row.
   * @returns {string} the badge tooltip: the agent, its mode and its probe result.
   */
  const tip = (row) => `${row.agent}: ${row.mode} · ${PROBES[row.probe] || row.probe}`;

  /**
   * @param {Object} view the state's agent_modes.
   * @returns {string} the status symbol tooltip: the worst case, then one line per agent.
   */
  function summary(view) {
    const rows = (view && view.agents) || [];
    return [WORST[(view && view.worst) || "none"], ...rows.map(tip)].join("\n");
  }

  const glyph = (tone) => GLYPHS[tone] || GLYPHS.none;

  return {GLYPHS, index, find, tip, summary, glyph};
})();
