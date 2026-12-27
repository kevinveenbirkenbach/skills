const FlowLayout = (() => {
  "use strict";
  const GRID = {column: 232, row: 60, width: 184, height: 44, pad: 12};
  const TONES = {merged: "ok", conflict: "bad", waiting: "neutral", "up-to-date": "neutral"};
  const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const list = (value) => (Array.isArray(value) ? value : []);

  /**
   * @param {Array<string>} names the branches of one repository that the graph shows besides those its edges name.
   * @param {Array<{from: string, to: string}>} edges the flow edges of that repository.
   * @returns {Map<string, number>} the layer of every branch: 0 for a branch nothing flows into, else one more than
   * its deepest source, the longest path from the sources, so every edge points to a later layer.
   */
  function layers(names, edges) {
    const all = [...new Set([...names, ...edges.flatMap((edge) => [edge.from, edge.to])])];
    const before = new Map(all.map((name) => [name, []]));
    for (const edge of edges) {
      before.get(edge.to).push(edge.from);
    }
    const layer = new Map();
    const open = new Set();
    const depth = (name) => {
      if (layer.has(name)) {
        return layer.get(name);
      }
      if (open.has(name)) {
        return 0;
      }
      open.add(name);
      const found = before.get(name).reduce((deepest, source) => Math.max(deepest, depth(source) + 1), 0);
      open.delete(name);
      layer.set(name, found);
      return found;
    };
    all.forEach(depth);
    return layer;
  }

  /**
   * @param {string|null} result the edge's last result, one of the results of /api/flows, null before its first run.
   * @returns {string} its tone: ok for merged, bad for conflict, neutral for waiting, up-to-date and no run yet.
   */
  const tone = (result) => TONES[result] || "neutral";

  /**
   * @param {Array<string>} names as layers() takes them.
   * @param {Array<object>} edges as layers() takes them; each keeps its other fields.
   * @returns {object} nodes, edges, width and height of the left-to-right layered
   * graph: nodes {name, layer, row, x, y, linked} with x, y the top left corner of a GRID.width by GRID.height box, a
   * layer's branches ordered by the mean row of their sources, then by name, unlinked ones last; edges with x1, y1 on
   * the right edge of the source box, x2, y2 on the left edge of the target box and tone(); width and height the
   * room all boxes take.
   */
  function layout(names, edges) {
    const layer = layers(names, edges);
    const linked = new Set(edges.flatMap((edge) => [edge.from, edge.to]));
    const columns = [];
    for (const [name, at] of layer) {
      (columns[at] = columns[at] || []).push(name);
    }
    const row = new Map();
    columns.forEach((column, at) => {
      const weight = (name) => {
        const sources = edges.filter((edge) => edge.to === name).map((edge) => row.get(edge.from));
        return at && sources.length ? sources.reduce((sum, value) => sum + value, 0) / sources.length : 0;
      };
      column.sort((a, b) => Number(linked.has(b)) - Number(linked.has(a)) || weight(a) - weight(b) || compare(a, b));
      column.forEach((name, index) => row.set(name, index));
    });
    const place = (name) => ({x: GRID.pad + layer.get(name) * GRID.column, y: GRID.pad + row.get(name) * GRID.row});
    const nodes = [...layer.keys()].sort(compare).map((name) => ({name, layer: layer.get(name), row: row.get(name), ...place(name), linked: linked.has(name)}));
    const placed = edges.map((edge) => {
      const from = place(edge.from);
      const to = place(edge.to);
      return {...edge, x1: from.x + GRID.width, y1: from.y + GRID.height / 2, x2: to.x, y2: to.y + GRID.height / 2, tone: tone(edge.result)};
    });
    const tallest = Math.max(1, ...columns.filter(Boolean).map((column) => column.length));
    return {nodes, edges: placed, width: 2 * GRID.pad + Math.max(0, columns.length - 1) * GRID.column + GRID.width, height: 2 * GRID.pad + (tallest - 1) * GRID.row + GRID.height};
  }

  /**
   * @param {object} edge a placed edge of layout().
   * @returns {string} the SVG path of a cubic curve from its source to its target; its middle is the mean of both ends.
   */
  function curve(edge) {
    const middle = (edge.x1 + edge.x2) / 2;
    return `M${edge.x1},${edge.y1} C${middle},${edge.y1} ${middle},${edge.y2} ${edge.x2},${edge.y2}`;
  }

  /**
   * @param {Array<{from: string, to: string}>} edges the stored edges of one repository.
   * @param {string} start a branch.
   * @param {string} goal a branch.
   * @returns {boolean} whether goal is start or follows from it along the edges, over any number of hops.
   */
  function reaches(edges, start, goal) {
    const seen = new Set([start]);
    const pending = [start];
    while (pending.length) {
      const branch = pending.shift();
      if (branch === goal) {
        return true;
      }
      for (const edge of edges.filter((one) => one.from === branch && !seen.has(one.to))) {
        seen.add(edge.to);
        pending.push(edge.to);
      }
    }
    return false;
  }

  /**
   * @param {Array<{repo: string, from: string, to: string}>} edges every stored edge, as /api/flows lists them.
   * @param {string} repo the repository path.
   * @param {string} from the source branch.
   * @param {string} to the target branch.
   * @returns {string} why the hub refuses the edge from -> to of repo, the reasons of flows.refusal() for an edge onto
   * itself, a second identical edge or one that closes a cycle, directly or over other edges; "" when it may be added.
   */
  function refusal(edges, repo, from, to) {
    if (from === to) {
      return `${from} cannot flow into itself`;
    }
    const mine = list(edges).filter((edge) => edge.repo === repo);
    if (mine.some((edge) => edge.from === from && edge.to === to)) {
      return `${from} already flows into ${to}`;
    }
    return reaches(mine, to, from) ? `${from} -> ${to} closes a cycle: ${to} already flows into ${from}` : "";
  }

  /**
   * @param {object|null} view the answer of /api/flows, {edges, results}, null or with an error while none is read.
   * @returns {Array<{id: string, repo: string, red: boolean}>|null} the flow edges as ArtFilter's context takes them,
   * id flow:<edge id>, red for a last result of conflict; null while no answer is read.
   */
  function context(view) {
    if (!view || view.error || !Array.isArray(view.edges)) {
      return null;
    }
    return view.edges.map((edge) => ({id: `flow:${edge.id}`, repo: edge.repo, red: edge.result === "conflict"}));
  }

  return {GRID, layers, tone, layout, curve, reaches, refusal, context};
})();
if (typeof module === "object" && module.exports) {
  module.exports = FlowLayout;
}
