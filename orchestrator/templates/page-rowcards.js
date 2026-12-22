  /**
   * @param {Object} box a box of rows.
   * @param {Object} row one of its rows.
   * @returns {Element} the row as a card with the whole entry.
   */
  function rowCard(box, row) {
    const node = h("li", rowStop(row, "row-card", false), row.whole(), rowCorner(row));
    return row.dress(node, node.firstElementChild);
  }

  /**
   * @param {Object} box a box of rows.
   * @returns {Object} roomPage() of Cards: every row as a card with its whole entry, in columns at least
   * ROW_CARD_LEAST pixels wide, as many side by side as the width holds; the cards fill the first column from top
   * to bottom, then the next.
   */
  function rowCardsView(box) {
    const host = rowPart(box, box.body, "cards", () => h("div", {class: "rows-cards", "data-stops": "main"}));
    const across = RowViews.across(host.getBoundingClientRect().width, ROW_CARD_LEAST, ROW_GAP);
    if (host.children.length !== across) {
      host.replaceChildren(...Array.from({length: across}, (_, at) => h("ol", {class: `${box.words.list} rows-list`, "data-lane": String(at)})));
    }
    tinted(host, "--rows-across", String(across));
    return rowPage(box, [...host.children], box.words.pager, box.rows, "card");
  }
