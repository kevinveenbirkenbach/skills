const HarbourGalaxyReads = (() => {
  "use strict";
  const GALAXY = "/api/galaxy";
  const SURFACE = "/api/galaxy/surface";
  const CITADEL = {id: "citadel", url: "/api/galaxy/citadel"};
  const STANDING = ["z2", "z3"];
  const BRANCH = "@";

  /**
   * @param {number} intervalMs the Harbour's read cycle in milliseconds, HARBOUR_READ_MS of the page.
   * @returns {Object} a schedule {interval, last, busy} that has run no cycle yet.
   */
  const create = (intervalMs) => ({interval: intervalMs, last: null, busy: false});

  /**
   * @param {Object} schedule create()'s schedule.
   * @param {number} now the clock in milliseconds.
   * @param {boolean} hidden whether the document is hidden.
   * @returns {boolean} whether a read cycle is due: never while the document is hidden or a cycle is in flight, else
   * once interval milliseconds passed since the last cycle began, so the feed is read at most once per interval (394).
   */
  const due = (schedule, now, hidden) => !hidden && !schedule.busy && (schedule.last === null || now - schedule.last >= schedule.interval);

  /**
   * @param {string} id the planet, moon or citadel stood on.
   * @returns {Object} the surface request {kind, url} of that body (397 decision 6), for the citadel its engine room,
   * archive and inbox read (396 decision 4).
   */
  const surface = (id) => ({kind: "surface", url: id === CITADEL.id ? CITADEL.url : `${SURFACE}?${id.includes(BRANCH) ? "moon" : "planet"}=${encodeURIComponent(id)}`});

  /**
   * @param {string} level the zoom level: z0, z1, z2 or z3.
   * @param {string|null} body the planet or moon stood on at z2 and z3.
   * @returns {Object[]} the requests {kind, url} of one cycle: the galaxy feed alone at z0 and z1, the feed and the
   * surface of the body stood on at z2 and z3; never one request per sun or planet (394 decision 5).
   */
  function plan(level, body) {
    const feed = {kind: "galaxy", url: GALAXY};
    return STANDING.includes(level) && typeof body === "string" && body ? [feed, surface(body)] : [feed];
  }

  /**
   * @param {Object} schedule create()'s schedule.
   * @param {number} now the clock when the cycle begins.
   */
  function begin(schedule, now) {
    Object.assign(schedule, {busy: true, last: now});
  }

  /**
   * @param {Object} schedule create()'s schedule whose cycle ended, answered or failed.
   */
  function end(schedule) {
    schedule.busy = false;
  }

  return {GALAXY, SURFACE, CITADEL, create, due, surface, plan, begin, end};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyReads;
}
