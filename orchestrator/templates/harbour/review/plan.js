const HarbourReview = (() => {
  "use strict";
  const KIND = "review";
  const SHED = "inspection-shed";
  const CRATE = "crate";
  const PLACES = {front: "front", inside: "inside", gangway: "gangway"};
  const DIGIT = "review-digit";
  const LAMP = "review-lamp";
  const SEAL = "review-seal";
  const SEALS = {clean: "✓", blocked: "!", waived: "~"};
  const FRONT = {row: 6, step: 1.7, edge: 0.4, foot: 0.35};
  const INSIDE = {row: 3, step: 2.5, edge: 2.2, foot: -0.6, rise: 2.4};
  const GANGWAY = {row: 2, step: 1.35, edge: 0.85, foot: -1.37, keep: 4};
  const PLATE = {w: 0.5, h: 0.62, room: 1};
  const BULB = {size: 0.42, step: 0.46, row: 5, lift: 0.12};
  const WAX = 0.72;

  const inState = (runs, state) => runs.filter((run) => run.state === state);
  const crateOf = (table) => table.sprites.find((entry) => entry.name === CRATE);
  const lensWords = (run) => run.lenses.map((lens) => `${lens.name} ${lens.state}`).join(", ");

  /**
   * @param {Object[]} runs review_runs of /api/harbour.
   * @returns {Array[]} per run what the Harbour draws of it, so the scene is built again when one of these changes and
   * not for every minute a lens takes.
   */
  const sig = (runs) => runs.map((run) => [run.id, run.job, run.state, run.place, run.reason, run.agent, run.session, run.repository, run.verdict, run.lenses.map((lens) => [lens.name, lens.state])]);

  /**
   * @param {Object[]} runs review_runs of /api/harbour.
   * @param {Object} scene the scene so far {stations, piers}.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} {run, at, x, y}: where each crate stands, at a value of PLACES. The waiting runs stand in front
   * of the inspection shed by their place, the running ones inside it, and in the rest of that row the newest ended
   * ones, which still lack their stamp; at the gangway of a pier, the landing its ramp starts from, the newest
   * GANGWAY.keep stamped runs of its repository. A stamped run without a pier is not drawn, its card tells of it.
   */
  function spots(runs, scene, table) {
    const shed = scene.stations.get(SHED);
    const height = crateOf(table).world[1];
    const base = shed.y + shed.h;
    const running = inState(runs, "running");
    const inside = [...running, ...inState(runs, "ended").slice(0, Math.max(0, INSIDE.row - running.length))];
    const lined = (list, at, plan, x, foot, rise) => list.map((run, nth) => ({run, at, x: x + plan.edge + (nth % plan.row) * plan.step, y: foot - height - Math.floor(nth / plan.row) * rise}));
    return [
      ...lined(inState(ReviewRuns.line(runs), "waiting"), PLACES.front, FRONT, shed.x, base + FRONT.foot, height),
      ...lined(inside, PLACES.inside, INSIDE, shed.x, base + INSIDE.foot, INSIDE.rise),
      ...scene.piers.flatMap((pier) => lined(inState(runs, "stamped").filter((run) => run.repository === pier.repo).slice(0, GANGWAY.keep), PLACES.gangway, GANGWAY, pier.x,
        pier.slipway.y + pier.slipway.h + GANGWAY.foot, height)),
    ];
  }

  /**
   * @param {Object} run a review run.
   * @returns {string} the crate's label: its place and why it waits, its lenses with their states, or its verdict.
   */
  function label(run) {
    const told = {waiting: () => run.reason, stamped: () => `sealed: ${run.verdict}`};
    const last = told[run.state] ? told[run.state]() : `${ReviewRuns.RUNS[run.state].word}: ${lensWords(run)}`;
    return [run.state === "waiting" ? `Review ${ReviewRuns.place(run)}` : "Review", run.agent, last].filter(Boolean).join(" · ");
  }

  /**
   * @param {Object[]} runs review_runs of /api/harbour.
   * @param {Object} scene the scene so far {stations, piers}.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} one entity review:<id> per crate of spots(): at its spot, place its number in the queue, job its
   * queue job; a problem once the verdict blocks, or a lens has findings and no verdict stands yet.
   */
  function entities(runs, scene, table) {
    const [w, h] = crateOf(table).world;
    return spots(runs, scene, table).map(({run, at, x, y}) => ({id: `${KIND}:${run.id}`, kind: KIND, label: label(run), box: {x, y, w, h}, repo: at === PLACES.gangway ? run.repository : "",
      principals: [run.session].filter(Boolean), problem: run.state === "stamped" ? run.verdict === "blocked" : run.lenses.some((lens) => lens.state === "findings"), at, place: run.place, job: run.job}));
  }

  /**
   * @param {Object} run a review run.
   * @param {Object} box its crate's box.
   * @returns {Object[]} the marks on or above the crate, each {paint, x, y, w, h}: a plate per digit of a waiting run's
   * place, the seal of a stamped run's verdict, else one lamp per lens for its state, BULB.row in a row.
   */
  function marks(run, box) {
    const middle = box.x + box.w / 2;
    if (run.state === "waiting") {
      const digits = [...String(run.place)];
      const w = Math.min(PLATE.w, PLATE.room / digits.length);
      return digits.map((digit, at) => ({paint: `${DIGIT}-${digit}`, x: middle + (at - digits.length / 2) * w, y: box.y + (box.h - PLATE.h) / 2, w, h: PLATE.h}));
    }
    if (run.state === "stamped") {
      return [{paint: `${SEAL}-${run.verdict}`, x: middle - WAX / 2, y: box.y + (box.h - WAX) / 2, w: WAX, h: WAX}];
    }
    return run.lenses.map((lens, at) => {
      const row = Math.floor(at / BULB.row);
      const count = Math.min(BULB.row, run.lenses.length - row * BULB.row);
      return {paint: `${LAMP}-${lens.state}`, lens: lens.name, x: middle + ((at % BULB.row) - count / 2) * BULB.step, y: box.y - BULB.lift - (row + 1) * BULB.step, w: BULB.size, h: BULB.size};
    });
  }

  /**
   * @param {Object[]} runs review_runs of /api/harbour.
   * @param {Object} scene the scene so far {stations, piers}.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object[]} per crate of spots() the crate the crane queue draws too, then its marks(), all bound to it.
   */
  function sprites(runs, scene, table) {
    const entry = crateOf(table);
    const [w, h] = entry.world;
    return spots(runs, scene, table).flatMap(({run, x, y}) => {
      const state = `${KIND}:${run.id}`;
      const facets = {state, entity: state, depth: entry.depth, face: null};
      return [{id: `${state}/${CRATE}`, sprite: CRATE, x, y, w, h, ...facets},
        ...marks(run, {x, y, w, h}).map((mark, at) => ({id: `${state}/${mark.paint}/${at}`, sprite: null, ...mark, ...facets}))];
    });
  }

  return {KIND, PLACES, DIGIT, LAMP, SEAL, SEALS, GANGWAY, INSIDE, sig, entities, sprites};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourReview;
}
