const HarbourGalaxyLevers = (() => {
  "use strict";

  /**
   * @param {Object} body the body of the world the menu is for.
   * @param {Object|null} site the building site of the town the click hit, null for none.
   * @returns {Object[]} what the operator can start here besides the build order, each {key, label, hint, icon, ...} and
   * each the twin of a control Row mode has (399 decision 2): a new planet on a sun, an agent on a planet or on the task
   * of a site, the failed row of a plot.
   */
  function entries(body, site) {
    if (body.kind === "sun") {
      return [{key: "planet", label: "New planet", hint: "Create a repository on this account: the hub adds one operator row, your passkey grants it", icon: "bi-plus-circle", start: `${body.id}/`}];
    }
    if (body.kind === "plot") {
      return body.task ? [{key: "row", label: "Open its operator row", hint: `${body.task}: read why it failed, add it again or dismiss it`, icon: "bi-terminal", task: body.task}] : [];
    }
    if (body.kind !== "planet" || body.building) {
      return [];
    }
    return [site && site.task ? {key: "agent", label: "Start an agent", hint: `On ${site.task}, with the dialog of Row mode`, icon: "bi-person-plus", task: site.task, repo: null}
      : {key: "agent", label: "Start an agent", hint: "On an open task of this repository, with the dialog of Row mode", icon: "bi-person-plus", task: null, repo: body.id}];
  }

  return {entries};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyLevers;
}
