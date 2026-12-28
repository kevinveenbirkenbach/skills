  const BACK_ROUTE = "/api/board/back";
  const BACK_SIGN = `${BACK_ROUTE}/sign`;
  const CHANGES_SHOWN = 12;

  /**
   * @param {Object} change a change of the history of /api/board (480).
   * @returns {string} what it changed, from which value to which.
   */
  function changeWords(change) {
    const cut = change.what.indexOf(":");
    const name = change.what.slice(cut + 1);
    return change.what.slice(0, cut) === "limit" ? `Limit of ${revealed(BoardRules.nameOf(name))}: ${BoardRules.wordOf(change.old)} → ${BoardRules.wordOf(change.new)}` : `Lane of ${revealed(name)}: ${change.old} → ${change.new}`;
  }

  /**
   * @param {Object} change the newest change of its limit or lane.
   * Gives it the value from before with the operator's passkey over that change; the hub refuses once somebody changed
   * it since, and the page then shows what counts.
   */
  async function takeBack(change) {
    if (boardSteer.sent) {
      return;
    }
    boardSteer.sent = true;
    await principalSigned(BACK_SIGN, BACK_ROUTE, {id: change.id}, {id: change.id}, `Take back: ${changeWords(change)}`, [SignItems.items.boardBack(change)]);
    boardSteer.sent = false;
    boardSteer.at = 0;
    steerView();
  }

  /**
   * @returns {HTMLElement|null} the last changes of the limits and lanes: who, when, from which value to which; the
   * newest of each limit and lane carries a button that takes it back while this page may steer. Null without any.
   */
  function boardHistory() {
    const view = steerView();
    const changes = view && Array.isArray(view.history) ? view.history.slice(0, CHANGES_SHOWN) : [];
    if (!changes.length) {
      return null;
    }
    const back = (change) => h("button", {type: "button", class: "btn small", id: `board-back-${change.id}`, ...named(`Take back: ${changeWords(change)}`, "Take back: one passkey gives it the value from before"), on: {click: () => takeBack(change)}}, icon("bi-arrow-counterclockwise"), "Take back");
    return h("section", {class: "task-menu-section board-history"}, h("h3", {}, "Limits and lanes"), h("ol", {class: "board-changes"}, changes.map((change) =>
      h("li", {"data-change": change.id}, h("span", {class: "board-change"}, changeWords(change)), h("span", {class: "muted"}, `${revealed(change.by)}, `, when(change.at)), view.may_steer && change.last ? back(change) : null))));
  }
