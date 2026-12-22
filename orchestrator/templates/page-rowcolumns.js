  /**
   * @param {Object} box a box of rows.
   * @param {Object} row one of its rows.
   * @returns {Element} the row as a brick of a column: time, kind and recipient over its text; the open brick holds
   * the whole entry.
   */
  function rowBrick(box, row) {
    const open = box.open === row.key;
    const tag = h("span", {class: "row-kind"}, row.tag());
    const node = h("li", {...rowStop(row, "row-brick", open), "aria-expanded": String(open)},
      h("div", {class: "row-head"}, rowWaits(row), when(row.ts), tag, row.to ? h("span", {class: "row-who"}, icon("bi-arrow-right"), h("span", {class: "row-to"}, row.to)) : null),
      open ? h("div", {class: "row-whole"}, row.whole()) : h("p", {class: "row-text"}, row.text));
    return row.dress(node, tag);
  }

  /**
   * @param {Object} box a box of rows.
   * @returns {Object} {page, pages, pager, open} of Columns: one column per agent or actor, the one with the newest
   * entry first, each with its entries newest on top and a pager of its own; as many columns as the width holds
   * stand side by side, and the box's pager turns to the next ones.
   */
  function rowColumnsView(box) {
    const groups = RowViews.groups(box.rows);
    const host = rowPart(box, box.body, "columns", () => h("div", {class: "rows-columns", "data-stops": "main"}));
    const across = RowViews.across(host.getBoundingClientRect().width, ROW_COLUMN_LEAST, ROW_GAP);
    const pages = Math.ceil(groups.length / across);
    const held = box.body.contains(document.activeElement) ? document.activeElement.closest("[data-row]") : null;
    const wanted = box.byKey.get(box.reveal || (held ? held.dataset.row : ""));
    if (wanted && !box.frame.turned) {
      box.frame.page = Math.floor(groups.findIndex((group) => group.who === wanted.who) / across);
    }
    box.frame.turned = false;
    const page = Math.min(Math.max(box.frame.page || 0, 0), pages - 1);
    box.frame.page = page;
    tinted(host, "--rows-across", String(across));
    const kept = box.frame.columns || (box.frame.columns = new Map());
    const shown = groups.slice(page * across, (page + 1) * across);
    const sections = shown.map((group) => {
      if (!kept.has(group.who)) {
        const [head, list, foot] = [h("header", {class: "rows-column-head"}), h("ol", {class: `${box.words.list} rows-list`}), h("div", {class: "rows-column-foot"})];
        kept.set(group.who, {head, list, foot, section: h("section", {class: "rows-column", "data-who": group.who, "data-lane": group.who, "aria-label": `${box.words.who} ${group.who || "–"}`}, head, list, foot)});
      }
      return kept.get(group.who).section;
    });
    syncRows(host, sections);
    shown.forEach((group) => {
      const {head, list, foot} = kept.get(group.who);
      const count = `${group.rows.length} ${group.rows.length === 1 ? "entry" : "entries"}`;
      head.replaceChildren(h("span", {class: "row-who"}, group.rows[0].sender()), h("span", {class: "count", ...named(count)}, String(group.rows.length)));
      const turned = foot.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : "";
      const paged = rowPage(box, [list], `${box.words.pager}/${group.who}`, group.rows, "brick");
      foot.replaceChildren(...(paged.pager ? [paged.pager] : []));
      if (turned) {
        const turns = [...foot.querySelectorAll(".leaf-pager-turn:not(:disabled)")];
        (turns.find((node) => node.getAttribute("aria-label") === turned) || turns[0] || box.root).focus({preventScroll: true});
      }
    });
    const open = (at) => {
      box.frame.page = at;
      box.frame.turned = true;
      box.redraw();
    };
    return {page, pages, open, pager: pages > 1 ? roomPager(box.words.pager, page, pages, open) : null};
  }
