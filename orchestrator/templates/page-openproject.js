  const OP_POLL = 60;
  const BOARD_WIDGET = "tasks/board";
  const BOARD_TICK = "board:";
  const SOURCE_TONES = {agent: "neutral", github: "violet", openproject: "info", gantt: "teal", artifact: "warn"};
  const BOARD_CHOICE = "kanban.board";
  const opView = {data: null, at: 0, busy: false, keys: "", view: BoardSources.MERGED, choices: [], funnel: null, picks: null};

  /**
   * Reads /api/openproject, the file the host client wrote; the hub asks OpenProject nothing. Registers the op.<field>:
   * filter keys of its schema and redraws the Tasks page once it is in.
   */
  async function fetchOpenproject() {
    if (opView.busy) {
      return;
    }
    opView.busy = true;
    try {
      const response = await fetch("/api/openproject", {cache: "no-store"});
      if (response.ok) {
        opView.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    opView.at = nowSeconds();
    opView.busy = false;
    defineOpFilters();
    drawTasks();
  }

  function needOpenproject() {
    if (nowSeconds() - opView.at >= OP_POLL && !opView.busy) {
      fetchOpenproject();
    }
  }

  /**
   * Hands TaskQuery the op.<field>: keys OpenProjectInbox.filterKeys() builds from the served schema, custom fields
   * included; an unchanged schema registers nothing anew.
   */
  function defineOpFilters() {
    const entries = OpenProjectInbox.filterKeys(opView.data ? opView.data.schema : {});
    const keys = entries.map((entry) => entry.key).join(" ");
    if (keys !== opView.keys) {
      opView.keys = keys;
      TaskQuery.define(OpenProjectInbox.PREFIX, entries);
      taskView.sig = "";
    }
  }

  const opOverrides = () => (settings.openproject && settings.openproject.statuses) || {};

  /**
   * @returns {Object} OpenProjectInbox.rowsOf() of the served file under the stored status mapping; asks for a fresh
   * file once the last read is OP_POLL seconds old.
   */
  function opSourceRows() {
    needOpenproject();
    return OpenProjectInbox.rowsOf(opView.data, opOverrides(), nowSeconds());
  }

  /**
   * @param {Object[]} rows rows of a source other than agent and GitHub.
   * @returns {Object[]} those the Tasks filter lets through; stale: and running: hold for none of them.
   */
  function shownSource(rows) {
    const query = TaskQuery.parse(taskView.q);
    const context = {...taskQueryContext(), now: nowSeconds(), stale: () => false, running: () => false};
    return rows.filter((row) => TaskQuery.matches(query, row, context));
  }

  /**
   * Registers the board's funnel section once: a tick per board for the merged view and the Show members switch, kept
   * per widget in the view store by the funnel; a change redraws the board.
   */
  function registerBoardFunnel() {
    if (opView.funnel || typeof Funnel !== "object") {
      return;
    }
    const items = () => [
      ...opView.choices.filter((choice) => choice.id !== BoardSources.MERGED).map((choice) => ({id: `${BOARD_TICK}${choice.id}`, label: choice.label.replace(/ only$/, ""), group: "Merged board", count: choice.count,
        hint: `${choice.label.replace(/ only$/, "")}: ${choice.count} items; a click takes them into or out of the merged board, the single views keep them`})),
      {id: "members", label: "Show members", group: "Collectors", switch: true, fallback: false, hint: "Show members: the PRs and issues a collector card holds also as cards of their own on the merged board"},
    ];
    opView.funnel = Funnel.section(BOARD_WIDGET, {kind: "show", name: "Board", items, onChange: redrawTasks});
    ViewStore.on(Funnel.PATH, redrawTasks);
    ViewStore.on(BOARD_CHOICE, redrawTasks);
  }

  /**
   * @returns {Object} {out, members}: the boards the funnel ticked out of the merged view and whether Show members is
   * on; nothing out and members off without a funnel.
   */
  function boardFunnel() {
    registerBoardFunnel();
    const items = typeof Funnel === "object" ? Funnel.items(BOARD_WIDGET, "show") : [];
    const out = new Set(items.filter((item) => item.id.startsWith(BOARD_TICK) && !item.on).map((item) => item.id.slice(BOARD_TICK.length)));
    return {out, members: items.some((item) => item.id === "members" && item.on)};
  }

  /**
   * @param {Object} row an agent task row.
   * @returns {boolean} whether the switcher and the ticks let it onto the board.
   */
  function boardShows(row) {
    return BoardSources.inView(row, opView.view, boardFunnel().out);
  }

  /**
   * @returns {Object[]} the board's rows besides the agent tasks (146): remote agents, GitHub, work packages and their collector
   * cards, Gantt versions and artifacts, each through the Tasks filter, the switcher and the ticks; keeps the
   * switcher's choices with their counts for the menus. Reads the artifact tree once when the page has none.
   */
  function boardOthers() {
    const op = opSourceRows();
    if (!tree.data && !tree.busy) {
      fetchTree().then(redrawTasks);
    }
    const remote = shownSource(boardRemote());
    const groups = {remote, github: boardGithub(), openproject: shownSource(op.rows), gantt: shownSource(op.versions), artifact: shownSource(BoardSources.artifactRows(tree.data))};
    const agents = state.tasks.filter(Kanban.onBoard);
    const every = [...agents, ...remote, ...groups.github, ...groups.openproject, ...groups.gantt, ...groups.artifact];
    const further = opView.data ? opView.data.further.map(({name, discovered}) => ({name, ...discovered})) : [];
    opView.choices = BoardSources.choices(every, opView.data ? {...opView.data.discovered, further} : null).map((choice) => ({...choice, count: every.filter((row) => choice.id === BoardSources.MERGED || BoardSources.boardsOf(row).includes(choice.id)).length}));
    const saved = ViewStore.get(BOARD_CHOICE);
    opView.view = opView.choices.some((choice) => choice.id === saved) ? saved : BoardSources.MERGED;
    const {out, members} = boardFunnel();
    return BoardSources.merge(groups, {view: opView.view, out, members});
  }

  /**
   * @returns {Object[]} a card per remote agent of the list the host's GitHub timer wrote (464); asks the hub for it anew
   * once it is CLOUD_POLL seconds old, and draws again for another answer only.
   */
  function boardRemote() {
    if (nowSeconds() - cloudBoard.at >= CLOUD_POLL) {
      const before = JSON.stringify(cloudBoard.data);
      fetchCloudAgents().then(() => JSON.stringify(cloudBoard.data) !== before && boardHost().redraw());
    }
    return BoardRules.remoteCards(cloudBoard.data, state.tasks);
  }

  /**
   * @returns {HTMLElement|null} above the board of the Tasks page why no remote agent starts and the use of each account
   * (480), null while the hub says neither.
   */
  function boardStarts() {
    const notes = ui.screen === "tasks" ? BoardRules.startNotes(cloudBoard.data, nowSeconds()) : [];
    return notes.length ? h("ul", {class: "cloud-notes board-starts", "aria-label": "Starts of remote agents"}, notes.map(({sign, words, tone}) => cloudNote(sign, words, tone))) : null;
  }

  /**
   * @returns {HTMLElement} the Board switcher: Merged, one source alone, or one OpenProject project or board; the choice
   * stays in the view store, for every browser, until a choice the board no longer offers falls back to Merged.
   */
  function boardSwitch() {
    const choices = opView.choices.length ? opView.choices : [{id: BoardSources.MERGED, label: "Merged", count: 0}];
    const change = (event) => {
      opView.view = event.target.value;
      ViewStore.set(BOARD_CHOICE, event.target.value);
      redrawTasks();
    };
    return h("label", {class: "kanban-lanes-pick board-switch"}, h("span", {class: "tool-word"}, "Board"),
      h("select", {class: "field", id: "board-switch", ...named("Board", "Board: every source merged, or one source, OpenProject project or board alone; the funnel ticks boards in or out of the merged view"), on: {change}},
        choices.map((choice) => h("option", {value: choice.id, selected: choice.id === opView.view}, `${revealed(choice.label)} (${choice.count})`))));
  }

  /**
   * @param {Object} member one collector member {task, title, url, kind, column, present}.
   * @returns {HTMLElement} its chip: a link to it and its own state, "not sampled" for one the GitHub sample lacks.
   */
  function memberChip(member) {
    const word = member.present ? columnWord(member.column) : "not sampled";
    return h("li", {class: "collector-member", "data-member": member.task, "data-column": member.column || "absent"},
      h("a", {class: "chip", href: member.url, target: "_blank", rel: "noopener noreferrer", ...named(revealed(member.task), revealed(`${member.task}: ${member.title || "not in the sample"} · ${word}; opens on GitHub`)), on: {click: (event) => event.stopPropagation()}}, icon("bi-github"), revealed(member.task)),
      pill(word, member.present ? "neutral" : "warn"));
  }

  /**
   * @param {Object} row a work package, collector, Gantt version or artifact row.
   * @param {string} lane its lane id.
   * @param {string} column its FLOW column.
   * @returns {HTMLElement} its board card: id, source, status and the title; a collector lists its members as chips
   * with their own state. A click or Enter opens it in its place, Edit a work package or collector in the task popup
   * (151); a drag of a work package or collector writes the mapped status (152).
   */
  function sourceCard(row, lane, column) {
    const source = Kanban.sourceOf(row);
    const sourceName = (BoardSources.SOURCES.find(([id]) => id === source) || [source, source])[1];
    const shownName = instanceWord(row, source) || sourceName;
    const editable = Boolean(SourceEdit.sourceOf(row));
    const card = () => [...document.querySelectorAll("#main .source-card")].find((node) => node.dataset.sourceTask === row.task) || null;
    const links = [cardLink(row.url, `Open ${sourceName}`, "bi-box-arrow-up-right"), editable ? cardButton("Edit", "bi-pencil", `Edit ${row.task} in the popup`, () => srcSelect(row, card)) : null];
    const members = row.collector ? h("ul", {class: "collector-members", "aria-label": revealed(`Linked to ${row.task}`)}, row.members.map(memberChip)) : null;
    return plainCard(row, [lane, column], {look: BOARD_TONES[column] || "queued", name: `source-card${row.collector ? " collector-card" : ""}`, on: editable ? sourceDrag(row) : null,
      attrs: {"data-source": source, "data-source-task": row.task, "data-kind": row.kind, "data-collector": row.collector ? String(row.members.length) : null, draggable: editable ? "true" : null},
      head: [pill(shownName, SOURCE_TONES[source] || "neutral"), row.status && source !== "artifact" ? pill(revealed(row.status), "neutral") : null, row.collector ? pill(`${row.members.length} linked`, "violet") : null],
      more: [cardFacts(row, links), members]});
  }

  /**
   * @returns {Object[]} the Source category entries of the sources besides agents and GitHub, with their counts, only
   * for a source that holds rows.
   */
  function sourceEntries() {
    const op = opView.data ? OpenProjectInbox.rowsOf(opView.data, opOverrides(), nowSeconds()) : {rows: [], versions: []};
    const counts = [["openproject", "OpenProject", op.rows.length], ["gantt", "Gantt versions", op.versions.length], ["artifacts", "Artifacts", BoardSources.artifactRows(tree.data).length]];
    return counts.filter(([, , count]) => count > 0).map(([value, label, count]) => ({value, label, count, face: false}));
  }

  /**
   * @returns {Object[]} one filter panel category per op.<field>: key of the schema with values: the allowed values of
   * the schema and those the work packages hold, each with its count; none before the first file.
   */
  function opFilterCats() {
    if (!opView.data) {
      return [];
    }
    const rows = OpenProjectInbox.rowsOf(opView.data, opOverrides(), nowSeconds()).rows;
    return OpenProjectInbox.filterKeys(opView.data.schema).map((entry) => {
      const counts = new Map(OpenProjectInbox.valueCounts(rows, entry.field).map((found) => [found.value, found.count]));
      const values = [...new Set([...entry.values, ...counts.keys()])].sort((a, b) => a.localeCompare(b, "en"));
      return values.length ? filterCat(entry.key, `OP: ${entry.label}`, "bi-kanban", values.map((value) => ({value, label: value, count: counts.get(value) || 0, face: false}))) : null;
    }).filter(Boolean);
  }

  /**
   * @param {Object} status a served status.
   * @param {Object} columns OpenProjectInbox.standing().
   * @returns {HTMLElement} its row of the mapping table: the status, a column picker and whether the operator edited it.
   */
  function mappingRow(status, columns) {
    const id = String(status.id);
    const edited = Object.hasOwn(opOverrides(), id);
    const change = async (event) => {
      const statuses = OpenProjectInbox.overriding(status, event.target.value, opOverrides());
      if (await saveSettings({...settings, openproject: {statuses}})) {
        toast(revealed(`${status.name}: ${columnWord(event.target.value)}`), ["Kept in the hub settings for every browser."], true);
      }
      redrawTasks();
    };
    const own = OpenProjectInbox.ownStatus(status, {});
    const choices = [...(own ? [[own, "A column of its own"]] : []), ...Kanban.FLOW];
    return h("tr", {"data-status": id}, h("th", {scope: "row"}, revealed(status.name)),
      h("td", {}, h("select", {class: "field", "data-status-column": id, ...named(`${revealed(status.name)} column`, `${revealed(status.name)}: the board column its work packages land in`), on: {change}},
        choices.map(([column, label]) => h("option", {value: column, selected: column === columns[id]}, label)))),
      h("td", {class: "muted"}, edited ? "edited" : "generated"));
  }

  /**
   * @param {Object} host the served host {projects, boards, command, store, file, script}.
   * @param {Object} data the served file of the instance.
   * @param {string} name the further instance it is, "" for the default one.
   * @returns {HTMLElement} the discovery list: a tick per project and board of the instance, and the operator row that
   * writes the ticks into the host file, which the hub cannot write; the row follows every tick.
   */
  function discoveryList(host, data, name) {
    const found = data.discovered || {projects: [], boards: []};
    opView.picks = {[name]: {projects: new Set(host.projects), boards: new Set(host.boards)}, ...opView.picks};
    const picks = opView.picks[name];
    const written = () => OpenProjectInbox.pickCommand(host, data.url, picks, name);
    const command = h("div", {class: "op-command", id: `op-pick-command${name ? `-${name}` : ""}`}, commandChip(written()));
    let copy = copyButton(written());
    const tick = (kind, id) => (event) => {
      picks[kind][event.target.checked ? "add" : "delete"](id);
      command.replaceChildren(commandChip(written()));
      const next = copyButton(written());
      copy.replaceWith(next);
      copy = next;
    };
    const box = (kind, entry, label) => h("label", {class: "check", "data-op-pick": `${name ? `${name}:` : ""}${kind}:${entry.id}`}, h("input", {type: "checkbox", checked: picks[kind].has(entry.id), on: {change: tick(kind, entry.id)}}), revealed(label));
    const projects = new Map(found.projects.map((entry) => [entry.id, entry.name]));
    return h("section", {class: "op-discovery", "aria-label": "OpenProject projects and boards"},
      h("h4", {}, "Projects"), found.projects.length ? found.projects.map((entry) => box("projects", entry, entry.name)) : h("p", {class: "muted"}, "No project discovered yet."),
      h("h4", {}, "Boards"), found.boards.length ? found.boards.map((entry) => box("boards", entry, `${entry.name} · ${projects.get(entry.project) || entry.project}`)) : h("p", {class: "muted"}, "No board discovered yet."),
      h("p", {class: "muted"}, `Set on the host only: run this operator row, the next run of the timer reads the ticks${name ? "" : ` from ${host.file}`}.`), command, copy);
  }

  /**
   * @returns {HTMLElement} the OpenProject menu of the board head (145): the sources with their stored errors and the
   * last run, the discovery ticks with their operator row, the keyring row and the editable status mapping table.
   */
  function openprojectMenu() {
    const data = opView.data;
    const host = data ? data.host : null;
    const errors = data ? data.sources.filter((entry) => entry.error).length + (data.error ? 1 : 0) : 0;
    const sources = data && data.sources.length ? h("ul", {class: "op-sources"}, data.sources.map((entry) => h("li", {"data-op-source": entry.id, "data-error": entry.error ? "true" : "false"},
      h("span", {}, revealed(entry.name || entry.id)), entry.error ? pill(revealed(entry.error), "bad") : pill(`${entry.count} items`, "ok")))) : h("p", {class: "muted"}, "No ticked project or board yet.");
    const columns = data ? OpenProjectInbox.standing(data.statuses, opOverrides()) : {};
    const table = data && data.statuses.length ? h("table", {class: "matrix op-mapping", "aria-label": "Status to board column"}, h("thead", {}, h("tr", {}, h("th", {scope: "col"}, "Status"), h("th", {scope: "col"}, "Column"), h("th", {scope: "col"}, "Mapping"))),
      h("tbody", {}, data.statuses.map((status) => mappingRow(status, columns)))) : null;
    const store = host ? h("div", {class: "op-store"}, h("p", {class: "muted"}, "The API token lives in your keyring only; store it once on the host:"), commandChip(host.store), copyButton(host.store)) : null;
    const head = data ? h("p", {class: "muted op-run"}, data.t ? h("span", {}, "Read ", when(data.t)) : "Not read yet", data.error ? pill(revealed(data.error), "bad") : null) : h("p", {class: "muted"}, "The host client has written no file yet.");
    const hint = `OpenProject: ${data && data.url ? revealed(data.url) : "no instance"}; ${errors} sources with an error; projects, boards, the token row and the status mapping`;
    return h("details", {class: "menu op-menu", id: "op-menu"}, h("summary", named("OpenProject", hint), icon("bi-kanban"), h("span", {class: "tool-word"}, "OpenProject"), errors ? counter(errors) : null, caret()),
      h("div", {class: "menu-box"}, connectForm("openproject", "OpenProject URL", data && data.url ? data.url : ""), head, sources, host && data.url ? discoveryList(host, data, "") : null, store, table));
  }

  /**
   * @param {"openproject"|"matrix"} kind the connect.py subcommand.
   * @param {string} label what the url field asks for.
   * @param {string} url the url shown first, "" for none.
   * @returns {HTMLElement} a url field and a Connect button that adds the CLI row (169); the token is typed in the terminal only.
   */
  function connectForm(kind, label, url) {
    const field = h("input", {type: "url", required: true, placeholder: "https://", value: url, "aria-label": label, pattern: "https://.+", "data-history": `connect-${kind}`});
    const submit = (event) => {
      event.preventDefault();
      if (field.reportValidity()) {
        connectRow(kind, field.value.trim().replace(/\/+$/, ""));
      }
    };
    return h("form", {class: "connect-form", "data-connect": kind, on: {submit}}, h("label", {}, label, field),
      h("button", {type: "submit", class: "btn small", title: "Adds an operator row; run it in your terminal, it asks for the token there"}, icon("bi-plug"), "Connect"));
  }

  /**
   * @returns {HTMLElement|null} the OpenProject part of the Gantt view: one bar per work package and version from its
   * start to its due day, a dot where only one is set, coloured by its board column; null without a dated row.
   */
  function openprojectGantt() {
    const op = opSourceRows();
    const rows = shownSource([...op.rows, ...op.versions]);
    const bars = OpenProjectInbox.ganttBars(rows);
    if (!bars.length) {
      return null;
    }
    const now = nowSeconds();
    const begin = Math.min(now, ...bars.map((bar) => bar.start));
    const span = Math.max(Math.max(now, ...bars.map((bar) => bar.end)) - begin, 86400);
    const height = GANTT.top + bars.length * GANTT.lane + 10;
    const x = (ts) => GANTT.label + ((ts - begin) / span) * (GANTT.width - GANTT.label - GANTT.right);
    const byTask = new Map(rows.map((row) => [row.task, row]));
    const svg = s("svg", {class: "chart gantt op-gantt", width: GANTT.width, height, viewBox: `0 0 ${GANTT.width} ${height}`, role: "img", "aria-label": "OpenProject Gantt: one bar per work package and version from its start to its due day, coloured by its board column"});
    ganttAxis(svg, x, begin, begin + span, height);
    bars.forEach((bar, index) => {
      const top = GANTT.top + index * GANTT.lane;
      const row = byTask.get(bar.task);
      const words = `${revealed(bar.task)}: ${revealed(row.title)} · ${columnWord(bar.column)}, ${absolute.format(stampOf(bar.start))} to ${absolute.format(stampOf(bar.end))}`;
      svg.append(s("rect", {class: index % 2 ? "lane odd" : "lane", x: 0, y: top, width: GANTT.width, height: GANTT.lane}));
      svg.append(s("text", {class: "lane-label", x: 8, y: top + GANTT.lane / 2, dy: "0.35em", "data-op": bar.task}, s("title", {}, words), cut(revealed(`${bar.task} ${row.title}`), 30)));
      const mark = bar.dot ? s("circle", {class: `gh-bar col-${bar.column}`, "data-op": bar.task, cx: fixed(x(bar.start)), cy: fixed(top + GANTT.lane / 2), r: 5}, s("title", {}, words))
        : s("rect", {class: `gh-bar col-${bar.column}`, "data-op": bar.task, "data-start": bar.start, "data-end": bar.end, x: fixed(x(bar.start)), y: fixed(top + (GANTT.lane - GANTT.bar) / 2), width: fixed(Math.max(x(bar.end) - x(bar.start), 2)), height: GANTT.bar, rx: 3}, s("title", {}, words));
      svg.append(mark);
    });
    svg.append(s("line", {class: "now", x1: fixed(x(now)), x2: fixed(x(now)), y1: GANTT.top - 6, y2: height - 4}));
    return h("section", {class: "gh-timeline-box op-gantt-box", "aria-label": "OpenProject Gantt"}, h("h3", {class: "group-title"}, "OpenProject", counter(bars.length)), h("div", {class: "gantt-scroll"}, svg));
  }
