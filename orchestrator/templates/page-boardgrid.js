  const TASK_DROPS = {queued: "queued", laptop: "running", done: "done"};
  const SOURCE_DROPS = {laptop: "running", remote: "running"};
  const boardRooms = new Map();

  const boardNarrow = () => stripNarrow.matches;

  /**
   * @returns {Object} {prefix, redraw} of the board where it is drawn now: on the Tasks page its keys carry no prefix;
   * anywhere else, such as a Home tile, they carry the screen, so a tile and the page never share a page or a size.
   */
  const boardHost = () => (ui.screen === "tasks" ? {prefix: "", redraw: redrawTasks} : {prefix: `${ui.screen}:`, redraw: drawHome});

  /**
   * @param {number} open how many columns are open.
   * @returns {Object} {height, width} below the heads and of an open column, as last measured, else by the window.
   */
  function boardRoom(open) {
    const {prefix} = boardHost();
    const found = boardRooms.has(prefix) ? boardRooms.get(prefix) : {height: window.innerHeight - 200, whole: window.innerWidth - 48, strips: 0};
    return {height: found.height, width: (found.whole - found.strips) / Math.max(1, open)};
  }

  /**
   * @param {HTMLElement} box the drawn board, whose parent scrolls it.
   * @returns {Object} what boardRoom() reads: the height below its heads, its width and what its strips and gaps take.
   */
  function measuredRoom(box) {
    const strips = [...box.querySelectorAll('.task-column[data-folded="true"]')].reduce((sum, node) => sum + node.offsetWidth, 0);
    const gaps = box.querySelectorAll(".task-column").length * BoardRules.LANE.between + 2 * BoardRules.CARD.pad;
    return {height: box.parentElement.clientHeight - box.querySelector(".kanban-head").offsetHeight, whole: box.clientWidth, strips: boardNarrow() ? 2 * BoardRules.CARD.pad : strips + gaps};
  }

  const CARD_OF = {agent: (row, lane, column, cards) => kanbanCard(row, lane, column, cards), github: (row, lane, column) => githubBoardCard(row, lane, column), [Waits.SOURCE]: (row, lane, column) => waitsCard(row, lane, column),
    [BoardRules.REMOTE]: (row, lane, column) => remoteBoardCard(row, lane, column), [BoardRules.HELPER]: (row, lane, column) => helperBoardCard(row, lane, column), session: (row, lane, column) => sessionBoardCard(row, lane, column),
    [Backlog.COLUMN]: (row, lane, column) => backlogCard(row, lane, column)};

  const drawnCard = (row, lane, column, cards) => (Object.hasOwn(CARD_OF, Kanban.sourceOf(row)) ? CARD_OF[Kanban.sourceOf(row)] : sourceCard)(row, lane, column, cards);

  function dropTask(lane, column, mode) {
    const {task} = kanban.dragging;
    const rowIn = (rows) => rows.find((one) => one.task === task);
    const hub = rowIn(state.tasks);
    const pin = mode === "priority" && hub ? BoardRules.pinFor(rowIn(Kanban.pending(state.tasks, kanban.staged)), lane.id, hub) : null;
    kanban.dragging = null;
    stageMove(task, [{column: TASK_DROPS[column]}, ...(pin ? [{lane: pin}] : [])]);
  }

  /**
   * @param {Object} lane a BoardRules.layout() lane.
   * @param {string} column a column id.
   * @param {string} mode the lane mode: a drop changes the pin only under priority, and only the task columns take a task;
   * a GitHub or work package card takes every column, dropSrc() writes its mapped status or names why it refuses.
   * @returns {Object} the dragover and drop handlers of a cell or a strip.
   */
  function cellDrops(lane, column, mode) {
    const taken = () => kanban.dragging && (kanban.dragging.mode === "source" || (kanban.dragging.mode === "card" && Object.hasOwn(TASK_DROPS, column)));
    return {
      dragover: (event) => taken() && event.preventDefault(),
      drop: (event) => {
        if (!taken()) {
          return;
        }
        event.preventDefault();
        if (kanban.dragging.mode === "source") {
          const {row} = kanban.dragging;
          kanban.dragging = null;
          dropSrc(row, SOURCE_DROPS[column] || column);
        } else {
          dropTask(lane, column, mode);
        }
      },
    };
  }

  /**
   * @param {Object} lane a BoardRules.layout() lane.
   * @param {Object} column a BoardRules.layout() column.
   * @param {Object} look {folds, plan, cards, mode}: the folded columns, BoardRules.plan() of the lanes, the shown task
   * rows and the lane mode.
   * @returns {HTMLElement} the cell: one page of its cards with their pager; of a folded column only their number.
   */
  function kanbanCell(lane, column, look) {
    const rows = lane.cells[column.id];
    const attrs = {"data-lane": lane.id, "data-column": column.id, "aria-label": revealed(`${lane.label} · ${column.label}`), on: column.id === Backlog.COLUMN ? backlogDrops(lane.id, null) : cellDrops(lane, column.id, look.mode)};
    if (look.folds.has(column.id)) {
      return h("ol", {class: "kanban-cell", "data-folded": "", hidden: boardNarrow(), ...attrs}, rows.length ? h("li", {class: "strip-count"}, String(rows.length)) : null);
    }
    const host = boardHost();
    const size = Object.hasOwn(look.plan.heights, lane.id) ? BoardRules.pageOf(rows.length, look.plan.heights[lane.id], look.plan.across) : 1;
    const paged = pagedRows(`${host.prefix}board:${look.mode}:${lane.id}:${column.id}`, rows, host.redraw, {fixed: size});
    return h("ol", {class: "kanban-cell task-cards", ...attrs}, paged.shown.map((row) => drawnCard(row, lane.id, column.id, look.cards)), paged.pager ? h("li", {class: "kanban-pager"}, paged.pager) : null);
  }

  const laneKey = (mode, lane) => `${mode}:${lane.id}`;

  /**
   * @param {Object} lane a BoardRules.layout() lane.
   * @param {Object[]} columns the BoardRules.layout() columns.
   * @param {Object} look as kanbanCell() takes it, and shut, the keys of the folded lanes.
   * @param {number} index its place on the board, for its DOM id.
   * @returns {HTMLElement} the lane with its toggle and one cell per column; folded it is one line with its number of
   * cards.
   */
  function kanbanLane(lane, columns, look, index) {
    const key = laneKey(look.mode, lane);
    const shut = Object.hasOwn(look.shut, key);
    const id = `kanban-lane-${index}`;
    const name = revealed(lane.label);
    const toggle = h("button", {type: "button", class: "lane-toggle", "aria-expanded": String(!shut), "aria-controls": id, "data-focus": `lane:${key}`, "data-tip": `${name}: ${cardsOf(lane.count)}; a click ${shut ? "opens" : "folds"} the lane`, on: {click: () => flipLane(key, shut)}},
      icon(shut ? "bi-chevron-right" : "bi-chevron-down"), name, counter(lane.count));
    return h("section", {class: "kanban-lane", "data-lane": lane.id, "data-open": String(!shut)}, toggle,
      h("div", {class: "kanban-cells", id, hidden: shut, "--room": shut ? null : `${look.plan.heights[lane.id]}px`}, shut ? null : columns.map((column) => kanbanCell(lane, column, look))));
  }

  /**
   * @param {Object[]} lanes the BoardRules.layout() lanes.
   * @param {string} mode the lane mode, whose page survives redraws.
   * @param {number} height the height below the heads.
   * @returns {Object} pagedRows()'s {shown, pager, page, pageOf, open} of the lanes and their key: as many lanes on a page
   * as fit with one row of cards each, one dot per page named by its lanes; while they take more than one page the lanes
   * without a card leave them; a card dragged over ◀ or ▶ turns the page, so it drops into any lane.
   */
  function boardLanes(lanes, mode, height) {
    const host = boardHost();
    const key = `${host.prefix}board-lanes:${mode}`;
    const spare = (lane) => !Object.values(lane.cells).some((cell) => cell.length);
    const paging = {fixed: BoardRules.lanesIn(height), spare, drag: () => Boolean(kanban.dragging), label: (page) => page.map((lane) => lane.label).join(", ")};
    return {key, ...pagedRows(key, lanes, host.redraw, paging)};
  }

  /**
   * @param {Object[]} lanes the lanes of the shown page.
   * @param {Set<string>} folds the folded columns.
   * @param {Object} shut the keys of the folded lanes.
   * @param {string} mode the lane mode.
   * @returns {Object[]} the lanes as BoardRules.plan() takes them.
   */
  function planned(lanes, folds, shut, mode) {
    return lanes.map((lane) => ({id: lane.id, open: !Object.hasOwn(shut, laneKey(mode, lane)), fullest: Math.max(0, ...Object.entries(lane.cells).filter(([column]) => !folds.has(column)).map(([, rows]) => rows.length))}));
  }

  /**
   * @returns {Function} puts the focus on its first run, once the redrawn board is in the page, on the control
   * kanban.focus names, else on the limit somebody types, else, where keepFocus() found no place for it, on the control
   * or card that had it, or on the first head.
   */
  function boardFocus() {
    const active = document.activeElement;
    const held = active && active.closest("#main .kanban") ? active.closest("[data-focus]") : null;
    const typing = held !== null && held.matches(".column-limit-field");
    const asked = kanban.focus !== null || typing;
    let due = kanban.focus === null && held ? held.dataset.focus : kanban.focus;
    return (box) => {
      const now = document.activeElement;
      const name = due;
      due = null;
      if (name === null || (now && now !== document.body && now !== active && !(asked && box.contains(now)))) {
        return;
      }
      kanban.focus = null;
      const found = [...box.querySelectorAll("[data-focus]")].find((node) => node.dataset.focus === name) || box.querySelector(".column-fold");
      if (found) {
        found.focus({preventScroll: true});
      }
      if (boardSteer.edit === null || found !== box.querySelector(".column-limit-field")) {
        return;
      }
      if (boardSteer.edit.fresh) {
        boardSteer.edit.fresh = false;
        found.select();
      } else if (typing) {
        found.value = boardSteer.edit.text;
        found.setSelectionRange(held.selectionStart, held.selectionEnd);
      }
    };
  }

  /**
   * @param {HTMLElement} box the scrolling frame of the board, before it is in the page.
   * @param {Function} settle runs once it is there and after each change of its size.
   * Watches it until it leaves the page; fadeSwap() may insert it late, and Chrome first reports it unplaced at 0×0.
   */
  function watchBoard(box, settle) {
    let attached = false;
    const watch = new ResizeObserver(() => {
      if (box.isConnected) {
        attached = true;
        settle();
      } else if (attached) {
        watch.disconnect();
      }
    });
    watch.observe(box);
  }

  /**
   * @param {Object} flow BoardRules.layout().
   * @param {Object[]} tasks the shown task rows.
   * @param {string} mode the lane mode.
   * @returns {Object} {frame, pager}: the board, heads above lanes, in the room it has; once in the page it measures that
   * room and draws again when more or fewer cards fit than it assumed.
   */
  function boardGrid(flow, tasks, mode) {
    const {lanes: shut, ...kept} = boardFold();
    const columns = flow.columns.map((column) => ({...column, label: revealed(column.label)}));
    const folds = BoardRules.foldedColumns(columns, kept, boardNarrow());
    const open = columns.length - folds.size;
    const layoutOf = () => {
      const room = boardRoom(open);
      const paged = boardLanes(flow.lanes, mode, room.height);
      return {paged, plan: BoardRules.plan(planned(paged.shown, folds, shut, mode), room)};
    };
    const {paged, plan} = layoutOf();
    const look = {folds, plan, cards: tasks, mode, shut};
    const {CARD, LANE} = BoardRules;
    const tracks = boardNarrow() ? "minmax(0, 1fr)" : columns.map(({id}) => (folds.has(id) ? "max-content" : "minmax(0, 1fr)")).join(" ");
    const box = h("div", {class: "kanban", "data-columns": String(columns.length), "data-lanes": mode, "data-paged": paged.key, "--tracks": tracks, "--card-h": `${CARD.height}px`, "--card-w": `${CARD.width}px`, "--card-gap": `${CARD.gap}px`, "--cell-pad": `${CARD.pad}px`,
      "--toggle-h": `${LANE.toggle}px`, "--lane-gap": `${LANE.gap}px`, "--between": `${LANE.between}px`, "--pager-h": `${CARD.pager}px`},
    h("div", {class: "kanban-head"}, columns.map((column) => columnHead(column, folds.has(column.id)))),
    paged.shown.map((lane) => kanbanLane(lane, columns, look, flow.lanes.indexOf(lane))), s("svg", {class: "kanban-lines", "aria-hidden": "true"}), h("div", {class: "kanban-edges"}));
    const lanePage = new Map(flow.lanes.flatMap((lane) => Object.values(lane.cells).flat().map((row) => [row.task, lane])));
    const away = paged.pageOf ? {page: paged.page, open: paged.open, pageOf: (task) => (lanePage.has(task) ? paged.pageOf(lanePage.get(task)) : -1)} : null;
    const refocus = boardFocus();
    const {prefix, redraw} = boardHost();
    const frame = h("div", {class: "kanban-scroll"}, box);
    let edge = edgeOf(document.activeElement);
    kanban.relink = () => {
      kanbanLines(box, tasks, away, edge);
      edge = null;
    };
    watchBoard(frame, () => {
      refocus(box);
      if (frame.clientHeight) {
        boardRooms.set(prefix, measuredRoom(box));
      }
      kanban.relink();
      if (JSON.stringify(layoutOf().plan) !== JSON.stringify(plan)) {
        window.requestAnimationFrame(() => box.isConnected && redraw());
      }
    });
    return {frame, pager: paged.pager};
  }
