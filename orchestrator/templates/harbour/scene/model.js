const HarbourModel = (() => {
  "use strict";
  const STATIONS = [
    ["lighthouse", "Lighthouse: radio"],
    ["harbour-office", "Harbour master's office: the operator"],
    ["design-office", "Design office: requirements"],
    ["forge", "Forge: CPU"],
    ["warehouse", "Warehouse: RAM"],
    ["inspection-shed", "Inspection shed: tests and gates"],
    ["customs-gate", "Customs: MEDUSA and security"],
    ["signal-mast", "Signal mast: memory stage"],
    ["goods-entrance", "Goods entrance: issues and requests"],
    ["noticeboard", "Noticeboard: work orders"],
    ["break-room", "Break room: idle agents"],
    ["bunkhouse", "Bunkhouse: night shift"],
  ];
  const GUEST_PIER = ["guest-pier", "Guest pier: external principals"];
  const AGENT_KINDS = ["session", "chair"];
  const EXTERNAL = "external";
  const NIGHT_MODES = ["drain", "suspend"];
  const NIGHT = ["sleeping", "suspending"];
  const SHIFTS = {working: "working", unreachable: "unreachable", alive: "idle"};
  const PLACES = {working: "bench", unreachable: "bench", idle: "break", drained: "night", suspended: "night"};
  const STOP = ["stop", "critical"];
  const OPERATOR_KIND = "operator";
  const SUBAGENT_KIND = "subagent";
  const PERSON_KIND = "person";
  const FIGURES = {agent: "agent", human: "human"};
  const STAGES = ["ok", "warn", "stop", "critical"];
  const CI_STATES = {green: "green", red: "red", pending: "pending"};
  const NOT_ORDERS = ["command", "queue"];
  const HOTFIX = "hotfix";
  const CUTTERS = 6;
  const LINE = 120;
  const MAYDAY = "mayday";
  const RUNNING = "running";
  const FAILED = ["failed", "refused"];
  const CALL = "call";
  const CALL_S = 300;
  const ACTIVE = ["working", "idle"];
  const ISLANDS = 3;
  const ANSI = /\x1b\[[0-9;?]*[ -/]*[@-~]/g;
  const CONTROL = /[\u0000-\u001f\u007f-\u009f]/g;

  const text = (value) => (typeof value === "string" ? value : "");
  const byId = (a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  const byTask = (a, b) => (text(a.task) < text(b.task) ? -1 : text(a.task) > text(b.task) ? 1 : 0);
  const count = (value) => (Number.isInteger(value) && value >= 0 ? value : null);
  const clip = (value) => text(value).replace(ANSI, "").replace(CONTROL, " ").replace(/\s+/g, " ").trim().slice(0, LINE);

  /**
   * @param {string|undefined} presence a state.presence value: working, alive, sleeping, suspending, unreachable or dead.
   * @param {string|undefined} part the night part of the session: its own state.night_parts entry, else state.night.
   * @returns {string|null} the agent's shift: working, unreachable, idle, drained or suspended; idle without a presence;
   * null for a dead session, which leaves the yard.
   */
  function shift(presence, part) {
    if (NIGHT.includes(presence)) {
      return part === "suspend" ? "suspended" : "drained";
    }
    if (presence === "dead") {
      return null;
    }
    return SHIFTS[presence] || "idle";
  }

  /**
   * @param {string} value a shift().
   * @returns {string} where a worker of that shift stands: bench, break or night.
   */
  const placeOf = (value) => PLACES[value];

  /**
   * @param {Object} state the hub state.
   * @returns {Object[]} every principal node once: state.graph.everyone (or nodes) and state.humans.people.
   */
  function principals(state) {
    const graph = state.graph || {};
    const listed = [...(graph.everyone || graph.nodes || []), ...((state.humans && state.humans.people) || [])];
    const seen = new Map();
    listed.forEach((node) => {
      if (node && typeof node.id === "string" && !seen.has(node.id)) {
        seen.set(node.id, node);
      }
    });
    return [...seen.values()];
  }

  const namesOf = (node) => new Set([text(node.label), ...(Array.isArray(node.names) ? node.names : [])].filter(Boolean));

  /**
   * @param {Object} node an agent node.
   * @param {Object[]} tasks state.tasks.
   * @returns {string} the repository of the first open task, by task id, the agent works on; "" without one.
   */
  function repoOf(node, tasks) {
    const names = namesOf(node);
    const found = tasks.filter((row) => row && !row.ended && names.has(text(row.worker)) && text(row.repo)).sort((a, b) => (text(a.task) < text(b.task) ? -1 : 1));
    return found.length ? found[0].repo : "";
  }

  /**
   * @param {Object} state the hub state.
   * @param {string[]} extra the repositories the Harbour view names (the pkgmgr tree).
   * @returns {string[]} every repository once, sorted: the tree's and those an open task names.
   */
  function repositories(state, extra) {
    const named = (state.tasks || []).filter((row) => row && !row.ended).map((row) => text(row.repo));
    return [...new Set([...(extra || []), ...named].filter(Boolean))].sort();
  }

  /**
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {Object} {running, waiting, holds}: running [{id, job}] in grant order; waiting [{id, slot, job, held}] in
   * QueueTab.cards() order, slot 0 next to run; holds [{id, job, slot}] one per barrier pin, the boom right behind its
   * job's slot; held marks a waiting job QueueTab.held() holds (a drain, the live guard, the temperature cap, a barrier),
   * the rule Row and Clock use, and every one behind a boom.
   */
  function queue(jobs) {
    const rows = new Map((jobs || []).map((job) => [job.id, job]));
    const cards = QueueTab.cards(jobs || []);
    const running = cards.filter((card) => card.status === "active").map((card) => ({id: `job:${card.id}`, job: rows.get(card.id)}));
    const ordered = cards.filter((card) => card.status === "waiting").map((card) => rows.get(card.id));
    const holds = [];
    const waiting = ordered.map((job, slot) => {
      const entry = {id: `job:${job.id}`, slot, job, held: QueueTab.held(job) || holds.length > 0};
      if (job.barrier === true) {
        holds.push({id: `hold:${job.id}`, job, slot});
      }
      return entry;
    });
    return {running, waiting, holds};
  }

  /**
   * @param {Object|undefined} cpu the /api/harbour cpu {cpu, upper}: the CPU percent and the upper edge of its band.
   * @returns {Object} {heat, upper}: heat above while the percent lies above the edge, within while it does not,
   * unbanded while the edge is unknown, null while the percent is unknown; upper the edge in whole percent, null while
   * unknown; the percent itself is not kept.
   */
  function forgeOf(cpu) {
    const load = cpu && Number.isFinite(cpu.cpu) ? cpu.cpu : null;
    const upper = cpu && Number.isFinite(cpu.upper) ? cpu.upper : null;
    return {heat: load === null ? null : upper === null ? "unbanded" : load > upper ? "above" : "within", upper: upper === null ? null : Math.round(upper)};
  }

  /**
   * @param {Object} node an agent node.
   * @param {Object[]} tasks state.tasks.
   * @returns {Object|null} {task, title, met, total} of the first open work order, by task id, the agent works on, an
   * operator row or a queue row none; met and total its key results, both null unless whole counts with met at most
   * total.
   */
  function orderOf(node, tasks) {
    const names = namesOf(node);
    const row = tasks.filter((one) => one && !one.ended && !NOT_ORDERS.includes(one.kind) && names.has(text(one.worker)) && text(one.task)).sort(byTask)[0];
    if (!row) {
      return null;
    }
    const [met, total] = [count(row.met), count(row.total)];
    const known = met !== null && total !== null && met <= total;
    return {task: row.task, title: clip(row.title) || row.task, met: known ? met : null, total: known ? total : null, workdir: text(row.workdir)};
  }

  /**
   * @param {string} key a session id.
   * @param {Object} state the hub state.
   * @param {Object} facts {waiting, row}: whether a waiting queue job of the session stands in the crane queue, and its
   * rowOf().
   * @returns {string|null} what the agent does besides its shift: phone while a call to it of the last CALL_S seconds
   * before state.now stays unread (its readers known and without it), carry while its job waits in the crane queue,
   * read while its operator row runs; null otherwise.
   */
  function activityOf(key, state, facts) {
    const now = Number.isFinite(state.now) ? state.now : null;
    const rows = Array.isArray(state.radio) ? state.radio : [];
    const ringing = now !== null && rows.some((row) => row && row.class === CALL && Number.isFinite(row.ts) && row.ts <= now && row.ts > now - CALL_S
      && Array.isArray(row.targets) && row.targets.includes(key) && Array.isArray(row.readers) && !row.readers.some((reader) => reader && reader.session === key));
    if (ringing) {
      return "phone";
    }
    if (facts.waiting) {
      return "carry";
    }
    return facts.row && !facts.row.failed ? "read" : null;
  }

  /**
   * @param {Object|null} order orderOf().
   * @param {Object[]} reviews state.reviews, the pending commit reviews, each with worktree and files {path: {old,
   * new}}.
   * @returns {Object|null} {id, boards} of the first pending review, by id, whose worktree is the order's workdir:
   * boards [{path, added, removed}] per file of its whole files, sorted by path, added the lines of new that old lacks,
   * removed those of old that new lacks; null without one or while it carries no files.
   */
  function workpieceOf(order, reviews) {
    const review = order && order.workdir ? reviews.filter((one) => one && text(one.worktree) === order.workdir && one.files && typeof one.files === "object").sort(byId)[0] : null;
    if (!review) {
      return null;
    }
    const lines = (value) => (typeof value === "string" ? value.split("\n") : []);
    const missing = (from, to) => {
      const kept = new Set(lines(to));
      return lines(from).filter((line) => !kept.has(line)).length;
    };
    const boards = Object.entries(review.files).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([path, sides]) => ({path, added: missing(sides && sides.new, sides && sides.old), removed: missing(sides && sides.old, sides && sides.new)}));
    return {id: text(review.id), boards};
  }

  /**
   * @param {Object|null} releases the /api/harbour releases by repository.
   * @param {string[]} repos the repositories with a pier.
   * @returns {Object} {islands, barges}: islands [{id, repo, ts, ok}] the ISLANDS repositories deployed last, newest
   * first, ts and ok of their last deploy run; barges [{id, repo, count}] per pier whose open Dependabot pull requests
   * are known and above 0.
   */
  function bayOf(releases, repos) {
    const entries = releases && typeof releases === "object" ? Object.entries(releases).filter(([, entry]) => entry && typeof entry === "object") : [];
    const last = entries.map(([repo, entry]) => [repo, Array.isArray(entry.deploys) ? entry.deploys.filter((run) => Array.isArray(run) && Number.isFinite(run[0])).at(-1) : null])
      .filter(([, run]) => run).sort(([a, x], [b, y]) => y[0] - x[0] || (a < b ? -1 : 1)).slice(0, ISLANDS);
    return {
      islands: last.map(([repo, run]) => ({id: `island:${repo}`, repo, ts: run[0], ok: run[1] === true})),
      barges: entries.filter(([repo, entry]) => repos.includes(repo) && Number.isInteger(entry.dependabot) && entry.dependabot > 0)
        .map(([repo, entry]) => ({id: `barge:${repo}`, repo, count: entry.dependabot})).sort(byId),
    };
  }

  /**
   * @param {string} key a session id.
   * @param {Object[]} jobs state.jobs, the hub's runner jobs.
   * @returns {Object|null} {id, task, failed, line} of the session's newest runner job while it runs or once it failed
   * or was refused; line the last line of its output without escape and control characters, at most LINE long; null
   * without one, or for one queued or done.
   */
  function rowOf(key, jobs) {
    const job = jobs.filter((one) => one && one.session === key && Number.isFinite(one.created_ts)).sort((a, b) => b.created_ts - a.created_ts || byId(a, b))[0];
    if (!job || !(job.status === RUNNING || FAILED.includes(job.status))) {
      return null;
    }
    const lines = text(job.output).split(/\r\n|\r|\n/).map(clip).filter(Boolean);
    return {id: text(job.id), task: text(job.task), failed: job.status !== RUNNING, line: lines.length ? lines[lines.length - 1] : ""};
  }

  /**
   * @param {Object} state the hub state.
   * @returns {Set} the sessions whose mayday is under way: a radio mayday they sent at or after state.alarm_since.
   */
  function maydays(state) {
    const since = state.alarm_since;
    const rows = Number.isFinite(since) && Array.isArray(state.radio) ? state.radio : [];
    return new Set(rows.filter((row) => row && row.class === MAYDAY && Number.isFinite(row.ts) && row.ts >= since).map((row) => row.source));
  }

  /**
   * @param {Object[]} tasks state.tasks.
   * @returns {Object[]} {id, task, repo, title} of the open hotfix tasks, by task id, at most CUTTERS.
   */
  const hotfixes = (tasks) => tasks.filter((row) => row && !row.ended && row.kind === HOTFIX && text(row.task)).sort(byTask).slice(0, CUTTERS)
    .map((row) => ({id: `cutter:${row.task}`, task: row.task, repo: text(row.repo), title: clip(row.title) || row.task}));

  /**
   * @param {Object|null} releases the /api/harbour releases by repository, null while unknown.
   * @param {string} repo a repository.
   * @returns {string|null} its default branch's CI state, one of CI_STATES; null while unknown.
   */
  function ciOf(releases, repo) {
    const entry = releases && typeof releases === "object" && Object.hasOwn(releases, repo) ? releases[repo] : null;
    const state = entry && entry.ci ? entry.ci.state : null;
    return Object.values(CI_STATES).includes(state) ? state : null;
  }

  /**
   * @param {Object[]} [runs] the review runs of the Harbour view.
   * @returns {Map} session id to the words its figure shows while a review run of it waits, for the run next in line.
   */
  function waits(runs) {
    const waiting = (runs || []).filter((run) => run.state === "waiting" && run.session).sort((a, b) => b.place - a.place);
    return new Map(waiting.map((run) => [run.session, `waits on review #${run.place}`]));
  }

  /**
   * @param {Object} input {state, harbour}: state the hub state; harbour the /api/harbour answer {repos, memory,
   * building, piers, releases, cpu, review_runs} or null.
   * @returns {Object} the yard as entities without coordinates: {stations, guestPier, repos, building, workers,
   * apprentices, operator, guests, people, queue, memory, match, forge, ci, hotfixes, alerts, commits, islands, barges};
   * building the repositories an open operator row creates and repos lacks yet, sorted; workers [{id, key, label, shift,
   * place, repo, figure, mayday, order, row, activity, workpiece, note}], repo "" for a worker no open task places, mayday
   * whether its mayday is under way (maydays()), order orderOf(), row rowOf(), activity activityOf() for a working or
   * idle one, else null, workpiece workpieceOf(), note its text of waits(), "" without one; islands and barges of bayOf(); apprentices [{id, key, label, parent, figure}] of a drawn worker; guests
   * [{id, key, label, figure}] for every external principal; people [{id, key, label, figure}] for every internal
   * person; operator {id, key, label, figure}; figure a value of FIGURES, agent for workers, apprentices and external
   * sessions, chairs and subagents, human for the operator, people and every other external principal; memory {stage, stop, crates}, crates the place of the
   * stage in STAGES counted from 1, 0 while unknown; forge forgeOf(); ci ciOf() by repository; hotfixes hotfixes();
   * alerts the open credential leaks, null while unknown; commits the pending commit reviews. The forge and the
   * warehouse label end with their reading, unknown while unread.
   */
  function build(input) {
    const state = input.state || {};
    const harbour = input.harbour || {};
    const tasks = state.tasks || [];
    const presence = state.presence || {};
    const parts = state.night_parts || {};
    const night = NIGHT_MODES.includes(state.night) ? state.night : "day";
    const nodes = principals(state);
    const external = (node) => node.scope === EXTERNAL;
    const alarms = maydays(state);
    const jobs = Array.isArray(state.jobs) ? state.jobs : [];
    const lined = queue(state.queue_jobs);
    const reviewing = waits(harbour.review_runs);
    const carrying = new Set(lined.waiting.map(({job}) => job && job.session).filter(Boolean));
    const reviews = Array.isArray(state.reviews) ? state.reviews : [];
    const workers = nodes.filter((node) => AGENT_KINDS.includes(node.kind) && !external(node)).map((node) => {
      const value = shift(presence[node.id], parts[node.id] || night);
      const [order, row] = [orderOf(node, tasks), rowOf(node.id, jobs)];
      return value && {id: `agent:${node.id}`, key: node.id, label: text(node.label) || node.id, shift: value, place: placeOf(value), repo: repoOf(node, tasks), figure: FIGURES.agent,
        mayday: alarms.has(node.id), order, row, activity: ACTIVE.includes(value) ? activityOf(node.id, state, {waiting: carrying.has(node.id), row}) : null,
        workpiece: workpieceOf(order, reviews), note: reviewing.get(node.id) || ""};
    }).filter(Boolean).sort(byId);
    const drawn = new Set(workers.map((worker) => worker.key));
    const apprentices = nodes.filter((node) => node.kind === SUBAGENT_KIND && drawn.has(node.parent))
      .map((node) => ({id: `subagent:${node.id}`, key: node.id, label: text(node.label) || node.id, parent: `agent:${node.parent}`, figure: FIGURES.agent})).sort(byId);
    const guests = nodes.filter((node) => external(node) && node.kind !== OPERATOR_KIND)
      .map((node) => ({id: `guest:${node.id}`, key: node.id, label: text(node.label) || node.id, figure: [...AGENT_KINDS, SUBAGENT_KIND].includes(node.kind) ? FIGURES.agent : FIGURES.human}))
      .sort(byId);
    const people = nodes.filter((node) => node.kind === PERSON_KIND && !external(node))
      .map((node) => ({id: `person:${node.id}`, key: node.id, label: text(node.label) || node.id, figure: FIGURES.human})).sort(byId);
    const chair = nodes.find((node) => node.kind === OPERATOR_KIND);
    const stage = text(harbour.memory) || null;
    const forge = forgeOf(harbour.cpu);
    const band = forge.upper === null ? "band unknown" : `${forge.heat} its band of ${forge.upper} %`;
    const readings = {forge: forge.heat === null ? "unknown" : `CPU ${band}`, warehouse: STAGES.includes(stage) ? `memory stage ${stage}` : "unknown"};
    const station = ([name, label]) => ({id: `station:${name}`, sprite: name, label: Object.hasOwn(readings, name) ? `${label} · ${readings[name]}` : label});
    const repos = repositories(state, harbour.repos);
    return {
      stations: STATIONS.map(station),
      guestPier: station(GUEST_PIER),
      repos,
      building: [...new Set(Array.isArray(harbour.building) ? harbour.building : [])].filter((repo) => typeof repo === "string" && repo && !repos.includes(repo)).sort(),
      workers,
      apprentices,
      operator: chair ? {id: `operator:${chair.id}`, key: chair.id, label: text(chair.label) || chair.id, figure: FIGURES.human} : null,
      guests,
      people,
      queue: lined,
      memory: {stage, stop: STOP.includes(stage), crates: STAGES.indexOf(stage) + 1},
      match: Math.max(0, Number((state.badges || {}).tasks) || 0),
      forge,
      ci: Object.fromEntries(repos.map((repo) => [repo, ciOf(harbour.releases, repo)])),
      hotfixes: hotfixes(tasks),
      alerts: count((state.leaks || {}).open),
      commits: reviews.length,
      ...bayOf(harbour.releases, repos),
    };
  }

  return {PLACES, FIGURES, CI_STATES, build};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourModel;
}
