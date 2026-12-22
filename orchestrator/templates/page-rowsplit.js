  /**
   * @param {Object} box a box of rows.
   * @param {Object} row the picked row.
   * @returns {Element} the whole entry for the right side of List and content.
   */
  function rowPane(box, row) {
    const node = h("article", {...row.attrs, class: `${row.attrs.class} row-pane`, "data-row": row.key}, row.whole(), rowCorner(row));
    return row.dress(node, node.firstElementChild);
  }

  /**
   * @param {Object} box a box of rows.
   * @returns {Object} roomPage() of List and content: the lines on the left and the whole picked entry on the right;
   * the arrows move the pick with the focus, a click picks, and without a pick the first line of the page shows. A
   * picked entry that leaves the rows leaves the right side empty: another entry never takes its place by itself, so
   * no action of another entry comes to stand under the pointer.
   */
  function rowSplitView(box) {
    box.body.classList.add("rows-split");
    const list = rowList(box, box.body, "main", box.words.list, false);
    const pane = rowPart(box, box.body, "pane", () => h("div", {class: "rows-pane data-scroll", role: "region", "aria-label": "Picked entry"}));
    const paged = rowPage(box, [list], box.words.pager, box.rows, "line");
    if (!box.picked) {
      box.picked = box.rows[paged.first].key;
    }
    const row = box.byKey.get(box.picked);
    const gone = () => rowPart(box, pane, "gone", () => h("p", {class: "muted rows-none"}, "This entry is no longer listed. Pick a line to read another one."));
    keepScroll(pane, () => syncRows(pane, [row ? rowNode(box, row, "pane", () => rowPane(box, row)) : gone()]));
    [...list.children].forEach((node) => (node.dataset.row === box.picked ? node.setAttribute("aria-current", "true") : node.removeAttribute("aria-current")));
    return paged;
  }
