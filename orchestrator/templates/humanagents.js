const HumanAgents = (() => {
  "use strict";
  const PREFIX = "person:";
  const STORE = "kvb-orchestrator.agent-kinds";
  const FILTERS = [["all", "All", "bi-people"], ["human", "Human", "bi-person"], ["artificial", "Artificial", "bi-robot"]];
  const isPerson = (id) => String(id).startsWith(PREFIX);
  const known = (mode) => FILTERS.some(([id]) => id === mode);

  /**
   * @param {Object[]} nodes every node, artificial and human, in one shape; a person carries human: true.
   * @param {string} mode all, human or artificial.
   * @param {string} operator the operator's node id, the centre every view draws around, kept in every mode.
   * @returns {Object[]} the nodes the mode shows: every node, the operator and the people, or all but the people.
   */
  function shown(nodes, mode, operator) {
    if (mode === "human") {
      return nodes.filter((node) => node.human === true || node.id === operator);
    }
    return mode === "artificial" ? nodes.filter((node) => node.human !== true) : nodes;
  }

  /**
   * @param {Object} graph state.graph as the hub serves it, or as merged() returned it before.
   * @param {Object[]} humans state.humans.people: the confirmed people as graph nodes.
   * @param {string} mode all, human or artificial.
   * @param {string} operator the operator's node id.
   * @param {number} ring the orbit radius the people sit on, spread evenly around it.
   * @returns {Object} a new graph: everyone (the artificial nodes and the people), ranked (the served order of the
   * artificial ids, kept so another mode restores it), nodes as shown() picks them, and a layout whose order holds the
   * shown ids and whose orbit places each person.
   */
  function merged(graph, humans, mode, operator, ring) {
    const artificial = (graph.everyone || graph.nodes).filter((node) => node.human !== true);
    const everyone = [...artificial, ...humans];
    const nodes = shown(everyone, mode, operator);
    const ids = new Set(nodes.map((node) => node.id));
    const orbit = {...graph.layout.orbit};
    humans.forEach((node, index) => {
      orbit[node.id] = {angle: -Math.PI / 2 + (2 * Math.PI * (index + 0.5)) / humans.length, radius: ring};
    });
    const ranked = (graph.ranked || graph.layout.order).filter((id) => !isPerson(id));
    const order = [...ranked, ...humans.map((node) => node.id)].filter((id) => ids.has(id));
    return {...graph, everyone, ranked, nodes, layout: {...graph.layout, order, orbit}};
  }

  /**
   * @param {Object[]} humans state.humans.people.
   * @returns {Object} the state.people entries of the people: {name, now, names} under the node id.
   */
  function names(humans) {
    return Object.fromEntries(humans.map((node) => [node.id, {name: node.label, now: node.label, names: node.names}]));
  }

  /**
   * @param {Object[]} humans state.humans.people.
   * @param {string} who a GitHub login (any case) or a Matrix id.
   * @returns {Object|null} the person whose record names it.
   */
  function byAccount(humans, who) {
    const wanted = String(who || "").toLowerCase();
    return wanted ? humans.find((node) => node.person.github.toLowerCase() === wanted || node.person.matrix.toLowerCase() === wanted) || null : null;
  }

  /**
   * @param {Object[]} humans state.humans.people.
   * @returns {string[][]} [value, label] of every person with a Matrix id, the recipients the composer and the reject
   * sheet add to the agents.
   */
  function recipients(humans) {
    return humans.filter((node) => node.person.matrix).map((node) => [node.id, `${node.label} (Matrix)`]);
  }

  return {PREFIX, STORE, FILTERS, isPerson, known, shown, merged, names, byAccount, recipients};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HumanAgents;
}
