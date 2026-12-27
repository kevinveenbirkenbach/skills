const HarbourIsland = (() => {
  "use strict";
  const ISLAND = 10;
  const BELT = 11.4;
  const SEA = 30;
  const LANE = 17;
  const FIGURE_H = 1.6;
  const BELT_SPEED = 0.00004;
  const SHIP_SPEED = 0.00003;
  const STROLL = 3.2;
  const STROLL_SPEED = 0.00018;
  const ZOOM = {min: 0.5, max: 3, step: 1.25};
  const CAMERAS = [
    {id: "overview", key: "1", label: "Strategy overview", position: [0, 36, 26], target: [0, 0, 0], fov: 42},
    {id: "close", key: "2", label: "Harbour close-up", position: [3, 8, 12], target: [2, 0.5, 3], fov: 45},
    {id: "side", key: "3", label: "Side view", position: [32, 5, 0], target: [0, 2, 0], fov: 40},
  ];
  const SPACING = 1.3;
  const PLACES = {bench: {angle: Math.PI / 2, radius: 6.5}, office: {angle: Math.PI / 6, radius: 7.2}, pier: {angle: (5 * Math.PI) / 6, radius: 8.4},
    night: {angle: -Math.PI / 2, radius: 5.5}, break: {angle: 0, radius: 0}};

  const HILL = {radius: 4.2, top: 0.85};
  const GRASS = 0.5;

  /**
   * @param {number} x a world x.
   * @param {number} z a world z.
   * @returns {number} the height of the island's top there: the hill's inside its radius, else the grass's.
   */
  const groundAt = (x, z) => (Math.hypot(x, z) < HILL.radius ? HILL.top : GRASS);

  const clampZoom =(zoom) => Math.min(ZOOM.max, Math.max(ZOOM.min, Number.isFinite(zoom) ? zoom : 1));

  /**
   * @param {string} id a camera id of CAMERAS; an unknown id is the overview.
   * @param {number} zoom the zoom factor, clamped to ZOOM; 2 halves the distance to the target.
   * @returns {Object} {id, position, target, fov} of that camera at that zoom.
   */
  function camera(id, zoom) {
    const spec = CAMERAS.find((one) => one.id === id) || CAMERAS[0];
    const factor = clampZoom(zoom);
    const position = spec.position.map((value, at) => spec.target[at] + (value - spec.target[at]) / factor);
    return {id: spec.id, position, target: [...spec.target], fov: spec.fov};
  }

  const sub = (a, b) => a.map((value, at) => value - b[at]);
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a.reduce((sum, value, at) => sum + value * b[at], 0);
  const unit = (a) => {
    const length = Math.hypot(...a) || 1;
    return a.map((value) => value / length);
  };

  /**
   * @param {number[]} position the eye.
   * @param {number[]} target the point looked at.
   * @returns {number[]} the 16 numbers of the view matrix, column-major as three.js keeps it, with y up.
   */
  function viewMatrix(position, target) {
    const back = unit(sub(position, target));
    const right = unit(cross([0, 1, 0], back));
    const up = cross(back, right);
    return [right[0], up[0], back[0], 0, right[1], up[1], back[1], 0, right[2], up[2], back[2], 0, -dot(right, position), -dot(up, position), -dot(back, position), 1];
  }

  /**
   * @param {string[]} repos the repositories riding the belt.
   * @param {number} nowMs the frame time.
   * @param {boolean} calm reduced motion: the belt stands still.
   * @returns {Object[]} {repo, x, z, angle} per repository, spread evenly round the belt that circles the island.
   */
  function cargo(repos, nowMs, calm) {
    const shift = calm ? 0 : nowMs * BELT_SPEED * 2 * Math.PI;
    return repos.map((repo, at) => {
      const angle = (2 * Math.PI * at) / Math.max(1, repos.length) + shift;
      return {repo, x: BELT * Math.cos(angle), z: BELT * Math.sin(angle), angle};
    });
  }

  /**
   * @param {Object[]} running the model's queue.running [{id, job}].
   * @param {number} nowMs the frame time.
   * @param {boolean} calm reduced motion: the ships ride at anchor.
   * @returns {Object[]} one ship per running process kind, by kind: {kind, count, x, z, heading}, sailing the lane
   * round the island, heading the direction of travel in radians.
   */
  function ships(running, nowMs, calm) {
    const counts = new Map();
    (running || []).forEach(({job}) => {
      const kind = job && typeof job.kind === "string" && job.kind ? job.kind : "job";
      counts.set(kind, (counts.get(kind) || 0) + 1);
    });
    const kinds = [...counts.keys()].sort();
    const shift = calm ? 0 : nowMs * SHIP_SPEED * 2 * Math.PI;
    return kinds.map((kind, at) => {
      const angle = (2 * Math.PI * at) / kinds.length + shift;
      return {kind, count: counts.get(kind), x: LANE * Math.cos(angle), z: LANE * Math.sin(angle), heading: angle + Math.PI / 2};
    });
  }

  /**
   * @param {Object[]} actors HarbourFigure.actorsOf().
   * @param {number} nowMs the frame time.
   * @param {boolean} calm reduced motion: walkers stand on their path.
   * @returns {Object[]} {actor, x, z, dx, dz} per actor: walkers stroll round the island's middle, each on its own
   * phase, (dx, dz) their motion; the others stand side by side at their place, an apprentice behind its master.
   */
  function places(actors, nowMs, calm) {
    const groups = new Map();
    const walkers = actors.filter((actor) => actor.walking);
    actors.filter((actor) => !actor.walking).forEach((actor) => {
      const place = actor.shift === "drained" || actor.shift === "suspended" ? "night" : PLACES[actor.place] ? actor.place : "break";
      groups.set(place, [...(groups.get(place) || []), actor]);
    });
    const placed = [];
    groups.forEach((group, place) => {
      const spec = PLACES[place];
      group.forEach((actor, at) => {
        const ring = spec.radius ? null : 1.4;
        const angle = ring ? (2 * Math.PI * at) / group.length : spec.angle + ((at - (group.length - 1) / 2) * SPACING) / spec.radius;
        const radius = ring || spec.radius;
        placed.push({actor, x: radius * Math.cos(angle), z: radius * Math.sin(angle), dx: 0, dz: 0});
      });
    });
    walkers.forEach((actor, at) => {
      const angle = (2 * Math.PI * at) / walkers.length + (calm ? 0 : nowMs * STROLL_SPEED);
      placed.push({actor, x: STROLL * Math.cos(angle), z: STROLL * Math.sin(angle), dx: -Math.sin(angle), dz: Math.cos(angle)});
    });
    return placed;
  }

  return {ISLAND, BELT, SEA, LANE, FIGURE_H, ZOOM, CAMERAS, HILL, GRASS, groundAt, clampZoom, camera, viewMatrix, cargo, ships, places};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourIsland;
}
