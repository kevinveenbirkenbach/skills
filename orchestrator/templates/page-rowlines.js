  /**
   * @param {Object} box a box of rows.
   * @returns {Object} roomPage() of Lines, the start view: every row on one line, as many as the height holds; a
   * click or Enter opens the whole entry in place and Escape closes it (rowLine()).
   */
  function rowLinesView(box) {
    return rowPage(box, [rowList(box, box.body, "main", box.words.list, box.words.label)], box.words.pager, box.rows, "line");
  }
