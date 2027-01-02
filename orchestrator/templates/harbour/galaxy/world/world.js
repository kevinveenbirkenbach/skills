const HarbourGalaxyWorld = (() => {
  "use strict";
  const O = HarbourGalaxyOrrery;
  const KINDS = {citadel: "Citadel", sun: "Sun", planet: "Planet", moon: "Moon", station: "Station", ship: "Ship", plot: "Plot"};
  const CITADEL = "citadel";
  const SAILS = 12;
  const SAIL_RANK = ["green", "amber", "red"];
  const SAIL_OF = {green: "green", success: "green", amber: "amber", pending: "amber", running: "amber", queued: "amber", red: "red", failure: "red", failed: "red", error: "red"};
  const SAIL_UNKNOWN = "amber";
  const FLAGS = ["approved", "changes-requested", "review-pending", "draft"];
  const WAITING = "target-unknown";
  const LAMPS = ["green", "amber", "red", "dark"];
  const SHIP_KINDS = ["pull-request", "deploy"];
  const CI_WORDS = {green: "CI green", red: "CI red", amber: "CI running"};
  const BOUND = 2.2;
  const DEPLOY_WAIT = 0.85;
  const SPIN = {sun: 0.00004, planet: 0.00012, moon: 0.0003, station: 0.0002, citadel: 0.00002, plot: 0};
  const BREATH = {ms: 4200, depth: 0.03};

  const text = (value) => typeof value === "string" && value.trim() !== "";
  const list = (value) => (Array.isArray(value) ? value.filter((entry) => entry && typeof entry === "object" && text(entry.id)) : []);
  const tail = (id) => id.slice(id.lastIndexOf("/") + 1) || id;
  const count = (value) => (typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null);
  const tally = (value) => (count(value) === null ? 0 : value);
  const counted = (values) => values.map(count).filter((value) => value !== null);
  const ciWords = (signal) => (signal === null ? "CI unknown" : CI_WORDS[signal]);

  /**
   * @param {number[]} from [x, y, z] the lane starts at.
   * @param {number[]} to [x, y, z] it ends at.
   * @param {number} share how far along, 0 to 1.
   * @returns {number[]} the point that share along the straight lane.
   */
  const along = (from, to, share) => from.map((value, at) => value + (to[at] - value) * share);

  /**
   * @param {Object} ship a feed ship.
   * @returns {boolean} whether it is a deploy whose target the hub cannot read (flag WAITING, to null), which waits at
   * its planet (406 decision 9).
   */
  const waiting = (ship) => ship.kind === "deploy" && ship.to === null && ship.flag === WAITING;

  /**
   * @param {Object} ship a feed ship.
   * @param {Object} from the body its lane starts at.
   * @param {Object} to the body its lane ends at.
   * @returns {string} its label: the deploy's planet and station, or its planet with target unknown while waiting(), or
   * the pull request's number.
   */
  function labelOf(ship, from, to) {
    if (waiting(ship)) {
      return `deploy ${from.label}, target unknown`;
    }
    return ship.kind === "deploy" ? `deploy ${from.label} to ${to.label}` : `pull request ${tail(ship.id)}`;
  }

  /**
   * @param {string[]} states the checks' states in the order the feed lists them.
   * @returns {Object} {sails, more}: sails the signals green, amber and red of the first SAILS checks in their order,
   * a state SAIL_OF does not know amber, more the worst signal of the checks beyond them (red over amber over green),
   * null for none.
   */
  function sailsOf(states) {
    const signals = (Array.isArray(states) ? states : []).map((state) => (Object.hasOwn(SAIL_OF, state) ? SAIL_OF[state] : SAIL_UNKNOWN));
    const rest = signals.slice(SAILS);
    const worst = rest.reduce((top, signal) => (SAIL_RANK.indexOf(signal) > SAIL_RANK.indexOf(top) ? signal : top), rest.length ? "green" : null);
    return {sails: signals.slice(0, SAILS), more: worst};
  }

  /**
   * @param {Object} ship a feed ship.
   * @param {Map} bodies id to body of the world.
   * @returns {Object|null} the drawn ship {id, kind, label, name, from, to, pos, sails, more, flag, lantern, fading}:
   * a pull request stands at its finished share between its moon and its planet, docked when merged and back at its
   * moon fading when closed; a deploy travels its elapsed share from its planet to its station and waits outside it
   * with a red lantern when failed, one whose target the hub cannot read (flag WAITING, to null) waits at its planet
   * (406 decision 9); null for a queue job or a lane whose ends are not in the world.
   */
  function shipOf(ship, bodies) {
    const [from, to] = [bodies.get(ship.from), bodies.get(waiting(ship) ? ship.from : ship.to)];
    if (!SHIP_KINDS.includes(ship.kind) || !from || !to) {
      return null;
    }
    const progress = Math.min(1, tally(ship.progress));
    const failed = ship.kind === "deploy" && ship.failed === true;
    const share = ship.merged === true ? 1 : ship.closed === true ? 0 : failed ? Math.min(progress, DEPLOY_WAIT) : progress;
    const {sails, more} = sailsOf(ship.sails);
    const flag = FLAGS.includes(ship.flag) ? ship.flag : null;
    const label = labelOf(ship, from, to);
    return {id: ship.id, kind: "ship", type: ship.kind, label, name: `${KINDS.ship} ${label}${flag ? ` · ${flag.replace("-", " ")}` : ""}`, from: from.id, to: to.id,
      pos: along(from.pos, to.pos, share), sails, more, flag, lantern: failed ? "red" : null, fading: ship.closed === true};
  }

  /**
   * @param {Object} feed the /api/galaxy answer: {galaxy, galaxies, suns, planets, moons, stations, ships, ...}.
   * @returns {Object} the drawn world {galaxy, citadel, suns, planets, plots, moons, stations, ships, bodies, bounds,
   * skipped}: every body {id, kind, label, name, pos, radius, ...} at the place its stored orbit slot gives, the
   * citadel at the origin, bounds {radius, reach} the sphere the camera's eye stays in and how far its target may go,
   * skipped the ids left out for a missing slot or an unknown parent. The page computes no fact here; it only turns
   * the feed's numbers into places and looks.
   */
  function build(feed) {
    const data = feed && typeof feed === "object" ? feed : {};
    const skipped = [];
    const bodies = new Map();
    const citadel = {id: CITADEL, kind: "citadel", label: KINDS.citadel, name: "Citadel: the hub's home at the galaxy core", pos: [0, 0, 0], radius: O.CITADEL.radius};
    bodies.set(CITADEL, citadel);
    const keep = (body, entry) => {
      if (!body.pos) {
        skipped.push(entry.id);
        return null;
      }
      bodies.set(body.id, body);
      return body;
    };
    const suns = list(data.suns).map((sun) => keep({id: sun.id, kind: "sun", label: text(sun.owner) ? sun.owner : sun.id, provider: text(sun.provider) ? sun.provider : null,
      linked: sun.linked !== false, pos: O.sunAt(sun.orbit ? sun.orbit.slot : null), radius: O.SUN.radius, name: ""}, sun)).filter(Boolean);
    suns.forEach((sun) => {
      sun.name = `${KINDS.sun} ${sun.label}${sun.provider ? ` (${sun.provider})` : ""}${sun.linked ? "" : " · not linked"}`;
    });
    const planetsIn = list(data.planets);
    const largest = Math.max(0, ...counted(planetsIn.map((planet) => planet.size)));
    const highest = Math.max(0, ...counted(planetsIn.map((planet) => planet.activity)));
    const planets = planetsIn.map((planet) => {
      const sun = bodies.get(planet.sun);
      const signal = O.ring(planet.ci);
      const sites = tally(planet.sites);
      const activity = count(planet.activity);
      const label = tail(planet.id);
      return keep({id: planet.id, kind: "planet", sun: planet.sun, label, pos: sun && sun.kind === "sun" ? O.planetAt(sun.pos, planet.orbit) : null, radius: O.radius(count(planet.size), largest),
        glow: O.glow(activity, highest), ring: signal, sites, building: planet.building === true, size: count(planet.size), activity,
        name: planet.building === true ? `${KINDS.planet} ${label} · under construction` : `${KINDS.planet} ${label} · ${ciWords(signal)} · ${activity === null ? "activity unknown" : `${activity} in 24 h`}${sites ? ` · ${sites} building sites` : ""}`}, planet);
    }).filter(Boolean);
    const plots = list(data.plots).map((plot) => {
      const sun = bodies.get(plot.sun);
      const why = text(plot.why) ? plot.why : "no reason given";
      return keep({id: plot.id, kind: "plot", sun: plot.sun, label: tail(plot.id), task: text(plot.task) ? plot.task : null, radius: O.radius(null, largest),
        pos: sun && sun.kind === "sun" ? O.planetAt(sun.pos, plot.orbit) : null, name: `${KINDS.plot} ${tail(plot.id)} · creation failed: ${why}`}, plot);
    }).filter(Boolean);
    const moons = list(data.moons).map((moon) => {
      const planet = bodies.get(moon.planet);
      const distance = count(moon.distance);
      const orbit = planet && planet.kind === "planet" ? O.moonOrbit(distance, planet.radius) : null;
      const branch = text(moon.branch) ? moon.branch : tail(moon.id);
      const label = orbit && orbit.clamped ? `${branch} (${distance})` : branch;
      const signal = O.ring(moon.ci);
      return keep({id: moon.id, kind: "moon", planet: moon.planet, sun: planet ? planet.sun : null, label, distance, ring: signal, radius: O.MOON.radius,
        pos: orbit ? O.moonAt(planet.pos, moon.orbit, orbit.radius) : null,
        name: `${KINDS.moon} ${label} · ${count(moon.ahead) === null ? "?" : moon.ahead} ahead, ${count(moon.behind) === null ? "?" : moon.behind} behind · ${ciWords(signal)}`}, moon);
    }).filter(Boolean);
    const stations = list(data.stations).map((station) => {
      const sun = bodies.get(station.sun);
      const label = station.id.replace(/^host:/, "");
      const type = text(station.type) ? station.type : "server";
      const health = LAMPS.includes(station.health) ? station.health : null;
      return keep({id: station.id, kind: "station", sun: station.sun, label, type, health, radius: O.STATION.size, pos: sun && sun.kind === "sun" ? O.stationAt(sun.pos, station.orbit) : null,
        name: `${KINDS.station} ${label} · ${type} · health ${health === null ? "unknown" : health}`}, station);
    }).filter(Boolean);
    const ships = list(data.ships).map((ship) => shipOf(ship, bodies)).filter(Boolean);
    const reach = Math.max(O.SUN.first, ...suns.map((sun) => Math.hypot(sun.pos[0], sun.pos[2]))) + O.extent();
    const galaxy = data.galaxy && text(data.galaxy.id) ? {id: data.galaxy.id, label: text(data.galaxy.label) ? data.galaxy.label : data.galaxy.id} : null;
    return {galaxy, citadel, suns, planets, plots, moons, stations, ships, bodies, bounds: {radius: BOUND * reach, reach}, skipped};
  }

  /**
   * @param {Object} body a body of the world: the citadel, a sun, planet, moon or station.
   * @param {number} now the frame's time in milliseconds.
   * @param {boolean} calm reduced motion: nothing turns or breathes.
   * @returns {Object} {pos, spin, scale} of the body in this frame: its stored place unchanged, since bodies hold their
   * place and never revolve (395 decision 3), its turn about its own axis and a slow breath of its size.
   */
  function pose(body, now, calm) {
    const rate = SPIN[body.kind];
    return {pos: body.pos, spin: calm ? 0 : (now * rate) % (2 * Math.PI), scale: calm ? 1 : 1 + BREATH.depth * Math.sin((2 * Math.PI * now) / BREATH.ms)};
  }

  /**
   * @param {Object} world build()'s world.
   * @param {string} id a body's id.
   * @returns {string|null} the id of the sun the body belongs to: a sun its own, a planet or station its sun, a moon
   * its planet's sun, a ship the sun of its lane's end; null for the citadel and unknown ids.
   */
  function sunOf(world, id) {
    const body = world.bodies.get(id) || world.ships.find((ship) => ship.id === id) || null;
    if (!body || body.kind === "citadel") {
      return null;
    }
    return body.kind === "sun" ? body.id : body.kind === "ship" ? sunOf(world, body.to) : body.sun;
  }

  /**
   * @param {Object} world build()'s world.
   * @param {Object} view {level, sun}: the zoom level z0 or z1 and the shown sun's id at z1.
   * @returns {Object[]} the bodies that get a spot: at z0 the citadel and every sun, at z1 the shown sun with its
   * planets, the plots of failed creations, their moons, its stations and the ships between them; none at another level, where the surface brings
   * its own.
   */
  function spots(world, view) {
    if (view.level === "z0") {
      return [world.citadel, ...world.suns];
    }
    if (view.level !== "z1" || !world.bodies.has(view.sun)) {
      return [];
    }
    const mine = (body) => sunOf(world, body.id) === view.sun;
    return [world.bodies.get(view.sun), ...world.planets.filter(mine), ...world.plots.filter(mine), ...world.moons.filter(mine), ...world.stations.filter(mine), ...world.ships.filter(mine)];
  }

  /**
   * @param {Object} world build()'s world.
   * @param {number[]} point [x, z] on the orbit plane.
   * @param {string} kind the kind of body wanted.
   * @param {number} reach how far from the point a body may lie.
   * @returns {Object|null} the body of that kind nearest to the point within reach, null for none.
   */
  function nearest(world, point, kind, reach) {
    let best = null;
    let gap = reach;
    for (const body of world.bodies.values()) {
      const away = body.kind === kind ? Math.hypot(body.pos[0] - point[0], body.pos[2] - point[1]) : Infinity;
      if (away <= gap) {
        [best, gap] = [body, away];
      }
    }
    return best;
  }

  /**
   * @param {Object} world build()'s world.
   * @param {string} id the galaxy object in focus.
   * @returns {string|null} the entity id the flat map focuses for it (395 decision 8): a planet's pier, a moon's or a
   * pull request's planet's pier; null for an object the map draws no parent of, so the map shows the whole bay.
   */
  function mapFocus(world, id) {
    const body = world.bodies.get(id) || world.ships.find((ship) => ship.id === id) || null;
    if (!body) {
      return null;
    }
    const planet = body.kind === "planet" ? body.id : body.kind === "moon" ? body.planet : body.kind === "ship" && body.type === "pull-request" ? body.to : null;
    return planet ? `repo:${planet}` : null;
  }

  /**
   * @param {Object} world build()'s world.
   * @param {string|null} entity the flat map's focused entity id.
   * @returns {string} the galaxy object to focus: the planet of a pier, else the citadel, where the map's stations
   * live (396).
   */
  function galaxyFocus(world, entity) {
    const repo = typeof entity === "string" && entity.startsWith("repo:") ? entity.slice("repo:".length) : null;
    return repo && world.bodies.has(repo) && world.bodies.get(repo).kind === "planet" ? repo : CITADEL;
  }

  return {KINDS, CITADEL, SAILS, FLAGS, SHIP_KINDS, sailsOf, build, pose, sunOf, spots, nearest, mapFocus, galaxyFocus};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyWorld;
}
