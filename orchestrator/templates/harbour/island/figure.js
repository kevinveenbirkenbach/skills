const HarbourFigure = (() => {
  "use strict";
  const WALK_MS = 320;
  const TALK_S = 30;
  const BOB_MS = 1400;
  const BOB = 0.035;
  const WALK_BOB = 0.06;
  const CAMERA_VIEWS = {overview: "top", close: "front", side: "side"};
  const KINDS = {agent: "robot", human: "human"};
  const NIGHT = ["drained", "suspended"];
  const ACTIVITY_POSES = {phone: "talk", carry: "carry", read: "type"};
  const WORK_POSES = ["hammer", "push", "type"];
  const POSE_FX = {sleep: null, talk: "speech-bubble", think: "thought-cloud", cheer: "sparkles", hammer: "impact", type: "gears", push: "dust", wave: "heart"};

  const text = (value) => (typeof value === "string" ? value : "");

  /**
   * @param {string} key any string, such as a principal id.
   * @returns {number} a small stable non-negative integer for it, so a figure keeps its work pose and bob phase.
   */
  function seedOf(key) {
    let hash = 0;
    for (const char of text(key)) {
      hash = (hash * 31 + char.charCodeAt(0)) % 9973;
    }
    return hash;
  }

  /**
   * @param {Object} actor {figure, shift, activity, talking, walking, cheer, seed, wave} from actorsOf().
   * @param {number} nowMs the frame time; walking figures step walk-a and walk-b every WALK_MS.
   * @returns {string} the pose of the pose table the figure takes: sleep for a drained or suspended agent, the walk
   * frame of a walker, talk while it speaks on the radio or its phone rings, carry, type for its activity, cheer for a
   * finished order, think while unreachable, a work pose by its seed while working, wave for a waving human, else stand.
   */
  function poseOf(actor, nowMs) {
    if (NIGHT.includes(actor.shift)) {
      return "sleep";
    }
    if (actor.talking || actor.activity === "phone") {
      return "talk";
    }
    if (Object.hasOwn(ACTIVITY_POSES, actor.activity)) {
      return ACTIVITY_POSES[actor.activity];
    }
    if (actor.walking) {
      return Math.floor(nowMs / WALK_MS) % 2 ? "walk-b" : "walk-a";
    }
    if (actor.cheer) {
      return "cheer";
    }
    if (actor.shift === "unreachable") {
      return "think";
    }
    if (actor.shift === "working") {
      return WORK_POSES[(actor.seed || 0) % WORK_POSES.length];
    }
    return actor.wave ? "wave" : "stand";
  }

  /**
   * @param {Object} actor an actorsOf() entry.
   * @param {string} pose its poseOf().
   * @returns {string|null} the one overlay above the figure: dream-cloud for a suspended agent, sweat during its mayday,
   * else the overlay of its pose (speech bubble while it talks, thought cloud while it thinks, sparkles when it cheers,
   * impact, gears, dust or a heart for the work and wave poses); null for none.
   */
  function fxOf(actor, pose) {
    if (actor.shift === "suspended") {
      return "dream-cloud";
    }
    if (actor.mayday) {
      return "sweat";
    }
    return Object.hasOwn(POSE_FX, pose) ? POSE_FX[pose] : null;
  }

  /**
   * @param {string} camera an id of HarbourIsland.CAMERAS.
   * @param {number} dx the figure's sideways screen motion; below zero it walks left.
   * @returns {Object} {view, mirror}: the sprite angle that camera sees (top for the overview, front for the close-up,
   * side for the side view) and whether the sprite, drawn facing right, is mirrored to face left.
   */
  const viewOf = (camera, dx) => ({view: CAMERA_VIEWS[camera] || CAMERA_VIEWS.close, mirror: dx < 0});

  /**
   * @param {string} figure a HarbourModel figure: agent or human.
   * @param {string} pose a pose of the table.
   * @param {string} view a view of the table.
   * @returns {string} the picture name, robot-pose-view or human-pose-view.
   */
  const spriteOf = (figure, pose, view) => `${KINDS[figure] || KINDS.agent}-${pose}-${view}`;

  /**
   * @param {Object} table the pose table (poses.json).
   * @param {string} name a picture name of it, a spriteOf() or fx-name.
   * @returns {string} its URL, carrying the table's set version.
   */
  const url = (table, name) => `/harbour/poses/${table.version}/${name}.${table.format}`;

  /**
   * @param {Object} table the pose table.
   * @param {string} figure a HarbourModel figure.
   * @param {string} pose the pose drawn.
   * @param {string} view the view drawn.
   * @returns {number[]|null} [x, y, r] of the blank face disc the build measured in that picture (table.discs), as
   * fractions of the picture (x of its width, y and r of its height), where the avatar is laid at runtime; null for a
   * picture without a disc.
   */
  function faceOf(table, figure, pose, view) {
    const entry = (table.discs || {})[spriteOf(figure, pose, view)];
    return entry ? [entry.x, entry.y, entry.r] : null;
  }

  /**
   * @param {number} radius the disc radius of faceOf(), a fraction of the picture's height.
   * @param {number} spritePx the figure's height on screen in pixels.
   * @returns {number} the face's diameter on screen, exactly the disc's.
   */
  const faceSize = (radius, spritePx) => 2 * radius * spritePx;

  /**
   * @param {number} nowMs the frame time.
   * @param {number} seed the figure's seedOf().
   * @param {boolean} walking a walker bobs higher and twice as fast.
   * @param {boolean} calm reduced motion: no bobbing.
   * @returns {number} the lift of the figure in figure heights, between 0 and its bob height.
   */
  function bob(nowMs, seed, walking, calm) {
    if (calm) {
      return 0;
    }
    const period = walking ? BOB_MS / 2 : BOB_MS;
    const phase = ((nowMs + seed * 97) % period) / period;
    return (walking ? WALK_BOB : BOB) * (0.5 - 0.5 * Math.cos(2 * Math.PI * phase));
  }

  /**
   * @param {Object} state the hub state, whose radio rows carry {source, ts} and whose now is in seconds.
   * @returns {Set} the principals that posted on the radio within TALK_S before state.now.
   */
  function talkers(state) {
    const now = Number.isFinite(state.now) ? state.now : null;
    const rows = now !== null && Array.isArray(state.radio) ? state.radio : [];
    return new Set(rows.filter((row) => row && Number.isFinite(row.ts) && row.ts <= now && row.ts > now - TALK_S).map((row) => text(row.source)).filter(Boolean));
  }

  /**
   * @param {Object} model a HarbourModel.build() result.
   * @param {Object} state the hub state.
   * @returns {Object[]} one actor per drawn principal: {id, key, label, figure, role, shift, place, activity, talking,
   * walking, cheer, mayday, wave, seed, repo}; role is worker, apprentice, operator, person or guest. Idle workers stroll,
   * the operator waves, a worker whose order met every criterion cheers.
   */
  function actorsOf(model, state) {
    const talking = talkers(state || {});
    const base = (one, role, extra) => ({id: one.id, key: one.key, label: one.label, figure: one.figure, role, shift: "idle", place: "break", activity: null,
      talking: talking.has(one.key), walking: false, cheer: false, mayday: false, wave: false, seed: seedOf(one.key), repo: "", ...extra});
    const done = (order) => Boolean(order && order.total && order.met === order.total);
    const workers = (model.workers || []).map((one) => base(one, "worker", {shift: one.shift, place: one.place, activity: one.activity, walking: one.shift === "idle" && !one.activity,
      cheer: done(one.order), mayday: Boolean(one.mayday), repo: one.repo}));
    const apprentices = (model.apprentices || []).map((one) => base(one, "apprentice", {shift: "working", place: "bench", activity: "carry"}));
    const operator = model.operator ? [base(model.operator, "operator", {place: "office", wave: true})] : [];
    const people = (model.people || []).map((one) => base(one, "person", {place: "office"}));
    const guests = (model.guests || []).map((one) => base(one, "guest", {place: "pier"}));
    return [...workers, ...apprentices, ...operator, ...people, ...guests];
  }

  return {WALK_MS, TALK_S, CAMERA_VIEWS, seedOf, poseOf, fxOf, viewOf, spriteOf, url, faceOf, faceSize, bob, talkers, actorsOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourFigure;
}
