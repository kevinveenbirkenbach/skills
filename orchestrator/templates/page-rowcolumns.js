  /**
   * @param {Object} box a box of rows.
   * @param {Object} row one of its rows.
   * @returns {Element} the row as a brick of a column: time, kind and recipient over its text; the open brick holds
   * the whole entry and keeps its text, hidden, as a part of its name.
   */
  function rowBrick(box, row) {
    const open = box.open === row.key;
    const tag = h("span", {class: "row-kind"}, row.tag());
    const head = rowHead(rowWaits(row), when(row.ts), tag, row.to ? h("span", {class: "row-who"}, icon("bi-arrow-right"), h("span", {class: "row-to"}, row.to)) : null);
    const said = rowQuiet(h("p", {class: "row-text", hidden: open ? true : null}, row.text));
    const node = h("li", {...rowStop(row, "row-brick", open), ...rowFold(open, 1), ...rowNamed(head, said)}, head, said, open ? h("div", {class: "row-whole"}, row.whole()) : null);
    return row.dress(node, tag);
  }

  /**
   * @param {Object} box a box of rows.
   * @returns {Object} {page, pages, pager, open} of Columns: one column per agent or actor, the one with the newest
   * entry first, each with its entries newest on top and a pager of its own; as many columns as the width holds
   * stand side by side, and the box's pager turns to the next ones.
   */
  function rowColumnsView(box) {
    const groups = rowGroups(box);
    const host = rowPart(box, box.body, "columns", () => h("div", {class: "rows-columns", "data-stops": "main"}));
    const across = RowViews.across(host.getBoundingClientRect().width, ROW_COLUMN_LEAST, ROW_GAP);
    const held = box.body.contains(document.activeElement) ? document.activeElement.closest("[data-row]") : null;
    const wanted = box.byKey.get(box.reveal || (held ? held.dataset.row : box.carried));
    const place = box.frame.place;
    const keys = groups.map((group) => group.who);
    const {pages, page, away} = RowViews.place(place, RowViews.anchorOf(place.keys, keys), wanted && !place.turned ? keys.indexOf(wanted.who) : -1, (start) => RowViews.pages(keys.map(() => 1), 1, 0, across, start));
    const [first, last] = RowViews.span(pages[page]);
    Object.assign(place, {keys: keys.slice(first, last), away, first, turned: false});
    tinted(host, "--rows-across", String(across));
    const kept = box.frame.columns || (box.frame.columns = new Map());
    const shown = groups.slice(first, last);
    const sections = shown.map((group) => {
      if (!kept.has(group.who)) {
        const name = `${box.words.who} ${revealed(group.rows[0].name)}`;
        const [head, list, foot] = [h("header", {class: "rows-column-head"}), h("ol", {class: `${box.words.list} rows-list`, ...rowTree(name)}), h("div", {class: "rows-column-foot"})];
        kept.set(group.who, {head, list, foot, section: h("section", {class: "rows-column", "data-who": group.who, "data-lane": group.who, "aria-label": name}, head, list, foot)});
      }
      return kept.get(group.who).section;
    });
    syncRows(host, sections);
    shown.forEach((group) => {
      const {head, list, foot} = kept.get(group.who);
      head.replaceChildren(rowQuiet(h("span", {class: "row-who"}, group.rows[0].owner())), h("span", {class: "count", ...named(rowCount(group.rows.length))}, String(group.rows.length)));
      const paged = rowPage(box, [list], `${box.words.pager}/column/${group.who}`, group.rows, "brick");
      footFilled(foot, () => (paged.pager ? [paged.pager] : []), list.querySelector("[data-stop]"));
    });
    const open = (at) => {
      roomTurn(place, keys, pages, at);
      box.redraw();
    };
    return {page, pages: pages.length, open, pager: pages.length > 1 ? roomPager(box.words.pager, page, pages.length, open) : null};
  }
