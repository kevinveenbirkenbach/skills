const AgentLife = (() => {
  "use strict";
  const HOUR = 3600;
  const CHIPS = [[24 * HOUR, "24 h"], [48 * HOUR, "48 h"], [7 * 24 * HOUR, "7 d"], [30 * 24 * HOUR, "30 d"]];
  const KEPT = new Set(["operator", "chair", "person"]);
  const DEFAULT = {follow: true, span: null, subagents: false};

  /**
   * @param {*} raw a stored choice.
   * @returns {Object} {follow, span, subagents}: follow the time window unless a span of whole seconds is picked,
   * subagents hidden unless switched on (262).
   */
  function valid(raw) {
    const span = raw && Number.isInteger(raw.span) && raw.span > 0 ? raw.span : null;
    return {follow: !(raw && raw.follow === false && span !== null), span, subagents: Boolean(raw && raw.subagents === true)};
  }

  /**
   * @param {Object} choice a valid() choice.
   * @param {number} windowSeconds the general time window in seconds, 0 for all.
   * @returns {number} the lifetime in seconds: the window's while the choice follows it, else its own span; Infinity
   * for the window "all".
   */
  function lifetime(choice, windowSeconds) {
    const span = choice.follow ? windowSeconds : choice.span;
    return span > 0 ? span : Infinity;
  }

  /**
   * @param {Object[]} nodes the hub's graph nodes, each with id, kind, label, names, seen (the newest sign of life in
   * epoch seconds or null), subagent and parent.
   * @param {Object} choice a valid() choice.
   * @param {number} windowSeconds the general time window in seconds, 0 for all.
   * @param {number} now the time now in epoch seconds.
   * @returns {Object} {hidden, parents, silent, folded, keys}: hidden maps each hidden node id to its reason, silent or
   * subagent; parents maps a folded subagent's id to its parent's id; silent and folded count them; keys maps every
   * id, label and name to its node id. The Operator, the chair and every principal (a person node) are never hidden.
   */
  function plan(nodes, choice, windowSeconds, now) {
    const limit = lifetime(choice, windowSeconds);
    const hidden = new Map();
    const parents = new Map();
    const keys = new Map();
    for (const node of nodes || []) {
      for (const key of [node.id, node.label, ...(node.names || [])]) {
        if (key && !keys.has(key)) {
          keys.set(key, node.id);
        }
      }
      if (KEPT.has(node.kind)) {
        continue;
      }
      if (node.subagent && !choice.subagents) {
        hidden.set(node.id, "subagent");
        parents.set(node.id, node.parent);
      } else if (limit !== Infinity && !(Number.isFinite(node.seen) && now - node.seen <= limit)) {
        hidden.set(node.id, "silent");
      }
    }
    const count = (reason) => [...hidden.values()].filter((found) => found === reason).length;
    return {hidden, parents, keys, silent: count("silent"), folded: count("subagent")};
  }

  /**
   * @param {Object} found a plan().
   * @param {string} key an agent's node id, label, name or session id.
   * @returns {boolean} whether it shows; an agent the graph does not know shows.
   */
  const shown = (found, key) => !found.hidden.has(found.keys.get(key));

  /**
   * @param {Object} found a plan().
   * @param {string} key an agent's node id, label, name or session id.
   * @returns {string} the node id its counts go to: a folded subagent's parent, else its own; the key itself for an
   * agent the graph does not know.
   */
  function ownerOf(found, key) {
    const id = found.keys.has(key) ? found.keys.get(key) : key;
    return found.parents.has(id) ? found.parents.get(id) : id;
  }

  /**
   * @param {Object} found a plan().
   * @param {string} key the agent a row, card or job belongs to.
   * @returns {boolean} whether the row shows: unless its agent, or the parent a subagent folds into, is silent; a
   * folded subagent's rows count for its parent and stay.
   */
  const rowShown = (found, key) => found.hidden.get(ownerOf(found, key)) !== "silent";

  /**
   * @param {Object} found a plan().
   * @param {Array<Array>} counts [key, count] pairs keyed by agent.
   * @returns {Map<string, number>} the counts by ownerOf(): a folded subagent's count adds to its parent's, so no total
   * shrinks; a silent agent keeps its own.
   */
  function fold(found, counts) {
    const total = new Map();
    for (const [key, value] of counts) {
      const owner = ownerOf(found, key);
      total.set(owner, (total.get(owner) || 0) + value);
    }
    return total;
  }

  /**
   * @param {Object} found a plan().
   * @param {string} span the lifetime's words, such as "1 d".
   * @returns {string} the filter menu's entry of the silence cut (decision 8), such as "Silent > 1 d: 10 hidden".
   */
  const silentLabel = (found, span) => `Silent > ${span}: ${found.silent} hidden`;

  return {CHIPS, DEFAULT, valid, lifetime, plan, shown, ownerOf, rowShown, fold, silentLabel};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AgentLife;
}
