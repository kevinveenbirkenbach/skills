const ArtLists = (() => {
  "use strict";
  const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

  /**
   * @param {Array<{repo: string, key: string, tone: string}>} rows one entry per list row: its repository name, its
   * sort key (the worktree path or the branch name) and the tone of its worst light.
   * @param {object<string, number>} rank the order of the tones, lower first, such as BranchLights.RANK; a tone it
   * does not name sorts last.
   * @returns {Array<{repo: string, rows: Array<object>}>} one group per repository, by repository name; inside a group
   * the worst tone first, then the key. The rows keep their other fields.
   */
  function grouped(rows, rank) {
    const weight = (tone) => (tone in rank ? rank[tone] : Infinity);
    const groups = new Map();
    for (const row of rows) {
      if (!groups.has(row.repo)) {
        groups.set(row.repo, []);
      }
      groups.get(row.repo).push(row);
    }
    return [...groups.keys()].sort(compare).map((repo) => ({
      repo,
      rows: groups.get(repo).slice().sort((a, b) => weight(a.tone) - weight(b.tone) || compare(a.key, b.key)),
    }));
  }

  return {grouped};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ArtLists;
}
