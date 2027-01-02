const AgentStart = (() => {
  "use strict";
  const KIND = "agent-start";
  const BARRED = ["operator/", "hotfix/"];
  const NAME_PREFIX = "Hub ";
  const NAME_LIMIT = 64;
  const CONTROL = /\p{C}/u;

  const agentName = (task) => `${NAME_PREFIX}${task}`;

  /**
   * @param {Object} row a task row of the hub state (tasks.task_row()).
   * @returns {string|null} why the task offers no Start agent, as agentstart.startable() says it: a task under
   * operator/ or hotfix/, an ended task, a name past NAME_LIMIT or not one line, no absolute worktree; null when it may.
   */
  function startable(row) {
    const task = row && row.task;
    if (typeof task !== "string" || !task) {
      return "no task";
    }
    if (BARRED.some((prefix) => task.startsWith(prefix))) {
      return `a task under ${BARRED.join(" or ")} is never started from the hub`;
    }
    if (row.ended !== false) {
      return `${task} has ended`;
    }
    if ([...agentName(task)].length > NAME_LIMIT || CONTROL.test(task)) {
      return `${task} is too long or not one line for the agent name ${NAME_PREFIX}<task>`;
    }
    return typeof row.worktree === "string" && row.worktree.startsWith("/") ? null : `${task} has no worktree`;
  }

  /**
   * @param {Object} shown the preview the dialog drew: task, worktree, runtime, profile and limits.
   * @param {string} promptSha256 the page's sha256 hex of the prompt it drew.
   * @returns {Object} the item the passkey signs, agentstart.start_item() built from what the dialog showed.
   */
  const item = (shown, promptSha256) => ({kind: KIND, task: shown.task, worktree: shown.worktree, prompt_sha256: promptSha256, runtime: shown.runtime, profile: shown.profile,
    limits: {wall_seconds: shown.limits.wall_seconds, memory_bytes: shown.limits.memory_bytes, tokens: shown.limits.tokens}});

  /**
   * @param {Object} shown the preview the dialog drew: limits {wall_seconds, memory_bytes, tokens} and down, the command
   * that ends the run in its container.
   * @returns {Array<Array<string>>} [label, words] per cap the dialog shows before the passkey, and what Stop and the
   * budget leave behind.
   */
  const limitRows = ({limits, down}) => [
    ["Wall clock", `${limits.wall_seconds / 3600} h`],
    ["Memory", `${limits.memory_bytes / 2 ** 30} GiB`],
    ["Token budget", `${Number(limits.tokens).toLocaleString("en-US")} tokens`],
    ["After Stop or the budget", `Only the call on this computer ends. In its container the run may go on until the ${limits.wall_seconds / 3600} h are over; this ends it there: ${down}`],
  ];

  /**
   * @param {string} agent the agent's name as the page shows it.
   * @param {Object} answer what the stop route said: goes_on, "" for a start the runner never took.
   * @returns {Object} {title, lines} of the notice.
   */
  const stopped = (agent, {goes_on: goesOn}) => ({title: goesOn ? `Stop goes to the runner: ${agent}` : `Stopped: ${agent}`, lines: goesOn ? [goesOn] : []});

  /**
   * @param {Array<Object>} rows state.tasks.
   * @param {string|null} repo a pier's repository, null for every repository.
   * @returns {Array<Object>} the rows a New workbench offers: startable() ones of that repository, in state order.
   */
  const workbenchTasks = (rows, repo) => (rows || []).filter((row) => !startable(row) && (repo === null || row.repo === repo));

  return {KIND, agentName, startable, item, limitRows, stopped, workbenchTasks};
})();

if (typeof module === "object" && module.exports) {
  module.exports = AgentStart;
}
