const GitHubInbox = (() => {
  "use strict";
  const sourceOf = (row) => (typeof Kanban === "object" ? Kanban : require("./kanban.js")).sourceOf(row);
  const ambience = () => (typeof Ambience === "object" ? Ambience : require("./ambience.js"));
  const COLOR = /^[0-9a-f]{6}$/;
  const INKS = {dark: [31, 35, 40], light: [255, 255, 255]};
  const SOURCES = [["agents", "Agents"], ["prs", "GitHub PRs"], ["issues", "GitHub issues"]];
  const KINDS = {pr: ["PR", "violet"], issue: ["Issue", "teal"]};
  const WAITS = {review_requested: "review requested", assigned: "assigned", mentioned: "mentioned", new_review: "new review", red_checks: "red checks"};
  const CHECKS = {SUCCESS: ["checks green", "ok"], FAILURE: ["checks red", "bad"], ERROR: ["checks red", "bad"], PENDING: ["checks running", "info"]};
  const FROM = {
    agents: (row) => sourceOf(row) === "agent",
    github: (row) => sourceOf(row) === "github",
    prs: (row) => sourceOf(row) === "github" && row.kind === "pr",
    issues: (row) => sourceOf(row) === "github" && row.kind === "issue",
    openproject: (row) => sourceOf(row) === "openproject",
    gantt: (row) => sourceOf(row) === "gantt",
    artifacts: (row) => sourceOf(row) === "artifact",
  };
  const POINT = 5;
  const STATES = ["OPEN", "MERGED", "CLOSED"];
  const UNITS = [[86400, "d"], [3600, "h"], [60, "min"]];
  const hidden = {owners: new Set(), repos: new Set()};

  /**
   * @param {*} text an ISO time GitHub gave.
   * @returns {number|null} its epoch seconds; null for anything else.
   */
  function epochOf(text) {
    const ms = typeof text === "string" ? Date.parse(text) : NaN;
    return Number.isFinite(ms) ? ms / 1000 : null;
  }

  /**
   * @param {Object} item a served PR or issue.
   * @returns {string} its MIG page for Infinito detail: the image pins of a PR's head branch, of the default branch for
   * an issue; "" without a MIG base, which the hub serves only for infinito-nexus/core and its forks.
   */
  function migLink(item) {
    if (typeof item.mig !== "string" || !item.mig) {
      return "";
    }
    return item.kind === "pr" && item.head ? `${item.mig}/updates?ref=${encodeURIComponent(item.head)}` : `${item.mig}/updates`;
  }

  /**
   * @param {Object} item a served PR or issue of /api/github.
   * @returns {Object} it as a Tasks row TaskQuery reads: task repo#number, the author as worker, owner the repo's owner, the head branch,
   * status open; source github, url, mig, waits, sources, labels, label_colors (name to six hex digits), open_threads (the
   * PR's unresolved review threads, 0 for an issue), draft, checks, review, the changed files {path, status,
   * additions, deletions}, changed how many files the PR changes on GitHub, sha the 40-hex head commit a signed review or merge binds ("" for none) and the created,
   * updated and pushed (head commit) epochs; state OPEN, MERGED or CLOSED (OPEN where the sample names none, as it
   * samples open items only), closes the issues a PR closes and prs the open PRs linked to an issue, each as
   * {repo, number, task, url}.
   */
  function rowOf(item) {
    return {
      task: `${item.repo}#${item.number}`, source: "github", kind: item.kind, title: item.title || "", worker: item.author || "-", repo: item.repo, owner: repoOwner(item.repo),
      branch: item.head || "", base: item.base || "", workdir: "-", worktree: "", worktree_branch: "", objective: "-", status: "open", ended: false,
      open_work: [], roles: {}, queue: null, number: item.number, url: item.url, mig: migLink(item), waits: Array.isArray(item.waits) ? item.waits : [],
      sources: Array.isArray(item.sources) ? item.sources : [], labels: Array.isArray(item.labels) ? item.labels : [], draft: item.draft === true,
      label_colors: item.label_colors && typeof item.label_colors === "object" ? item.label_colors : {}, open_threads: Number.isInteger(item.open_threads) && item.open_threads > 0 ? item.open_threads : 0,
      checks: item.checks || "", review: item.review_decision || "", files: Array.isArray(item.paths) ? item.paths : [], changed: Number.isInteger(item.files) ? item.files : Infinity, sha: /^[0-9a-f]{40}$/.test(item.sha || "") ? item.sha : "",
      created: epochOf(item.created), updated: epochOf(item.updated), pushed: epochOf(item.pushed),
      state: STATES.includes(String(item.state || "").toUpperCase()) ? String(item.state).toUpperCase() : "OPEN", closes: linksOf(item.closes), prs: linksOf(item.prs),
    };
  }

  /**
   * @param {string} color a label colour of six lower-case hex digits.
   * @returns {string} the ink of INKS that contrasts more with it: dark or light.
   */
  function inkOf(color) {
    const rgb = ambience().hex(`#${color}`);
    return ambience().contrast(rgb, INKS.dark) >= ambience().contrast(rgb, INKS.light) ? "dark" : "light";
  }

  /**
   * @param {string[]} labels an item's label names.
   * @param {*} blocking the blocking labels of the hub settings, any shape.
   * @returns {string[]} the labels whose trimmed name equals a blocking one regardless of case, in the item's order.
   */
  function blockingOf(labels, blocking) {
    const wanted = new Set((Array.isArray(blocking) ? blocking : []).filter((name) => typeof name === "string").map((name) => name.trim().toLowerCase()));
    return labels.filter((label) => wanted.has(String(label).trim().toLowerCase()));
  }

  /**
   * @param {Object} row a rowOf() row or a GitHub Match card with labels and label_colors.
   * @param {*} blocking as for blockingOf().
   * @returns {Object[]} one chip per label in GitHub's order: {name, color, ink, blocking}; color the six hex digits or
   * "" when the sample holds none, ink inkOf() it ("" without a colour), blocking whether blockingOf() holds it.
   */
  function labelChips(row, blocking) {
    const colors = row.label_colors || {};
    const blocked = new Set(blockingOf(row.labels || [], blocking));
    return (row.labels || []).map((name) => {
      const color = COLOR.test(colors[name] || "") ? colors[name] : "";
      return {name, color, ink: color ? inkOf(color) : "", blocking: blocked.has(name)};
    });
  }

  /**
   * @param {*} count a PR's open_threads.
   * @returns {string} "1 open thread" or "N open threads"; "" for none, so the chip is absent.
   */
  const threadsWords = (count) => (Number.isInteger(count) && count > 0 ? `${count} open ${count === 1 ? "thread" : "threads"}` : "");

  /**
   * @param {*} list a served closes or prs list.
   * @returns {Object[]} its well-formed references as {repo, number, task: repo#number, url}.
   */
  function linksOf(list) {
    return (Array.isArray(list) ? list : []).filter((ref) => ref && typeof ref.repo === "string" && Number.isInteger(ref.number))
      .map((ref) => ({repo: ref.repo, number: ref.number, task: `${ref.repo}#${ref.number}`, url: typeof ref.url === "string" ? ref.url : ""}));
  }

  /**
   * @param {*} repo an owner/name.
   * @returns {string} its owner lower-cased, "" for anything else.
   */
  function repoOwner(repo) {
    return typeof repo === "string" ? repo.split("/")[0].toLowerCase() : "";
  }

  /**
   * @param {*} repo an owner/name.
   * @returns {boolean} whether neither its owner nor the repository is hidden through hide().
   */
  function shownRepo(repo) {
    return !hidden.owners.has(repoOwner(repo)) && !hidden.repos.has(String(repo || "").toLowerCase());
  }

  /**
   * Hides the items, cards and Stream events of owners and repositories in every view that reads rowsOf(), stats() or
   * shownRepo(); the funnel menu (requirement 142) calls it with its stored Show section, the hub stores nothing here.
   * @param {Object} picked {owners, repos}: the owners and the owner/name repositories to hide, each list replacing the
   * last; a missing list shows all of its kind again.
   */
  function hide(picked) {
    const lowered = (list) => new Set((Array.isArray(list) ? list : []).filter((value) => typeof value === "string" && value).map((value) => value.toLowerCase()));
    hidden.owners = lowered(picked && picked.owners);
    hidden.repos = lowered(picked && picked.repos);
  }

  /**
   * @returns {Object} {owners, repos}: what hide() hides now, sorted.
   */
  const hiddenNow = () => ({owners: [...hidden.owners].sort(), repos: [...hidden.repos].sort()});

  /**
   * @param {Object|null} view the /api/github answer.
   * @returns {Object[]} the funnel's owner list: {owner, count, hidden, repos: [{repo, count, hidden}]} per owner of its
   * PRs and issues, hidden ones included, the owners and repositories by name.
   */
  function ownersOf(view) {
    const counts = new Map();
    for (const item of view ? [...(Array.isArray(view.prs) ? view.prs : []), ...(Array.isArray(view.issues) ? view.issues : [])] : []) {
      if (item && typeof item.repo === "string" && item.repo.includes("/")) {
        const owner = repoOwner(item.repo);
        const repos = counts.get(owner) || new Map();
        repos.set(item.repo, (repos.get(item.repo) || 0) + 1);
        counts.set(owner, repos);
      }
    }
    return [...counts.keys()].sort().map((owner) => {
      const repos = [...counts.get(owner).entries()].sort(([a], [b]) => a.localeCompare(b)).map(([repo, count]) => ({repo, count, hidden: !shownRepo(repo)}));
      return {owner, count: repos.reduce((sum, repo) => sum + repo.count, 0), hidden: hidden.owners.has(owner), repos};
    });
  }

  /**
   * @param {Object|null} view the /api/github answer; null before the first.
   * @returns {Object[]} rowOf() of its PRs, then its issues, in the order served, without the ones hide() hides.
   */
  function rowsOf(view) {
    if (!view) {
      return [];
    }
    return [...(Array.isArray(view.prs) ? view.prs : []), ...(Array.isArray(view.issues) ? view.issues : [])].filter((item) => item && typeof item.url === "string" && shownRepo(item.repo)).map(rowOf);
  }

  /**
   * @param {string} value a from: value, lower-cased.
   * @param {Object} row a Tasks row or a rowOf() row.
   * @returns {boolean|null} whether the row comes from that source; null for a value FROM does not know.
   */
  function fromHolds(value, row) {
    return Object.hasOwn(FROM, value) ? FROM[value](row) : null;
  }

  /**
   * @param {number|null} seconds an age.
   * @returns {string} it in the largest whole unit of days, hours and minutes, "0 min" below one; "–" for null.
   */
  function ageText(seconds) {
    if (seconds === null || !Number.isFinite(seconds)) {
      return "–";
    }
    const [size, unit] = UNITS.find(([span]) => seconds >= span) || UNITS[UNITS.length - 1];
    return `${Math.floor(Math.max(0, seconds) / size)} ${unit}`;
  }

  /**
   * @param {Object|null} view the /api/github answer.
   * @param {number} now epoch seconds.
   * @returns {Object} {prs, issues, waiting, oldest, sampled, checked, error, skipped}: the open counts, how many wait on
   * the operator, the age in seconds of the oldest open item (null without one), all of the rows rowsOf() shows, and the
   * sample times (null before the first).
   */
  function stats(view, now) {
    const rows = rowsOf(view);
    const created = rows.map((row) => row.created).filter((t) => t !== null);
    return {
      prs: rows.filter((row) => row.kind === "pr").length, issues: rows.filter((row) => row.kind === "issue").length,
      waiting: rows.filter((row) => row.waits.length > 0).length, oldest: created.length ? Math.max(0, now - Math.min(...created)) : null,
      sampled: view && Number.isFinite(view.t) ? view.t : null, checked: view && Number.isFinite(view.checked) ? view.checked : null,
      error: view && view.error ? String(view.error) : "", skipped: view && view.skipped ? String(view.skipped) : "",
    };
  }

  /**
   * @param {*} points the history the hub serves: [t, prs, issues, waiting, oldest created epoch or 0], any shape.
   * @param {Object} span {from, to} in epoch seconds.
   * @returns {Object} {prs, issues, waiting, age}: one [t, value] list per series of the well-formed points inside the
   * span, in time order; age in days of the oldest open item, left out where none was open.
   */
  function series(points, span) {
    const kept = (Array.isArray(points) ? points : []).filter((point) => Array.isArray(point) && point.length === POINT && point.every(Number.isFinite) && point[0] >= span.from && point[0] <= span.to)
      .sort((a, b) => a[0] - b[0]);
    return {
      prs: kept.map((point) => [point[0], point[1]]),
      issues: kept.map((point) => [point[0], point[2]]),
      waiting: kept.map((point) => [point[0], point[3]]),
      age: kept.filter((point) => point[4] > 0).map((point) => [point[0], Math.max(0, point[0] - point[4]) / 86400]),
    };
  }

  return {SOURCES, KINDS, WAITS, CHECKS, FROM, epochOf, migLink, inkOf, blockingOf, labelChips, threadsWords, rowOf, rowsOf, repoOwner, shownRepo, hide, hiddenNow, ownersOf, fromHolds, ageText, stats, series};
})();
if (typeof module === "object" && module.exports) {
  module.exports = GitHubInbox;
}
