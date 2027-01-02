const HarbourGalaxySurface = (() => {
  "use strict";
  const PLATE = {radius: 72, rim: 5};
  const LANDING = [0, 40];
  const BUILDINGS = [
    {id: "release-harbour", label: "Release harbour", offset: [0, 12], turn: Math.PI},
    {id: "readme-tower", label: "README tower", offset: [-26, -52], turn: 0},
    {id: "ci-lighthouse", label: "CI lighthouse", offset: [34, -16], turn: 0},
    {id: "requirement-library", label: "Requirement library", offset: [-30, -18], turn: 0},
    {id: "issue-market", label: "Issue market", offset: [24, -56], turn: 0},
    {id: "workshop", label: "Workshop", offset: [0, -82], turn: 0},
  ];
  const SITE_ROW = {from: [-42, -12], step: [0, -8], columns: 3, column: [-8, 0]};
  const STAGES = {staked: "kit-pegs-sign", blueprint: "kit-easel", scaffold: "kit-scaffold", inspection: "kit-scaffold"};
  const STAGE_WORDS = {staked: "staked plot", blueprint: "blueprint", scaffold: "scaffold", inspection: "inspection"};
  const LAUNCHED = "launched";
  const BUILT = ["finished", LAUNCHED];
  const LAUNCH = {from: [-12, 24], gap: 5, turn: Math.PI / 2};
  const README_STEPS = [500, 2000, 6000, 15000];
  const WINDOWS = 24;
  const SITES = 24;
  const HULLS = 8;
  const HOUSES = 50;
  const SIGNALS = {green: "green", red: "red", pending: "amber", amber: "amber"};

  const finite = (value) => typeof value === "number" && Number.isFinite(value) && value >= 0;
  const text = (value) => typeof value === "string" && value.trim() !== "";
  const at = (offset) => [LANDING[0] + offset[0], LANDING[1] + offset[1]];
  const inside = (pos) => {
    const reach = PLATE.radius - PLATE.rim;
    const away = Math.hypot(pos[0], pos[1]);
    return away > reach ? pos.map((value) => (value * reach) / away) : pos;
  };
  const signalOf = (ci) => (typeof ci === "string" && Object.hasOwn(SIGNALS, ci) ? SIGNALS[ci] : null);

  /**
   * @param {Object|null} surface the surface answer, null while unread.
   * @param {Object} planet the planet's body, whose sites count stands in for an unread surface.
   * @returns {Object[]} the requirement documents still under construction: every site of the answer, which lists
   * each document at its 401 stage, before finished and launched, a stage STAGES does not know staked; else one staked
   * plot per site the galaxy feed counts.
   */
  function openSites(surface, planet) {
    const listed = surface && Array.isArray(surface.sites) ? surface.sites.filter((site) => site && text(site.id) && !BUILT.includes(site.stage)) : null;
    const rows = listed || Array.from({length: planet.sites}, (_, index) => ({id: `${planet.id}#site-${index + 1}`, title: `building site ${index + 1}`, stage: "staked"}));
    return rows.map((site) => ({...site, stage: Object.hasOwn(STAGES, site.stage) ? site.stage : "staked"}));
  }

  /**
   * @param {string} id a building id of BUILDINGS.
   * @param {string} state finished, site, damaged, shuttered or unknown.
   * @returns {string} the model of 407 that draws it: town-<id>, -site for a site or a shuttered one, -damaged.
   */
  const modelOf = (id, state) => `town-${id}${state === "site" || state === "shuttered" ? "-site" : state === "damaged" ? "-damaged" : ""}`;

  /**
   * @param {number|null} length the README's length in characters, null without one.
   * @returns {number} the tower's storeys 1 to 5 by README_STEPS, 0 for none.
   */
  const storeys = (length) => (finite(length) && length > 0 ? 1 + README_STEPS.filter((edge) => length > edge).length : 0);

  /**
   * @param {Object|null} surface the /api/galaxy/surface answer of the planet, null while unread.
   * @param {Object} planet the planet's body of the world, for its CI and its site count.
   * @returns {Object[]} the six buildings {id, label, model, state, pos, turn, name, ...}: every planet has them at the
   * same offsets from the landing place (397 decision 1), each a site while its thing does not exist, finished while
   * it does and damaged while its own signal is red; a checkout-less planet shutters tower and library; an unread
   * surface draws them finished and says so; the library carries the true count of building sites, of which sites()
   * draws at most SITES.
   */
  function buildings(surface, planet) {
    const read = surface && typeof surface === "object";
    const checkout = !read || surface.checkout !== false;
    const known = (key) => read && Object.hasOwn(surface, key);
    const ci = signalOf(known("ci") ? surface.ci : planet.ring);
    const readme = known("readme") ? surface.readme : undefined;
    const requirements = known("requirements") && Array.isArray(surface.requirements) ? surface.requirements : known("requirements") ? null : undefined;
    const tags = known("tags") && Array.isArray(surface.tags) ? surface.tags.filter((tag) => tag && text(tag.name)) : known("tags") ? null : undefined;
    const bridges = known("workshop") && Array.isArray(surface.workshop) ? surface.workshop.filter((row) => row && text(row.branch)).map((row) => ({branch: row.branch, signal: signalOf(row.ci), pr: row.pr === true})) : [];
    const state = {
      "release-harbour": tags === undefined ? "unknown" : !tags || !tags.length ? "site" : signalOf(surface.release) === "red" ? "damaged" : "finished",
      "readme-tower": !checkout ? "shuttered" : readme === undefined ? "unknown" : readme ? "finished" : "site",
      "ci-lighthouse": ci === null ? (read ? "site" : "unknown") : ci === "red" ? "damaged" : "finished",
      "requirement-library": !checkout ? "shuttered" : requirements === undefined ? "unknown" : requirements ? "finished" : "site",
      "issue-market": !known("issues") ? "unknown" : surface.issues ? "finished" : "site",
      workshop: bridges.some((bridge) => bridge.pr && bridge.signal === "red") ? "damaged" : read ? "finished" : "unknown",
    };
    const open = (requirements || []).filter((row) => row && finite(row.open) && row.open > 0).length;
    const length = readme && typeof readme === "object" ? readme.length : typeof readme === "string" ? readme.length : null;
    const extras = {
      "release-harbour": {flag: tags && tags.length ? tags[0].name : null, hulls: tags ? Math.min(HULLS, Math.max(0, tags.length - 1)) : 0},
      "readme-tower": {storeys: storeys(length)},
      "ci-lighthouse": {beam: ci},
      "requirement-library": {windows: Math.min(WINDOWS, open), number: open > WINDOWS ? open : null, sites: openSites(surface, planet).length},
      "issue-market": {stalls: read && Array.isArray(surface.issues) ? surface.issues.length : 0},
      workshop: {bridges},
    };
    const words = {unknown: "not read yet", shuttered: "no checkout", site: "construction site", damaged: "damaged", finished: "finished"};
    return BUILDINGS.map((spec) => {
      const own = state[spec.id];
      const extra = extras[spec.id];
      const reading = [words[own], extra.beam ? `${extra.beam} beam` : "", extra.windows ? `${extra.windows} lit windows` : "", extra.number ? `${extra.number} open` : "",
        extra.sites ? `${extra.sites} building sites` : "", extra.flag ? `latest ${extra.flag}` : "", extra.storeys ? `${extra.storeys} storeys` : "",
        extra.bridges && extra.bridges.length ? `${extra.bridges.length} bridges` : ""].filter(Boolean).join(" · ");
      return {id: spec.id, kind: "building", label: spec.label, model: modelOf(spec.id, own), state: own, pos: at(spec.offset), turn: spec.turn, name: `${spec.label} · ${reading}`, ...extra};
    });
  }

  /**
   * @param {Object|null} surface the surface answer, null while unread.
   * @param {Object} planet the planet's body, whose sites count stands in for an unread surface.
   * @returns {Object[]} the construction sites of 401 beside the library {id, label, model, stage, pos, name}: the
   * first SITES of openSites() in rows of SITE_ROW.columns, so they all stand on the plate.
   */
  function sites(surface, planet) {
    return openSites(surface, planet).slice(0, SITES).map((site, index) => {
      const {stage} = site;
      const [row, column] = [Math.floor(index / SITE_ROW.columns), index % SITE_ROW.columns];
      const offset = [0, 1].map((axis) => SITE_ROW.from[axis] + row * SITE_ROW.step[axis] + column * SITE_ROW.column[axis]);
      const title = text(site.title) ? site.title : site.id;
      const parts = finite(site.total) ? ` · ${finite(site.ticked) ? site.ticked : 0} of ${site.total}` : "";
      return {id: site.id, kind: "site", label: title, task: text(site.task) ? site.task : null, model: STAGES[stage], stage, pos: inside(at(offset)), beam: stage === "inspection" ? signalOf(site.beam) : null, name: `Building site ${title} · ${STAGE_WORDS[stage]}${parts}`};
    });
  }

  /**
   * @param {Object|null} surface the surface answer, null while unread.
   * @param {Object|null} before the answer read before it, null on the first read of this planet.
   * @returns {Object[]} the ships that leave the release harbour {id, kind, label, pos, turn, name}: one for each site
   * that stands launched now and stood unlaunched a read ago, with the building's pennant (401 decision 3); none on
   * the first read, as nobody saw those leave.
   */
  function launches(surface, before) {
    const stood = new Map((before && Array.isArray(before.sites) ? before.sites : []).filter((site) => site && text(site.id)).map((site) => [site.id, site.stage]));
    const left = (surface && Array.isArray(surface.sites) ? surface.sites : []).filter((site) => site && site.stage === LAUNCHED && stood.has(site.id) && stood.get(site.id) !== LAUNCHED);
    return left.slice(0, HULLS).map((site, index) => {
      const title = text(site.title) ? site.title : site.id;
      return {id: `ship:${site.id}`, kind: "launch", label: title, pos: inside(at([LAUNCH.from[0] + index * LAUNCH.gap, LAUNCH.from[1]])), turn: LAUNCH.turn, name: `Ship leaving the release harbour · ${title}`};
    });
  }

  /**
   * @param {Object} moon a moon's body {id, label} with ahead and behind from the feed.
   * @param {number|null} ahead commits the branch is ahead of the default branch.
   * @param {number|null} behind commits it is behind.
   * @returns {Object} a moon's town (397 decision 4): {houses, number, plots}, houses the commits ahead, newest first
   * so the first stands nearest the workshop, at most HOUSES, number the true count above that, plots the commits
   * behind as empty plots.
   */
  function moonTown(moon, ahead, behind) {
    const count = finite(ahead) ? ahead : 0;
    return {id: moon.id, houses: Math.min(HOUSES, count), number: count > HOUSES ? count : null, plots: finite(behind) ? behind : 0};
  }

  /**
   * @returns {Object[]} the planet's lookout points of 398 decision 6 {id, label, pos, height}: the harbour quay, the
   * lighthouse gallery and the tower top.
   */
  function lookouts() {
    const of = (id) => at(BUILDINGS.find((spec) => spec.id === id).offset);
    return [{id: "quay", label: "Harbour quay", pos: [...LANDING], height: 2}, {id: "lighthouse-gallery", label: "Lighthouse gallery", pos: of("ci-lighthouse"), height: 13},
      {id: "tower-top", label: "Tower top", pos: of("readme-tower"), height: 16}];
  }

  /**
   * @param {Object|null} surface the surface answer of the planet stood on, null while unread.
   * @param {Object} planet the planet's body of the world.
   * @param {Object|null} before the surface answer read before this one, null on the first.
   * @returns {Object} the drawn surface {planet, plate, landing, town, buildings, sites, launches, lookouts, checkout}: a round
   * paper plate PLATE.radius metres wide, one unit one metre (394 decision 6), landing the quay where the camera
   * lands facing town, the middle of the six buildings.
   */
  function town(surface, planet, before = null) {
    const placed = buildings(surface, planet);
    const middle = [0, 1].map((axis) => placed.reduce((sum, one) => sum + one.pos[axis], 0) / placed.length);
    return {planet: planet.id, plate: PLATE, landing: [...LANDING], town: middle, buildings: placed, sites: sites(surface, planet), launches: launches(surface, before), lookouts: lookouts(),
      checkout: !(surface && surface.checkout === false)};
  }

  /**
   * @param {number} x a surface x in metres.
   * @param {number} z a surface z.
   * @returns {boolean} whether the point stands on the plate.
   */
  const onPlate = (x, z) => Math.hypot(x, z) <= PLATE.radius;

  return {PLATE, LANDING, BUILDINGS, STAGES, BUILT, README_STEPS, WINDOWS, SITES, HULLS, HOUSES, modelOf, storeys, buildings, sites, launches, moonTown, lookouts, town, onPlate};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxySurface;
}
