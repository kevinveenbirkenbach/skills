const HarbourPierName = (() => {
  "use strict";
  const LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?";
  const REPO = new RegExp(`^(?=.{1,300}$)(?=[^/]{1,253}/)${LABEL}(?:\\.${LABEL})+/[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[a-z0-9][a-z0-9_-]{0,99}$`);

  /**
   * @param {string} name what the operator typed.
   * @param {string[]} known the repositories that stand already.
   * @returns {string} why no repository of that name can be created, "" when it can; the hub checks it again before any
   * command sees it (REPO of harbour_steer.py).
   */
  function problem(name, known) {
    if (!REPO.test(name)) {
      return "Write host/owner/name, such as github.com/me/tool: no port, and small letters in the host and the name.";
    }
    return known.some((one) => one.toLowerCase() === name.toLowerCase()) ? "This repository stands already." : "";
  }

  return {problem};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourPierName;
}
