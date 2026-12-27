const RepoLinks = (() => {
  "use strict";

  /**
   * @param {string} url a git remote URL in any form git takes (https, ssh, scp-like, file path).
   * @returns {string} host/owner/name in lower case without scheme, user, port or .git, "" for none.
   */
  function key(url) {
    const text = String(url || "").trim().toLowerCase();
    if (!text) {
      return "";
    }
    const scp = /^[^/@:]+@([^:/]+):(.+)$/.exec(text);
    const bare = scp ? `${scp[1]}/${scp[2]}` : text.replace(/^[a-z+]+:\/\//, "").replace(/^[^/@]+@/, "").replace(/^([^/:]+):\d+\//, "$1/");
    return bare.replace(/\.git\/?$/, "").replace(/\/+$/, "");
  }

  /**
   * @param {object} repo a repository of /api/tree.
   * @returns {object<string, string>} its remote names to URLs: repo.remotes when pkgmgr reports them, else origin from repo.remote.
   */
  function remotesOf(repo) {
    return repo.remotes && typeof repo.remotes === "object" ? repo.remotes : repo.remote ? {origin: repo.remote} : {};
  }

  /**
   * @param {Array<object>} repos the repositories of /api/tree.
   * @returns {Map<string, {parent: string, upstream: string}>} per repository path its upstream: parent the path of the
   * listed repository whose origin is its upstream remote, "" when none is listed; upstream the upstream remote's key.
   */
  function forks(repos) {
    const byOrigin = new Map();
    for (const repo of repos) {
      const origin = key(remotesOf(repo).origin);
      if (origin) {
        byOrigin.set(origin, repo.path);
      }
    }
    const found = new Map();
    for (const repo of repos) {
      const upstream = key(remotesOf(repo).upstream);
      if (upstream && upstream !== key(remotesOf(repo).origin)) {
        const parent = byOrigin.get(upstream) || "";
        found.set(repo.path, {parent: parent === repo.path ? "" : parent, upstream});
      }
    }
    return found;
  }

  /**
   * @param {Array<object>} repos the repositories of /api/tree.
   * @returns {Array<{repo: object, depth: number, fork: object|null}>} the repositories in list order: each listed
   * upstream followed by its forks one level deeper, a cycle broken at its first repository.
   */
  function ordered(repos) {
    const links = forks(repos);
    const children = new Map();
    for (const [path, link] of links) {
      if (link.parent) {
        children.set(link.parent, [...(children.get(link.parent) || []), path]);
      }
    }
    const byPath = new Map(repos.map((repo) => [repo.path, repo]));
    const seen = new Set();
    const rows = [];
    const visit = (path, depth) => {
      if (seen.has(path) || !byPath.has(path)) {
        return;
      }
      seen.add(path);
      rows.push({repo: byPath.get(path), depth, fork: links.get(path) || null});
      (children.get(path) || []).sort().forEach((child) => visit(child, depth + 1));
    };
    repos.filter((repo) => !(links.get(repo.path) || {}).parent).forEach((repo) => visit(repo.path, 0));
    repos.forEach((repo) => visit(repo.path, 0));
    return rows;
  }

  return {key, remotesOf, forks, ordered};
})();
if (typeof module === "object" && module.exports) {
  module.exports = RepoLinks;
}
