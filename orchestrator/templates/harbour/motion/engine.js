const HarbourEngine = (() => {
  "use strict";
  const SPEED = 60;
  const HOLD_S = 1;
  const STEP_S = 60;
  const LIVE = "live";
  const REPLAY = "replay";
  const KEEP = Math.max(...Object.values(HarbourCarriers.SECONDS), HarbourShip.SAIL_S);
  const UNKNOWN = "unknown";
  const ALARM = "alarm";
  const MARKS = [UNKNOWN, ALARM];
  let current = null;

  /**
   * @param {Object} setup {classes, table, emit}: the Radio page's table of radio classes, the parsed sprites.json and
   * emit(name, payload), HarbourRegistry.emit, which hears "sailed" {repository, version} and "ci" {repository, state,
   * before}; an engine without emit emits nothing.
   * @returns {Object} an engine: the motion history it was fed, the live starts of the events it saw arrive, the
   * horizons up to which it had the state and the page's own events, the release state it knew last by repository, the
   * tags it listed by repository, whether the hub knows no release state at all (blind) and the repositories whose
   * state it does not know (unknown), the last known CI state by repository, the anchors of the scene, the replay clock
   * {mode, at, playing, wall, speed}, the Match cards counted last, the events only this page saw and the payload it
   * read last.
   */
  function create(setup) {
    return {classes: setup.classes, table: setup.table, emit: typeof setup.emit === "function" ? setup.emit : () => {}, history: null, sig: "", starts: new Map(), seen: {state: null, page: null}, known: null,
      listed: new Map(), blind: false, unknown: new Set(), ci: new Map(), anchors: null, clock: {mode: LIVE, at: 0, playing: false, wall: 0, speed: SPEED}, cards: null,
      extra: [], input: {state: null, harbour: null}, memo: null};
  }

  /**
   * @param {Object} setup as for create().
   * @returns {Object} the page's engine, made once; current() returns it.
   */
  function boot(setup) {
    current = current || create(setup);
    return current;
  }

  /**
   * @returns {Object|null} the page's engine, null before boot().
   */
  const page = () => current;

  /**
   * @param {Object} engine create()'s engine.
   * @param {Object} event a history event.
   * @returns {boolean} whether the engine sees the event arrive now: a tag the last known release state did not list
   * for a repository it listed, any other event whose time lies after the horizon of its source, the hub state's until
   * for radio rows, grants and runner jobs, the wall clock of the last feed for Match cards; nothing before the engine
   * had that source.
   */
  function isNew(engine, event) {
    if (event.kind === "tag") {
      return engine.listed.has(event.repo) && !engine.listed.get(event.repo).has(event.key);
    }
    const seen = event.kind === "card" ? engine.seen.page : engine.seen.state;
    return seen !== null && event.ts > seen;
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {Object[]} arrived the events HarbourFeed.record() just started.
   */
  function sailings(engine, arrived) {
    const newest = new Map(arrived.filter((event) => event.kind === "tag").map((event) => [event.repo, event]));
    newest.forEach((event, repository) => engine.emit("sailed", {repository, version: event.version}));
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {Object} releases the release state the engine knows by repository.
   * @param {boolean} live whether a change emits "ci".
   */
  function weather(engine, releases, live) {
    Object.entries(releases).forEach(([repository, release]) => {
      const state = release.ci && typeof release.ci.state === "string" ? release.ci.state : null;
      const before = engine.ci.get(repository);
      if (state === null) {
        return;
      }
      if (live && before !== undefined && before !== state) {
        engine.emit("ci", {repository, state, before});
      }
      engine.ci.set(repository, state);
    });
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {Object} payload {state, harbour}: the hub state and the /api/harbour answer, whose releases are null while
   * the hub knows none and hold null for a repository whose state it does not know.
   * @param {number} wall the wall clock, seconds.
   * @returns {boolean} whether what the Harbour shows changed: live an event that starts motion, a read, a release step,
   * the release state turning unknown or known; in a replay any change of the history; false for a payload the engine
   * read already and live for events that start no motion, which draw nothing. Only events isNew() accepts start motion;
   * a repository of unknown state keeps the state the engine knew last and is marked unknown. Live, the newest new tag
   * of a repository emits "sailed" and a change of a repository's known CI state emits "ci"; an unknown CI state is no
   * change.
   */
  function feed(engine, payload, wall) {
    if (payload.state === engine.input.state && payload.harbour === engine.input.harbour) {
      return false;
    }
    const state = payload.state || {};
    const cards = Math.max(0, Number((state.badges || {}).tasks) || 0);
    if (engine.cards !== null && cards > engine.cards) {
      engine.extra.push({key: `card:${wall}`, kind: "card", ts: wall});
    }
    engine.cards = cards;
    engine.extra = engine.extra.filter((event) => event.ts > wall - HarbourFeed.DAY);
    const fresh = HarbourFeed.releasesOf(payload.harbour);
    const kept = engine.known || {};
    const known = fresh === null ? engine.known : Object.fromEntries(Object.entries(fresh).map(([repo, entry]) => [repo, entry || kept[repo]]).filter(([, entry]) => entry));
    const history = HarbourFeed.history(state, {releases: known}, engine.classes, engine.extra);
    const live = engine.clock.mode === LIVE;
    const arrived = HarbourFeed.record(engine.starts, history.events, wall, (event) => isNew(engine, event), KEEP);
    if (live) {
      sailings(engine, arrived);
    }
    weather(engine, known || {}, live);
    Object.keys(fresh || {}).filter((repo) => fresh[repo]).forEach((repo) => engine.listed.set(repo, new Set(history.events.filter((event) => event.kind === "tag" && event.repo === repo).map((event) => event.key))));
    Object.assign(engine, {known, blind: fresh === null, unknown: new Set(Object.keys(fresh || {}).filter((repo) => !fresh[repo]))});
    engine.seen = {state: Math.max(engine.seen.state ?? -Infinity, history.until), page: wall};
    engine.input = {state: payload.state, harbour: payload.harbour};
    engine.history = history;
    engine.memo = null;
    const moving = live ? arrived.map((event) => event.key) : history.events;
    const sig = JSON.stringify([engine.clock.mode, moving, history.releases, history.mail, engine.blind, [...engine.unknown]]);
    const changed = sig !== engine.sig;
    engine.sig = sig;
    return changed;
  }

  /**
   * @param {Object} engine create()'s engine, for a Harbour opened again: it forgets the live starts, the listed tags,
   * the horizons and the CI states it saw, and the clock turns live.
   */
  function reopen(engine) {
    engine.starts.clear();
    engine.listed.clear();
    engine.ci.clear();
    Object.assign(engine, {seen: {state: null, page: null}, cards: null, input: {state: null, harbour: null}, sig: "", memo: null});
    live(engine);
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {Object} scene the Harbour scene just built.
   */
  function scene(engine, scene) {
    engine.anchors = HarbourCarriers.anchors(scene, engine.table);
    engine.memo = null;
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {number} wall the wall clock, seconds.
   * @returns {number[]} [from, to]: the span the replay covers, the last HarbourFeed.DAY of the state's window up to now,
   * from never after to.
   */
  function span(engine, wall) {
    const since = engine.history ? engine.history.since : wall - HarbourFeed.DAY;
    return [Math.min(wall, Math.max(since, wall - HarbourFeed.DAY)), wall];
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {number} wall the wall clock, seconds.
   * @returns {number} the moment the Harbour shows: the wall clock while live, else the replayed second, which runs
   * the clock's speed times faster than the wall clock while playing; a replay that reaches now turns live.
   */
  function time(engine, wall) {
    const clock = engine.clock;
    if (clock.mode === LIVE) {
      return wall;
    }
    const at = clock.playing ? clock.at + (wall - clock.wall) * clock.speed : clock.at;
    if (at >= wall) {
      live(engine);
      return wall;
    }
    return at;
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {number} at the second to replay, kept inside span().
   * @param {number} wall the wall clock, seconds.
   */
  function seek(engine, at, wall) {
    const [from, to] = span(engine, wall);
    Object.assign(engine.clock, {mode: REPLAY, at: Math.min(to, Math.max(from, at)), wall});
    engine.memo = null;
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {number} steps how many steps of STEP_S seconds to go, back below 0; a step on from live stays live.
   * @param {number} wall the wall clock, seconds.
   */
  function step(engine, steps, wall) {
    const at = time(engine, wall) + steps * STEP_S;
    if (at >= wall) {
      live(engine);
    } else {
      seek(engine, at, wall);
    }
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {boolean} on play or pause the replay; playing from live starts at the span's beginning.
   * @param {number} wall the wall clock, seconds.
   * @param {number} [speed] replayed seconds per wall second from now on, SPEED unless a caller such as a tour asks for
   * another; a speed that is not a finite number above 0 leaves the clock as it is.
   */
  function play(engine, on, wall, speed = SPEED) {
    if (!(Number.isFinite(speed) && speed > 0)) {
      return;
    }
    const at = engine.clock.mode === LIVE ? span(engine, wall)[0] : time(engine, wall);
    Object.assign(engine.clock, {mode: REPLAY, at, playing: on, wall, speed});
    engine.memo = null;
  }

  /**
   * @param {Object} engine create()'s engine, back on the wall clock.
   */
  function live(engine) {
    Object.assign(engine.clock, {mode: LIVE, at: 0, playing: false, wall: 0, speed: SPEED});
    engine.memo = null;
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {number} wall the wall clock, seconds.
   * @param {Object} look {calm, detail}: reduced motion, and HarbourPace's detail level.
   * @returns {Object} what the Harbour shows at time(): {t, mode, playing, items, ships, marks, mail, news}. Live, only
   * the events the engine saw arrive move, from the second it saw them; a replay moves every event from its own time
   * and stretches a carrier's flight and a ship's departure to HOLD_S wall seconds at least, at whatever speed the clock
   * runs. items are HarbourCarriers.at(), none at detail 0; ships by repository {stage, departure, unknown}, no
   * departure under reduced motion or at detail 0, unknown while the hub does not know that repository's release state
   * and the stage is the last one the engine knew; marks only the MARKS set now, UNKNOWN to the repositories of the
   * unknown ships, ALARM to the ids of the items with an alarm; mail and news the unread posts and newsletters by agent
   * key, both null while the readers are unknown.
   */
  function view(engine, wall, look) {
    const t = time(engine, wall);
    const key = `${t}|${look.calm}|${look.detail}`;
    if (engine.memo && engine.memo.key === key) {
      return engine.memo.view;
    }
    const replay = engine.clock.mode === REPLAY;
    const events = engine.history ? engine.history.events : [];
    const releases = (engine.history && engine.history.releases) || {};
    const mail = engine.history ? engine.history.mail : null;
    const spot = engine.anchors;
    const startOf = replay ? (event) => event.ts : (event) => engine.starts.get(event.key);
    const hold = replay ? HOLD_S * engine.clock.speed : 0;
    const items = spot && look.detail > 0 ? HarbourCarriers.at({events, startOf, hold, anchors: spot, t, calm: look.calm}, engine.classes) : [];
    const still = look.calm || look.detail === 0;
    const ships = new Map((spot ? spot.piers : []).map((pier) => {
      const stage = HarbourShip.stage(releases[pier.repo], t);
      const start = stage.tag ? startOf({key: HarbourFeed.tagKey(pier.repo, stage.tag.ts, stage.tag.version), ts: stage.tag.ts}) : undefined;
      const departure = still || start === undefined ? null : HarbourShip.departure(stage.tag, start, t, hold);
      return [pier.repo, {stage, departure, unknown: engine.blind || engine.unknown.has(pier.repo)}];
    }));
    const count = (cls) => (mail === null ? null : new Map((spot ? spot.workers : []).map((worker) => [worker.key, HarbourFeed.unread(mail, worker, cls, t)])));
    const marked = [[UNKNOWN, [...ships].filter(([, ship]) => ship.unknown).map(([repo]) => repo)], [ALARM, items.filter((item) => item.alarm).map((item) => item.id)]];
    const marks = new Map(marked.filter(([, on]) => on.length));
    const shown = {t, mode: engine.clock.mode, playing: engine.clock.playing, items, ships, marks, mail: count("post"), news: count("newsletter")};
    engine.memo = {key, view: shown};
    return shown;
  }

  return {SPEED, HOLD_S, STEP_S, LIVE, REPLAY, KEEP, UNKNOWN, ALARM, MARKS, create, boot, page, feed, reopen, scene, span, time, seek, step, play, live, view};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourEngine;
}
