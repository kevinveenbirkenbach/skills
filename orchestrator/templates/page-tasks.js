  const TASK_STATUS = {queued: ["waiting", "info"], running: ["running", "ok"], blocked: ["blocked", "bad"], done: ["done", "neutral"], stopped: ["stopped", "neutral"], awaiting: ["waiting for a grant", "warn"]};
  const TASK_COLUMNS = Kanban.COLUMNS;
  const TASK_KINDS = {command: ["Command", "bad"], hotfix: ["Hotfix", "warn"], queue: ["Queue job", "teal"]};
  const TASK_FILTERS = [
    ["all", "All", "bi-list-check", () => true],
    ["open", "Open", "bi-play-circle", (row) => !row.ended],
    ["work", "Open work", "bi-pencil-square", (row) => row.open_work.length > 0],
    ["operator", "Waits on Operator", "bi-person-raised-hand", null],
    ["grant", "Waiting for a grant", "bi-hourglass-split", (row) => row.kind === "queue" && row.status === "awaiting"],
    ["ended", "Ended", "bi-check2-circle", (row) => row.ended],
  ];
  const ROLE_TONES = {R: "ok", A: "violet", S: "info", C: "warn", I: "neutral"};
  const ROLE_WORDS = {R: "Responsible", A: "Accountable", S: "Supportive", C: "Consulted", I: "Informed"};
  const MATRIX_PARTIES = 40;
  const taskView = {filter: "all", q: "", dom: null, sig: "", sort: "prio", descending: false, forecast: "always", scope: "all", picked: new Set(), plan: null, bulk: null};
  const ETA_HINTS = {
    true: "ETA: its start, or for a task not yet started now or the latest ETA of its predecessors, plus the forecast length of the estimation mode",
    false: "ETA: the end of the ended task",
  };

  const branchOf = (row) => row.worktree_branch || (row.branch !== "-" ? row.branch : "");
  const titleOf = (row) => revealed(row.title !== "-" ? row.title : row.task);
  const openJobs = (task) => state.jobs.filter((job) => job.kind === "task" && job.task === task && (job.status === "queued" || job.status === "running"));

  function taskStatus(row) {
    const [label, tone] = Object.hasOwn(TASK_STATUS, row.status) ? TASK_STATUS[row.status] : [row.status, "neutral"];
    return pill(label, tone);
  }

  function taskBadges(row, withStatus) {
    const [kindName, kindTone] = Object.hasOwn(TASK_KINDS, row.kind) ? TASK_KINDS[row.kind] : [null, null];
    const score = row.wsjf;
    return [
      kindName ? pill(kindName, kindTone) : null,
      withStatus ? taskStatus(row) : null,
      row.total ? pill(`KR ${row.met}/${row.total}`, row.met === row.total ? "ok" : "info") : null,
      row.prio !== null ? h("span", {class: "pill", "data-tone": "violet", title: "pinned priority"}, `Prio ${row.prio}`) : null,
      score ? h("span", {class: "pill", "data-tone": "teal", title: `WSJF: business value ${score.value} / complexity ${score.complexity}`}, `WSJF ${score.score}`) : null,
      openJobs(row.task).length ? pill("Change at the runner", "warn") : null,
    ];
  }

  function roleSummary(row) {
    const holders = (letter) => Object.entries(row.roles).filter(([, letters]) => letters.includes(letter)).map(([party]) => party);
    return ["R", "A"].map((letter) => (holders(letter).length ? h("span", {title: ROLE_WORDS[letter]}, `${letter}: ${holders(letter).join(", ")}`) : null));
  }

  function taskPlace(row) {
    if (row.kind === "queue") {
      const outcome = !row.ended ? null : row.queue.exit !== null ? ` · exit ${row.queue.exit}` : " · ended without an exit code";
      return h("span", {}, `${row.queue.kind} for ${row.queue.parent} · queued `, when(row.queue.enqueued), outcome);
    }
    const place = row.worktree || (row.workdir !== "-" ? row.workdir : "");
    return place ? h("code", {title: row.repo || place}, place) : null;
  }

  function opener(row) {
    return h("button", {type: "button", class: "linkish", title: `Open ${row.task}`, on: {click: () => taskSheet(row.task)}}, row.kind === "command" ? h("code", {}, titleOf(row)) : titleOf(row));
  }

  /**
   * @param {Object} row a row of state.tasks.
   * @returns {HTMLElement|null} the held command in smaller type below a titled queue job's headline (130), null for
   * every other row.
   */
  function jobCommand(row) {
    const command = Kanban.commandOf(row);
    return command ? commandChip(command, "job-cmd") : null;
  }

  const etaOf = () => Plan.etas(state.tasks, state.task_edges, {now: state.now, estimation: settings.estimation});

  function etaMark(found) {
    const known = Boolean(found) && found.eta !== null;
    const forecast = Boolean(found) && found.forecast;
    return h("span", {class: "task-eta", "data-eta": known ? String(found.eta) : "", "data-start": found && found.start !== null ? String(found.start) : "", "data-forecast": String(forecast), title: ETA_HINTS[forecast]},
      icon("bi-flag"), "ETA ", known ? absolute.format(stampOf(found.eta)) : "–");
  }

  /**
   * @param {Object} row a row of state.tasks.
   * @param {Object} eta its entry of etaOf().
   * @param {Object[]} [waiting] the operator rows that hang under it (234): its 🙋 badge opens them below.
   * @returns {HTMLElement} its row of the list.
   */
  function taskItem(row, eta, waiting) {
    const under = waitsUnder(row.task, waiting);
    const classes = ["task-row", row.open_work.length ? "open-work" : "", under.badge ? "has-waits" : "", row.ended ? "ended" : "", taskWorking(row, Kanban.marks(row, markSources())) ? "is-working" : ""].filter(Boolean).join(" ");
    const pick = row.editable ? h("input", {type: "checkbox", class: "task-pick", "aria-label": `Select ${row.task}`, title: `Select ${row.task} for a bulk business value`, checked: taskView.picked.has(row.task), on: {change: (event) => pickTask(row.task, event.target.checked)}}) : null;
    return h("li", {class: classes, "data-task": row.task, "data-item": `task:${row.task}`, "data-kind": row.kind, "data-status": row.status},
      h("div", {class: "head-row"}, pick, h("code", {class: "task-id"}, row.task), under.badge, taskBadges(row, true), h("span", {class: "spacer"}), etaMark(eta),
        row.editable ? iconBtn("bi-sort-numeric-down", "Priority", "btn small soft", () => taskSheet(row.task), `Priority and WSJF of ${row.task}: pin or estimate, signed with the passkey`) : null),
      row.kind === "command" ? codeBox(`task:${row.task}`, "closed", [h("div", {class: "command"}, opener(row))], titleOf(row), [], null) : opener(row),
      jobCommand(row),
      row.objective !== "-" ? h("div", {class: "muted"}, `Objective: ${row.objective}`) : null,
      h("div", {class: "task-meta"}, row.worker !== "-" ? h("span", {class: "who"}, agentLink(row.worker)) : null, roleSummary(row), taskPlace(row)),
      flowLine(row.flow, branchOf(row)),
      workChips(row.open_work),
      under.list);
  }

  function roleLetters(letters) {
    return [...letters].map((letter) => h("span", {class: "letter", "data-tone": ROLE_TONES[letter], title: ROLE_WORDS[letter]}, letter));
  }

  function taskMatrix(rows) {
    const parties = [...new Set(rows.flatMap((row) => Object.keys(row.roles)))].sort((a, b) => Number(a !== HUMAN) - Number(b !== HUMAN) || a.localeCompare(b, "en"));
    if (!parties.length) {
      return emptyState("No roles", "None of the shown tasks names R, A, S, C or I.");
    }
    const columns = parties.slice(0, MATRIX_PARTIES);
    const legend = h("div", {class: "legend"}, Object.entries(ROLE_WORDS).map(([letter, word]) => h("span", {}, roleLetters(letter), word)),
      parties.length > columns.length ? h("span", {class: "muted"}, `${parties.length - columns.length} more parties not shown`) : null);
    const head = h("thead", {}, h("tr", {}, h("th", {scope: "col"}, "Task"), columns.map((party) => h("th", {scope: "col", title: party}, h("span", {class: "party"}, party)))));
    const found = waitsPlan();
    const count = (task) => found.ids.filter((id) => found.parent[id] === task).length;
    const mark = (row) => (found.ids.includes(row.task) ? [wavingHand(`${row.task} waits on you`), pill("Waits on you", "warn")]
      : count(row.task) ? h("span", {class: "pill waits-badge", "data-tone": "warn", "data-waits": String(count(row.task))}, wavingHand(`${count(row.task)} waiting on you under ${row.task}`), String(count(row.task))) : null);
    const line = (row) => h("tr", {"data-task": row.task, class: [row.open_work.length ? "open-work" : "", found.ids.includes(row.task) ? "waits-row" : ""].filter(Boolean).join(" ") || null},
      h("th", {scope: "row"}, h("div", {class: "matrix-task"}, mark(row), h("code", {class: "task-id"}, row.task), opener(row))),
      columns.map((party) => {
        const letters = Object.hasOwn(row.roles, party) ? row.roles[party] : "";
        return h("td", {title: letters ? `${party}: ${letters}` : null}, roleLetters(letters));
      }));
    const table = h("table", {class: "matrix", "aria-label": "RASCI matrix: tasks by parties"}, head, h("tbody", {}, rows.map(line)));
    return h("div", {class: "matrix-box"}, h("div", {class: "matrix-scroll"}, table), legend);
  }

  function taskModel3d() {
    const rows = shownTasks();
    const ids = new Set(rows.map((row) => row.task));
    const starts = new Map(Plan.bars(rows, state.task_edges, {now: state.now, estimation: settings.estimation, forecast: "always"}).map((bar) => [bar.task, bar.start]));
    const toneOf = (row) => TONE_ROLES[Object.hasOwn(TASK_STATUS, row.status) ? TASK_STATUS[row.status][1] : "neutral"];
    return {
      nodes: rows.map((row) => ({id: row.task, kind: "task", label: `${row.task} · ${titleOf(row)}`, tone: toneOf(row), glow: row.status === "running", depth: 0, ts: starts.get(row.task), parent: null})),
      links: state.task_edges.filter((edge) => ids.has(edge.from) && ids.has(edge.to) && edge.from !== edge.to).map((edge) => ({source: edge.from, target: edge.to, kind: edge.kind})),
    };
  }

  function taskSelect(id, anchor, closed) {
    const row = state.tasks.find((entry) => entry.task === id);
    if (!row) {
      return;
    }
    const at = (ts) => (ts === null ? "" : absolute.format(stampOf(ts)));
    const open = h("button", {type: "button", class: "btn small soft", ...named("Open task", `Open ${row.task}: priority, WSJF, RASCI and signed changes`), on: {click: () => {
      closePopup();
      taskSheet(row.task);
    }}}, icon("bi-box-arrow-up-right"), "Open");
    openPopup(row.task, [popupHead(icon(Nav.ICONS.tasks), titleOf(row), h("code", {class: "task-id"}, row.task)), h("div", {class: "popup-body"},
      h("div", {class: "states"}, taskBadges(row, true)), meta([["Worker", row.worker], ["Branch", branchOf(row)], ["Start", at(row.start)], ["End", at(row.end)]]),
      etaMark(etaOf().get(row.task)), h("div", {class: "actions"}, open))], anchor, closed);
  }

  function chooseTaskFilter(id) {
    if (id === "operator") {
      go("inbox", null);
      return;
    }
    adoptTaskQuery(TaskQuery.withValues(taskView.q, "status", id === "all" ? [] : [id]));
    mirrorTaskQuery();
    if (ui.screen === "inbox") {
      go("tasks", null);
    } else {
      drawTasks();
    }
  }

  function resetTaskFilter() {
    kanban.running = false;
    kanban.stale = false;
    taskView.sig = "";
    chooseTaskFilter("all");
  }

  /**
   * @param rows - every task of the register.
   * @param inbox - whether Waits on Operator shows.
   * @returns {HTMLElement[]} the status tabs as one radio group of the Filter menu, each with its count.
   */
  function taskChips(rows, inbox) {
    return TASK_FILTERS.map(([id, label, name, test]) => {
      const total = test ? rows.filter(test).length : waitingCount();
      return h("label", {class: "check task-filter", "data-filter": id, title: `${label}: ${total}`},
        h("input", {type: "radio", name: "task-filter", value: id, checked: inbox ? id === "operator" : id === taskView.filter, on: {change: () => chooseTaskFilter(id)}}),
        icon(name), h("span", {class: "task-filter-word"}, label), counter(total));
    });
  }

  /**
   * @param dom - taskView.dom.
   * @returns {string[]} the names of the active filters: the status tab other than All, and on the board Running and
   * Stale; [] while All shows everything.
   */
  function activeTaskFilters(dom) {
    const [id, label] = TASK_FILTERS.find(([key]) => key === (dom.inbox ? "operator" : taskView.filter));
    const board = !dom.inbox && dom.view === "board";
    return [id === "all" ? "" : label, board && kanban.running ? "Running" : "", board && kanban.stale ? "Stale" : ""].filter(Boolean);
  }

  function clearTaskSearch() {
    taskView.q = "";
    if (taskView.dom && taskView.dom.search) {
      taskView.dom.search.value = "";
    }
    resetTaskFilter();
  }

  /**
   * @param dom - taskView.dom.
   * @returns {HTMLElement} the empty state of a search or filter no task matches: it names the search and the active
   * filters, and its Clear button empties the search and resets the filters, so every task shows again.
   */
  function noTaskState(dom) {
    const note = Plan.emptyNote(taskView.q, activeTaskFilters(dom));
    const box = emptyState("No task", note.text);
    box.classList.add("task-empty");
    if (note.clear) {
      box.append(h("button", {type: "button", class: "btn small", id: "task-empty-clear", ...named("Clear", "Clear: empty the search and reset the filters, every task shows again"), on: {click: clearTaskSearch}}, "Clear"));
    }
    return box;
  }

  /**
   * @param dom - taskView.dom.
   * @returns {HTMLElement[]} the one removable chip naming the active filter (the status tab, and on the board Running
   * and Stale), whose x resets to All with every card shown; [] while All shows everything.
   */
  function taskFilterChip(dom) {
    const [id, , name] = TASK_FILTERS.find(([key]) => key === (dom.inbox ? "operator" : taskView.filter));
    const board = !dom.inbox && dom.view === "board";
    const words = activeTaskFilters(dom).join(" · ");
    if (!words) {
      return [];
    }
    return [h("span", {class: "chip task-filter-chip", id: "task-filter-chip", "data-key": "task-filter-chip", "data-filter": id, role: "group", "aria-label": `Filter: ${words}`, title: `Filter: ${words}`},
      icon(id === "all" ? "bi-funnel" : name), h("span", {class: "task-chip-word"}, words),
      h("button", {type: "button", class: "x", ...named("Reset filter", `Reset filter: back to All${board ? ", every card shown" : ""}`), on: {click: resetTaskFilter}}, icon("bi-x-lg")))];
  }

  const TASK_MENU_KEYS = {"task-actions": (attrs) => keyAttrs("task-actions", attrs)};

  /**
   * @param id - the menu's element id.
   * @param label - the summary's name.
   * @param hint - the summary's tooltip.
   * @param name - the summary's icon.
   * @param parts - the box's sections.
   * @param keyed - whether the summary takes its key of TASK_MENU_KEYS; false on Waits on Operator, a page of its own.
   * @returns {HTMLElement} a details.menu of the Tasks toolbar; above 640 px placeMenuBox() keeps its open box inside
   * the window wherever the bottom bar puts the menu, below it the narrow dock's own rules place the box.
   */
  function taskMenu(id, label, hint, name, parts, keyed) {
    const box = h("div", {class: "menu-box end"}, parts);
    return h("details", {class: "menu task-menu", id, on: {toggle: (event) => event.currentTarget.open && !stripNarrow.matches && placeMenuBox(event.currentTarget, box)}},
      h("summary", keyed ? TASK_MENU_KEYS[id](named(label, hint)) : named(label, hint), icon(name), h("span", {class: "tool-word"}, label), caret()), box);
  }

  const taskSection = (title, ...nodes) => h("section", {class: "task-menu-section"}, h("h3", {}, title), ...nodes);

  /**
   * @param dom - taskView.dom of the board.
   * Moves the groups of kanban.bar to their places: the status pills into the toolbar, the board filters into the
   * Filter menu, the board actions into the Actions menu; an empty board leaves a note in both menus.
   */
  function placeBoardTools(dom) {
    const group = (key) => (kanban.bar ? kanban.bar.querySelector(`[data-tools="${key}"]`) : null);
    const none = () => h("p", {class: "muted"}, "No card matches the filter.");
    const status = group("status");
    const active = document.activeElement;
    const kept = active && active.id && (dom.boardFilters.contains(active) || dom.boardActions.contains(active)) ? active.id : "";
    fadeSwap(dom.status, status ? [...status.children] : []);
    dom.boardFilters.replaceChildren(group("filters") || none());
    dom.boardActions.replaceChildren(group("actions") || none());
    const again = kept ? document.getElementById(kept) : null;
    if (again) {
      again.focus({preventScroll: true});
    }
  }

  /**
   * @returns {HTMLElement} the Match button of every task bar (165), pressed on Match; the task views open from the
   * flyout of the Tasks tab (253).
   */
  function matchButton() {
    const match = ui.screen === "match";
    return h("button", {type: "button", class: "btn small icon-only task-match", ...named("Match"), "aria-pressed": String(match), on: {click: () => go("match", null)}}, icon(Nav.ICONS.match));
  }

  function tasksScreen() {
    const inbox = ui.screen === "inbox";
    const view = ui.views.tasks;
    if (!inbox && view === "queue") {
      return queueScreen();
    }
    const board = !inbox && view === "board";
    const count = h("span", {class: "muted task-count"});
    const search = inbox ? null : h("input", {"data-no-history": "search with its own bookmarks", type: "search", class: "field", placeholder: "Filter: text, or agent:Main status:open -kind:queue …", value: taskView.q, ...keyAttrs("tasks-search", named("Filter tasks", `Filter tasks: plain words search task, title, worker and branch; ${TaskQuery.KEYS.join(", ")} take key:value, a comma is OR, a minus NOT, ( … OR … ) groups`)), on: {input: (event) => setTaskQuery(event.target.value)}});
    const marker = inbox ? null : h("button", {type: "button", class: "btn icon-only task-mark", id: "task-bookmark", "aria-pressed": "false", ...named("Bookmark", "Bookmark: save this filter under a name in the hub settings, for every browser"), on: {click: saveBookmark}}, icon("bi-bookmark-star"));
    const query = h("span", {class: "task-query", role: "group", "aria-label": "Filter tokens"});
    const stage = !inbox && view === "3d" ? h("div", {class: "stage"}) : null;
    const body = inbox ? inboxScreen() : stage ? h("div", {class: "card stage-card tasks-body", "data-panel": "tasks/3d"}, stage) : h("div", {class: "tasks-body", "data-panel": `tasks/${view}`});
    const chip = h("span", {class: "task-chip"});
    const status = h("span", {class: "task-status", role: "group", "aria-label": "Board status"});
    const tools = () => h("div", {class: "task-menu-tools"});
    const [boardFilters, boardActions, undo] = [tools(), tools(), h("div", {class: "task-menu-tools task-undo", "aria-live": "polite"})];
    taskView.dom = {count, body, inbox, view, stage, chip, status, boardFilters, boardActions, search, marker, query};
    taskView.sig = "";
    taskView.plan = null;
    taskView.bulk = null;
    const plan = inbox ? null : planTools(view);
    const viewTools = plan || board ? h("div", {class: "task-menu-tools"}, plan ? plan.view : null, board ? boardFilters : null) : null;
    const filter = filterButton(inbox ? "inbox" : `tasks/${view}`, inbox, () => viewTools);
    const actions = taskMenu("task-actions", "Actions", "Actions: prune stale tasks, apply or discard staged moves, request estimates or choices, undo a signature", "bi-lightning", [
      board ? taskSection("Board", boardActions) : null, plan ? taskSection("Plan", h("div", {class: "task-menu-tools"}, plan.actions)) : null, taskSection("Undo", undo), choiceMenu()], !inbox);
    const bar = boxHead("Tasks", "task-toolbar task-bar", matchButton(), stage ? layoutTools("tasks") : null, search, marker, chip, status, actions, inbox ? null : srcNewButton(), count, board ? PageBar.hidden("tasks", boardEye().root) : null, filter, inbox ? null : query);
    undoView.box = undo;
    drawUndo();
    return h("div", {class: "graph tasks"}, PageBar.tools(inbox ? "inbox" : "tasks", bar), body);
  }

  /**
   * @returns {Object[]} the rows the search field lets through (128): a plain text searches as before, a filter query
   * carries the Status tab as its status: token.
   */
  function shownTasks() {
    const query = TaskQuery.parse(taskView.q);
    const context = taskQueryContext();
    return state.tasks.filter((row) => TaskQuery.matches(query, row, context));
  }

  function drawTasks() {
    const dom = taskView.dom;
    if (!dom) {
      return;
    }
    if (dom.stage) {
      stage3d("tasks", dom.stage);
    }
    const q = taskView.q;
    const sig = JSON.stringify([state.tasks, Waits.open(state.inbox).map((item) => [item.id, item.title, item.command, item.check, item.agent, item.blocked]), openInbox().filter((item) => !item.until).map((item) => item.agent), state.jobs, state.task_edges, state.queue_line, Kanban.queueSig(state.queue_jobs), state.beats, state.runner, settings.estimation, settings.trend, settings.bookmarks, settings.board, settings.openproject, agentNames(), githubView.at, GitHubInbox.hiddenNow(), opView.at, opView.view, Boolean(tree.data), taskView.filter, taskView.sort, taskView.descending, taskView.forecast, taskView.scope, q, waitingCount(), Math.floor(nowSeconds() / 60)]);
    if (sig === taskView.sig) {
      return;
    }
    taskView.sig = sig;
    const rows = state.tasks;
    const editable = new Set(rows.filter((row) => row.editable).map((row) => row.task));
    for (const task of [...taskView.picked]) {
      if (!editable.has(task)) {
        taskView.picked.delete(task);
      }
    }
    syncPlan();
    fadeSwap(dom.chip, taskFilterChip(dom));
    if (!dom.inbox) {
      drawFilterBar(dom);
    }
    mirrorTaskQuery();
    if (dom.inbox) {
      dom.count.textContent = `${rows.length} tasks in the register`;
      return;
    }
    const shown = shownTasks();
    const withGithub = GITHUB_VIEWS.includes(dom.view);
    const github = withGithub ? boardGithub() : [];
    dom.count.textContent = `${shown.length} of ${rows.length} tasks${github.length ? ` · ${github.length} on GitHub` : ""}`;
    if (dom.stage) {
      return;
    }
    const views = {
      list: (found) => {
        const etas = etaOf();
        const laid = waitsLaid(found, found);
        const entry = (row) => (Object.hasOwn(laid.loose, row.task) ? waitsEntry(laid.loose[row.task], false) : taskItem(row, etas.get(row.task), laid.under[row.task]));
        const {shown: page, pager} = pagedRows("tasks/list", Plan.sortRows(laid.rows, taskView.sort, taskView.descending), redrawTasks);
        return laid.rows.length ? [h("ol", {class: "task-list"}, page.map(entry)), pager] : null;
      },
      board: kanbanBoard,
      rasci: taskMatrix,
      gantt: (found) => [found.length ? ganttChart(found) : null, githubTimeline(github), openprojectGantt()],
      burn: (found) => burnChart(rows, found),
      graph: (found) => taskGraph(found, github),
      repos: (found) => repoMatrix(found, github),
    };
    kanban.bar = null;
    const board = dom.view === "board" && (boardOthers().length || Waits.open(state.inbox).length);
    const tasks = shown.length || github.length || board || dom.view === "burn" ? views[dom.view](shown) : noTaskState(dom);
    const nodes = [tasks, ...(dom.view === "list" ? [githubList(github)] : [])].flat().filter(Boolean);
    if (dom.view === "board") {
      placeBoardTools(dom);
    }
    fadeSwap(dom.body, nodes);
  }
