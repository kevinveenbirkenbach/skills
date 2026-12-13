const HarbourFilters = (() => {
  "use strict";
  const TYPES = [
    ["station", "Stations", (entity) => entity.kind === "station" || entity.kind === "railway"],
    ["pier", "Piers", (entity) => entity.kind === "pier"],
    ["agent", "Agents", (entity) => entity.figure === HarbourModel.FIGURES.agent],
    ["human", "Humans", (entity) => entity.figure === HarbourModel.FIGURES.human],
    ["crate", "Crates", (entity) => entity.kind === "crate"],
    ["boom", "Booms", (entity) => entity.kind === "boom"],
  ];
  const EMPTY = Object.freeze({principal: "", repo: "", type: "", problems: false});

  /**
   * @param {Object} filters {principal, repo, type, problems}.
   * @returns {boolean} whether any filter is set.
   */
  const active = (filters) => Boolean(filters.principal || filters.repo || filters.type || filters.problems);

  /**
   * @param {Object} entity a HarbourLayout entity.
   * @param {Object} filters {principal, repo, type, problems}.
   * @returns {boolean} whether the entity passes every set filter: it names the principal, sits on the repository, is
   * of the type (agents and humans by the figure the model gives each principal, so an external agent is an agent),
   * and with problems only is a problem.
   */
  function matches(entity, filters) {
    const type = TYPES.find(([id]) => id === filters.type);
    return (!filters.principal || entity.principals.includes(filters.principal))
      && (!filters.repo || entity.repo === filters.repo)
      && (!filters.type || Boolean(type && type[2](entity)))
      && (!filters.problems || entity.problem);
  }

  /**
   * @param {Object[]} entities the scene's entities.
   * @param {Object} filters {principal, repo, type, problems}.
   * @returns {Set|null} the ids of the entities the filters leave lit, the rest dimmed; null while no filter is set.
   */
  const lit = (entities, filters) => (active(filters) ? new Set(entities.filter((entity) => matches(entity, filters)).map((entity) => entity.id)) : null);

  /**
   * @param {Object[]} entities the scene's entities.
   * @returns {Object} {principals, repos, types}: principals [key, label] once per agent or human the yard shows (an
   * entity with a figure), by label; repos the repositories of the piers; types [id, label] of TYPES.
   */
  function options(entities) {
    const people = new Map();
    entities.filter((entity) => entity.figure && entity.principals.length).forEach((entity) => {
      if (!people.has(entity.principals[0])) {
        people.set(entity.principals[0], entity.label);
      }
    });
    const principals = [...people.entries()].sort((a, b) => a[1].localeCompare(b[1]) || a[0].localeCompare(b[0]));
    const repos = entities.filter((entity) => entity.kind === "pier").map((entity) => entity.repo).sort();
    return {principals, repos, types: TYPES.map(([id, label]) => [id, label])};
  }

  /**
   * @param {Object[]} entities the scene's entities.
   * @param {string} text what the operator typed.
   * @returns {Object|null} the entity the text finds best: a label equal to it, then one starting with it, then a word
   * of a label starting with it, then a label or id holding it; among equals the first in the list. null for empty
   * text or no hit.
   */
  function search(entities, text) {
    const wanted = String(text || "").trim().toLowerCase();
    if (!wanted) {
      return null;
    }
    const rank = (entity) => {
      const label = entity.label.toLowerCase();
      const tests = [label === wanted, label.startsWith(wanted), label.split(/[\s:·/@-]+/u).some((word) => word.startsWith(wanted)), label.includes(wanted) || entity.id.toLowerCase().includes(wanted)];
      const at = tests.indexOf(true);
      return at < 0 ? Infinity : at;
    };
    const scored = entities.map((entity, at) => [rank(entity), at, entity]).filter(([score]) => score !== Infinity).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    return scored.length ? scored[0][2] : null;
  }

  return {EMPTY, lit, options, search};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourFilters;
}
