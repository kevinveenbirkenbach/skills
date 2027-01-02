  const BACKLOG_ORDER = "kanban.backlog";
  const BACKLOG_MARKS = {issue: "bi-record-circle", document: "bi-file-text", package: "bi-box-seam"};
  const backlog = {opened: new Set(), ticked: new Set(), sent: false, bound: false};

  /**
   * @returns {Object|null} the backlog of /api/board (497), null while the host has not looked yet.
   */
  function backlogList() {
    const view = steerView();
    return view && view.backlog ? view.backlog : null;
  }

  const backlogQueue = () => {
    const list = backlogList();
    return list ? Backlog.order(list.points, ViewStore.get(BACKLOG_ORDER)) : [];
  };

  /**
   * @returns {boolean} whether the board has the column: only the merged board that shows every column has it.
   */
  const backlogShown = () => backlogList() !== null && opView.view === BoardSources.MERGED && !kanban.running && !kanban.stale && !kanban.only;

  /**
   * @returns {Object[]} the rows of the points the Tasks filter lets through, none without backlogShown().
   */
  function backlogRows() {
    if (!backlog.bound) {
      backlog.bound = true;
      ViewStore.on(BACKLOG_ORDER, redrawTasks);
    }
    return backlogShown() ? shownSource(backlogQueue().map(Backlog.rowOf)) : [];
  }

  /**
   * @param {Object[]} cards the cards of every other source.
   * @returns {Object} {points, others}: the rows of backlogRows(), which have no worker yet, so the filter by worker
   * leaves them, and the cards without those of an issue among the points, so an issue stands on the board once.
   */
  function besideBacklog(cards) {
    const points = backlogRows();
    const shown = new Set(points.filter((row) => row.point.kind === "issue").map((row) => row.url));
    return {points, others: cards.filter((row) => row.kind !== "issue" || Kanban.flowColumn(row) !== "open" || !shown.has(row.url))};
  }

  /**
   * @param {Object} flow what BoardRules.layout() returns.
   * @param {string} lanes the lanes the board shows.
   * @returns {Object} Backlog.seated() of it, with the lanes that are folded.
   */
  function backlogSeated(flow, lanes) {
    const {lanes: shut} = boardFold();
    return Backlog.seated(flow, backlog.opened, (lane) => Object.hasOwn(shut, laneKey(lanes, {id: lane})));
  }

  /**
   * @param {string} id a point.
   * @param {Object} to where it goes, as Backlog.moved() takes it.
   * @param {string} focus the control that has the focus afterwards.
   * Keeps the new order in the view store of the hub, so it stands after the next look and after a restart.
   */
  async function backlogMove(id, to, focus) {
    kanban.focus = focus;
    const points = backlogList().points;
    if (!(await ViewStore.update(BACKLOG_ORDER, (placed) => Backlog.moved(points, placed, id, to)))) {
      toast("The order of the backlog was not kept", [ViewStore.error()], false);
    }
  }

  /**
   * @param {string} lane the id of the lane of the board, which is one of the queue only while the board shows those.
   * @param {Object} point the point under the pointer, null for the free part of a cell.
   * @returns {Object} the dragover and drop handlers that take a point of the backlog.
   */
  function backlogDrops(lane, point) {
    const taken = () => kanban.dragging && kanban.dragging.mode === Backlog.COLUMN && ([Backlog.PRIORITY, Backlog.REGULAR].includes(lane) || point !== null);
    return {
      dragover: (event) => taken() && event.preventDefault(),
      drop: (event) => {
        if (taken()) {
          event.preventDefault();
          event.stopPropagation();
          const {task} = kanban.dragging;
          kanban.dragging = null;
          if (point === null || point.id !== task) {
            backlogMove(task, point === null ? {lane} : {lane: point.lane, before: point.id}, `card:${Backlog.COLUMN}:${task}`);
          }
        }
      },
    };
  }

  function backlogMenu(point, label) {
    const queue = backlogQueue();
    const focus = `backlog-move:${point.id}`;
    const step = (by, glyph, word) => {
      const to = Backlog.step(queue, point.id, by);
      return to ? menuItem(glyph, word, () => backlogMove(point.id, to, focus), `${label}: ${word}`) : null;
    };
    const front = point.place === 1 && point.lane === Backlog.PRIORITY ? null : menuItem("bi-chevron-bar-up", "To the front", () => backlogMove(point.id, {lane: Backlog.PRIORITY, before: queue[0].lane === Backlog.PRIORITY ? queue[0].id : null}, focus), `${label}: first of all, in the Priority lane`);
    return h("details", {class: "menu kanban-menu", on: {toggle: floatMenu, click: (event) => event.stopPropagation(), keydown: (event) => event.stopPropagation()}},
      h("summary", {...named(`Move ${label}`, `Move ${label} in the backlog`), "data-focus": focus}, icon("bi-three-dots-vertical")),
      h("div", {class: "menu-box"}, h("div", {class: "actions", role: "group", "aria-label": "Place"}, front, step(-1, "bi-arrow-up", "One up"), step(1, "bi-arrow-down", "One down"),
        menuItem("bi-arrow-counterclockwise", "Back to its own place", () => backlogMove(point.id, {lane: Backlog.REGULAR}, focus), `${label}: where the host puts it`))));
  }

  /**
   * @param {Object} point a point.
   * @param {string} label what it is called.
   * @returns {HTMLElement} its tick for a round of remote agents; of a private one the words that its work stays on the
   * laptop.
   */
  function backlogTick(point, label) {
    if (point.private) {
      return h("span", {class: "backlog-sign backlog-private", role: "img", ...named(`${label}: private, its work stays on the laptop`, "Private repository: its work stays on the laptop, so no round of remote agents takes it")}, icon("bi-lock-fill"), "Private");
    }
    const change = (event) => {
      backlog.ticked[event.target.checked ? "add" : "delete"](point.id);
      kanban.focus = `tick:${point.id}`;
      redrawTasks();
    };
    return h("input", {type: "checkbox", class: "backlog-tick", checked: backlog.ticked.has(point.id), "data-focus": `tick:${point.id}`, ...named(`Take ${label} into a round`, `Take ${label} into a round of remote agents`), on: {change}});
  }

  /**
   * @param {Object} row a point of the backlog as Backlog.rowOf() makes it.
   * @param {string} lane its lane id.
   * @param {string} column its column.
   * @returns {HTMLElement} its card: tick, place, number and repository, ticked boxes, area, and its title as the link.
   */
  function backlogPoint(row, lane, column) {
    const {point} = row;
    const name = Backlog.nameOf(point);
    const label = revealed(`${name} of ${point.repo}`);
    const title = revealed(point.title);
    const [owner, repository] = point.repo.split("/");
    const open = openAttrs(row);
    const boxes = point.kind === "document" ? h("span", {class: "backlog-sign backlog-boxes", role: "img", ...named(`${point.ticked} of ${point.boxes} boxes ticked`)}, icon("bi-check2-square"), `${point.ticked}/${point.boxes}`) : null;
    const facts = [["Place", `${point.place} of the queue`], ["Area", point.area], ["Repository", point.repo], ["Point", name], ...(point.kind === "document" ? [["Boxes", `${point.ticked} of ${point.boxes} ticked`]] : []), ...(point.since ? [["Since", absolute.format(stampOf(point.since))]] : [])];
    return stateTint(h("li", {class: "task-card kanban-card backlog-card", "data-lane": lane, "data-column": column, "data-point": point.id, "data-place": String(point.place), "data-private": String(point.private), "data-tip": `${label}: ${title}`, draggable: "true", ...open,
      on: {...open.on, ...backlogDrops(lane, point), dragstart: (event) => {
        event.stopPropagation();
        kanban.dragging = {task: point.id, mode: Backlog.COLUMN};
        event.dataTransfer.setData(KANBAN_DRAG, point.id);
        event.dataTransfer.effectAllowed = "move";
      }, dragend: () => {
        kanban.dragging = null;
      }}},
    h("div", {class: "head-row"}, backlogTick(point, label), h("span", {class: "backlog-place", role: "img", ...named(`Place ${point.place}`)}, String(point.place)), icon(BACKLOG_MARKS[point.kind]),
      h("code", {class: "task-id"}, point.number === null ? null : `${point.kind === "issue" ? "#" : ""}${point.number} `, h("span", {class: "backlog-owner"}, revealed(`${owner}/`)), revealed(repository)), boxes, backlogMenu(point, label)),
    h("div", {class: "kanban-title", "data-full": title}, h("span", {class: "backlog-area", role: "img", ...named(`Area ${revealed(point.area)}`)}, revealed(point.area)),
      point.url ? h("a", {class: "backlog-link", href: point.url, target: "_blank", rel: "noopener noreferrer", draggable: "false"}, title) : h("span", {class: "backlog-link"}, title)),
    h("div", {class: "kanban-more", hidden: open["data-open"] === "false"}, meta(facts))), KANBAN_STATES.find((entry) => entry.key === "queued"));
  }

  function backlogGroup(row) {
    const flip = () => {
      backlog.opened[row.open ? "delete" : "add"](row.key);
      kanban.focus = `backlog-group:${row.key}`;
      redrawTasks();
    };
    return h("li", {class: "task-card backlog-group", "data-group": row.key}, h("button", {type: "button", class: "backlog-fold", "aria-expanded": String(row.open), "data-focus": `backlog-group:${row.key}`, "data-tip": `${row.title}: ${row.count} more; a click ${row.open ? "folds" : "opens"} them`, on: {click: flip}},
      icon(row.open ? "bi-chevron-down" : "bi-chevron-right"), h("span", {class: "backlog-group-name"}, row.title), counter(row.count)));
  }

  /**
   * @returns {HTMLElement} the age of the list, why the last look brought none, what it leaves out, and the notices of
   * scanners and failed runs, which are numbers only.
   */
  function backlogNote() {
    const list = backlogList();
    const number = (value) => (value === null ? "?" : value.toLocaleString("en-GB"));
    const age = list.t === null ? "No look has worked yet" : ["Looked ", when(list.t)];
    const tip = list.error ? `The last look failed, so the list stays as it was: ${list.error}` : "A program on this computer looks every half hour";
    const homeless = list.homeless ? `. Finished packages that name no repository are not shown: ${list.homeless}` : "";
    return h("li", {class: "task-card backlog-note", "data-stale": String(Boolean(list.error)), "data-tip": revealed(`${tip}${homeless}`)},
      h("span", {class: "backlog-age"}, icon(list.error ? "bi-exclamation-triangle" : "bi-clock-history"), age, list.error ? "; no look has worked since" : null, list.unread ? `, ${list.unread} documents follow` : null,
        list.homeless ? `, ${list.homeless} not shown` : null),
      h("span", {class: "backlog-numbers"}, h("span", {"data-number": "scanners"}, "Scanner notices ", h("b", {}, number(list.scanners))), h("span", {"data-number": "failed"}, "Failed runs ", h("b", {}, number(list.failed)))));
  }

  /**
   * @param {Object} row a row of the backlog's cells.
   * @param {string} lane its lane id.
   * @param {string} column its column.
   * @returns {HTMLElement} a point, the head of a group or the note on the list.
   */
  function backlogCard(row, lane, column) {
    if (row.kind === Backlog.NOTE) {
      return backlogNote();
    }
    return row.kind === Backlog.GROUP ? backlogGroup(row) : backlogPoint(row, lane, column);
  }

  const backlogTicked = () => backlogQueue().filter((point) => backlog.ticked.has(point.id) && !point.private);

  /**
   * @returns {HTMLElement|null} while points are ticked: how many, and the button that opens the card of the round.
   */
  function backlogBar() {
    const ticked = backlogTicked();
    if (!ticked.length) {
      return null;
    }
    const none = () => {
      backlog.ticked.clear();
      redrawTasks();
    };
    return h("div", {class: "backlog-bar", role: "group", "aria-label": "Round from the backlog"}, h("span", {"aria-live": "polite"}, `${ticked.length} ${ticked.length === 1 ? "point" : "points"} ticked`),
      h("button", {type: "button", class: "btn small primary", "data-focus": "backlog-round", "data-tip": "Opens one card with the tasks, the cost and the probable end; nothing is sent yet", on: {click: backlogRound}}, icon("bi-cloud"), "Round of remote agents"),
      h("button", {type: "button", class: "btn small ghost", "data-focus": "backlog-none", on: {click: none}}, "Untick all"));
  }

  /**
   * @param {number} count the tasks of the round.
   * @returns {string[][]} [label, words] on its cost and its probable end, from the remote agents that ended and the use
   * of the accounts.
   */
  function backlogCost(count) {
    const {lanes, queue, use} = cloudBoard.data;
    const places = queue ? queue.places : null;
    const {hours, of, end} = Backlog.estimate(lanes, places, count, nowSeconds());
    const known = (use || []).filter((account) => account.week !== null);
    const free = places === null ? "nobody knows how many places are free" : "no place is free now";
    return [
      ["Cost", hours === null ? `Not known yet: only ${of} remote agents have ended` : `About ${hours.toFixed(1)} agent hours, by the median of the last ${of} remote agents`],
      ["Accounts", known.length ? known.map((account) => `${account.label} at ${account.week} % of its week`).join(", ") : "Nobody measured their use"],
      ["Probable end", end !== null ? absolute.format(stampOf(end)) : hours === null ? "Not known yet" : `Not known: ${free}`],
    ];
  }

  /**
   * @returns {void} the one card of the round is open: its tasks, its cost and its probable end. Its button signs a call
   * to the chairman, who writes the briefs; the points stay in the backlog until a brief names them. While nobody holds
   * the chair no card opens and the ticks stay.
   */
  function backlogRound() {
    const tasks = Backlog.tasksOf(backlogTicked());
    const desk = Organigram.chairman(state.claims);
    if (desk === "") {
      toast("No round was opened", ["Nobody holds the chair, and the chairman writes the briefs. Appoint one on the page Agents, then open the round again."], false);
      return;
    }
    const send = async (event) => {
      if (backlog.sent) {
        return;
      }
      const button = event.currentTarget;
      backlog.sent = true;
      button.disabled = true;
      const sent = await rejectSigned([{to: desk, class: "call", text: Backlog.orderText(tasks), upload: "", voice: ""}]);
      backlog.sent = false;
      button.disabled = false;
      if (sent) {
        backlog.ticked.clear();
        redrawTasks();
        closeSheet();
      }
    };
    const rows = tasks.map((task) => h("li", {class: "backlog-task"}, h("strong", {}, revealed(task.repo)), task.points.length > 1 ? pill(`${task.points.length} small issues, one task`, "neutral") : null,
      h("ul", {}, task.points.map((point) => h("li", {}, revealed(`${Backlog.nameOf(point)}: ${point.title}`))))));
    openSheet("Round from the backlog", h("div", {class: "backlog-round"}, h("p", {}, `${tasks.length} ${tasks.length === 1 ? "task" : "tasks"} for remote agents`), h("ol", {class: "backlog-tasks"}, rows),
      h("dl", {class: "backlog-cost"}, backlogCost(tasks.length).map(([label, words]) => h("div", {"data-fact": label}, h("dt", {}, label), h("dd", {}, words)))),
      h("p", {class: "muted"}, revealed(`Your passkey signs a call to ${desk}, who writes the briefs and proposes the waiting list. No agent starts before you approve that list.`)),
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small ghost", on: {click: closeSheet}}, "Cancel"), h("button", {type: "button", class: "btn small primary", "data-round-send": "", on: {click: send}}, icon("bi-key"), "Sign and send"))));
    document.querySelector("#sheet [data-round-send]").focus();
  }
