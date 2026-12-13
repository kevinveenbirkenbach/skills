  /**
   * @param {Object} item an inbox item of an operator row, as Waits on Operator, the Tasks list and the Home tile show
   * it.
   * @returns {?HTMLElement} its RUNNING or QUEUED "in CLI" pill with the mark's age (263) while a terminal runs the
   * row, else null.
   */
  function cliPill(item) {
    const found = CliStamp.of(item, nowSeconds());
    return found ? h("span", {class: "pill cli-stamp", "data-tone": "info", "data-cli": found.state, role: "status", "aria-label": found.label, title: found.label}, `${found.word} · ${found.note}`) : null;
  }
