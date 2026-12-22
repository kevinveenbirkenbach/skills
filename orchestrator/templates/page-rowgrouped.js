  /**
   * @param {Object} box a box of rows.
   * @param {Object} group {who, rows} of RowViews.groups().
   * @returns {Element} one line for the group: who, how many entries, how many of them wait, and the newest entry's
   * time, kind and text.
   */
  function rowGroupHead(box, group) {
    const open = box.group === group.who;
    const newest = group.rows[0];
    const waits = group.rows.filter((row) => row.waiting).length;
    return h("li", {class: `row-group row-stop${open ? " open" : ""}${waits ? " waiting" : ""}`, "data-group": group.who, "data-stop": `group:${group.who}`, tabindex: "-1", ...rowFold(open, 1)},
      rowHead(icon(open ? "bi-chevron-down" : "bi-chevron-right"), h("span", {class: "row-who"}, newest.sender()), h("span", {class: "count", ...named(rowCount(group.rows.length))}, String(group.rows.length)),
        waits ? h("span", {class: "row-wait", role: "img", ...named(`${waits} of them wait for you`)}, icon("bi-hourglass-split"), String(waits)) : null,
        when(newest.ts), h("span", {class: "row-kind"}, newest.tag()), h("span", {class: "row-text"}, newest.text)));
  }

  /**
   * @param {Object} box a box of rows.
   * @returns {Object} roomPage() of Grouped: one line per agent or actor, ordered by their newest entry; a click or
   * Enter lists the entries of that one as lines under it, a second one folds them.
   */
  function rowGroupedView(box) {
    const groups = RowViews.groups(box.rows);
    if (box.group !== null && !groups.some((group) => group.who === box.group)) {
      box.group = null;
    }
    const items = groups.flatMap((group) => [{group}, ...(group.who === box.group ? group.rows.map((row) => ({row})) : [])]);
    const heads = new Map();
    const head = (group) => heads.get(group.who) || heads.set(group.who, rowGroupHead(box, group)).get(group.who);
    const held = box.body.contains(document.activeElement) ? document.activeElement.closest("[data-stop]") : null;
    const carried = box.byKey.get(box.carried);
    const wanted = box.reveal ? `row:${box.reveal}` : held ? held.dataset.stop : carried ? `group:${carried.who}` : "";
    const idOf = (item) => (item.group ? `group:${item.group.who}` : `row:${item.row.key}`);
    return roomPage({key: `${box.words.pager}/grouped`, boxes: [rowList(box, box.body, "main", box.words.list, true)], count: items.length, gap: 0, redraw: box.redraw,
      show: wanted ? items.findIndex((item) => idOf(item) === wanted) : -1,
      idOf: (at) => `${idOf(items[at])}${items[at].row && box.open === items[at].row.key ? "+" : ""}`,
      node: (at) => (items[at].group ? head(items[at].group) : rowNode(box, items[at].row, "line", () => rowLine(box, items[at].row)))});
  }
