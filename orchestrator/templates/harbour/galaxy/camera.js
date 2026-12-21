const HarbourGalaxyCamera = (() => {
  "use strict";
  const FOV = 45;
  const LIMITS = {
    galaxy: {min: 4, max: 3200, pitch: [0.35, 1.45]},
    surface: {min: 6, max: 160, pitch: [0.2, 1.45]},
  };
  const HOME = {distance: 170, pitch: 0.95};
  const LEVELS = {z1: 420, land: 12, sunDistance: 260, planetDistance: 40, surfaceDistance: 55};
  const SURFACE_PITCH = 0.6;
  const STEP = 1.25;
  const PAN = 0.06;
  const ROTATE = Math.PI / 12;
  const EDGE = {px: 12, share: 0.5};
  const FLIGHT_MS = 900;
  const SPHERE = 0.9;
  const PANS = {forward: [1, 0], back: [-1, 0], left: [0, -1], right: [0, 1]};

  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
  const sub = (a, b) => a.map((value, at) => value - b[at]);
  const dot = (a, b) => a.reduce((sum, value, at) => sum + value * b[at], 0);

  /**
   * @param {Object} cam a camera {target: [x, z], distance, yaw, pitch}: the point looked at on the orbit plane, the
   * eye's distance from it, its turn about the vertical and its height angle above the plane, both in radians.
   * @returns {number[]} [x, y, z] of the eye.
   */
  function eye(cam) {
    const flat = cam.distance * Math.cos(cam.pitch);
    return [cam.target[0] + flat * Math.sin(cam.yaw), cam.distance * Math.sin(cam.pitch), cam.target[1] + flat * Math.cos(cam.yaw)];
  }

  /**
   * @param {Object} cam a camera.
   * @returns {Object} {forward, right}: the unit directions [x, z] on the orbit plane the view looks along and its
   * right hand, which W and D move the target along.
   */
  const axes = (cam) => ({forward: [-Math.sin(cam.yaw), -Math.cos(cam.yaw)], right: [Math.cos(cam.yaw), -Math.sin(cam.yaw)]});

  /**
   * @param {Object} cam a camera.
   * @returns {Object} {eye, back, right, up}: the eye and the camera's three unit axes, as three.js lookAt() builds
   * them with y up, written out from yaw and pitch; the pitch limits stay below a right angle, so they never fold.
   */
  function basis(cam) {
    const [cp, sp, cy, sy] = [Math.cos(cam.pitch), Math.sin(cam.pitch), Math.cos(cam.yaw), Math.sin(cam.yaw)];
    return {eye: eye(cam), back: [cp * sy, sp, cp * cy], right: [cy, 0, -sy], up: [-sp * sy, cp, -sp * cy]};
  }

  /**
   * @param {Object} cam a camera.
   * @param {number[]} point [x, y, z] in the world.
   * @param {Object} size the stage {w, h} in CSS pixels.
   * @returns {Object} {x, y, ahead}: the point's place on the stage and whether it lies in front of the eye.
   */
  function project(cam, point, size) {
    const frame = basis(cam);
    const v = sub(point, frame.eye);
    const depth = -dot(v, frame.back);
    const half = Math.tan((FOV * Math.PI) / 360);
    const aspect = size.w / Math.max(1, size.h);
    const [nx, ny] = [dot(v, frame.right) / (Math.max(depth, 1e-6) * half * aspect), dot(v, frame.up) / (Math.max(depth, 1e-6) * half)];
    return {x: ((nx + 1) / 2) * size.w, y: ((1 - ny) / 2) * size.h, ahead: depth > 0};
  }

  /**
   * @param {Object} cam a camera.
   * @param {number} x a stage x in CSS pixels.
   * @param {number} y a stage y.
   * @param {Object} size the stage {w, h}.
   * @returns {number[]|null} [x, z] where the ray from the eye through that pixel meets the orbit plane; null for a
   * pixel at or above the horizon. One ray, origin and direction, so a controller ray can feed it later (398).
   */
  function groundAt(cam, x, y, size) {
    const frame = basis(cam);
    const half = Math.tan((FOV * Math.PI) / 360);
    const [nx, ny] = [(x / size.w) * 2 - 1, 1 - (y / size.h) * 2];
    const direction = [0, 1, 2].map((at) => nx * half * (size.w / Math.max(1, size.h)) * frame.right[at] + ny * half * frame.up[at] - frame.back[at]);
    if (direction[1] >= -1e-9) {
      return null;
    }
    const t = -frame.eye[1] / direction[1];
    return [frame.eye[0] + direction[0] * t, frame.eye[2] + direction[2] * t];
  }

  /**
   * @param {Object} cam a camera.
   * @param {Object} limits LIMITS.galaxy or LIMITS.surface.
   * @param {Object} bounds {radius, reach}: the sphere about the origin the eye stays in and how far from the origin
   * the target may go.
   * @returns {Object} the camera moved inside: distance within the limits and SPHERE of the sphere, pitch within the
   * limits so the eye never dips below the orbit plane, the target within reach and, where the eye still stood outside
   * the sphere, pulled toward the origin until the eye stands on it.
   */
  function clampTo(cam, limits, bounds) {
    const distance = clamp(cam.distance, limits.min, Math.max(limits.min, Math.min(limits.max, bounds.radius * SPHERE)));
    const pitch = clamp(cam.pitch, limits.pitch[0], limits.pitch[1]);
    const away = Math.hypot(cam.target[0], cam.target[1]);
    const near = away > bounds.reach ? bounds.reach / away : 1;
    const next = {target: [cam.target[0] * near, cam.target[1] * near], distance, yaw: cam.yaw, pitch};
    const at = eye(next);
    if (Math.hypot(...at) <= bounds.radius) {
      return next;
    }
    const v = sub(at, [next.target[0], 0, next.target[1]]);
    const a = next.target[0] ** 2 + next.target[1] ** 2;
    const b = 2 * (next.target[0] * v[0] + next.target[1] * v[2]);
    const c = dot(v, v) - bounds.radius ** 2;
    const k = a > 0 ? clamp((-b + Math.sqrt(Math.max(0, b * b - 4 * a * c))) / (2 * a), 0, 1) : 0;
    return {...next, target: [next.target[0] * k, next.target[1] * k]};
  }

  /**
   * @param {Object} cam a camera.
   * @param {number} along steps forward along the view, negative back.
   * @param {number} across steps to the right, negative left.
   * @returns {Object} the camera with its target moved PAN of its distance per step on the orbit plane; distance and
   * pitch, and so the eye's height, stay.
   */
  function pan(cam, along, across) {
    const {forward, right} = axes(cam);
    const step = PAN * cam.distance;
    return {...cam, target: [0, 1].map((at) => cam.target[at] + (forward[at] * along + right[at] * across) * step)};
  }

  /**
   * @param {Object|null} pointer {x, y} on the stage, null once the pointer left it.
   * @param {Object} size the stage {w, h}.
   * @returns {number[]} [along, across] the edge pan asks for: within EDGE.px of the top edge forward, of the bottom
   * back, of the left and right edge sideways; [0, 0] in the middle and off the stage.
   */
  function edge(pointer, size) {
    if (!pointer || pointer.x < 0 || pointer.y < 0 || pointer.x > size.w || pointer.y > size.h) {
      return [0, 0];
    }
    const along = pointer.y <= EDGE.px ? 1 : pointer.y >= size.h - EDGE.px ? -1 : 0;
    const across = pointer.x <= EDGE.px ? -1 : pointer.x >= size.w - EDGE.px ? 1 : 0;
    return [along, across];
  }

  /**
   * @param {Object} cam a camera.
   * @param {number} factor the zoom, above 1 closer.
   * @param {number[]|null} ground [x, z] under the pointer (groundAt()), null to zoom about the target.
   * @param {Object} limits LIMITS.galaxy or LIMITS.surface.
   * @param {Object} bounds the camera's bounds, as clampTo() takes them.
   * @returns {Object} the camera scaled about the ground point by the clamped distance change, which keeps that point
   * on the same pixel: eye and target move on the lines through it, the view direction stays.
   */
  function zoomAt(cam, factor, ground, limits, bounds) {
    const wanted = clamp(cam.distance / factor, limits.min, Math.max(limits.min, Math.min(limits.max, bounds.radius * SPHERE)));
    const scale = wanted / cam.distance;
    const about = ground || cam.target;
    return clampTo({...cam, distance: wanted, target: [0, 1].map((at) => about[at] + (cam.target[at] - about[at]) * scale)}, limits, bounds);
  }

  /**
   * @param {Object} cam a camera.
   * @param {number} turns how many ROTATE steps, negative the other way.
   * @returns {Object} the camera turned about its target, which stays.
   */
  const rotate = (cam, turns) => ({...cam, yaw: cam.yaw + turns * ROTATE});

  /**
   * @param {Object|null} cam the camera now, null on the first visit.
   * @returns {Object} the camera above the citadel at the galaxy core, keeping the current heading: where Home and H
   * fly (395, 396) and where the first visit opens.
   */
  const home = (cam) => ({target: [0, 0], distance: HOME.distance, yaw: cam ? cam.yaw : 0, pitch: HOME.pitch});

  /**
   * @param {Object} cam the camera now.
   * @param {number[]} pos [x, y, z] of the body to look at.
   * @param {number} distance how far to stand from it.
   * @returns {Object} the camera on that body with heading and pitch kept.
   */
  const focus = (cam, pos, distance) => ({...cam, target: [pos[0], pos[2]], distance});

  /**
   * @param {number[]} quay [x, z] of the landing place on the surface plate.
   * @param {number[]} town [x, z] of the town's middle the camera faces.
   * @returns {Object} the camera at the landing place looking toward the town (397 decision 9).
   */
  const landing = (quay, town) => ({target: [...quay], distance: LEVELS.surfaceDistance, yaw: Math.atan2(quay[0] - town[0], quay[1] - town[1]), pitch: SURFACE_PITCH});

  /**
   * @param {Object} from the camera the flight starts at.
   * @param {Object} to the camera it ends at.
   * @param {number} t the share of FLIGHT_MS gone, clamped to 0 to 1.
   * @returns {Object} the camera on the way, eased in and out, the distance on a logarithmic path and the heading the
   * short way round.
   */
  function mix(from, to, t) {
    const s = clamp(t, 0, 1);
    const e = s * s * (3 - 2 * s);
    const turn = Math.atan2(Math.sin(to.yaw - from.yaw), Math.cos(to.yaw - from.yaw));
    return {target: [0, 1].map((at) => from.target[at] + (to.target[at] - from.target[at]) * e),
      distance: Math.exp(Math.log(from.distance) + (Math.log(to.distance) - Math.log(from.distance)) * e), yaw: from.yaw + turn * e, pitch: from.pitch + (to.pitch - from.pitch) * e};
  }

  /**
   * @param {Object} cam a galaxy camera.
   * @param {Function} nearestSun (point, reach) => the sun nearest to [x, z] within reach, or null.
   * @param {number} reach how far from a sun its system reaches.
   * @returns {Object} {level, sun}: z1 and the sun when the camera stands within LEVELS.z1 of a target inside a sun
   * system, else z0 and null.
   */
  function levelOf(cam, nearestSun, reach) {
    const sun = cam.distance <= LEVELS.z1 ? nearestSun(cam.target, reach) : null;
    return sun ? {level: "z1", sun: sun.id} : {level: "z0", sun: null};
  }

  return {FOV, LIMITS, HOME, LEVELS, STEP, PAN, ROTATE, EDGE, FLIGHT_MS, PANS, eye, axes, project, groundAt, clampTo, pan, edge, zoomAt, rotate, home, focus, landing, mix, levelOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyCamera;
}
