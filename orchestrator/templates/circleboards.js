const CircleBoards = (() => {
  "use strict";
  const DEFAULT = "default";
  const NAME = /^[a-z0-9](?:[a-z0-9-]{0,28}[a-z0-9])?$/;
  const URL_SHAPE = /^https:\/\/[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::[1-9][0-9]{0,4})?(?:\/[A-Za-z0-9._~-]{1,100}){0,8}$/;

  /**
   * @param {number|string} value the project of a circle as the settings keep it: 5, or business:3 on a further instance.
   * @returns {Object} {instance, project}.
   */
  function placeOf(value) {
    const [name, id] = String(value).split(":");
    return id === undefined ? {instance: DEFAULT, project: Number(name)} : {instance: name, project: Number(id)};
  }

  const valueOf = ({instance, project}) => (instance === DEFAULT ? project : `${instance}:${project}`);
  const nameFits = (name) => name !== DEFAULT && NAME.test(name);
  const urlFits = (url) => URL_SHAPE.test(url);

  /**
   * @param {Object[]} circles every circle as {id, members}.
   * @param {Object} boards the project of each circle by its id.
   * @param {string} id the circle asked for.
   * @param {string[]} way the circles the search came through, so that two which hold each other end it.
   * @returns {string[]} id where it has a project of its own, else the nearest circles around it that have one.
   */
  function above(circles, boards, id, way) {
    if (Object.hasOwn(boards, id)) {
      return [id];
    }
    const seen = [...way, id];
    return circles.filter((row) => row.members.circles.includes(id) && !seen.includes(row.id)).flatMap((row) => above(circles, boards, row.id, seen));
  }

  /**
   * @param {Object[]} circles every circle as {id, name, members}.
   * @param {Object} boards the project of each circle by its id.
   * @param {string} id the circle a task is raised in.
   * @param {number|string} own the project picked for this one task, "" for none.
   * @returns {Object} {place, from}: where the task goes and the circle that names it, "" for the picked one; or
   * {refused}: why it goes nowhere. It never falls back to another project.
   */
  function targetOf(circles, boards, id, own) {
    if (own !== "") {
      return {place: placeOf(own), from: ""};
    }
    const circle = circles.find((row) => row.id === id);
    if (!circle) {
      return {refused: "No circle of this channel holds this person. Pick a project for this task."};
    }
    const found = above(circles, boards, id, []);
    const values = new Set(found.map((one) => boards[one]));
    if (values.size !== 1) {
      return {refused: values.size ? `The circles around ${circle.name} name different projects.` : `The circle ${circle.name} has no project, nor has one around it.`};
    }
    return {place: placeOf([...values][0]), from: found[0]};
  }

  /**
   * @param {Object[]} circles every circle as {id, members}.
   * @param {string} id a circle.
   * @param {string[]} way the circles the search came through.
   * @returns {Set<string>} everyone in it and in the circles it holds, a person as person:<id>.
   */
  function inside(circles, id, way) {
    const circle = way.includes(id) ? null : circles.find((row) => row.id === id);
    if (!circle) {
      return new Set();
    }
    const {agents, people, circles: inner} = circle.members;
    return new Set([...agents, ...people.map((one) => `person:${one}`), ...inner.flatMap((one) => [...inside(circles, one, [...way, id])])]);
  }

  /**
   * @param {Object[]} circles every circle as {id, members}.
   * @param {Object[]} sources the group each mapped circle mirrors as {circle, members}, each member with its person, "" for none.
   * @returns {Object[]} the circles, with the people of a mirrored group among those of its circle.
   */
  function mirroring(circles, sources) {
    return circles.map((row) => {
      const outside = sources.filter((one) => one.circle === row.id).flatMap((one) => one.members.map((member) => member.person)).filter(Boolean);
      return {...row, members: {...row.members, people: [...row.members.people, ...outside]}};
    });
  }

  /**
   * @param {Object[]} circles every circle as {id, members}.
   * @param {string[]} channel the circles of the channel in their signed order.
   * @param {string} person the id of the person the task is for.
   * @returns {string} the circle of them with the fewest members that holds the person, the first of equals; "" for none.
   */
  function narrowest(circles, channel, person) {
    const held = channel.map((id) => ({id, members: inside(circles, id, [])})).filter((row) => row.members.has(`person:${person}`));
    return held.reduce((best, row) => (best && best.members.size <= row.members.size ? best : row), null)?.id || "";
  }

  /**
   * @param {Object[]} identities the {kind, value} of a person.
   * @param {string} instance an OpenProject instance.
   * @returns {number|null} the user the person is there, null for none.
   */
  function userOn(identities, instance) {
    const found = identities.filter((one) => one.kind === "openproject").map((one) => one.value.split("@")).find(([, at]) => (at || DEFAULT) === instance);
    return found ? Number(found[0]) : null;
  }

  return {DEFAULT, placeOf, valueOf, nameFits, urlFits, targetOf, mirroring, narrowest, userOn};
})();
if (typeof module === "object" && module.exports) {
  module.exports = CircleBoards;
}
