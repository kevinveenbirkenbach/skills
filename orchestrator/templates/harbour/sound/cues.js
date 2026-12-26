const HarbourCues = (() => {
  "use strict";
  const CUES = {sailed: "bell", red: "foghorn", call: "crackle", mayday: "siren"};
  const RADIO = ["call", "mayday"];
  const SLACK_S = 30;
  const LOAD_FULL = 8;
  const AMBIENCE = {waves: [0.25, 0.35], gulls: [0.05, 0.25], hammer: [0, 0.6]};
  const WEATHER = {rain: 0.5, wind: 0.4};
  const BEACON = "station:lighthouse";

  /**
   * @param {Object[]} events HarbourFeed.radio()'s events of the state's radio rows.
   * @param {number} until the second the state's window ends.
   * @returns {Object} {until, events}: the calls and maydays by key.
   */
  function facts(events, until) {
    return {until, events: new Map(events.filter((event) => RADIO.includes(event.cls)).map((event) => [event.key, event]))};
  }

  /**
   * @param {Object|null} before facts() of the last state, null for the first one the page sees.
   * @param {Object} after facts() of this state.
   * @returns {Object[]} {cue, key, event} for each call (crackle) or mayday (siren) that was not there before and
   * happened at most SLACK_S before the last state's end; none for the first state.
   */
  function triggers(before, after) {
    if (!before) {
      return [];
    }
    return [...after.events].filter(([key, event]) => !before.events.has(key) && event.ts >= before.until - SLACK_S).map(([key, event]) => ({cue: CUES[event.cls], key, event}));
  }

  /**
   * @param {string} name a registry event of the motion engine: sailed ({repository, version}, once per departure) or
   * ci ({repository, state, before}, when a repository's known CI state changes).
   * @param {Object} payload the event's payload.
   * @returns {Object|null} {cue, key, repo}: a bell when a ship sails, a foghorn when CI turns HarbourModel.CI_STATES.red;
   * null for any other event, state or payload.
   */
  function rung(name, payload) {
    const repo = payload && typeof payload.repository === "string" && payload.repository ? payload.repository : null;
    if (repo && name === "sailed") {
      return {cue: CUES.sailed, key: `sailed:${repo}`, repo};
    }
    return repo && name === "ci" && payload.state === HarbourModel.CI_STATES.red ? {cue: CUES.red, key: `ci:${repo}`, repo} : null;
  }

  const centre = (box) => ({x: box.x + box.w / 2, y: box.y + box.h / 2});

  /**
   * @param {Object} trigger a triggers() or rung() entry.
   * @param {Object} scene the layout's scene {piers, entities}.
   * @returns {Object|null} the world point the sound comes from: a departure or red CI from its repository's slipway, a
   * call from the agent called (else the caller), a mayday from its sender, else from the lighthouse; null when the
   * scene shows none of them.
   */
  function place(trigger, scene) {
    const repo = trigger.repo;
    if (repo) {
      const pier = scene.piers.find((one) => one.repo === repo);
      return pier ? centre(pier.slipway) : null;
    }
    const event = trigger.event || {};
    const keys = trigger.cue === CUES.call ? [...(event.targets || []), event.source] : [event.source];
    const ids = [...keys.filter(Boolean).map((key) => `agent:${key}`), BEACON];
    const found = ids.map((id) => scene.entities.find((one) => one.id === id)).find(Boolean);
    return found ? centre(found.box) : null;
  }

  /**
   * @param {Object|null} point a world point.
   * @param {Object} rect the camera's view() rectangle {x0, y0, x1, y1}.
   * @returns {Object|null} {pan, gain} of a sound from there: panned by where it lies across the view, -1 left to 1
   * right; null outside the view, which stays silent.
   */
  function audible(point, rect) {
    if (!point || point.x < rect.x0 || point.x > rect.x1 || point.y < rect.y0 || point.y > rect.y1) {
      return null;
    }
    return {pan: Math.max(-1, Math.min(1, ((point.x - rect.x0) / Math.max(1e-9, rect.x1 - rect.x0)) * 2 - 1)), gain: 1};
  }

  /**
   * @param {Object} scene the layout's scene {entities}.
   * @param {Object} rect the camera's view() rectangle.
   * @param {Object|null} weather HarbourWeather.read()'s weather.
   * @returns {Object} the ambience gains {waves, gulls, hammer, rain, wind}, 0 to 1: waves and gulls rise with the load
   * in view, the working agents and the running crates the view shows over LOAD_FULL, hammering only while one
   * works in view; rain and wind follow the weather.
   */
  function ambience(scene, rect, weather) {
    const shown = scene.entities.filter((one) => HarbourCamera.meets(one.box, rect));
    const working = shown.filter((one) => one.kind === "worker" && one.shift === "working").length;
    const running = shown.filter((one) => one.kind === "crate" && one.slot === undefined).length;
    const load = Math.min(1, (working + running) / LOAD_FULL);
    const level = ([floor, rise]) => floor + rise * load;
    return {
      waves: level(AMBIENCE.waves),
      gulls: level(AMBIENCE.gulls),
      hammer: working ? level(AMBIENCE.hammer) : 0,
      rain: weather ? Math.max(weather.rain, weather.snow) * WEATHER.rain : 0,
      wind: weather ? weather.strength * WEATHER.wind : 0,
    };
  }

  return {CUES, facts, triggers, rung, place, audible, ambience};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourCues;
}
