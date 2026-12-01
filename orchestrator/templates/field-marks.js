const FieldMarks = (() => {
  "use strict";
  const {marked} = typeof Mentions === "object" ? Mentions : require("./mentions.js");
  const LIVE = ["working", "alive"];
  const RESTING = ["sleeping", "suspending"];
  const NIGHT = {drain: "drained", suspend: "suspended"};
  const TASK_STATES = {running: "running", queued: "queued", awaiting: "queued", blocked: "blocked", done: "done", stopped: "stopped"};
  const LEGEND = [
    {kind: "skill", state: "valid", sample: "/kvb-check-gate", label: "Skill installed", look: "blue tint"},
    {kind: "skill", state: "renamed", sample: "/kvb-old-name", label: "Skill renamed or legacy, the tooltip names its successor", look: "orange dashed underline"},
    {kind: "skill", state: "unknown", sample: "/no-such-skill", label: "Skill unknown", look: "red wavy underline"},
    {kind: "agent", state: "live", sample: "@Main 2.0", label: "Agent live: working or alive", look: "green tint"},
    {kind: "agent", state: "suspended", sample: "@Stage 2.0", label: "Agent suspended or drained", look: "orange dotted underline"},
    {kind: "agent", state: "offline", sample: "@Store", label: "Agent offline: dead or unreachable", look: "grey dashed underline"},
    {kind: "agent", state: "unknown", sample: "@nobody", label: "Agent unknown: pick it from the @ list", look: "red wavy underline"},
    {kind: "task", state: "running", sample: "#iam-rbac", label: "Task running", look: "blue tint"},
    {kind: "task", state: "queued", sample: "#store-i18n", label: "Task queued", look: "neutral"},
    {kind: "task", state: "blocked", sample: "#work/feature", label: "Task blocked", look: "orange dotted underline"},
    {kind: "task", state: "done", sample: "#old-iam", label: "Task done", look: "grey line-through"},
    {kind: "task", state: "stopped", sample: "#dropped", label: "Task stopped", look: "grey dashed underline"},
    {kind: "task", state: "unknown", sample: "#no-such-task", label: "Task unknown", look: "red wavy underline"},
  ];

  /**
   * @param {string} kind skill, agent or task.
   * @param {string} state a state of LEGEND for that kind.
   * @returns {string} the mark class, such as "hl-agent-live".
   */
  const classOf = (kind, state) => `hl-${kind}-${state}`;

  /**
   * @param {string} name what follows the "/".
   * @param {Array<{name, description, successor}>} skills the rows /api/skills serves; a row with a successor is a
   * renamed or legacy skill.
   * @returns {Object} {state, hint}: valid when a row of that name has no successor, renamed when every row of that
   * name has one, which the hint names, unknown without a row.
   */
  function skillState(name, skills) {
    const rows = skills.filter((row) => row.name === name);
    const current = rows.find((row) => !row.successor);
    if (current) {
      return {state: "valid", hint: current.description ? `/${name}: ${current.description}` : `/${name}`};
    }
    if (rows.length) {
      return {state: "renamed", hint: `/${name} is renamed or legacy: use /${rows[0].successor}`};
    }
    return {state: "unknown", hint: `/${name}: no installed skill of that name`};
  }

  /**
   * @param {string} id the session id an @ token stands for.
   * @param {Object} world {people, presence, parts, mode, human} of the state: parts and mode as night.py writes them.
   * @returns {Object} {state, hint}: live while working or alive, suspended while sleeping or suspending (the hint
   * says drained or suspended by the session's night part), offline for every other presence, unknown for no agent.
   */
  function agentState(id, world) {
    if (id === world.human || !Object.hasOwn(world.people, id)) {
      return {state: "unknown", hint: `@${id}: no agent with this session id; pick one from the @ list`};
    }
    const entry = world.people[id];
    const name = entry.now || entry.name || id;
    const presence = Object.hasOwn(world.presence, id) ? world.presence[id] : "";
    if (LIVE.includes(presence)) {
      return {state: "live", hint: `${name}: ${presence}`};
    }
    if (RESTING.includes(presence)) {
      const part = Object.hasOwn(world.parts, id) ? world.parts[id] : world.mode;
      return {state: "suspended", hint: `${name}: ${Object.hasOwn(NIGHT, part) ? NIGHT[part] : "suspended"}`};
    }
    return {state: "offline", hint: `${name}: ${presence || "no presence"}`};
  }

  /**
   * @param {string} id the task id a # token stands for.
   * @param {Array<{task, title, status}>} tasks the state's tasks and queue jobs.
   * @returns {Object} {state, hint}: the row's status, a queue job's awaiting as queued, any other status queued as the
   * register reads a row without one; unknown without a row.
   */
  function taskState(id, tasks) {
    const row = tasks.find((task) => task.task === id);
    if (!row) {
      return {state: "unknown", hint: `#${id}: no task with this id`};
    }
    const state = Object.hasOwn(TASK_STATES, row.status) ? TASK_STATES[row.status] : "queued";
    return {state, hint: row.title ? `#${id} (${state}): ${row.title}` : `#${id} (${state})`};
  }

  /**
   * @param {string} text a field's value.
   * @param {Array<{shown, wire}>} picks the agents picked into the field, as for Mentions.tokens().
   * @param {Object} world {skills, people, presence, parts, mode, human, tasks}; skills null while /api/skills has not
   * answered yet, which leaves every /<skill> unmarked.
   * @returns {Array<{kind, id, start, end, state, hint, cls}>} every token of Mentions.marked() with its state and mark
   * class.
   */
  function marks(text, picks, world) {
    return marked(text, picks).filter((token) => token.kind !== "skill" || Array.isArray(world.skills)).map((token) => {
      const found = token.kind === "skill" ? skillState(token.id, world.skills) : token.kind === "agent" ? agentState(token.id, world) : taskState(token.id, world.tasks);
      return {...token, ...found, cls: classOf(token.kind, found.state)};
    });
  }

  /**
   * @param {string} query what the operator typed into the cheat sheet's field.
   * @returns {Array<{kind, state, sample, label, look, cls}>} the LEGEND rows whose sample, label or look holds the
   * query, case ignored; all rows for an empty query.
   */
  function legend(query) {
    const words = String(query || "").trim().toLowerCase();
    return LEGEND.filter((row) => !words || [row.sample, row.label, row.look, "marks in text fields"].some((text) => text.toLowerCase().includes(words))).map((row) => ({...row, cls: classOf(row.kind, row.state)}));
  }

  return {LEGEND, classOf, skillState, agentState, taskState, marks, legend};
})();
if (typeof module === "object" && module.exports) {
  module.exports = FieldMarks;
}
