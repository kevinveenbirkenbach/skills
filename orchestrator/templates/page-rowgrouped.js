  const ROW_SEEN = "kvb-orchestrator.row-groups";
  const ROW_SEEN_KEPT = 400;

  /**
   * @param {Object} box a box of rows.
   * @param {string} who a group that opens now.
   * Keeps the time of its newest entry in this browser, per name of the box, for the ROW_SEEN_KEPT groups opened last.
   */
  function rowGroupSeen(box, who) {
    const key = `${box.name}/${who}`;
    const others = Object.entries(stored(ROW_SEEN, {})).filter(([other]) => other !== key);
    keep(ROW_SEEN, Object.fromEntries([...others, [key, box.rows.find((row) => row.who === who).ts]].slice(-ROW_SEEN_KEPT)));
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object} group {who, rows} of RowViews.groups().
   * @returns {number} how many of its entries are newer than the newest one it had when it was opened last; all of them
   * for a group never opened.
   */
  function rowGroupNews(box, group) {
    const seen = stored(ROW_SEEN, {})[`${box.name}/${group.who}`];
    return seen === undefined ? group.rows.length : group.rows.filter((row) => row.ts > seen).length;
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object} group {who, rows} of RowViews.groups().
   * @returns {Element} one line for the group: who, how many entries came since it was opened last (rowGroupNews()),
   * how many of all wait, and the newest entry's time, kind and text.
   */
  function rowGroupHead(box, group) {
    const open = box.group === group.who;
    const newest = group.rows[0];
    const waits = group.rows.filter((row) => row.waiting).length;
    const news = rowGroupNews(box, group);
    box.shown.push(newest.key);
    const head = rowHead(icon(open ? "bi-chevron-down" : "bi-chevron-right"), h("span", {class: "row-who"}, newest.owner()), h("span", {class: "count", ...named(`${news} new of ${rowCount(group.rows.length)}`)}, String(news)),
      waits ? h("span", {class: "row-wait", role: "img", ...named(`${waits} of them wait for you`)}, icon("bi-hourglass-split"), String(waits)) : null,
      when(newest.ts), h("span", {class: "row-kind"}, newest.tag()), h("span", {class: "row-text"}, newest.text));
    return h("li", {class: `row-group row-stop${open ? " open" : ""}${waits ? " waiting" : ""}`, "data-group": group.who, "data-stop": `group:${group.who}`, tabindex: "-1", ...rowFold(open, 1), ...rowNamed(head)}, head);
  }

  /**
   * @param {Object} box a box of rows.
   * @returns {Object} roomPage() of Grouped: one line per agent or actor, ordered by their newest entry; a click or
   * Enter lists the entries of that one as lines under it, a second one folds them.
   */
  function rowGroupedView(box) {
    const groups = rowGroups(box);
    if (box.group !== null && !groups.some((group) => group.who === box.group)) {
      box.group = null;
    }
    const items = groups.flatMap((group, at) => [{group, at, of: groups.length}, ...(group.who === box.group ? group.rows.map((row, under) => ({row, at: under, of: group.rows.length})) : [])]);
    const heads = new Map();
    const head = (group) => heads.get(group.who) || heads.set(group.who, rowGroupHead(box, group)).get(group.who);
    const held = box.body.contains(document.activeElement) ? document.activeElement.closest("[data-stop]") : null;
    const carried = box.byKey.get(box.carried);
    const wanted = box.reveal ? `row:${box.reveal}` : held ? held.dataset.stop : carried ? `group:${carried.who}` : "";
    const idOf = (item) => (item.group ? `group:${item.group.who}` : `row:${item.row.key}`);
    return roomPage({key: `${box.words.pager}/grouped`, boxes: [rowList(box, box.body, "main", box.words.list, box.words.label)], count: items.length, gap: 0, redraw: box.redraw,
      show: wanted ? items.findIndex((item) => idOf(item) === wanted) : -1,
      keyOf: (at) => idOf(items[at]),
      idOf: (at) => `${idOf(items[at])}${items[at].row && box.open === items[at].row.key ? "+" : ""}`,
      node: (at) => rowPlaced(items[at].group ? head(items[at].group) : rowNode(box, items[at].row, "line", () => rowLine(box, items[at].row)), items[at].at, items[at].of)});
  }
