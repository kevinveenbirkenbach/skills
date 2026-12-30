const Circles = (() => {
  "use strict";
  const KINDS = [["agents", "--agent"], ["people", "--person"], ["circles", "--circle"]];
  const LONGEST = 40;
  const REPOSITORY = /(?:^|[\s,[])repo:([\w.-]+\/[\w.-]+)(?=$|[\s,\]])/;

  /**
   * @param {string} name what the operator calls a new circle.
   * @returns {string} its id: lower case letters, digits and single hyphens, "" for a name without any.
   */
  function slug(name) {
    return name.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "").slice(0, LONGEST).replace(/-+$/, "");
  }

  /**
   * @param {string} id a circle's id.
   * @param {Object} members {name, agents, people, circles}: everything it holds after the change.
   * @returns {string[]} the circles.py arguments that set exactly that.
   */
  function set(id, members) {
    return ["circle", id, "--name", members.name, ...KINDS.flatMap(([kind, flag]) => members[kind].flatMap((member) => [flag, member]))];
  }

  /**
   * @param {Object} members as set() takes them.
   * @param {string} kind agents, people or circles.
   * @param {string} member who joins or leaves.
   * @param {boolean} inside whether it is in the circle afterwards.
   * @returns {Object} the members after it, each once; the given ones stay as they are.
   */
  function moved(members, kind, member, inside) {
    const others = members[kind].filter((one) => one !== member);
    return {...members, [kind]: inside ? [...others, member] : others};
  }

  /**
   * @param {Object[]} first the {id, name} of the first circles.
   * @returns {string[][]} per circle the arguments that make it, empty.
   */
  const made = (first) => first.map(({id, name}) => set(id, {name, agents: [], people: [], circles: []}));

  /**
   * @param {Object} row a proposal of the card.
   * @param {string} repository owner/name of the only repository it goes to, "" for every agent.
   * @returns {string[]} the arguments that release exactly the text the card shows.
   */
  const release = (row, repository) => ["release", row.commit, row.note, ...(repository ? ["repository", repository] : ["all"])];

  /**
   * @param {string} applies the applies: field of a note.
   * @returns {string} owner/name of the first repository it names, "" for none.
   */
  function repositoryOf(applies) {
    const found = REPOSITORY.exec(applies);
    return found ? found[1] : "";
  }

  const findings = (row) => (row.held.length ? `The leak check finds ${row.held.map((one) => (one.line ? `${one.name} in line ${one.line}` : one.name)).join(", ")}.` : "The leak check finds nothing.");

  return {slug, set, moved, made, release, repositoryOf, findings};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Circles;
}
