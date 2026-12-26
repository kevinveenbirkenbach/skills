const BranchLights = (() => {
  "use strict";
  const RANK = {bad: 0, warn: 1, neutral: 2, ok: 2};
  const COLUMNS = [
    ["tree", "🌳", "Tree: green clean · yellow only untracked files · red staged or changed files that deleting would lose · grey no worktree"],
    ["merge", "🔀", "Merge: green ancestor of the default branch · yellow merged by pull request, squash or patch · red not merged"],
    ["remote", "☁️", "Remote: green on its upstream, nothing unpushed · yellow commits not pushed · red only local and not merged · grey upstream gone after the merge"],
    ["upstream", "🏛️", "Upstream: green in upstream/<default> · yellow only in origin/<default> · red in neither · grey unknown"],
  ];

  function tree(entry) {
    const trees = entry.worktrees || [];
    if (!trees.length || trees.every((wt) => wt.state === "missing")) {
      return ["neutral", "no worktree"];
    }
    const changed = trees.filter((wt) => wt.state === "changed");
    if (changed.some((wt) => (wt.staged || 0) + (wt.unstaged || 0) > 0 || typeof wt.staged !== "number")) {
      return ["bad", changed.map((wt) => `${wt.path || "worktree"}: ${wt.staged ?? "?"} staged, ${wt.unstaged ?? "?"} changed, ${wt.untracked ?? "?"} new`).join("; ")];
    }
    return changed.length ? ["warn", `${changed.reduce((sum, wt) => sum + (wt.untracked || 0), 0)} untracked files`] : ["ok", "clean"];
  }

  function merged(entry) {
    return entry.state === "merged-clean" || Boolean(entry.merged_by);
  }

  function merge(entry) {
    if (merged(entry)) {
      const into = entry.merged_into ? ` into ${entry.merged_into}` : "";
      return !entry.merged_by || entry.merged_by === "ancestor" ? ["ok", `ancestor${into}`] : ["warn", `merged by ${entry.merged_by}${into}`];
    }
    return entry.state === "protected" ? ["neutral", "protected"] : ["bad", entry.reason || "not merged"];
  }

  function remote(entry) {
    if (entry.gone) {
      return merged(entry) ? ["neutral", "upstream gone after the merge"] : ["bad", "upstream gone, not merged"];
    }
    if (!entry.upstream) {
      return merged(entry) ? ["neutral", "only local, merged"] : ["bad", "only local, not merged"];
    }
    return entry.ahead ? ["warn", `${entry.ahead} commits not pushed to ${entry.upstream}`] : ["ok", `on ${entry.upstream}`];
  }

  function upstream(entry) {
    if (typeof entry.upstream_merged !== "boolean") {
      return ["neutral", "unknown"];
    }
    if (entry.upstream_merged) {
      return ["ok", "in upstream"];
    }
    return merged(entry) ? ["warn", "only in origin"] : ["bad", "in neither"];
  }

  const READERS = {tree, merge, remote, upstream};

  /**
   * @param {object} entry a branch of the tree as /api/tree serves it.
   * @returns {Array<{key: string, symbol: string, tone: string, label: string, hint: string}>} one light per column of
   * COLUMNS, tone ok, warn, bad or neutral.
   */
  function lights(entry) {
    return COLUMNS.map(([key, symbol, hint]) => {
      const [tone, label] = READERS[key](entry);
      return {key, symbol, tone, label, hint};
    });
  }

  /**
   * @param {object} wt one worktree of a branch as /api/tree serves it.
   * @returns {object} the Tree light of that worktree: key, symbol, tone, label, hint
   * alone, read by tree().
   */
  function worktreeLight(wt) {
    const [key, symbol, hint] = COLUMNS.find(([name]) => name === "tree");
    const [tone, label] = tree({worktrees: [wt]});
    return {key, symbol, tone, label, hint};
  }

  /**
   * @param {Array<object>} shown the lights() of one row.
   * @returns {string} its worst tone: bad before warn before ok and neutral.
   */
  function worst(shown) {
    return shown.reduce((found, light) => (RANK[light.tone] < RANK[found] ? light.tone : found), "ok");
  }

  /**
   * @param {Array<object>} entries the branches of one repository.
   * @returns {Array<object>} one light per column, each the worst of that column over the branches with its label and
   * how many branches share that tone; grey "no branch" lights for none.
   */
  function combined(entries) {
    const rows = entries.map(lights);
    return COLUMNS.map(([key, symbol, hint], index) => {
      const column = rows.map((row) => row[index]);
      if (!column.length) {
        return {key, symbol, tone: "neutral", label: "no branch", hint};
      }
      const pick = column.reduce((found, light) => (RANK[light.tone] < RANK[found.tone] ? light : found));
      const same = column.filter((light) => light.tone === pick.tone);
      return {key, symbol, tone: pick.tone, label: `${same.length} of ${column.length} branches: ${pick.label}`, hint};
    });
  }

  return {COLUMNS, lights, worktreeLight, worst, combined, RANK};
})();
if (typeof module === "object" && module.exports) {
  module.exports = BranchLights;
}
