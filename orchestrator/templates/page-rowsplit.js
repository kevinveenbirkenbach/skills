  /**
   * @param {Object} box a box of rows.
   * @param {Object} row the picked row.
   * @returns {Element} the whole entry for the right side of List and content.
   */
  function rowPane(box, row) {
    const {"data-item": item, ...attrs} = row.attrs;
    const node = h("article", {...attrs, class: `${attrs.class} row-pane`, "data-row": row.key, "data-shown": item === undefined ? row.key : item}, row.whole(), rowCorner(row));
    return row.dress(node, node.firstElementChild);
  }

  /**
   * @param {Object} box a box of rows.
   * @returns {Object} roomPage() of List and content: the lines on the left and the whole picked entry on the right;
   * the arrows move the pick with the focus, a click picks, and without a pick the first line of the page shows.
   */
  function rowSplitView(box) {
    box.body.classList.add("rows-split");
    const list = rowList(box, box.body, "main", box.words.list);
    const pane = rowPart(box, box.body, "pane", () => h("div", {class: "rows-pane data-scroll", "aria-live": "polite"}));
    const paged = rowPage(box, [list], box.words.pager, box.rows, "line");
    if (!box.byKey.has(box.picked)) {
      box.picked = box.rows[paged.first].key;
    }
    const row = box.byKey.get(box.picked);
    syncRows(pane, [rowNode(box, row, "pane", () => rowPane(box, row))]);
    [...list.children].forEach((node) => {
      node.toggleAttribute("aria-current", node.dataset.row === box.picked);
      node.setAttribute("aria-expanded", "false");
    });
    return paged;
  }
