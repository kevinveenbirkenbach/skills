const ArtFilter = (() => {
  "use strict";
  const KEY = "artifacts-filter";
  const TYPES = ["repos", "branches", "worktrees", "flows"];
  const LISTS = ["repos", "branches", "worktrees"];
  const TYPE_WORDS = {repos: "repositories", branches: "branches", worktrees: "worktrees", flows: "flow edges"};
  const DAY = 86400;
  const VALUE_LIMIT = 300;
  const PICK_LIMIT = 200;
  const FLOW_RED = "flow-red";
  const SIZE_GAP = "Size on disk: pkgmgr reports no size per worktree yet";
  const STATES = [["merged", "Merged"], ["ahead", "Ahead of upstream"], ["behind", "Behind upstream"], ["gone", "Upstream gone"], ["dirty", "Dirty"], ["open", "Open work"], ["gate-red", "Gate red"], ["gate-green", "Gate green"], [FLOW_RED, "Flow edge red"]];
  const AGES = [["day", "Today", DAY], ["week", "This week", 7 * DAY], ["month", "This month", 30 * DAY], ["older", "Older", Infinity]];
  const FIXED = {
    fork: [["fork", "Fork"], ["source", "Not a fork"]],
    state: STATES,
    age: AGES.map(([value, label]) => [value, label]),
    size: [["size", "Size on disk"]],
    kind: [["cache", "Cache"], ["image", "Image"], ["volume", "Volume"]],
  };
  const CATEGORIES = [
    {id: "forge", label: "Repository and forge", glyph: "bi-git", types: TYPES, search: true, why: "", keys: [
      ["repo", "Repository", "The repository's name"],
      ["owner", "Owner", "The owner of the origin remote, else of the repository's folder host/owner/name"],
      ["forge", "Forge", "The host of the origin remote, else of the repository's folder host/owner/name"],
      ["fork", "Fork", "A fork has an upstream remote other than its origin (195)"]]},
    {id: "state", label: "State", glyph: "bi-stoplights", types: TYPES, search: false, why: "", keys: [
      ["state", "State", "A branch carries the states of its worktrees, a repository those of its branches and worktrees"]]},
    {id: "agent", label: "Agent and task", glyph: "bi-people", types: LISTS, search: true, why: "a flow edge names no worker, task or session", keys: [
      ["worker", "Worker", "The agents working in a worktree"],
      ["task", "Task", "The open register tasks working in a worktree"],
      ["session", "Session", "The hub's sessions of each worker"]]},
    {id: "age", label: "Age and size", glyph: "bi-clock-history", types: LISTS, search: false, why: "a flow edge carries no activity, size or artefact", keys: [
      ["age", "Last activity", "The newest review, gate or push of the branch; a repository takes its newest branch, a branch without one has no age"],
      ["size", "Size on disk", SIZE_GAP],
      ["kind", "Artefact kind", "The register artefacts of the tasks working in a worktree"]]},
  ];
  const KEYS = CATEGORIES.flatMap((cat) => cat.keys.map(([key]) => key));
  const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const list = (value) => (Array.isArray(value) ? value : []);

  /**
   * @param {object} value a filter as localStorage gave it back, or anything else.
   * @returns {object} the filter: per key of KEYS the picked values, distinct strings of at most VALUE_LIMIT characters,
   * at most PICK_LIMIT of them, a fixed key keeping only its listed values; a key without a pick is left out.
   */
  function clean(value) {
    const out = {};
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      return out;
    }
    for (const key of KEYS) {
      const known = FIXED[key] ? new Set(FIXED[key].map(([one]) => one)) : null;
      const picked = [...new Set(list(value[key]).filter((one) => typeof one === "string" && one && one.length <= VALUE_LIMIT && (!known || known.has(one))))].slice(0, PICK_LIMIT);
      if (picked.length) {
        out[key] = picked;
      }
    }
    return out;
  }

  /**
   * @param {object} filter a filter.
   * @param {string} key one of KEYS.
   * @param {string} value the option.
   * @param {boolean} on true to pick it, false to drop it.
   * @returns {object} a new clean filter; the given one stays untouched.
   */
  function toggled(filter, key, value, on) {
    const own = list((filter || {})[key]).filter((one) => one !== value);
    return clean({...filter, [key]: on ? [...own, value] : own});
  }

  function union(...sets) {
    return Object.fromEntries(KEYS.map((key) => [key, [...new Set(sets.flatMap((set) => list(set[key])))]]));
  }

  function bucket(ts, now) {
    if (!Number.isFinite(ts) || !Number.isFinite(now)) {
      return [];
    }
    const found = AGES.find(([, , limit]) => now - ts <= limit);
    return [found[0]];
  }

  function lastOf(entry) {
    const stamps = list(entry.events).map((event) => event && event.ts).filter(Number.isFinite);
    return stamps.length ? Math.max(...stamps) : null;
  }

  function repoFacts(repo, forks) {
    const origin = RepoLinks.key(RepoLinks.remotesOf(repo).origin);
    const remote = origin.startsWith("/") ? [] : origin.split("/").filter(Boolean);
    const parts = remote.length >= 3 ? remote : String(repo.name || "").split("/").filter(Boolean);
    const known = parts.length >= 3;
    return {repo: [repo.name], owner: known ? [parts[1]] : [], forge: known ? [parts[0]] : [], fork: [forks.has(repo.path) ? "fork" : "source"]};
  }

  function branchFacts(entry, now) {
    const state = [
      entry.state === "merged-clean" || entry.merged_by ? "merged" : "",
      entry.ahead > 0 ? "ahead" : "",
      entry.behind > 0 ? "behind" : "",
      entry.gone ? "gone" : "",
    ].filter(Boolean);
    return {state, age: bucket(lastOf(entry), now)};
  }

  function treeFacts(wt, sessions) {
    const gate = wt.review && wt.review.gate ? wt.review.gate : "";
    const state = [
      wt.state === "changed" ? "dirty" : "",
      list(wt.open_work).length ? "open" : "",
      gate && gate !== "pass" ? "gate-red" : "",
      gate === "pass" ? "gate-green" : "",
    ].filter(Boolean);
    const workers = list(wt.workers).filter((name) => typeof name === "string" && name);
    return {
      state, worker: workers, task: list(wt.tasks).filter((task) => typeof task === "string" && task),
      session: workers.flatMap((name) => list(sessions[name])), kind: list(wt.artefacts).map((found) => found && found.kind).filter((kind) => typeof kind === "string" && kind),
    };
  }

  /**
   * @param {object} data the tree of /api/tree, null while none is read.
   * @param {object} context {now, sessions, flows}: now in epoch seconds; sessions the hub's session keys per agent
   * name; flows, null or left out until /api/flows answered (FlowLayout.context), the flow edges of the Flow type (218)
   * as [{id, repo, red}] with repo the repository path.
   * @returns {object} per type the rows the filter tests, each {id, facts}: id the artifacts model node id, facts per key
   * of KEYS the values the row carries; worktrees lists the worktrees of branches, the Worktrees list's rows, detached the
   * worktrees without a branch.
   */
  function collect(data, context) {
    const repos = data && Array.isArray(data.repos) ? data.repos : [];
    const forks = RepoLinks.forks(repos);
    const sessions = context.sessions || {};
    const out = {repos: [], branches: [], worktrees: [], detached: [], flows: []};
    for (const repo of repos) {
      const base = repoFacts(repo, forks);
      const parts = [];
      let newest = null;
      for (const entry of list(repo.branches)) {
        const own = branchFacts(entry, context.now);
        const last = lastOf(entry);
        newest = last !== null && (newest === null || last > newest) ? last : newest;
        const trees = list(entry.worktrees).map((wt) => ({id: `wt:${wt.path}`, facts: union(base, own, treeFacts(wt, sessions))}));
        out.worktrees.push(...trees);
        const row = {id: `branch:${repo.path}\u0000${entry.name}`, facts: union(base, own, ...trees.map((one) => one.facts))};
        out.branches.push(row);
        parts.push(row.facts);
      }
      const loose = list(repo.detached).map((wt) => ({id: `wt:${wt.path}`, facts: union(base, treeFacts(wt, sessions))}));
      out.detached.push(...loose);
      out.repos.push({id: `repo:${repo.path}`, facts: {...union(base, ...parts, ...loose.map((one) => one.facts)), age: bucket(newest, context.now)}});
    }
    const byPath = new Map(repos.map((repo) => [repo.path, repo]));
    for (const flow of list(context.flows)) {
      const repo = byPath.get(flow.repo);
      out.flows.push({id: String(flow.id), facts: union(repo ? repoFacts(repo, forks) : {}, {state: flow.red ? [FLOW_RED] : []})});
    }
    return out;
  }

  /**
   * @param {object} data the tree of /api/tree.
   * @param {string} type one of TYPES.
   * @param {object} context as collect() takes it.
   * @returns {Array<{id: string, facts: object}>} the rows of that type.
   */
  const rows = (data, type, context = {}) => collect(data, context)[type] || [];

  function offOption(key, value, type, context) {
    if (key === "size") {
      return SIZE_GAP;
    }
    if (key === "state" && value === FLOW_RED && type !== "flows") {
      return context.flows ? "Flow edge red: applies to the Flow type only" : "Flow edge red: applies to flow edges; none are read yet from /api/flows";
    }
    if (key === "state" && value !== FLOW_RED && type === "flows") {
      return `${STATES.find(([one]) => one === value)[1]}: applies to repositories, branches and worktrees, not to flow edges`;
    }
    return "";
  }

  const applying = (type) => CATEGORIES.filter((cat) => cat.types.includes(type));
  const pickedFor = (filter, key, type, context) => list(filter[key]).filter((value) => !offOption(key, value, type, context));

  /**
   * @param {object} row a row of rows(), {id, facts}.
   * @param {object} filter a clean filter.
   * @param {string} type the row's type.
   * @param {object} context as collect() takes it.
   * @returns {boolean} whether the row carries, for every key whose category applies to the type, one of the key's
   * picked values that apply there; picks of another category or of an option off for the type do not narrow it.
   */
  function matches(row, filter, type, context = {}) {
    return applying(type).every((cat) => cat.keys.every(([key]) => {
      const picked = pickedFor(filter, key, type, context);
      return !picked.length || picked.some((value) => list(row.facts[key]).includes(value));
    }));
  }

  /**
   * @param {object} filter a filter.
   * @param {string} type the active type.
   * @param {object} context as collect() takes it.
   * @returns {number} how many picked options narrow that type: the count of the funnel badge.
   */
  function active(filter, type, context = {}) {
    const picked = clean(filter);
    return applying(type).reduce((sum, cat) => sum + cat.keys.reduce((inner, [key]) => inner + pickedFor(picked, key, type, context).length, 0), 0);
  }

  function labelOf(key, value, owners) {
    return key === "session" && owners.has(value) ? `${owners.get(value)} · ${value.slice(0, 8)}` : value;
  }

  /**
   * @param {object} data the tree of /api/tree.
   * @param {string} type the active type, one of TYPES.
   * @param {object} filter a filter.
   * @param {object} context as collect() takes it.
   * @returns {Array<object>} the four categories in CATEGORIES order, each {id, label, glyph, search, off, count, groups}:
   * off why the category does not apply to the type, "" when it does; count its picks that narrow the type; groups one
   * per key, {key, label, hint, options}, each option {value, label, on, off, count}: off why it cannot narrow the type
   * (a missing field, another type), count how many rows of the type carry it, null while off.
   */
  function categories(data, type, filter, context = {}) {
    const found = rows(data, type, context);
    const picked = clean(filter);
    const owners = new Map(Object.entries(context.sessions || {}).flatMap(([name, keys]) => list(keys).map((one) => [one, name])));
    return CATEGORIES.map((cat) => {
      const off = cat.types.includes(type) ? "" : `${cat.label} does not apply to ${TYPE_WORDS[type]}: ${cat.why}`;
      const groups = cat.keys.map(([key, label, hint]) => {
        const chosen = list(picked[key]);
        const listed = FIXED[key] || [...new Set([...found.flatMap((row) => row.facts[key]), ...chosen])].map((value) => [value, labelOf(key, value, owners)]).sort((a, b) => compare(a[1], b[1]));
        const options = listed.map(([value, words]) => {
          const why = off || offOption(key, value, type, context);
          return {value, label: words, on: chosen.includes(value), off: why, count: why ? null : found.filter((row) => row.facts[key].includes(value)).length};
        });
        return {key, label, hint, options};
      });
      return {id: cat.id, label: cat.label, glyph: cat.glyph, search: cat.search, off, count: off ? 0 : groups.reduce((sum, group) => sum + group.options.filter((option) => option.on && !option.off).length, 0), groups};
    });
  }

  /**
   * @param {object} data the tree of /api/tree.
   * @param {object} filter a filter.
   * @param {object} context as collect() takes it.
   * @returns {Set<string>} the ids of every repository, branch, worktree (detached ones too) and flow edge the filter
   * keeps, each tested as its own type.
   */
  function passing(data, filter, context = {}) {
    const all = collect(data, context);
    const picked = clean(filter);
    const typed = [["repos", all.repos], ["branches", all.branches], ["worktrees", [...all.worktrees, ...all.detached]], ["flows", all.flows]];
    return new Set(typed.flatMap(([type, found]) => found.filter((row) => matches(row, picked, type, context)).map((row) => row.id)));
  }

  return {KEY, TYPES, CATEGORIES, KEYS, SIZE_GAP, clean, toggled, rows, matches, active, categories, passing};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ArtFilter;
}
