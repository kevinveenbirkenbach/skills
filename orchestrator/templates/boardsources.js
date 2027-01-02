const BoardSources = (() => {
  "use strict";
  const {FLOW, flowColumn, sourceOf} = typeof Kanban === "object" ? Kanban : require("./kanban.js");
  const FLOW_IDS = FLOW.map(([id]) => id);
  const SOURCES = [["agent", "Agents", "bi-robot"], ["remote", "Remote agents", "bi-cloud"], ["github", "GitHub", "bi-github"], ["openproject", "OpenProject", "bi-kanban"], ["gantt", "Gantt", "bi-bar-chart-steps"], ["artifact", "Artifacts", "bi-box-seam"]];
  const SOURCE_IDS = SOURCES.map(([id]) => id);
  const MERGED = "merged";
  const OP_REF = /\bOP#([0-9]{1,9})\b/g;
  const WP_BRANCH = /(?:^|\/)wp\/([0-9]{1,9})(?:-|$)/;
  const GITHUB_REF = /(?:^|[^\w./-])([A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9._-]{1,100})#([0-9]{1,9})\b/g;
  const MERGED_STATE = "merged-clean";
  const tail = (path) => String(path).split("/").filter(Boolean).slice(-2).join("/");

  const wpKey = (row) => (row.instance ? row.task : row.id);
  const at = (row) => (row.instance ? `${row.instance}:` : "");

  /**
   * @param {Object} row a board row.
   * @returns {string[]} the boards it belongs to, the ids the switcher and the ticks use: agent, github, gantt and
   * artifact for their sources, op:project:<id> and op:board:<id> for a work package, a Gantt version also under its
   * project; on a further instance its name stands behind op:.
   */
  function boardsOf(row) {
    const source = sourceOf(row);
    if (source === "openproject") {
      return [`op:${at(row)}project:${row.project.id}`, ...row.boards.map((id) => `op:${at(row)}board:${id}`)];
    }
    if (source === "gantt") {
      return ["gantt", ...(row.project && row.project.id !== null && row.project.id !== undefined ? [`op:${at(row)}project:${row.project.id}`] : [])];
    }
    return [source];
  }

  /**
   * @param {Object[]} rows every board row of every source.
   * @param {Object} discovered the served {projects, boards} of OpenProject, for the names, further the same of each
   * further instance with its name.
   * @returns {Object[]} {id, label} of the switcher: Merged first, then every source, then each OpenProject project and
   * board a row belongs to, by name.
   */
  function choices(rows, discovered) {
    const found = discovered ? [discovered, ...(discovered.further || [])] : [];
    const names = new Map(found.flatMap((one) => [["project", one.projects], ["board", one.boards]].flatMap(([kind, entries]) => (entries || [])
      .map((entry) => [`op:${one.name ? `${one.name}:` : ""}${kind}:${entry.id}`, `${entry.name}${one.name ? ` (${one.name})` : ""}`]))));
    const named = (id) => names.get(id) || id;
    const own = [...new Set(rows.flatMap(boardsOf))].filter((id) => id.startsWith("op:")).map((id) => ({id, label: `${/^op:(?:[a-z0-9-]+:)?board:/.test(id) ? "Board" : "Project"}: ${named(id)}`}))
      .sort((a, b) => a.label.localeCompare(b.label, "en"));
    return [{id: MERGED, label: "Merged"}, ...SOURCES.map(([id, label]) => ({id, label: `${label} only`})), ...own];
  }

  /**
   * @param {Object} row a board row.
   * @param {string} view the switcher's id: merged or a board of boardsOf().
   * @param {Set<string>} out the boards ticked out of the merged view.
   * @returns {boolean} whether the row shows: on the merged view unless one of its boards is ticked out, else when it
   * belongs to the picked board; the ticks touch the merged view only.
   */
  function inView(row, view, out) {
    const boards = boardsOf(row);
    return view === MERGED ? !boards.some((id) => out.has(id)) : boards.includes(view);
  }

  /**
   * @param {Object[]} wps the work package rows.
   * @param {Object[]} github the GitHub rows.
   * @returns {Map<number|string, Set<string>>} work package id, on a further instance its task, to the GitHub tasks (repo#number) linked to it, from
   * OpenProject's own GitHub links, owner/repo#n in its subject or description, OP#<id> in a PR or issue title and a
   * wp/<id>-… head branch; only links to a work package of wps count. No manual link exists.
   */
  function linksOf(wps, github) {
    const ids = new Set(wps.map(wpKey));
    const found = new Map();
    const add = (id, task) => {
      if (ids.has(id)) {
        found.set(id, (found.get(id) || new Set()).add(task));
      }
    };
    for (const wp of wps) {
      for (const ref of wp.github || []) {
        add(wpKey(wp), ref.task || `${ref.repo}#${ref.number}`);
      }
      for (const match of String(wp.text || "").matchAll(GITHUB_REF)) {
        add(wpKey(wp), `${match[1]}#${Number(match[2])}`);
      }
    }
    for (const row of github) {
      for (const match of String(row.title || "").matchAll(OP_REF)) {
        add(Number(match[1]), row.task);
      }
      const branch = WP_BRANCH.exec(String(row.branch || ""));
      if (branch) {
        add(Number(branch[1]), row.task);
      }
    }
    return found;
  }

  /**
   * @param {string[]} columns FLOW ids.
   * @returns {string|null} the slowest: the one first in FLOW order; null for none.
   */
  function slowest(columns) {
    const known = columns.filter((column) => FLOW_IDS.includes(column)).sort((a, b) => FLOW_IDS.indexOf(a) - FLOW_IDS.indexOf(b));
    return known.length ? known[0] : null;
  }

  /**
   * @param {Object[]} wps the work package rows.
   * @param {Object[]} github the GitHub rows.
   * @param {boolean} detect false leaves link detection off, the negative control of the tests: no collector.
   * @returns {Object} {rows, members}: rows the work packages, each one with a link a collector, collector true, members
   * one {task, title, url, kind, column, present} per linked item (present false for one the GitHub sample lacks) and
   * column its slowest present member's, its own where none is present; members the GitHub tasks some collector holds.
   */
  function collect(wps, github, detect) {
    const links = detect ? linksOf(wps, github) : new Map();
    const byTask = new Map(github.map((row) => [row.task, row]));
    const members = new Set();
    const rows = wps.map((wp) => {
      const linked = [...(links.get(wpKey(wp)) || [])].sort();
      if (!linked.length) {
        return wp;
      }
      const chips = linked.map((task) => {
        const row = byTask.get(task);
        members.add(task);
        return row ? {task, title: row.title, url: row.url, kind: row.kind, column: flowColumn(row), present: true} : {task, title: "", url: `https://github.com/${task.replace("#", "/issues/")}`, kind: "ref", column: "", present: false};
      });
      return {...wp, collector: true, members: chips, own_column: wp.column, column: slowest(chips.filter((chip) => chip.present).map((chip) => chip.column)) || wp.column};
    });
    return {rows, members};
  }

  /**
   * @param {Object[]} rows the shown rows of every source.
   * @returns {Object[]} rows without the pull requests a remote agent's card among them stands for, so no work has two cards.
   */
  function withoutTwins(rows) {
    const held = new Set(rows.filter((row) => row.source === "remote" && row.pull).map((row) => row.pull.url));
    return rows.filter((row) => row.source !== "github" || !held.has(row.url));
  }

  /**
   * @param {Object} groups {remote, github, openproject, gantt, artifact}: the shown rows of each source other than agent.
   * @param {Object} options {view, out: Set of ticked-out boards, members: show the members on the merged board,
   * detect: link detection on}.
   * @returns {Object[]} the rows the board draws besides the agent tasks: work packages as collector cards where linked;
   * on the merged view the GitHub members of a collector left out unless members is on, in a single view every row of
   * that view; each through inView().
   */
  function merge(groups, options) {
    const {rows, members} = collect(groups.openproject, groups.github, options.detect !== false);
    const hide = options.view === MERGED && !options.members;
    const github = hide ? groups.github.filter((row) => !members.has(row.task)) : groups.github;
    const shown = [...groups.remote, ...github, ...rows, ...groups.gantt, ...groups.artifact].filter((row) => inView(row, options.view, options.out));
    return options.view === MERGED ? withoutTwins(shown) : shown;
  }

  /**
   * @param {Object|null} tree the /api/tree answer of the Artifacts page; null before it is read.
   * @returns {Object[]} board rows of the source artifact: one per worktree (Done once its branch is merged, Running
   * while an agent works in it, else Waiting), one per unmerged branch without a worktree (Open) and one per register
   * artefact such as an image or a volume (Done once its task ended, else Running).
   */
  function artifactRows(tree) {
    const rows = [];
    const base = (task, title, kind, repo, branch, column) => ({
      task, source: "artifact", kind, title, worker: "-", repo, project: {id: null, name: ""}, boards: [], status: column, column, url: "", created: null, updated: null, start: null, due: null,
      op: {}, github: [], text: title, ended: column === "done", state: column === "done" ? "CLOSED" : "OPEN", branch, base: "", workdir: "-", worktree: "", worktree_branch: branch,
      objective: "-", open_work: [], roles: {}, queue: null, labels: [], waits: [], prio: null, after: [],
    });
    for (const repo of (tree && Array.isArray(tree.repos) ? tree.repos : [])) {
      for (const branch of repo.branches || []) {
        const merged = branch.state === MERGED_STATE;
        if (!(branch.worktrees || []).length && !merged && !branch.gone) {
          rows.push(base(`branch:${repo.name}:${branch.name}`, branch.name, "branch", repo.name, branch.name, "open"));
        }
        for (const tree of branch.worktrees || []) {
          const column = merged ? "done" : (tree.workers || []).length ? "running" : "queued";
          rows.push(base(`worktree:${tree.path}`, tail(tree.path), "worktree", repo.name, branch.name, column));
          for (const found of tree.artefacts || []) {
            rows.push(base(`artefact:${found.task}:${found.ref}`, found.name, found.kind || "artefact", repo.name, branch.name, found.ended ? "done" : "running"));
          }
        }
      }
    }
    for (const task of (tree && Array.isArray(tree.tasks) ? tree.tasks : [])) {
      for (const found of task.artefacts || []) {
        rows.push(base(`artefact:${found.task}:${found.ref}`, found.name, found.kind || "artefact", "", "", found.ended ? "done" : "running"));
      }
    }
    return [...new Map(rows.map((row) => [row.task, row])).values()];
  }

  return {SOURCES, SOURCE_IDS, MERGED, sourceOf, boardsOf, choices, inView, linksOf, slowest, collect, merge, artifactRows};
})();
if (typeof module === "object" && module.exports) {
  module.exports = BoardSources;
}
