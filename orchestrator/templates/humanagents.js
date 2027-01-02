const HumanAgents = (() => {
  "use strict";
  const PREFIX = "person:";
  const PARTICIPANT = "participant:";
  const STORE = "kvb-orchestrator.principal-scope";
  const INTERNAL = "internal";
  const EXTERNAL = "external";
  const FILTERS = [["all", "All", "bi-people"], [INTERNAL, "Internal", "bi-house-door"], [EXTERNAL, "External", "bi-globe2"]];
  const SCOPES = {[INTERNAL]: "Internal", [EXTERNAL]: "External"};
  const MARK = "Dashed ring: external principal";
  const KINDS = {git_email: "Git e-mail", github: "GitHub", matrix: "Matrix", openproject: "OpenProject", claude: "Claude account", sso: "SSO issuer|subject", email: "E-mail address", radio: "Radio name"};
  const isPerson = (id) => String(id).startsWith(PREFIX);
  const isParticipant = (id) => String(id).startsWith(PARTICIPANT);
  const isListed = (id) => isPerson(id) || isParticipant(id);
  const known = (mode) => FILTERS.some(([id]) => id === mode);
  const participantId = (row) => `${PARTICIPANT}${row.kind}:${String(row.value).toLowerCase()}`;
  const scopeOf = (node) => (node && node.scope === EXTERNAL ? EXTERNAL : INTERNAL);

  /**
   * @param {Object[]} participants state.humans.participants: {kind, value, label, person, sources, items, scope, roles} per identity.
   * @returns {Object[]} a principal node per participant no person holds yet, in the shape of a person's node; a mapped
   * identity is drawn as its person.
   */
  function participantNodes(participants) {
    return participants.filter((row) => !row.person).map((row) => ({
      id: participantId(row), kind: "person", parent: null, label: row.label, names: [...new Set([row.label, row.value])], timeline: [], tasks: [], claims: [],
      scope: scopeOf(row), roles: row.roles, participant: row,
    }));
  }

  /**
   * @param {Object[]} nodes every principal, in one shape; each carries its scope.
   * @param {string} mode all, internal or external.
   * @param {string} operator the operator's node id, the centre every view draws around, kept in every mode.
   * @returns {Object[]} the nodes the mode shows: every principal, or the operator and the principals of that scope.
   */
  function shown(nodes, mode, operator) {
    return known(mode) && mode !== "all" ? nodes.filter((node) => node.id === operator || scopeOf(node) === mode) : nodes;
  }

  /**
   * @param {Object} graph state.graph as the hub serves it, or as merged() returned it before.
   * @param {Object[]} people state.humans.people: the confirmed person records as principal nodes.
   * @param {string} mode all, internal or external.
   * @param {string} operator the operator's node id.
   * @param {number[]} rings the orbit radii; internal records sit on the first, external principals on the last, each
   * group spread evenly around its ring.
   * @param {Object[]} [participants] state.humans.participants; each one no person holds joins as its own principal.
   * @returns {Object} a new graph: everyone (the served nodes, the people and the unmapped participants), ranked (the
   * served order of the served ids, kept so another mode restores it), nodes as shown() picks them, and a layout whose
   * order holds the shown ids, internal before external, and whose orbit places each record on its scope's ring.
   */
  function merged(graph, people, mode, operator, rings, participants = []) {
    const listed = [...people, ...participantNodes(participants)];
    const groups = [INTERNAL, EXTERNAL].map((scope) => listed.filter((node) => scopeOf(node) === scope));
    const served = (graph.everyone || graph.nodes).filter((node) => !isListed(node.id));
    const everyone = [...served, ...groups.flat()];
    const nodes = shown(everyone, mode, operator);
    const ids = new Set(nodes.map((node) => node.id));
    const orbit = {...graph.layout.orbit};
    groups.forEach((group, index) => group.forEach((node, place) => {
      orbit[node.id] = {angle: -Math.PI / 2 + (2 * Math.PI * (place + 0.5)) / group.length, radius: index ? rings[rings.length - 1] : rings[0]};
    }));
    const ranked = (graph.ranked || graph.layout.order).filter((id) => !isListed(id));
    const order = [...ranked, ...groups.flat().map((node) => node.id)].filter((id) => ids.has(id));
    return {...graph, everyone, ranked, nodes, layout: {...graph.layout, order, orbit}};
  }

  /**
   * @param {Object[]} nodes state.humans.people, or the nodes of participantNodes().
   * @returns {Object} the state.people entries of the principals: {name, now, names, scope} under the node id.
   */
  function names(nodes) {
    return Object.fromEntries(nodes.map((node) => [node.id, {name: node.label, now: node.label, names: node.names, scope: scopeOf(node)}]));
  }

  /**
   * @param {Object[]} people state.humans.people.
   * @param {string} who a GitHub login (any case) or a Matrix id.
   * @returns {Object|null} the person whose record names it.
   */
  function byAccount(people, who) {
    const wanted = String(who || "").toLowerCase();
    return wanted ? people.find((node) => node.person.github.toLowerCase() === wanted || node.person.matrix.toLowerCase() === wanted) || null : null;
  }

  /**
   * @param {Object[]} people state.humans.people.
   * @returns {string[][]} [value, label] of every person with a Matrix id, the recipients the composer and the reject
   * sheet add to the agents.
   */
  function recipients(people) {
    return people.filter((node) => node.person.matrix).map((node) => [node.id, `${node.label} (Matrix)`]);
  }

  /**
   * @param {string} name a principal's shown name, login or e-mail.
   * @returns {string} the first letter of its first and of its last word, upper case, at most two: the fallback drawn on
   * the principal's colour circle while no picture is cached.
   */
  function initials(name) {
    const words = String(name || "").split(/[\s._@-]+/u).filter(Boolean);
    const picked = words.length > 1 ? [words[0], words[words.length - 1]] : words;
    return picked.map((word) => Array.from(word)[0]).join("").toUpperCase() || "?";
  }

  /**
   * @param {Object[]} participants state.humans.participants.
   * @param {string} person a person record's id.
   * @returns {Object[]} the participants that person holds, in served order.
   */
  function heldBy(participants, person) {
    return participants.filter((row) => row.person === person);
  }

  /**
   * @param {Object} node a principal node or a state.people entry.
   * @returns {string} the tooltip words of its scope, " · External" for an external principal, "" for an internal one,
   * so the quiet mark stays quiet.
   */
  function scopeNote(node) {
    return scopeOf(node) === EXTERNAL ? ` · ${SCOPES[EXTERNAL]}` : "";
  }

  /**
   * @param {Object} node a state.people entry.
   * @returns {string} scopeNote(), and " · started from the hub" for an agent the operator started there (324).
   */
  const originNote = (node) => `${scopeNote(node)}${node && node.from_hub ? " · started from the hub" : ""}`;

  return {PREFIX, PARTICIPANT, STORE, INTERNAL, EXTERNAL, FILTERS, SCOPES, MARK, KINDS, isPerson, isParticipant, isListed, known, participantId, scopeOf, scopeNote, originNote,
    participantNodes, shown, merged, names, byAccount, recipients, heldBy, initials};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HumanAgents;
}
