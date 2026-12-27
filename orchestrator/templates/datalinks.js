const DataLinks = (() => {
  "use strict";
  const MATCH = "#tasks/match";
  const OPERATOR = "#tasks/operator";
  const QUEUE = "#tasks/queue";
  const JOBS = ["jobs", "rows"];
  const REF_KINDS = {operator: "operator", "job-cancel": "queue", joblog: "job"};

  const plain = (value) => Boolean(value) && typeof value === "object" && !Array.isArray(value);
  const named = (value) => typeof value === "string" && value.trim() !== "" && value.length <= 200;
  const cssQuoted = (text) => String(text).replace(/["\\]/g, "\\$&");

  function parsed(text) {
    try {
      return JSON.parse(text);
    } catch {
      return null;
    }
  }

  /**
   * @param {string} kind card, decision, file, operator, job or queue.
   * @param {string} key the target: a Match card key kind:id, an operator row, a runner or queue job id.
   * @param {string} label the id the link shows.
   * @param {string} [path] for a file, the file the card shows.
   * @returns {Object} {kind, key, label, path}.
   */
  const target = (kind, key, label, path) => ({kind, key, label: label || key, path: path || null});

  function refTargets(ref) {
    if (!plain(ref)) {
      return [];
    }
    const found = [];
    if (named(ref.kind) && named(ref.id)) {
      const kind = REF_KINDS[ref.kind] || "card";
      found.push(target(kind, kind === "card" ? `${ref.kind}:${ref.id}` : ref.id, ref.id));
    }
    [ref.job, ...(Array.isArray(ref.jobs) ? ref.jobs : [])].filter(named).forEach((job) => found.push(target("job", job)));
    if (named(ref.task) && ref.task.startsWith("operator/")) {
      found.push(target("operator", ref.task));
    }
    return found;
  }

  /**
   * @param {string} column the column the value sits in.
   * @param {*} value the cell: an audit item such as decision:<id>, operator/<task>, file:<digest> or a JSON ref
   * {kind, id, job, jobs, task}.
   * @param {Object} record the whole row as DataGrid.rowObject() gives it; a file row's payload names its card and path.
   * @returns {Object[]} target() of every id in the cell that has a view (268): a card or approval its Match card, a
   * decision its decision card, operator/… its operator row, a job Jobs, a cancelled queue job its queue row, file:
   * the file in its card; [] for a plain id or text without a mapping.
   */
  function targetsOf(column, value, record) {
    const text = typeof value === "string" ? value.trim() : "";
    if (!text || column === "hash" || column === "prev") {
      return [];
    }
    if (text.startsWith("{")) {
      return refTargets(parsed(text));
    }
    if (/^decision:[A-Za-z0-9_-]{1,64}$/.test(text)) {
      return [target("decision", text)];
    }
    if (/^operator\/\S{1,200}$/.test(text)) {
      return [target("operator", text)];
    }
    const payload = record && plain(record.payload) ? record.payload : null;
    if (/^file:[0-9a-f]{64}$/.test(text) && payload && named(payload.card)) {
      return [target("file", payload.card, text.slice(0, 17), named(payload.path) ? payload.path : null)];
    }
    return [];
  }

  /**
   * @param {Object} found a target() of targetsOf().
   * @param {Object} known {cards, operator, queue}: Sets of the Match card keys, operator row ids and queue job ids
   * the hub holds now.
   * @returns {Object} {hash, live, land}: the hash of the target's view, live false for a target that is gone (it
   * then renders grey and plain), land the selector of the element the view highlights once drawn; a job lands on its
   * row in the jobs store of this tab.
   */
  function resolve(found, known) {
    if (found.kind === "card" || found.kind === "decision" || found.kind === "file") {
      const card = `.match-card.front[data-card="${cssQuoted(found.key)}"]`;
      return {hash: MATCH, live: known.cards.has(found.key), land: found.path ? `${card} .match-file[data-path="${cssQuoted(found.path)}"]` : card};
    }
    if (found.kind === "operator") {
      return {hash: OPERATOR, live: known.operator.has(found.key), land: `.inbox-list > li[data-ref="operator:${cssQuoted(found.key)}"]`};
    }
    if (found.kind === "queue") {
      const job = `[data-job="${cssQuoted(found.key)}"]`;
      return {hash: QUEUE, live: known.queue.has(found.key), land: `.queue-card${job}, .queue-clock-card${job}`};
    }
    return {hash: `#data/${JOBS.join("/")}/${encodeURIComponent(found.key)}`, live: true, land: `.data-row[data-key="${cssQuoted(found.key)}"]`};
  }

  /**
   * @param {string} actor an audit row's actor.
   * @param {Function} agentOf actor => the key of the agent it names in Agents, or null.
   * @returns {string|null} that key; null for the operator, the hub and any name no agent carries, which render plain.
   */
  const actorAgent = (actor, agentOf) => (named(actor) && actor !== "operator" && actor !== "hub" ? agentOf(actor) : null);

  return {targetsOf, resolve, actorAgent, MATCH, OPERATOR, QUEUE};
})();
if (typeof module === "object" && module.exports) {
  module.exports = DataLinks;
}
