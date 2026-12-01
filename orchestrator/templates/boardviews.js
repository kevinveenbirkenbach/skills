const BoardViews = (() => {
  "use strict";
  const {FLOW, flowColumn} = typeof Kanban === "object" ? Kanban : require("./kanban.js");
  const FLOW_IDS = FLOW.map(([id]) => id);
  const EDGE_KINDS = [["closes", "Closes"], ["links", "Linked PR"], ["branch", "Same branch"], ["after", "Follows"], ["base", "Branches from"], ["queue", "Waits behind"]];
  const SORTS = [["age", "Age"], ["status", "Status"], ["repo", "Repository"], ["author", "Author"], ["checks", "Checks"]];
  const CHECK_ORDER = ["FAILURE", "ERROR", "PENDING", "EXPECTED", "SUCCESS", ""];
  const TRUNKS = ["main", "master"];
  const GRID = {column: 220, row: 64, node: 180, height: 40, pad: 16};
  const branchOf = (row) => String(row.worktree_branch || (row.branch && row.branch !== "-" ? row.branch : ""));

  /**
   * @param tasks - the shown agent task rows.
   * @param github - the shown GitHubInbox.rowOf() rows.
   * @param taskEdges - state.task_edges, each {from, to, kind}.
   * @returns {nodes, edges}: nodes each {id, kind: task, pr, issue or ref, label, column, url}, a ref an item a shown
   * one links to that the sample does not hold; edges each {from, to, kind} of EDGE_KINDS without repeats: a PR to the
   * issue it closes, an issue's open PR to the issue, an agent task to the PR of its branch (main and master link
   * nothing), and the task edges between shown tasks.
   */
  function graph(tasks, github, taskEdges) {
    const nodes = new Map([...tasks.map((row) => [row.task, {id: row.task, kind: "task", label: row.title && row.title !== "-" ? row.title : row.task, column: flowColumn(row), url: ""}]),
      ...github.map((row) => [row.task, {id: row.task, kind: row.kind, label: row.title, column: flowColumn(row), url: row.url}])]);
    const edges = new Map();
    const add = (from, to, kind) => {
      if (from !== to && !edges.has(`${from} ${to}`)) {
        edges.set(`${from} ${to}`, {from, to, kind});
      }
    };
    const ref = (link) => {
      if (!nodes.has(link.task)) {
        nodes.set(link.task, {id: link.task, kind: "ref", label: link.task, column: "", url: link.url});
      }
      return link.task;
    };
    for (const row of github) {
      for (const link of row.kind === "pr" ? row.closes || [] : []) {
        add(row.task, ref(link), "closes");
      }
      for (const link of row.kind === "issue" ? row.prs || [] : []) {
        add(ref(link), row.task, "links");
      }
    }
    for (const row of tasks) {
      const branch = branchOf(row);
      for (const pr of branch && !TRUNKS.includes(branch) ? github.filter((item) => item.kind === "pr" && item.branch === branch) : []) {
        add(row.task, pr.task, "branch");
      }
    }
    const ids = new Set(tasks.map((row) => row.task));
    for (const edge of taskEdges) {
      if (ids.has(edge.from) && ids.has(edge.to)) {
        add(edge.from, edge.to, edge.kind);
      }
    }
    return {nodes: [...nodes.values()], edges: [...edges.values()]};
  }

  /**
   * @param nodes - graph() nodes.
   * @param edges - graph() edges.
   * @returns {nodes, width, height}: each node with layer, the longest edge path into it (a cycle stops growing after
   * as many rounds as nodes), row its place in the layer ordered by the mean row of its predecessors, then id, and
   * x, y its box's top left corner on GRID; width and height of the whole drawing.
   */
  function layered(nodes, edges) {
    const layer = new Map(nodes.map((node) => [node.id, 0]));
    for (let round = 0; round < nodes.length; round += 1) {
      let moved = false;
      for (const edge of edges) {
        if (layer.has(edge.from) && layer.has(edge.to) && layer.get(edge.to) < layer.get(edge.from) + 1 && layer.get(edge.from) + 1 < nodes.length) {
          layer.set(edge.to, layer.get(edge.from) + 1);
          moved = true;
        }
      }
      if (!moved) {
        break;
      }
    }
    const depth = Math.max(0, ...layer.values());
    const row = new Map();
    const placed = [];
    for (let at = 0; at <= depth; at += 1) {
      const mean = (node) => {
        const before = edges.filter((edge) => edge.to === node.id && row.has(edge.from)).map((edge) => row.get(edge.from));
        return before.length ? before.reduce((sum, value) => sum + value, 0) / before.length : Number.MAX_VALUE;
      };
      const own = nodes.filter((node) => layer.get(node.id) === at).map((node) => ({node, mean: mean(node)}))
        .sort((a, b) => Math.sign(a.mean - b.mean) || a.node.id.localeCompare(b.node.id, "en"));
      own.forEach(({node}, index) => {
        row.set(node.id, index);
        placed.push({...node, layer: at, row: index, x: GRID.pad + at * GRID.column, y: GRID.pad + index * GRID.row});
      });
    }
    const rows = Math.max(1, ...placed.map((node) => node.row + 1));
    return {nodes: placed, width: GRID.pad * 2 + depth * GRID.column + GRID.node, height: GRID.pad * 2 + (rows - 1) * GRID.row + GRID.height};
  }

  /**
   * @param rows - the shown agent task and GitHub rows.
   * @returns {repos, columns, cells, total}: repos the distinct repositories by name ("" for none, last), columns the
   * FLOW ids, cells {repo: {column: count}} for every pair, total the counted rows.
   */
  function matrix(rows) {
    const repoOf = (row) => String(row.repo || "");
    const repos = [...new Set(rows.map(repoOf))].sort((a, b) => (a === "") - (b === "") || a.localeCompare(b, "en"));
    const cells = Object.fromEntries(repos.map((repo) => [repo, Object.fromEntries(FLOW_IDS.map((column) => [column, 0]))]));
    for (const row of rows) {
      cells[repoOf(row)][flowColumn(row)] += 1;
    }
    return {repos, columns: FLOW_IDS, cells, total: rows.length};
  }

  /**
   * @param github - the shown GitHubInbox.rowOf() rows.
   * @param now - epoch seconds.
   * @returns one bar per item GitHub gave an opening time for, oldest first: {task, kind, column, start: the opening,
   * end: the last update of a merged or closed item, else now}.
   */
  function timeline(github, now) {
    return github.filter((row) => Number.isFinite(row.created)).map((row) => {
      const column = flowColumn(row);
      const end = column === "done" && Number.isFinite(row.updated) ? row.updated : now;
      return {task: row.task, kind: row.kind, column, start: row.created, end: Math.max(end, row.created)};
    }).sort((a, b) => a.start - b.start || a.task.localeCompare(b.task, "en"));
  }

  /**
   * @param github - GitHubInbox.rowOf() rows.
   * @param key - a SORTS id.
   * @param descending - whether the order flips.
   * @param now - epoch seconds.
   * @returns a sorted copy: age youngest first (an unknown opening last), status in FLOW order, repository and author by
   * name, checks red, running, green, none; ties by task.
   */
  function sortGithub(github, key, descending, now) {
    const age = (row) => (Number.isFinite(row.created) ? now - row.created : Infinity);
    const checks = (row) => (CHECK_ORDER.includes(row.checks) ? CHECK_ORDER.indexOf(row.checks) : CHECK_ORDER.length);
    const by = {
      age: (a, b) => (age(a) === age(b) ? 0 : age(a) === Infinity ? 1 : age(b) === Infinity ? -1 : age(a) - age(b)),
      status: (a, b) => FLOW_IDS.indexOf(flowColumn(a)) - FLOW_IDS.indexOf(flowColumn(b)),
      repo: (a, b) => String(a.repo).localeCompare(String(b.repo), "en"),
      author: (a, b) => String(a.worker).localeCompare(String(b.worker), "en"),
      checks: (a, b) => checks(a) - checks(b),
    };
    const sign = descending ? -1 : 1;
    return [...github].sort((a, b) => sign * by[key](a, b) || a.task.localeCompare(b.task, "en"));
  }

  return {EDGE_KINDS, SORTS, GRID, graph, layered, matrix, timeline, sortGithub};
})();
if (typeof module === "object" && module.exports) {
  module.exports = BoardViews;
}
