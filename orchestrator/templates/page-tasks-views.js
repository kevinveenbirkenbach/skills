  const BOARD_TONES = {done: "ended", running: "running", changes: "blocked"};
  const GITHUB_VIEWS = ["list", "board", "gantt", "graph", "repos"];
  const githubSort = {key: "age", descending: false};
  const columnWord = (id) => (Kanban.FLOW.find(([key]) => key === id) || [id, id])[1];

  const redrawTasks = () => {
    taskView.sig = "";
    drawTasks();
  };

  /**
   * @returns {Object} {columns, lanes} of the board as the hub settings keep them (127): the shown FLOW ids, every
   * column where the settings name none, and the lane mode, priority where they name none or an unknown one.
   */
  function boardPick() {
    const saved = settings.board || {columns: [], lanes: "priority"};
    const lanes = Kanban.LANE_MODES.some(([id]) => id === saved.lanes) ? saved.lanes : "priority";
    return {columns: Kanban.shownColumns(Array.isArray(saved.columns) ? saved.columns : []), lanes};
  }

  /**
   * @returns {Object[]} the GitHub rows the Tasks filter lets onto the board; asks for a fresh sample once the last
   * is old, [] before the first.
   */
  function boardGithub() {
    needGithub();
    return githubView.data ? shownGithub() : [];
  }

  /**
   * @param {Object} next the board section {columns, lanes} to keep.
   * @param {string} words the toast once the hub stored it.
   * Stores it in the hub settings with the passkey; the board redraws either way, so a declined passkey shows the
   * stored choice again.
   */
  async function saveBoard(next, words) {
    if (await saveSettings({...settings, board: next})) {
      toast(words, ["Kept in the hub settings for every browser."], true);
    }
    redrawTasks();
  }

  function columnsMenu(pick) {
    const preset = Kanban.presetOf(pick.columns);
    const write = (columns, words) => {
      kanban.reveal = false;
      return saveBoard({columns, lanes: pick.lanes}, words);
    };
    const presets = Kanban.PRESETS.map(([id, label, ids]) => h("button", {...named(label, `${label}: show ${ids.map(columnWord).join(", ")}`), type: "button", class: "btn small soft kanban-preset", "data-preset": id,
      "aria-pressed": String(preset === id), on: {click: () => write(ids, `Columns: ${label}`)}}, label));
    const tick = (id) => (event) => {
      const next = event.target.checked ? [...pick.columns, id] : pick.columns.filter((column) => column !== id);
      if (!next.length) {
        event.target.checked = true;
        return;
      }
      write(Kanban.shownColumns(next), `Columns: ${next.length} shown`);
    };
    const boxes = Kanban.FLOW.map(([id, label]) => h("label", {class: "check", "data-column": id},
      h("input", {type: "checkbox", value: id, "data-pick": `column:${id}`, checked: pick.columns.includes(id), on: {change: tick(id)}}), label));
    const hint = `Columns: ${pick.columns.length} of ${Kanban.FLOW.length} shown${preset ? `, preset ${columnPreset(preset)}` : ""}; kept in the hub settings with the passkey`;
    return h("details", {class: "menu kanban-columns", id: "kanban-columns"}, h("summary", keyAttrs("kanban-columns", named("Columns", hint)), icon("bi-layout-three-columns"), h("span", {class: "tool-word"}, "Columns"), counter(pick.columns.length), caret()),
      h("div", {class: "menu-box"}, h("div", {class: "actions", role: "group", "aria-label": "Presets"}, presets), h("div", {class: "kanban-column-picks", role: "group", "aria-label": "Shown columns"}, boxes)));
  }

  const columnPreset = (id) => Kanban.PRESETS.find(([key]) => key === id)[1];

  function lanesPicker(pick) {
    const change = (event) => saveBoard({columns: pick.columns, lanes: event.target.value}, `Lanes: ${Kanban.LANE_MODES.find(([id]) => id === event.target.value)[1]}`);
    return h("label", {class: "kanban-lanes-pick"}, h("span", {class: "tool-word"}, "Lanes"),
      h("select", {class: "field", id: "kanban-lanes", ...keyAttrs("kanban-lanes", named("Lanes", "Lanes: Priority, Repository, Account, Type or None; kept in the hub settings with the passkey")), on: {change}},
        Kanban.LANE_MODES.map(([id, label]) => h("option", {value: id, selected: id === pick.lanes}, label))));
  }

  /**
   * @returns {Object} the board's hidden eye (221), made once: its count is the cards in hidden columns, a click on the
   * eye shows every column in this browser until the next Columns pick, a click on the count (Shift+C) shows only the
   * hidden columns or every picked one again.
   */
  function boardEye() {
    if (!kanban.eye) {
      const reveal = () => {
        kanban.reveal = true;
        kanban.hiddenOnly = false;
        redrawTasks();
      };
      const only = (on) => {
        kanban.hiddenOnly = on;
        redrawTasks();
      };
      kanban.eye = hiddenEye("tasks", {reveal, only}, {id: "kanban-hidden", "data-shortcut": keyAttrs("kanban-hidden", {})["data-shortcut"]});
    }
    return kanban.eye;
  }

  function onlyChip() {
    if (!kanban.only) {
      return null;
    }
    const words = `Only ${columnWord(kanban.only)}`;
    const clear = () => {
      kanban.only = "";
      redrawTasks();
    };
    return h("span", {class: "chip kanban-only", "data-column": kanban.only, role: "group", "aria-label": words, title: `${words}: set by a cell of Repo × status`},
      h("span", {}, words), h("button", {type: "button", class: "x", ...named("Every picked column", "Back to the picked columns"), on: {click: clear}}, icon("bi-x-lg")));
  }

  /**
   * @param {Object} pick boardPick().
   * @param {HTMLElement|null} eye the root of boardEye() where the board is no Tasks screen, such as a Home tile; null
   * on the Tasks screen, whose header shows it.
   * @returns {HTMLElement} the board head: the Board switcher (146), the Columns menu, the Lanes picker, the
   * OpenProject menu (145), the eye and the column a matrix cell picked; the ticks per board and Show members live in
   * the board's funnel.
   */
  function boardViewBar(pick, eye) {
    return h("div", {class: "kanban-view", role: "toolbar", "aria-label": "Board view"}, boardSwitch(), columnsMenu(pick), lanesPicker(pick), openprojectMenu(), eye, onlyChip());
  }

  /**
   * @param {Object} row a GitHubInbox.rowOf() row.
   * @param {string} lane its lane id.
   * @param {string} column its FLOW column.
   * @returns {HTMLElement} its board card: id, kind, draft and checks, the title and the author, shown as the confirmed
   * person holding that login (githubAuthor(), data-person its node id) or else the login (148); a click or Enter
   * opens it in the task popup (151), a drag onto another column writes the mapped status (152).
   */
  function githubBoardCard(row, lane, column) {
    const author = githubAuthor(row.worker);
    const person = githubPerson(row.worker);
    const [kindName, kindTone] = GitHubInbox.KINDS[row.kind] || [row.kind, "neutral"];
    const checks = Object.hasOwn(GitHubInbox.CHECKS, row.checks) ? GitHubInbox.CHECKS[row.checks] : null;
    const look = KANBAN_STATES.find((entry) => entry.key === (BOARD_TONES[column] || "queued"));
    const open = () => srcSelect(row, () => [...document.querySelectorAll("#main .gh-board-card")].find((node) => node.dataset.github === row.task) || null);
    const keys = (event) => {
      if ((event.key === "Enter" || event.key === " ") && event.target === event.currentTarget) {
        event.preventDefault();
        open();
      }
    };
    return stateTint(h("li", {class: "task-card kanban-card gh-board-card", "data-github": row.task, draggable: "true", "data-kind": row.kind, "data-lane": lane, "data-column": column,
      "data-card-state": look.key, tabindex: 0, title: revealed(`${row.task}: ${columnWord(column)}; opens in the popup, drags to another column`), on: {click: open, keydown: keys, dragstart: srcDrag(row), dragend: () => {
        kanban.dragging = null;
      }}},
    h("div", {class: "head-row"}, h("code", {class: "task-id"}, revealed(row.task)), pill(kindName, kindTone), row.draft ? pill("draft", "neutral") : null, checks ? pill(checks[0], checks[1]) : null),
    h("span", {class: "kanban-title", "data-full": revealed(row.title)}, revealed(row.title)),
    h("span", {class: "muted gh-author", "data-person": person ? person.id : null, "data-tip": revealed(author)}, revealed(author))), look);
  }

  /**
   * @param {Object[]} rows shownGithub().
   * @returns {HTMLElement|null} the GitHub section of the List with its sort: age, status, repository, author or
   * checks, either way round; null without rows.
   */
  function githubList(rows) {
    if (!rows.length) {
      return null;
    }
    const pickSort = (event) => {
      githubSort.key = event.target.value;
      redrawTasks();
    };
    const flipSort = () => {
      githubSort.descending = !githubSort.descending;
      redrawTasks();
    };
    const order = githubSort.descending ? "Descending" : "Ascending";
    const select = h("select", {class: "field", id: "gh-sort", ...named("Sort GitHub", "Sort the GitHub items by age, status, repository, author or checks"), on: {change: pickSort}},
      BoardViews.SORTS.map(([id, label]) => h("option", {value: id, selected: id === githubSort.key}, label)));
    const attrs = {type: "button", class: "btn small icon-only", id: "gh-sort-flip", "aria-pressed": String(githubSort.descending), on: {click: flipSort}};
    const flip = h("button", {...attrs, ...named(order, `${order}: a click flips the GitHub order`)}, icon(githubSort.descending ? "bi-sort-down" : "bi-sort-up"));
    return h("div", {class: "gh-list"}, h("div", {class: "gh-sort", role: "group", "aria-label": "Sort GitHub"}, select, flip),
      githubSection(BoardViews.sortGithub(rows, githubSort.key, githubSort.descending, nowSeconds())));
  }

  /**
   * @param {Object[]} rows shownGithub().
   * @returns {HTMLElement|null} the GitHub part of the Timeline: one bar per item from its opening to now, or to its
   * last update once merged or closed, coloured by its board column; null without an opening time.
   */
  function githubTimeline(rows) {
    const now = nowSeconds();
    const bars = BoardViews.timeline(rows, now);
    if (!bars.length) {
      return null;
    }
    const begin = Math.min(...bars.map((bar) => bar.start));
    const span = Math.max(Math.max(now, ...bars.map((bar) => bar.end)) - begin, 3600);
    const height = GANTT.top + bars.length * GANTT.lane + 10;
    const x = (ts) => GANTT.label + ((ts - begin) / span) * (GANTT.width - GANTT.label - GANTT.right);
    const byTask = new Map(rows.map((row) => [row.task, row]));
    const svg = s("svg", {class: "chart gantt gh-timeline", width: GANTT.width, height, viewBox: `0 0 ${GANTT.width} ${height}`, role: "img", "aria-label": "Timeline: one bar per GitHub item from its opening to now or its merge, coloured by its board column"});
    ganttAxis(svg, x, begin, begin + span, height);
    bars.forEach((bar, index) => {
      const top = GANTT.top + index * GANTT.lane;
      const row = byTask.get(bar.task);
      svg.append(s("rect", {class: index % 2 ? "lane odd" : "lane", x: 0, y: top, width: GANTT.width, height: GANTT.lane}));
      svg.append(s("text", {class: "lane-label", x: 8, y: top + GANTT.lane / 2, dy: "0.35em", "data-github": bar.task, on: {click: () => window.open(row.url, "_blank", "noopener,noreferrer")}}, s("title", {}, revealed(`${bar.task}: ${row.title}`)), cut(revealed(bar.task), 30)));
      svg.append(s("rect", {class: `gh-bar col-${bar.column}`, "data-github": bar.task, "data-column": bar.column, "data-start": bar.start, "data-end": bar.end, x: fixed(x(bar.start)), y: fixed(top + (GANTT.lane - GANTT.bar) / 2),
        width: fixed(Math.max(x(bar.end) - x(bar.start), 2)), height: GANTT.bar, rx: 3}, s("title", {}, `${revealed(bar.task)}: ${columnWord(bar.column)}, ${absolute.format(stampOf(bar.start))} to ${absolute.format(stampOf(bar.end))}`)));
    });
    svg.append(s("line", {class: "now", x1: fixed(x(now)), x2: fixed(x(now)), y1: GANTT.top - 6, y2: height - 4}));
    const used = Kanban.FLOW.filter(([id]) => bars.some((bar) => bar.column === id));
    return h("section", {class: "gh-timeline-box", "aria-label": "GitHub timeline"}, h("h3", {class: "group-title"}, "GitHub", counter(bars.length)), h("div", {class: "gantt-scroll"}, svg),
      h("div", {class: "legend"}, used.map(([id, label]) => h("span", {class: `gh-key col-${id}`, "data-column": id}, label))));
  }

  function graphOpen(node) {
    if (node.kind === "task") {
      taskSelect(node.id, () => [...document.querySelectorAll("#main .dep-node")].find((found) => found.dataset.node === node.id) || null);
    } else if (node.url) {
      window.open(node.url, "_blank", "noopener,noreferrer");
    }
  }

  function graphNode(node) {
    const grid = BoardViews.GRID;
    const keys = (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        graphOpen(node);
      }
    };
    return s("g", {class: `dep-node kind-${node.kind}${node.column ? ` col-${node.column}` : ""}`, "data-node": node.id, "data-kind": node.kind, "data-column": node.column, tabindex: 0, role: "link", "aria-label": revealed(`${node.id}: ${node.label}`), on: {click: () => graphOpen(node), keydown: keys}},
      s("title", {}, revealed(`${node.id}: ${node.label}${node.column ? ` · ${columnWord(node.column)}` : " · not in the sample"}`)),
      s("rect", {x: node.x, y: node.y, width: grid.node, height: grid.height, rx: 6}),
      s("text", {class: "dep-label", x: node.x + 8, y: node.y + 16}, cut(revealed(node.label), 26)),
      s("text", {class: "dep-id", x: node.x + 8, y: node.y + 32}, cut(revealed(node.id), 30)));
  }

  /**
   * @param {Object[]} shown the shown agent tasks.
   * @param {Object[]} github shownGithub().
   * @returns {HTMLElement} the Dependency graph, an SVG drawn in layers by BoardViews.layered(): agent tasks, PRs and
   * issues as boxes, edges for closes #n, linked PRs, a task and the PR of its branch and the task edges.
   */
  function taskGraph(shown, github) {
    const model = BoardViews.graph(shown.filter(Kanban.onBoard), github, state.task_edges);
    if (!model.nodes.length) {
      return emptyState("No item", "No shown task, PR or issue to draw.");
    }
    const grid = BoardViews.GRID;
    const layout = BoardViews.layered(model.nodes, model.edges);
    const at = new Map(layout.nodes.map((node) => [node.id, node]));
    const words = Object.fromEntries(BoardViews.EDGE_KINDS);
    const lines = model.edges.map((edge) => {
      const [from, to] = [at.get(edge.from), at.get(edge.to)];
      const [x1, y1, x2, y2] = [from.x + grid.node, from.y + grid.height / 2, to.x, to.y + grid.height / 2];
      const bend = Math.max(Math.abs(x2 - x1) / 2, 24);
      return s("path", {class: `dep-edge k-${edge.kind}`, "data-from": edge.from, "data-to": edge.to, "data-kind": edge.kind, d: `M${fixed(x1)},${fixed(y1)} C${fixed(x1 + bend)},${fixed(y1)} ${fixed(x2 - bend)},${fixed(y2)} ${fixed(x2)},${fixed(y2)}`, "marker-end": "url(#dep-tip)"},
        s("title", {}, revealed(`${edge.from} → ${edge.to}: ${words[edge.kind] || edge.kind}`)));
    });
    const svg = s("svg", {class: "chart dep-graph", width: layout.width, height: layout.height, viewBox: `0 0 ${layout.width} ${layout.height}`, role: "group", "aria-label": "Dependency graph: tasks, PRs and issues, an arrow from what closes, links or precedes to what it reaches"},
      s("defs", {}, s("marker", {id: "dep-tip", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 8, markerHeight: 8, markerUnits: "userSpaceOnUse", orient: "auto"}, s("path", {class: "dep-tip", d: "M0,0 L10,5 L0,10 z"}))),
      s("g", {class: "dep-edges"}, lines), s("g", {class: "dep-nodes"}, layout.nodes.map(graphNode)));
    const kinds = BoardViews.EDGE_KINDS.filter(([kind]) => model.edges.some((edge) => edge.kind === kind));
    return h("div", {class: "dep-box"}, h("div", {class: "gantt-scroll dep-scroll"}, svg),
      h("div", {class: "legend"}, kinds.map(([kind, label]) => h("span", {class: `dep-key k-${kind}`, "data-kind": kind}, label)), h("span", {class: "muted"}, `${model.nodes.length} items · ${model.edges.length} edges`)));
  }

  /**
   * @param {string} repo the cell's repository, "" for none.
   * @param {string} column its FLOW column.
   * Filters the board to the cell: the repository as repo: of the filter, the column alone until its chip is cleared.
   */
  function openMatrixCell(repo, column) {
    kanban.only = column;
    kanban.reveal = false;
    if (repo) {
      adoptTaskQuery(TaskQuery.withValues(taskView.q, "repo", [repo]));
    }
    go("tasks", "board");
  }

  /**
   * @param {Object[]} shown the shown agent tasks.
   * @param {Object[]} github shownGithub().
   * @returns {HTMLElement} the Repo × status matrix: repositories as rows, the board columns as columns, the count of
   * tasks, PRs and issues in each cell; a counted cell filters the board to it.
   */
  function repoMatrix(shown, github) {
    const found = BoardViews.matrix([...shown.filter(Kanban.onBoard), ...github]);
    if (!found.repos.length) {
      return emptyState("No repository", "No shown task, PR or issue names a repository.");
    }
    const cell = (repo, column) => {
      const count = found.cells[repo][column];
      const where = `${repo || "No repository"} · ${columnWord(column)}`;
      const attrs = {type: "button", class: "btn small ghost matrix-cell", "data-repo": repo, "data-column": column, on: {click: () => openMatrixCell(repo, column)}};
      const open = count ? h("button", {...attrs, ...named(`${where}: ${count}`, `${where}: ${count}; a click shows them on the board`)}, String(count)) : h("span", {class: "muted"}, "·");
      return h("td", {"data-repo": repo, "data-column": column, "data-count": String(count)}, open);
    };
    const head = h("thead", {}, h("tr", {}, h("th", {scope: "col"}, "Repository"), found.columns.map((column) => h("th", {scope: "col", "data-column": column}, columnWord(column)))));
    const body = h("tbody", {}, found.repos.map((repo) => h("tr", {"data-repo": repo}, h("th", {scope: "row"}, h("code", {}, revealed(repo || "No repository"))), found.columns.map((column) => cell(repo, column)))));
    return h("div", {class: "matrix-box repo-matrix-box"}, h("div", {class: "matrix-scroll"}, h("table", {class: "matrix repo-matrix", "aria-label": "Repo × status: repositories by board column"}, head, body)),
      h("p", {class: "muted"}, `${found.total} items in ${found.repos.length} repositories`));
  }
