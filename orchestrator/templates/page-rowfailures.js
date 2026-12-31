  const failedRowsView = {open: false};

  /**
   * @param {Object[]} rows the hub's row_failures (455).
   * @returns {?HTMLElement} the fold with the failed rows per week and agent and why they failed, closed until the
   * operator opens it; null while no row failed.
   */
  function failedRows(rows) {
    if (!rows.length) {
      return null;
    }
    const cells = (row) => h("tr", {}, h("th", {scope: "row"}, row.week), h("td", {}, revealed(row.agent)), h("td", {class: "failed-count"}, String(row.failed)), h("td", {}, row.why.join(", ")));
    const head = h("tr", {}, ["Week", "Agent", "Failed", "Why"].map((word) => h("th", {scope: "col"}, word)));
    return h("details", {class: "inbox-done inbox-failed", open: failedRowsView.open, on: {toggle: (event) => {
      failedRowsView.open = event.currentTarget.open;
    }}}, h("summary", {}, RowFailures.newest(rows)), h("table", {class: "failed-rows", "aria-label": "Failed rows per week"}, h("thead", {}, head), h("tbody", {}, RowFailures.table(rows).map(cells))));
  }
