const AgentOrder = (() => {
  "use strict";

  /**
   * @param {string[]} order - the operator's agent order, state.agent_order.
   * @param {string[]} names - the names one agent goes by: its key, its current name.
   * @returns {number} the agent's rank from 0: the place of its first name the order holds; -1 when it holds none.
   */
  function rank(order, names) {
    return names.reduce((found, name) => (found >= 0 ? found : order.indexOf(name)), -1);
  }

  /**
   * @param {Function} rankOf - an item's rank(), -1 for an agent outside the order.
   * @returns {Function} the comparator of Array.prototype.sort: ranked items first by rank, then the unranked ones,
   * which the stable sort keeps in their given order.
   */
  function by(rankOf) {
    const place = (item) => {
      const at = rankOf(item);
      return at < 0 ? Infinity : at;
    };
    return (a, b) => {
      const [x, y] = [place(a), place(b)];
      return x === y ? 0 : x < y ? -1 : 1;
    };
  }

  /**
   * @param {Array} list - the items to show.
   * @param {Function} rankOf - an item's rank(), -1 for an agent outside the order.
   * @returns {Array} a sorted copy of list: by(rankOf).
   */
  function sort(list, rankOf) {
    return [...list].sort(by(rankOf));
  }

  /**
   * @param {number} at - an agent's rank(), -1 outside the order.
   * @param {number} count - the length of the order.
   * @returns {string} the rank for a tooltip, "Priority 2 of 5"; "" outside the order.
   */
  function tip(at, count) {
    return at < 0 ? "" : `Priority ${at + 1} of ${count}`;
  }

  return {rank, by, sort, tip};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AgentOrder;
}
