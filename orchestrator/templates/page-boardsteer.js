  const STEER_ROUTE = "/api/board";
  const LIMIT_ROUTE = "/api/board/limit";
  const LIMIT_SIGN = `${LIMIT_ROUTE}/sign`;
  const boardSteer = {view: null, at: 0, edit: null, sent: false};

  const cardsOf = (count) => `${count} ${count === 1 ? "card" : "cards"}`;

  const boardFold = () => BoardRules.kept(stored(STORE.boardFold, null));

  function keepFold(next) {
    keep(STORE.boardFold, next);
    boardHost().redraw();
  }

  /**
   * @returns {Object|null} the limits of /api/board (480), null while the hub gives none; at most every KANBAN_WIP_MS it
   * asks again and redraws the board once they changed.
   */
  function steerView() {
    if (Date.now() - boardSteer.at >= KANBAN_WIP_MS) {
      boardSteer.at = Date.now();
      getJson(STEER_ROUTE).then((result) => takeSteer(result.ok ? BoardRules.steering(result.data) : null));
    }
    return boardSteer.view;
  }

  function takeSteer(view) {
    if (JSON.stringify(view) !== JSON.stringify(boardSteer.view)) {
      boardSteer.view = view;
      boardHost().redraw();
    }
  }

  /**
   * @param {Object} column a column of BoardRules.layout() with its name revealed().
   * @param {boolean} folded whether it is folded now.
   * Folds or opens it and keeps the choice in this browser; in a narrow window it becomes the one open column.
   */
  function flipColumn(column, folded) {
    const kept = boardFold();
    keepFold(stripNarrow.matches ? {...kept, front: folded ? column.id : ""} : {...kept, columns: {...kept.columns, [column.id]: {folded: !folded, empty: column.cards === 0}}});
  }

  /**
   * @param {string} key the lane mode and the lane's id.
   * @param {boolean} folded whether it is folded now.
   */
  function flipLane(key, folded) {
    const kept = boardFold();
    keepFold({...kept, lanes: {...kept.lanes, [key]: !folded}});
  }

  function editLimit(column, text) {
    boardSteer.edit = {column, text, fresh: true};
    kanban.focus = `limit:${column}`;
    boardHost().redraw();
  }

  function closeLimit() {
    kanban.focus = `limit:${boardSteer.edit.column}`;
    boardSteer.edit = null;
    boardHost().redraw();
  }

  /**
   * @param {Object} column a column of BoardRules.layout() with its name revealed().
   * Sends the typed limit with the operator's passkey over the old and the new one. A refusal shows the hub's words and
   * leaves the field open, and the next try starts from the limit that counts by then.
   */
  async function sendLimit(column) {
    const edit = boardSteer.edit;
    const {limit, problem} = BoardRules.limitFrom(edit.text);
    const held = BoardRules.limitOf(boardSteer.view, column);
    if (problem) {
      toast(`Limit of ${column.label}: not changed`, [problem], false);
      return;
    }
    if (boardSteer.sent) {
      return;
    }
    if (limit === held.limit) {
      closeLimit();
      return;
    }
    const fields = {column: column.id, old: held.limit, new: limit};
    boardSteer.sent = true;
    const done = await principalSigned(LIMIT_SIGN, LIMIT_ROUTE, fields, fields, `Limit of ${column.label}, ${held.word} to ${BoardRules.wordOf(limit)}`, [SignItems.items.boardLimit(fields)]);
    boardSteer.sent = false;
    boardSteer.at = 0;
    if (done && boardSteer.edit === edit) {
      closeLimit();
    }
    steerView();
  }

  function limitField(column) {
    const keys = (event) => {
      event.stopPropagation();
      if (event.key === "Enter") {
        event.preventDefault();
        sendLimit(column);
      } else if (event.key === "Escape") {
        event.preventDefault();
        closeLimit();
      }
    };
    const typed = (event) => {
      boardSteer.edit.text = event.target.value;
    };
    return h("input", {class: "field column-limit-field", type: "text", inputmode: "numeric", maxlength: 4, value: boardSteer.edit.text, "data-focus": `limit:${column.id}`, "data-no-history": "a number, no text",
      ...named(`Limit of ${column.label}`, `Limit of ${column.label}: Enter sends it, Escape leaves it, an empty field lifts it`), on: {keydown: keys, input: typed}});
  }

  /**
   * @param {Object} column a column of BoardRules.layout() with its name revealed().
   * @returns {HTMLElement} its "n of limit"; the limit is a button that turns into a field in its place while the hub
   * lets this page steer.
   */
  function columnLimit(column) {
    const found = BoardRules.limitOf(steerView(), column);
    const editing = found.steer && boardSteer.edit !== null && boardSteer.edit.column === column.id;
    const change = () => editLimit(column.id, found.limit === null ? "" : String(found.limit));
    const number = !found.steer ? h("span", {class: "column-limit-word"}, found.word)
      : h("button", {type: "button", class: "column-limit-word", "data-focus": `limit:${column.id}`, ...named(`Change the limit of ${column.label}: ${found.word}`, `${found.hint}; a click changes the limit here`), on: {click: change}}, found.word);
    return h("span", {class: "column-limit", "data-limit": found.known ? found.word : null, "data-over": String(found.full), "data-tip": found.hint}, h("span", {class: "column-works"}, found.works === null ? "–" : String(found.works)), found.known ? [" of ", editing ? limitField(column) : number] : null);
  }

  /**
   * @param {Object} column a column of BoardRules.layout() with its name revealed().
   * @param {boolean} folded whether it is a strip.
   * @returns {HTMLElement} its head: a button with its name that folds and opens it, and columnLimit().
   */
  function columnHead(column, folded) {
    const glyph = Object.hasOwn(KANBAN_COLUMN_ICONS, column.id) ? KANBAN_COLUMN_ICONS[column.id] : "bi-tag";
    return h("h3", {class: "task-column group-title", "data-column": column.id, "data-folded": String(folded)},
      h("button", {type: "button", class: "column-fold", "aria-expanded": String(!folded), "data-focus": `column:${column.id}`, "data-tip": `${column.label}: ${column.count} cards; a click ${folded ? "opens" : "folds"} it`, on: {click: () => flipColumn(column, folded)}},
        icon(glyph), h("span", {class: "column-name"}, column.label)), columnLimit(column));
  }
