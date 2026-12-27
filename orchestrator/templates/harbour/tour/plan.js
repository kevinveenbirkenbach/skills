const HarbourTour = (() => {
  "use strict";
  const MS = 7000;
  const LEVELS = {station: HarbourLayout.TAGS.station, railway: 1, pier: 1, guest: 2, operator: 2, person: 2, worker: 2, apprentice: 2, crate: 2, boom: 2};
  const STATION = "{station}";
  const DAY = {chapters: 6, ms: 9000, lead: 3000};
  const TROUBLE = ["crate", "boom", "railway", "worker", "station", "pier"];
  const TOURS = [
    {id: "request-to-ship", title: "From request to ship", icon: "bi-box-seam", hint: "Follow one request from the goods entrance to a ship that sails", steps: [
      {id: "request", aims: [{station: "goods-entrance"}]},
      {id: "requirement", aims: [{station: "design-office"}]},
      {id: "order", aims: [{station: "noticeboard"}]},
      {id: "build", aims: [
        {kind: "worker", where: {shift: "working"}, has: ["repo"], caption: "{name}, an agent, picks up an order and builds the change at a workbench on {repo}."},
        {kind: "worker", caption: "{name} is an agent: agents pick up the orders and build every change."},
        {station: "break-room", caption: "Agents pick up the orders and build the changes; right now they all wait here."},
      ]},
      {id: "queue", aims: [
        {kind: "crate", where: {slot: 0}, caption: "Tests need the shared machine, so each test run waits in line as a crate; this one goes next."},
        {kind: "crate", caption: "Tests need the shared machine; the crane runs this crate's test right now."},
        {entity: "queue:railway", caption: "Tests need the shared machine, so each test run waits here as a crate; right now the line is empty."},
      ]},
      {id: "inspection", aims: [{station: "inspection-shed"}]},
      {id: "customs", aims: [{station: "customs-gate"}]},
      {id: "review", aims: [
        {kind: "operator", caption: "{name} reviews the change at this desk and seals it with a yes."},
        {station: "harbour-office"},
      ]},
      {id: "ship", aims: [{kind: "pier", caption: "Approved changes build the next release of {repo}: the ship on its slipway grows from keel to sails."}]},
      {id: "sail", aims: [{bay: true, caption: "Once the release is tagged, the ship sails off with its version on the flag."}]},
    ]},
    {id: "error", title: "What happens on an error", icon: "bi-exclamation-octagon", hint: "Where trouble shows up and what stops until it is fixed", steps: [
      {id: "look", aims: [{bay: true, caption: "When something goes wrong, the picture marks it in red. Here is where to look."}]},
      {id: "stuck", aims: [
        {kinds: TROUBLE, problem: true, caption: "{name}: this is stuck right now, so it shows in red."},
        {entity: "queue:railway", caption: "Nothing is stuck right now; a held crate or a halted crane would show in red."},
      ]},
      {id: "check", aims: [{station: "inspection-shed", caption: "{station} A change moves on only once its checks are green."}]},
      {id: "hold", aims: [
        {kind: "boom", caption: "A boom in the crane queue is a hold: every crate behind it waits until it is lifted."},
        {entity: "queue:railway", caption: "When a job must wait, a boom comes down here and every crate behind it stops."},
      ]},
      {id: "memory", aims: [{station: "signal-mast"}]},
      {id: "help", aims: [{station: "lighthouse", caption: "An agent in trouble calls for help by radio: a mayday sounds a siren and every worker looks up."}]},
      {id: "decide", aims: [
        {kind: "operator", caption: "{name} decides what happens next: back to the workbench, or hold the release."},
        {station: "harbour-office", caption: "The operator decides what happens next: back to the workbench, or hold the release."},
      ]},
    ]},
    {id: "who", title: "Who does what", icon: "bi-people", hint: "The operator, the agents, their helpers and the guests", steps: [
      {id: "operator", aims: [
        {kind: "operator", caption: "{name} is the operator: every change needs a yes or a no at this desk."},
        {station: "harbour-office"},
      ]},
      {id: "person", aims: [{kind: "person", caption: "{name} is a person on the team, not an agent."}]},
      {id: "agent", aims: [
        {kind: "worker", where: {shift: "working"}, has: ["repo"], caption: "{name} is an agent: it works on {repo} at its own workbench."},
        {kind: "worker", where: {shift: "working"}, caption: "{name} is an agent at work at its own workbench."},
        {station: "noticeboard", caption: "Agents take their work orders from this board."},
      ]},
      {id: "apprentice", aims: [{kind: "apprentice", caption: "{name} is a helper agent working beside the agent that started it."}]},
      {id: "idle", aims: [
        {kind: "worker", where: {shift: "idle"}, caption: "{name} has no task right now and waits in the break room."},
        {station: "break-room"},
      ]},
      {id: "night", aims: [
        {kind: "worker", where: {place: "night"}, caption: "{name} sleeps in the bunkhouse for the night."},
        {station: "bunkhouse"},
      ]},
      {id: "guest", aims: [
        {kind: "guest", caption: "{name} comes from outside and brings changes by rowboat."},
        {station: "guest-pier"},
      ]},
      {id: "talk", aims: [{station: "lighthouse", caption: "They all talk by radio: letters, calls, newsletters and alarms."}]},
    ]},
    {id: "today", title: `Today in ${HarbourDay.seconds(DAY)} seconds`, icon: "bi-clock-history", hint: `The last ${HarbourDay.HOURS} hours replayed in ${HarbourDay.seconds(DAY)} seconds`, day: DAY},
  ];

  const filled = (value) => value !== undefined && value !== null && value !== "" && value !== false && !(Array.isArray(value) && value.length === 0);
  const byPlace = (a, b) => a.box.x - b.box.x || a.box.y - b.box.y || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

  /**
   * @param {Object} aim a step's aim: {station}, {entity}, or {kind | kinds, where, has, problem}; kinds ranks its kinds
   * first to last, where holds facet values an entity must equal, has facets it must fill, problem a mark it must carry.
   * @param {Object} scene the Harbour scene with its entities.
   * @returns {Object|null} the entity the aim finds: the named station or entity, else the first fitting entity by kind
   * rank, then left to right, then top to bottom; null when the scene holds none.
   */
  function find(aim, scene) {
    const entities = scene.entities;
    if (aim.station || aim.entity) {
      const id = aim.entity || `station:${aim.station}`;
      return entities.find((one) => one.id === id) || null;
    }
    const kinds = aim.kinds || (aim.kind ? [aim.kind] : null);
    const fits = entities.filter((one) => (!kinds || kinds.includes(one.kind)) && (!aim.problem || one.problem)
      && Object.entries(aim.where || {}).every(([key, value]) => one[key] === value) && (aim.has || []).every((key) => filled(one[key])));
    const rank = (one) => (kinds ? kinds.indexOf(one.kind) : 0);
    return fits.sort((a, b) => rank(a) - rank(b) || byPlace(a, b))[0] || null;
  }

  /**
   * @param {string} text a caption, whose {name}, {repo} and {station} stand for the entity's label, its repository and
   * its station caption.
   * @param {Object|null} entity the entity the step aims at; null for the bay.
   * @returns {string} the caption the visitor reads.
   */
  function fill(text, entity) {
    const value = {name: entity ? entity.label : "", repo: entity ? entity.repo : "", station: entity ? HarbourCaptions.of(entity.id) : ""};
    return text.replace(/\{(name|repo|station)\}/g, (all, key) => value[key]).trim();
  }

  /**
   * @param {Object} step a tour step {id, ms, replay, aims}.
   * @param {Object} scene the Harbour scene.
   * @returns {Object|null} the step aimed at the first aim the scene holds: {id, aim, target, kind, caption, level, ms,
   * replay}, aim the index of the aim taken, target the entity id or null for the bay, caption the aim's own (its
   * station caption without one), level the zoom level to show it at; null when no aim finds anything.
   */
  function resolve(step, scene) {
    for (const [at, aim] of step.aims.entries()) {
      const entity = aim.bay ? null : find(aim, scene);
      if (aim.bay || entity) {
        const kind = entity ? entity.kind : "bay";
        return {id: step.id, aim: at, target: entity ? entity.id : null, kind, caption: fill(aim.caption || STATION, entity), level: aim.level ?? (entity ? LEVELS[kind] ?? 1 : 0),
          ms: step.ms || MS, replay: step.replay || null};
      }
    }
    return null;
  }

  /**
   * @param {Object} tour an entry of TOURS.
   * @param {Object} scene the Harbour scene the tour runs on.
   * @param {Object} context what a day tour narrates: {history, span, classes, format} as HarbourDay.steps() takes it.
   * @returns {Object[]} the concrete steps in order, each resolve()d on the scene; a step none of whose aims the scene
   * holds is left out.
   */
  function plan(tour, scene, context) {
    const steps = tour.day ? HarbourDay.steps(tour.day, context) : tour.steps;
    return steps.map((step) => resolve(step, scene)).filter(Boolean);
  }

  /**
   * @param {Object} tour an entry of TOURS.
   * @param {Object} scene the Harbour scene.
   * @param {Object} context as plan() takes it.
   * @param {Object} setup {cam, calm, now}: the camera to return to, whether the browser asks for reduced motion, and
   * the clock in milliseconds.
   * @returns {Object} a running tour {tour, id, title, icon, context, steps, at, playing, calm, home, since, spent,
   * ended}: since the clock at which the current step last started or resumed playing, spent the milliseconds of it
   * shown before that; it plays by itself unless calm, and it has ended at once when no step resolved.
   */
  function start(tour, scene, context, setup) {
    const steps = plan(tour, scene, context);
    return {tour, id: tour.id, title: tour.title, icon: tour.icon, context, steps, at: 0, playing: !setup.calm, calm: setup.calm, home: setup.cam, since: setup.now, spent: 0,
      ended: !steps.length};
  }

  /**
   * @param {Object} run a running tour.
   * @returns {Object|null} its current step; null once it ended.
   */
  const current = (run) => (run.ended ? null : run.steps[run.at]);

  /**
   * @param {Object} run a running tour.
   * @param {number} delta 1 for the next step, -1 for the one before.
   * @param {number} now the clock in milliseconds.
   * @returns {Object} the run on its new step: back stops at the first step, next past the last one ends the tour.
   */
  function go(run, delta, now) {
    const at = run.at + delta;
    return at >= run.steps.length ? {...run, ended: true, since: now, spent: 0} : {...run, at: Math.max(0, at), since: now, spent: 0};
  }

  /**
   * @param {Object} run a running tour.
   * @param {number} now the clock in milliseconds.
   * @returns {number} the milliseconds of the current step shown so far, at least 0 and at most its time; 0 after the
   * end.
   */
  const elapsed = (run, now) => (run.ended ? 0 : Math.max(0, Math.min(current(run).ms, run.spent + (run.playing ? now - run.since : 0))));

  /**
   * @param {Object} run a running tour.
   * @param {number} now the clock in milliseconds.
   * @returns {Object} the run paused with what it showed of its step kept; a paused or ended run as it is.
   */
  const pause = (run, now) => (run.playing && !run.ended ? {...run, playing: false, spent: elapsed(run, now), since: now} : run);

  /**
   * @param {Object} run a running tour.
   * @param {number} now the clock in milliseconds.
   * @returns {Object} the run paused, or playing on for the rest of its step; under reduced motion it never plays.
   */
  const toggle = (run, now) => (run.playing ? pause(run, now) : run.calm || run.ended ? run : {...run, playing: true, since: now});

  /**
   * @param {Object} run a running tour.
   * @returns {number|null} the clock in milliseconds at which the current step ends by itself; null while paused, under
   * reduced motion or after the end.
   */
  const due = (run) => (run.ended || !run.playing || run.calm ? null : run.since + current(run).ms - run.spent);

  /**
   * @param {Object} run a running tour.
   * @param {number} now the clock in milliseconds.
   * @returns {number|null} the replayed second the current step shows now: its replay's start, moved on at the step's
   * speed by what was shown of the step while it played; null for a step without a replay moment.
   */
  function moment(run, now) {
    const step = current(run);
    const replay = step ? step.replay : null;
    if (!replay || replay.live) {
      return null;
    }
    return replay.at + (replay.play ? replay.speed * elapsed(run, now) / 1000 : 0);
  }

  /**
   * @param {Object|null} saved the replay clock from before the tour.
   * @param {boolean} left whether the tour ends because the operator left the Harbour.
   * @returns {Object|null} the replay clock to return to once the tour is over: saved while the operator stays on the
   * Harbour, null for live.
   */
  const restored = (saved, left) => (left ? null : saved);

  /**
   * @param {Object} run a running tour.
   * @param {Object} scene the Harbour scene as it is now.
   * @param {number} now the clock in milliseconds.
   * @returns {Object} the run planned again on the scene: it stays on the step it showed, with its time so far, when
   * that step still resolves, else it starts the first step after it in the tour's order that does, else it ends.
   */
  function replan(run, scene, now) {
    const steps = plan(run.tour, scene, run.context);
    const shown = current(run);
    const kept = shown ? steps.findIndex((step) => step.id === shown.id) : -1;
    const order = (run.tour.steps || run.steps).map((step) => step.id);
    const later = shown ? order.slice(order.indexOf(shown.id) + 1) : [];
    const next = steps.findIndex((step) => later.includes(step.id));
    const at = kept >= 0 ? kept : next;
    return {...run, ...(kept >= 0 ? {} : {since: now, spent: 0}), steps, at: Math.max(0, at), ended: run.ended || at < 0};
  }

  /**
   * @param {Object} step a planned step.
   * @param {Object} scene the Harbour scene.
   * @param {Object} setup {levels, viewport}: the sprites.json levels and the stage size.
   * @returns {Object} the camera {x, y, scale} on the step: centred on its target at the home scale of the deeper of the
   * step's level and the level that draws the target; the whole bay for a step without a target or whose target left.
   */
  function camera(step, scene, setup) {
    const entity = step.target ? scene.entities.find((one) => one.id === step.target) : null;
    if (!entity) {
      return HarbourCamera.fit(scene.world, setup.viewport);
    }
    const level = Math.min(setup.levels.length - 1, Math.max(entity.level, step.level));
    return HarbourCamera.frame(entity.box, HarbourCamera.homeOf(setup.levels, level, HarbourCamera.fitScale(scene.world, setup.viewport)));
  }

  /**
   * @param {Object} run a running tour that has not ended.
   * @param {Object} scene the Harbour scene.
   * @param {Object} setup as camera() takes it.
   * @returns {Object} what showing the current step does: {step, cam, fly}; fly false under reduced motion, where the
   * camera jumps.
   */
  function shot(run, scene, setup) {
    const step = current(run);
    return {step, cam: camera(step, scene, setup), fly: !run.calm};
  }

  /**
   * @param {Object} run a running tour.
   * @returns {Object} {cam, fly}: the camera the tour started from, flown back to, or jumped to under reduced motion.
   */
  const leave = (run) => ({cam: run.home, fly: !run.calm});

  return {MS, LEVELS, TOURS, find, fill, resolve, plan, start, current, go, elapsed, pause, toggle, due, moment, restored, replan, camera, shot, leave};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourTour;
}
