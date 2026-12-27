  const KANBAN_LABELS = {blocked: "Blocked", stopped: "Stopped"};
  const KANBAN_COLUMN_ICONS = {open: "bi-record-circle", draft: "bi-pencil-square", review: "bi-chat-left-dots", changes: "bi-arrow-repeat", queued: "bi-hourglass", running: "bi-play-circle", ready: "bi-check2-square", done: "bi-check2-circle"};
  const KANBAN_TASK_COLUMNS = Kanban.COLUMNS.map(([id]) => id);
  const KANBAN_DRAG = "application/x-kvb-task";
  const KANBAN_LAYERS = "kanban.hidden";
  const KANBAN_JOBS_SHOWN = 3;
  const QUEUE_CLOCK = ["position", "waited", "eta"];
  const KANBAN_STATES = [
    {key: "running", tone: "ok", line: "solid", label: "Running", states: ["running", "claimed"]},
    {key: "operator", tone: "warn", line: "solid", label: "Waits on the operator: an open card of its owner waits for an answer", states: ["operator"]},
    {key: "queued", tone: "info", line: "solid", label: "Queued or waiting for a grant", states: ["queued", "awaiting"]},
    {key: "blocked", tone: "bad", line: "solid", label: "Blocked, or a queue job that failed", states: ["blocked", "failed"]},
    {key: "stale", tone: "faint", line: "dashed", label: `Stale: no register change for ${Plan.STALE_DAYS} days`, states: ["stale"]},
    {key: "ended", tone: "line-strong", line: "solid", label: "Ended: done or stopped", states: ["done", "stopped"]},
  ];
  const kanban = {staged: [], collapsed: new Set(), old: false, running: false, stale: false, reveal: false, hiddenOnly: false, eye: null, only: "", marks: {}, waiting: new Set(), under: {}, dragging: null, queue: {marks: {}, line: true, jobs: true}, bound: false, dragBound: false, bar: null};

  const KANBAN_WIP_MS = 15000;
  const kanbanWip = {view: null, at: 0, sig: ""};

  const queueFailed = (row) => row.kind === "queue" && row.queue !== null && typeof row.queue.exit === "number" && row.queue.exit !== 0;

  /**
   * @returns {Object|null} Kanban.wipBoard() of the last /api/wip answer; at most every KANBAN_WIP_MS it asks again and
   * redraws the board once the marks changed.
   */
  function wipMarks() {
    if (Date.now() - kanbanWip.at >= KANBAN_WIP_MS) {
      kanbanWip.at = Date.now();
      getJson("/api/wip").then((result) => {
        const next = result.ok && result.data ? result.data : null;
        const sig = JSON.stringify(Kanban.wipBoard(next, state.claims));
        kanbanWip.view = next;
        if (sig !== kanbanWip.sig) {
          kanbanWip.sig = sig;
          taskView.sig = "";
          drawTasks();
        }
      });
    }
    return Kanban.wipBoard(kanbanWip.view, state.claims);
  }

  /**
   * @param {Object|null} wip wipMarks().
   * @returns {HTMLElement|null} the hub-wide "n of limit" of live subagent units for the board's header (329 decision 4).
   */
  function wipHub(wip) {
    if (!wip) {
      return null;
    }
    const hint = `Live subagents on the host: ${wip.hub} units of the hub-wide WIP limit (opus 1, sonnet 0.5, haiku 0.25)`;
    return h("span", {class: "pill kanban-wip", "data-wip": "hub", "data-wip-full": String(wip.full), "data-tone": wip.full ? "bad" : null, role: "img", ...named(`WIP ${wip.hub}`, hint)},
      icon("bi-people"), `WIP ${wip.hub}`);
  }

  /**
   * @param {Object|null} wip wipMarks().
   * @returns {HTMLElement|null} per session holding a live subagent its "n of limit", beside the Running column's
   * head; a session at its limit carries the WIP mark (data-wip-full, a cone).
   */
  function wipSessions(wip) {
    if (!wip || !wip.sessions.length) {
      return null;
    }
    return h("span", {class: "kanban-wip-sessions"}, wip.sessions.map((row) => h("span", {class: "pill kanban-wip", "data-wip": row.session, "data-wip-full": String(row.full),
      "data-tone": row.full ? "bad" : null, role: "img", ...named(`${row.name} ${row.text}`, `${row.name}: ${row.live} live subagents, ${row.text} units of the per-session WIP limit${row.full ? "; at its limit, the next spawn waits" : ""}`)},
    row.full ? icon("bi-cone-striped") : null, `${row.name} ${row.text}`)));
  }

  /**
   * @param row - a card's task row.
   * @returns {string} its owner: the worker, else the first R holder, else "".
   */
  const cardOwner = (row) => (row.worker && row.worker !== "-" ? row.worker : (Object.entries(row.roles || {}).find(([, letters]) => letters.includes("R")) || [""])[0]);

  /**
   * @param row - a card's task row, staged changes applied.
   * @param found - {operator, stale, working}: whether an open card of its owner waits on the operator, whether
   * Plan.stale counts it and whether it carries the heartbeat (taskWorking).
   * @returns {Object} the card's KANBAN_STATES entry. An ended row reads failed for a queue job that ended with a
   * non-zero exit, else its status; an open row waits on the operator, else is blocked, else stale unless it works,
   * else its status. A status no entry lists reads as queued, as the hub reads a row without one.
   */
  function cardState(row, found) {
    const open = found.operator ? "operator" : row.status === "blocked" ? "blocked" : found.stale && !found.working ? "stale" : row.status;
    const key = row.ended ? (queueFailed(row) ? "failed" : row.status) : open;
    return KANBAN_STATES.find((entry) => entry.states.includes(key)) || KANBAN_STATES.find((entry) => entry.states.includes("queued"));
  }

  /**
   * @param {Element} node a card or a legend swatch.
   * @param {Object} entry its KANBAN_STATES entry.
   * @returns {Element} node with --card-state set to the entry's theme token and --card-line to its border style.
   */
  function stateTint(node, entry) {
    node.style.setProperty("--card-state", `var(--${entry.tone})`);
    node.style.setProperty("--card-line", entry.line);
    return node;
  }

  function stateLegend() {
    return h("div", {class: "legend kanban-legend", "data-legend-slot": "", role: "group", "aria-label": "Card colours"}, KANBAN_STATES.map((entry) =>
      h("span", {class: "kanban-key", "data-card-state": entry.key}, stateTint(h("i", {class: "kanban-swatch", "aria-hidden": "true"}), entry), entry.label)));
  }

  function ownerFace(row, owner) {
    const nobody = () => h("span", {class: "avatar kanban-nobody", role: "img", ...named("No owner", `${row.task}: no worker and no R holder`)}, icon("bi-person-circle"));
    return h("span", {class: "kanban-owner", "data-owner": owner}, owner ? agentFace(owner, false) : nobody());
  }

  function restage(next) {
    kanban.staged = next;
    taskView.sig = "";
    drawTasks();
  }

  function stageMove(task, targets) {
    const hub = state.tasks.find((row) => row.task === task);
    if (!hub) {
      return;
    }
    let next = kanban.staged;
    for (const target of targets.filter((entry) => (entry.column || entry.status ? hub.movable : hub.editable))) {
      next = Kanban.stage(next, hub, target, Kanban.pending(state.tasks, next));
    }
    restage(next);
  }

  async function applyStaged() {
    const changes = kanban.staged.map(({task, argv}) => ({task, argv}));
    if (changes.length && (await changeTasks(changes, `Apply ${changes.length} changes`, null))) {
      restage([]);
    }
  }

  function cardWhy(task) {
    const found = Kanban.why(state.jobs, task);
    if (!found) {
      return null;
    }
    const share = `${found.applied}/${found.total}`;
    const partly = found.applied ? h("span", {class: "pill kanban-partly", "data-tone": "warn", "data-partly": share, role: "img", ...named(`Partly applied: ${share}`, `${task}: ${found.applied} of the ${found.total} changes of the last batch applied, the others refused`)}, icon("bi-exclamation-diamond"), share) : null;
    return [partly, found.failed.map((job) => h("p", {class: "task-why", "data-job": job.id, title: job.command}, icon("bi-exclamation-triangle"), job.output.trim().split("\n").pop() || job.status))];
  }

  function menuItem(name, label, run, hint) {
    return h("button", {type: "button", class: "btn small ghost", ...named(label, hint), on: {click: (event) => {
      event.currentTarget.closest("details").open = false;
      run();
    }}}, icon(name), label);
  }

  function kanbanMenu(row, cards) {
    const columns = TASK_COLUMNS.map(([id, label]) => menuItem(KANBAN_COLUMN_ICONS[id], label, () => stageMove(row.task, [{column: id}]), `Move ${row.task} to ${label}`));
    const lanes = row.editable ? Kanban.LANES.map(([id, label]) => menuItem("bi-pin-angle", label, () => stageMove(row.task, [{lane: id}]), `Move ${row.task} to ${label}`)) : [];
    const others = cards.filter((other) => other.task !== row.task && !row.after.includes(other.task));
    const follow = row.editable && others.length ? h("select", {class: "field", ...named("Follows", `${row.task} follows the chosen task`), on: {change: (event) => stageMove(row.task, [{after: event.target.value}])}},
      h("option", {value: "", selected: true, disabled: true}, "…"), others.map((other) => h("option", {value: other.task}, other.task))) : null;
    const drops = row.editable ? row.after.map((task) => menuItem("bi-x-lg", task, () => stageMove(row.task, [{drop: task}]), `Remove: ${row.task} no longer follows ${task}`)) : [];
    return h("details", {class: "menu kanban-menu", on: {click: (event) => event.stopPropagation(), keydown: (event) => event.stopPropagation()}},
      h("summary", named("Move", `Move ${row.task}: column, lane and dependencies by keyboard`), icon("bi-three-dots-vertical")),
      h("div", {class: "menu-box"}, h("div", {class: "actions", role: "group", "aria-label": "Column"}, columns), lanes.length ? h("div", {class: "actions", role: "group", "aria-label": "Lane"}, lanes) : null, follow, drops.length ? h("div", {class: "actions", role: "group", "aria-label": "Follows"}, drops) : null,
        kanbanAssign(row), agentStartEntry(row), packageRouting(row.editable ? row.task : "")));
  }

  /**
   * @param {Object} row a board row.
   * @returns {HTMLElement|null} Assign to… (323 decision 10): the hub's agent list without the task's worker; a pick
   * signs `rasci.py set <task> --worker <name>` with one passkey, the item the queue job sheet and the Harbour drop
   * send; null for a row the board cannot change, an ended row, a command or hotfix task, or an empty list.
   */
  function kanbanAssign(row) {
    const names = row.editable && !row.ended && !QueueControls.assignRefusal(row.task) ? QueueControls.assignTargets(state.claims, state.agent_order, row.worker) : [];
    if (!names.length) {
      return null;
    }
    return h("select", {class: "field", "data-assign": row.task, ...named("Assign to…", `Assign ${row.task} to another agent: one passkey; both agents are told`), on: {change: (event) => {
      const name = event.target.value;
      event.target.closest("details").open = false;
      changeTasks([QueueControls.assignChange(row.task, name)], `Assign ${row.task}`, null);
    }}}, h("option", {value: "", selected: true, disabled: true}, "Assign to…"), names.map((name) => h("option", {value: name}, name)));
  }

  function dragFrom(task, mode) {
    return (event) => {
      event.stopPropagation();
      kanban.dragging = {task, mode};
      event.dataTransfer.setData(KANBAN_DRAG, task);
      event.dataTransfer.effectAllowed = mode === "card" ? "move" : "link";
    };
  }

  function cardLabels(row, stale) {
    const label = Kanban.labelOf(row);
    const stop = stale && row.editable ? iconBtn("bi-stop-circle", "Stop", "btn small ghost kanban-stop", (event) => {
      event.stopPropagation();
      stageMove(row.task, [{status: "stopped"}]);
    }, `Stop ${row.task}: stage the status stopped`) : null;
    return [
      label ? h("span", {class: "pill", "data-tone": "neutral", "data-label": label}, KANBAN_LABELS[label]) : null,
      stale ? h("span", {class: "pill kanban-stale", "data-tone": "neutral", "data-label": "stale"}, "Stale", stop) : null,
    ];
  }

  const cardOf = (task) => () => [...document.querySelectorAll("#main .kanban-card")].find((node) => node.dataset.task === task) || null;

  function whyButton(task, id) {
    const card = cardOf(task)();
    return card ? [...card.querySelectorAll(".queue-why")].find((node) => node.dataset.job === id) || null : null;
  }

  function openWhy(task, job) {
    const found = Kanban.whyHere(job);
    const anchor = () => whyButton(task, job.id);
    const body = h("div", {class: "popup-body"}, h("ol", {class: "queue-trace", "aria-label": `Rule trace of ${job.id}`}, found.steps.map((step) => h("li", {}, step))),
      job.reason && job.trace.length ? h("p", {class: "queue-reason"}, `Now: ${job.reason}`) : null);
    openPopup(found.label, [popupHead(icon("bi-signpost-split"), found.label, h("code", {class: "task-id"}, job.task || task)), body], anchor, () => {
      const button = anchor();
      if (button) {
        button.focus();
      }
    });
    const close = popupBox().querySelector(".popup-head button");
    if (close) {
      close.focus();
    }
  }

  function queuePlace(row) {
    const mark = kanban.queue.marks[row.task];
    if (!kanban.queue.line || !mark || mark.place === null) {
      return null;
    }
    return h("span", {class: "queue-place", "data-place": mark.place, role: "img", ...named(`Queue stop ${mark.place} of ${mark.of}`, `${row.task}: stop ${mark.place} of ${mark.of} on the queue line, in grant order`)}, String(mark.place));
  }

  function chipHint(job, chip) {
    if (chip.key === "waited") {
      return `${chip.hint}, since ${absolute.format(stampOf(state.now - job.waited_s))}`;
    }
    return chip.key === "eta" && job.eta_s !== null ? `${chip.hint}, about ${absolute.format(stampOf(state.now + job.eta_s))}` : chip.hint;
  }

  /**
   * @param {Object} row the card's row.
   * @param {Object} job one of its queue jobs.
   * @param {boolean} compact a queue card on the board (pick 23cb2bcc): only its place, the waited and ETA clock and
   * the Why button show, the other chips, the start button and the reason stay hidden in the card and show in the
   * Why popup.
   * @returns {HTMLLIElement} the job's line on the card.
   */
  function queueJob(row, job, compact) {
    const chips = [priorityBadge(job), ...Kanban.jobChips(job).map((chip) => h("span", {class: "pill queue-chip", "data-chip": chip.key, "data-tone": chip.tone, title: chipHint(job, chip), hidden: compact && !QUEUE_CLOCK.includes(chip.key)}, chip.text)),
      ...QueueTab.listValues(job).map((value) => h("span", {class: "pill queue-chip", "data-chip": value.field, hidden: compact}, `${value.label} ${Math.round(value.effective ?? 0)} %`, valueSymbol(value.override)))];
    if (compact && chips[0]) {
      chips[0].hidden = true;
    }
    const start = job.status === "waiting" ? startNow(job, START_NOW) : null;
    if (compact && start) {
      start.hidden = true;
    }
    const open = (event) => {
      event.stopPropagation();
      openWhy(row.task, job);
    };
    const hint = `Why ${job.id} stands at ${Kanban.whyHere(job).place}: the rules queue.py applied, in order`;
    const why = h("button", {type: "button", class: "btn small ghost queue-why", "data-job": job.id, ...named(`Why here: ${job.id}`, hint), on: {click: open}}, icon("bi-question-circle"), h("span", {class: "queue-why-text"}, "Why here?"));
    return h("li", {class: "queue-job", "data-job": job.id, "data-class": job.class || "", "data-kind": job.kind},
      h("div", {class: "queue-chips"}, chips, why, start), job.reason ? h("p", {class: "queue-reason", title: job.reason, hidden: compact}, job.reason) : null);
  }

  /**
   * @param {Object} row the card's row.
   * @param {boolean} compact whether the card is a compact queue card (queueJob()).
   * @returns {HTMLElement|null} the queue jobs of the card while the jobs layer is on.
   */
  function queueJobs(row, compact) {
    const mark = kanban.queue.marks[row.task];
    if (!kanban.queue.jobs || !mark || !mark.jobs.length) {
      return null;
    }
    const more = mark.jobs.length - KANBAN_JOBS_SHOWN;
    return h("ul", {class: "queue-jobs", "aria-label": `Queue jobs of ${row.task}`}, mark.jobs.slice(0, KANBAN_JOBS_SHOWN).map((job) => queueJob(row, job, compact)),
      more > 0 ? h("li", {class: "queue-more muted"}, `+${more} more queue jobs`) : null);
  }

  function broomButton(task) {
    const hint = `Prune ${task}: one passkey sets it stopped; the card leaves at once and ${undoWords()}`;
    const sweep = (event) => {
      event.stopPropagation();
      sweepTask(task);
    };
    return h("button", {type: "button", class: "btn small ghost kanban-broom", "data-broom": task, ...named(`Prune ${task}`, hint), on: {click: sweep}}, icon("bi-brush"), h("span", {class: "tool-word"}, "Prune"));
  }

  function kanbanCard(row, lane, column, cards) {
    const open = () => taskSelect(row.task, cardOf(row.task));
    const own = (event) => !event.target.closest("button, summary, details, select, .kanban-handle");
    const after = () => kanban.dragging && kanban.dragging.mode === "after" && kanban.dragging.task !== row.task;
    const found = kanban.marks[row.task];
    const working = taskWorking(row, found);
    const stale = Plan.stale(row, state.now);
    const owner = cardOwner(row);
    const look = cardState(row, {operator: Boolean(owner) && kanban.waiting.has(agentKey(owner)), stale, working});
    const actions = Prune.cardActions(row, look.key);
    const under = waitsUnder(row.task, kanban.under[row.task]);
    const compact = row.kind === "queue";
    return stateTint(h("li", {
      class: ["task-card", "kanban-card", row.pending ? "pending" : "", working ? "is-working" : ""].filter(Boolean).join(" "), "data-task": row.task, "data-item": `task:${row.task}`, "data-lane": lane, "data-column": column, tabindex: 0,
      "data-card-state": look.key, "data-stale-actions": actions.length ? actions.join(" ") : null, title: `${row.task}: ${look.label}`,
      "data-mark": found.length ? found[0].key : null, "data-marks": found.length ? found.map((mark) => mark.key).join(" ") : null,
      "data-pending": row.pending ? row.pending.map((argv) => argv.join(" ")).join("\n") : null, draggable: row.movable ? "true" : null,
      on: {
        click: (event) => own(event) && open(),
        keydown: (event) => {
          if ((event.key === "Enter" || event.key === " ") && event.target === event.currentTarget) {
            event.preventDefault();
            open();
          }
        },
        dragstart: dragFrom(row.task, "card"),
        dragend: () => {
          kanban.dragging = null;
        },
        dragover: (event) => after() && event.preventDefault(),
        drop: (event) => {
          if (after()) {
            event.preventDefault();
            event.stopPropagation();
            const from = kanban.dragging.task;
            kanban.dragging = null;
            stageMove(row.task, [{after: from}]);
          }
        },
      },
    },
    ownerFace(row, owner),
    h("div", {class: "head-row"}, queuePlace(row), h("code", {class: "task-id", "data-full": row.task}, row.task), under.badge, cardLabels(row, stale), h("span", {class: "spacer"}),
      row.pending ? h("span", {class: "kanban-pending", role: "img", ...named("Staged", row.pending.map(shownArgv).join("\n"))}, icon("bi-pencil")) : null,
      openJobs(row.task).length ? h("span", {class: "kanban-wait", role: "img", ...named("At the runner", `${row.task}: a signed change waits for the runner`)}, icon("bi-hourglass-split")) : null,
      row.editable ? h("span", {class: "kanban-handle", role: "img", draggable: "true", ...named("Follows", `Drag onto the card that waits for ${row.task}`), on: {dragstart: dragFrom(row.task, "after"), dragend: () => {
        kanban.dragging = null;
      }}}, icon("bi-arrow-right-circle")) : null,
      actions.includes("prune") ? broomButton(row.task) : null,
      row.movable ? kanbanMenu(row, cards) : null),
    h("span", {class: "kanban-title", "data-full": titleOf(row)}, titleOf(row)),
    compact ? null : jobCommand(row),
    markChips(row, found),
    !compact && row.worker !== "-" ? h("span", {class: "muted"}, row.worker) : null,
    queueJobs(row, compact),
    row.status === "blocked" && row.why && row.why !== "-" ? h("p", {class: "task-why kanban-blocked-why", title: row.why}, icon("bi-slash-circle"), row.why) : null,
    compact ? null : cardWhy(row.task), under.list), look);
  }

  /**
   * @param {Object} row a Waits.cardOf() row: an operator row that waits without a task here.
   * @param {string} lane its lane id.
   * @param {string} column its column, Kanban.WAITS.
   * @returns {HTMLElement} its card (234): the waving hand, the orange Waits on you pill, its id, what it asks and its
   * agent; a click or Enter opens Waits on Operator, where it is acted on.
   */
  function waitsCard(row, lane, column) {
    const item = row.operator;
    const open = () => go("inbox", null);
    return stateTint(h("li", {class: "task-card kanban-card waits-card", "data-operator": item.id, "data-task": item.id, "data-lane": lane, "data-column": column, "data-card-state": "operator", tabindex: 0,
      title: `${item.id}: waits on you; opens Waits on Operator${item.blocked ? `. ${item.blocked}` : ""}`, on: {click: open, keydown: (event) => {
        if ((event.key === "Enter" || event.key === " ") && event.target === event.currentTarget) {
          event.preventDefault();
          open();
        }
      }}},
    h("div", {class: "head-row"}, wavingHand(`${item.id} waits on you`), pill("Waits on you", "warn"), h("code", {class: "task-id", "data-full": revealed(item.id)}, revealed(item.id))),
    waitsWhat(item),
    item.agent ? h("span", {class: "muted"}, revealed(item.agent)) : null), KANBAN_STATES.find((entry) => entry.key === "operator"));
  }

  /**
   * @param {Object} lane a Kanban.flowBoard() lane.
   * @param {string} column a FLOW column id.
   * @param {string} label its name.
   * @param {Object[]} cards the shown task rows, for the Follows menu.
   * @param {string} mode the lane mode: a drop sets the pin only under priority, and only the task columns take a task drop;
   * a GitHub or work package card takes every column, dropSrc() writes its mapped status or names why the column refuses it.
   * @returns {HTMLElement} the cell, its cards drawn by source: task cards, GitHub cards and sourceCard() for the rest.
   */
  function kanbanCell(lane, column, label, cards, mode) {
    const card = () => kanban.dragging && kanban.dragging.mode === "card" && KANBAN_TASK_COLUMNS.includes(column);
    const source = () => kanban.dragging && kanban.dragging.mode === "source";
    const host = boardHost();
    const paged = pagedRows(`${host.prefix}board:${lane.id}:${column}`, lane.cells[column], host.redraw, host.paging);
    return h("ol", {class: "kanban-cell task-cards", "data-lane": lane.id, "data-column": column, "aria-label": `${lane.label} · ${label}`, on: {
      dragover: (event) => (card() || source()) && event.preventDefault(),
      drop: (event) => {
        if (source()) {
          event.preventDefault();
          const row = kanban.dragging.row;
          kanban.dragging = null;
          dropSrc(row, column);
        } else if (card()) {
          event.preventDefault();
          const task = kanban.dragging.task;
          kanban.dragging = null;
          stageMove(task, mode === "priority" ? [{column}, {lane: lane.id}] : [{column}]);
        }
      },
    }}, paged.shown.map((row) => ({agent: () => kanbanCard(row, lane.id, column, cards), github: () => githubBoardCard(row, lane.id, column), [Waits.SOURCE]: () => waitsCard(row, lane.id, column)}[Kanban.sourceOf(row)] || (() => sourceCard(row, lane.id, column)))()),
    paged.pager ? h("li", {class: "kanban-pager"}, paged.pager) : null);
  }

  /**
   * @param {Object} lane a Kanban.flowBoard() lane.
   * @param {Object[]} cards the shown task rows.
   * @param {Array[]} columns the drawn [[id, label]].
   * @param {string} mode the lane mode; a lane folds per mode, its DOM id counts from index.
   * @param {number} index its place on the board.
   * @returns {HTMLElement} the lane with its toggle and one cell per drawn column.
   */
  function kanbanLane(lane, cards, columns, mode, index) {
    const key = `${mode}:${lane.id}`;
    const open = !kanban.collapsed.has(key);
    const id = `kanban-lane-${index}`;
    const toggle = h("button", {type: "button", class: "lane-toggle", "aria-expanded": String(open), "aria-controls": id, title: `${lane.label}: ${open ? "collapse" : "expand"}`, on: {click: () => {
      if (open) {
        kanban.collapsed.add(key);
      } else {
        kanban.collapsed.delete(key);
      }
      taskView.sig = "";
      drawTasks();
    }}}, icon(open ? "bi-chevron-down" : "bi-chevron-right"), revealed(lane.label), counter(lane.count));
    return h("section", {class: "kanban-lane", "data-lane": lane.id, "data-open": String(open)}, toggle,
      h("div", {class: "kanban-cells", id, hidden: !open}, columns.map(([column, label]) => kanbanCell(lane, column, label, cards, mode))));
  }

  /**
   * @param {number} hidden the Done cards older than 24 h.
   * @param {number} stale the shown cards Plan.stale counts.
   * @param {number} marked the shown cards with a running mark.
   * @returns {Object} bar: the board's controls in three groups by data-tools:
   * "status" (the stale count while there is one, the prune countdown while one waits), "filters" (Running, Stale,
   * Older Done, the queue layers) and "actions" (Apply, Discard, Prune stale); a Home tile shows the bar in its head,
   * the Tasks toolbar moves each group into its place. listed: the staged moves, null without any.
   */
  function kanbanBar(hidden, stale, marked) {
    const count = kanban.staged.length;
    const words = `Apply ${count} changes`;
    const redraw = () => {
      taskView.sig = "";
      drawTasks();
    };
    const apply = h("button", {type: "button", class: "btn small primary", id: "kanban-apply", disabled: count === 0, ...keyAttrs("kanban-apply", named(words, `${words}: one passkey signs every staged move, the runner applies them through rasci.py`)), on: {click: applyStaged}}, icon("bi-check2-all"), h("span", {class: "tool-word"}, "Apply"), counter(count));
    const discard = h("button", {type: "button", class: "btn small", id: "kanban-discard", disabled: count === 0, ...keyAttrs("kanban-discard", named("Discard", "Discard the staged moves")), on: {click: () => restage([])}}, icon("bi-x-circle"), h("span", {class: "tool-word"}, "Discard"));
    const flipOld = () => {
      kanban.old = !kanban.old;
      redraw();
    };
    const flipStale = () => {
      kanban.stale = !kanban.stale;
      redraw();
    };
    const older = h("button", {type: "button", class: "btn small", id: "kanban-old", "aria-pressed": String(kanban.old), ...keyAttrs("kanban-old", named("Older Done", `Done cards older than 24 h: ${hidden}, ${kanban.old ? "shown" : "hidden"}`)), on: {click: flipOld}}, icon(kanban.old ? "bi-eye" : "bi-eye-slash"), h("span", {class: "tool-word"}, "Older Done"), counter(hidden));
    const only = h("button", {type: "button", class: "btn small", id: "kanban-stale-only", "aria-pressed": String(kanban.stale), ...keyAttrs("kanban-stale-only", named("Stale", `Stale: ${stale} cards without a register change for ${Plan.STALE_DAYS} days, ${kanban.stale ? "only these shown" : "every card shown"}`)), on: {click: flipStale}}, icon("bi-hourglass-bottom"), h("span", {class: "tool-word"}, "Stale"), counter(stale));
    const badgeHint = `Stale: ${stale} tasks without a register change for ${Plan.STALE_DAYS} days; opens the prune dialog with every stale task ticked`;
    const stalled = stale ? h("button", {type: "button", class: "pill kanban-stale-badge", id: "kanban-stale", "data-key": "kanban-stale", "data-tone": "warn", ...keyAttrs("kanban-prune", named(`Stale: ${stale}`, badgeHint)), on: {click: openPrune}}, icon("bi-hourglass-bottom"), String(stale)) : null;
    const prune = pruneControls(stale);
    const tools = (key, label, nodes) => h("div", {class: "kanban-tools", "data-tools": key, role: "group", "aria-label": label}, nodes);
    const listed = count ? h("ol", {class: "kanban-staged", id: "kanban-staged", "aria-label": `${words}: the passkey signs exactly these`},
      kanban.staged.map(({task, argv}) => h("li", {"data-task": task}, h("code", {}, shownArgv(argv))))) : null;
    const bar = h("div", {class: "kanban-bar", role: "toolbar", "aria-label": "Board"}, tools("status", "Board status", [wipHub(wipMarks()), stalled, prune.chip]),
      tools("filters", "Board filters", [runningToggle(marked), only, older, queueLegend()]), tools("actions", "Board actions", [apply, discard, prune.open]));
    return {bar, listed};
  }

  function queueLegend() {
    const layers = LegendChips.render(Kanban.QUEUE_LAYERS.map(([id, label, tone]) => ({id, label, tone})), KANBAN_LAYERS, "hidden");
    const words = "The installed queue.py lists no JSON (queue.py list --json): the board numbers the grant order but shows no class, gate, ETA or rule trace";
    const only = state.queue_jobs === null && state.queue_line.length ? h("span", {class: "pill", id: "kanban-queue-order", "data-tone": "warn", role: "img", ...named("Queue order only", words)}, icon("bi-info-circle"), "Order only") : null;
    return [layers, only];
  }

  function bindLayers() {
    if (!kanban.bound) {
      kanban.bound = true;
      ViewStore.on(KANBAN_LAYERS, () => {
        taskView.sig = "";
        drawTasks();
      });
    }
  }

  /**
   * Ends kanban.dragging with every drag, also one whose card left the DOM when a pager turn redrew the board and so
   * never gets its own dragend: a dragend or drop reaching the document, or the first pointer move after the drag,
   * which browsers hold back while one runs.
   */
  function bindDragEnd() {
    if (!kanban.dragBound) {
      kanban.dragBound = true;
      const clear = () => {
        kanban.dragging = null;
      };
      ["dragend", "drop", "pointermove"].forEach((type) => document.addEventListener(type, clear));
    }
  }

  /**
   * @param {HTMLElement} box the drawn .kanban board.
   * @param {Object[]} rows the task rows of every lane, shown or on another lane page.
   * @param {Object|null} away {page, pageOf, open} of the lane pages while there are several, else null: page is the
   * shown one, pageOf(task) the page of the lane holding it, -1 for none, open(index) turns there.
   * Draws each dependency arrow between two shown cards and, for one whose other card is on another lane page, a line
   * from the shown card to the board's top or bottom edge with a focusable marker there that turns to that page
   * (decision 76a6d0c7), then the queue line.
   */
  function kanbanLines(box, rows, away) {
    const svg = box.querySelector("svg.kanban-lines");
    const layer = box.querySelector(".kanban-edges");
    const base = box.getBoundingClientRect();
    const rectIn = (node) => {
      if (!node || !node.getClientRects().length) {
        return null;
      }
      const found = node.getBoundingClientRect();
      // The heartbeat scales a working card about its centre and fires no resize: lines take the resting geometry.
      const beat = node.closest(".is-working");
      const look = beat ? getComputedStyle(beat).transform : "none";
      const scale = look === "none" ? 1 : new DOMMatrixReadOnly(look).a;
      const outer = beat ? beat.getBoundingClientRect() : found;
      const [cx, cy] = [outer.left + outer.width / 2, outer.top + outer.height / 2];
      return {x: cx + (found.left - cx) / scale - base.left, y: cy + (found.top - cy) / scale - base.top, w: found.width / scale, h: found.height / scale};
    };
    const cardNode = (task) => [...box.querySelectorAll(".kanban-card")].find((card) => card.dataset.task === task) || null;
    const rectOf = (task) => rectIn(cardNode(task));
    const stopOf = (task) => {
      const card = cardNode(task);
      return rectIn(card && card.querySelector(".queue-place")) || rectIn(card);
    };
    const centre = (r) => ({x: r.x + r.w / 2, y: r.y + r.h / 2});
    const rim = (r, toward) => {
      const c = centre(r);
      const [dx, dy] = [toward.x - c.x, toward.y - c.y];
      const scale = Math.min(dx ? r.w / 2 / Math.abs(dx) : Infinity, dy ? r.h / 2 / Math.abs(dy) : Infinity, 1);
      return {x: c.x + dx * scale, y: c.y + dy * scale};
    };
    const hub = new Map(state.tasks.map((row) => [row.task, row]));
    const {arrows, queue} = Kanban.lines(rows, kanban.queue.line ? state.queue_line : []);
    const path = (start, end) => `M${fixed(start.x)},${fixed(start.y)} L${fixed(end.x)},${fixed(end.y)}`;
    const marks = [];
    const edges = [];
    for (const {from, to} of arrows) {
      const [a, b] = [rectOf(from), rectOf(to)];
      const staged = !(hub.has(to) && hub.get(to).after.includes(from));
      if (a && b) {
        const d = path(rim(a, centre(b)), rim(b, centre(a)));
        marks.push(s("g", {class: `kanban-arrow${staged ? " pending" : ""}`, "data-from": from, "data-to": to, on: {click: () => stageMove(to, [{drop: from}])}},
          s("title", {}, `${to} follows ${from}: click to remove`), s("path", {class: "kanban-hit", d}), s("path", {class: "kanban-link", d, "marker-end": "url(#kanban-tip)"})));
      } else if ((a || b) && away) {
        const far = a ? to : from;
        const at = away.pageOf(far);
        if (at >= 0 && at !== away.page) {
          const up = at < away.page;
          const edge = {x: centre(a || b).x, y: up ? 0 : base.height};
          const d = a ? path(rim(a, edge), edge) : path(edge, rim(b, edge));
          marks.push(s("g", {class: `kanban-edge-line${staged ? " pending" : ""}`, "data-from": from, "data-to": to}, s("path", {class: "kanban-link", d, "marker-end": "url(#kanban-tip)"})));
          const turn = () => {
            away.open(at);
            const card = [...document.querySelectorAll("#main .kanban-card")].find((node) => node.dataset.task === far);
            if (card) {
              card.focus();
            }
          };
          edges.push(h("button", {type: "button", class: `btn small ghost icon-only kanban-edge${staged ? " pending" : ""}`, "data-from": from, "data-to": to, "data-page": String(at + 1), "data-side": up ? "top" : "bottom", "--edge-x": `${fixed(edge.x)}px`,
            ...named(`${far}: page ${at + 1}`, `${to} follows ${from}; ${far} is on lane page ${at + 1}: open it`), on: {click: turn}}, icon(up ? "bi-arrow-up" : "bi-arrow-down")));
        }
      }
    }
    const focused = layer.contains(document.activeElement) ? [document.activeElement.dataset.from, document.activeElement.dataset.to] : null;
    layer.replaceChildren(...edges);
    const again = focused ? edges.find((node) => node.dataset.from === focused[0] && node.dataset.to === focused[1]) : null;
    if (again) {
      again.focus();
    }
    const stops = queue.map(stopOf).filter(Boolean).map(centre);
    if (stops.length > 1) {
      marks.push(s("polyline", {class: "kanban-queue", "data-tasks": queue.filter((task) => rectOf(task)).join(" "), points: stops.map((at) => `${fixed(at.x)},${fixed(at.y)}`).join(" ")}, s("title", {}, "Queue order")));
    }
    svg.replaceChildren(s("defs", {}, s("marker", {id: "kanban-tip", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 8, markerHeight: 8, markerUnits: "userSpaceOnUse", orient: "auto"}, s("path", {class: "kanban-tip", d: "M0,0 L10,5 L0,10 z"}))), ...marks);
  }

  /**
   * @param {Object[]} lanes the Kanban.flowBoard() lanes.
   * @param {string} mode the lane mode, whose page survives redraws.
   * @returns {Object} pagedRows()'s {shown, pager} of the lanes (127 decision 6, pick 6a49bc23) and their key: as many
   * lanes per page as the leaf holds, each lane weighed by its head and its fullest cell so a tall lane takes a page of
   * its own, paged before any cell, one dot per page named by its lanes; while the lanes take more than one page, the
   * lanes without a card leave the pages, so no page shows only empty lanes; a card dragged over ◀ or ▶ turns the page,
   * so it drops into any lane (decision 76a6d0c7).
   */
  function boardLanes(lanes, mode) {
    const host = boardHost();
    const key = `${host.prefix}board-lanes:${mode}`;
    const weight = (lane) => 1 + Math.max(0, ...Object.values(lane.cells).map((cell) => cell.length));
    const spare = (lane) => !Object.values(lane.cells).some((cell) => cell.length);
    const drag = () => Boolean(kanban.dragging);
    return {key, ...pagedRows(key, lanes, host.redraw, {...host.paging, first: true, weight, spare, drag, label: (page) => page.map((lane) => lane.label).join(", ")})};
  }

  /**
   * @returns {Object} {prefix, redraw, paging} for the board's paged lists where it is drawn now: on the Tasks page
   * their keys carry no prefix and the leaf's fit sizes them; anywhere else, such as a Home tile, the keys carry the
   * screen as prefix and a fixed page of the window's page size, redrawn with that screen, so a tile and the page never
   * share a page, a size or a fit mark.
   */
  function boardHost() {
    return ui.screen === "tasks" ? {prefix: "", redraw: redrawTasks, paging: {}} : {prefix: `${ui.screen}:`, redraw: drawHome, paging: {fixed: Nav.pageSize(window.innerHeight)}};
  }

  function kanbanBoard(shown) {
    const known = new Set(state.tasks.filter((row) => row.movable).map((row) => row.task));
    if (kanban.staged.some((change) => !known.has(change.task))) {
      kanban.staged = kanban.staged.filter((change) => known.has(change.task));
    }
    const ids = new Set(shown.map((row) => row.task));
    const placed = Kanban.pending(state.tasks, kanban.staged).filter((row) => ids.has(row.task) && Kanban.onBoard(row) && !sweepHidden(row) && boardShows(row));
    const sources = markSources();
    kanban.marks = Object.fromEntries(placed.map((row) => [row.task, Kanban.marks(row, sources)]));
    kanban.waiting = new Set(openInbox().filter((item) => !item.until && item.agent).map((item) => agentKey(item.agent)));
    const marked = placed.filter((row) => kanban.marks[row.task].length);
    const running = kanban.running ? marked : placed;
    const stale = running.filter((row) => Plan.stale(row, state.now));
    const rows = kanban.stale ? stale : running;
    if (!rows.length && (kanban.running || kanban.stale)) {
      const {bar, listed} = kanbanBar(0, stale.length, marked.length);
      kanban.bar = bar;
      kanban.hiddenOnly = false;
      boardEye().paint(0, false, 0, false);
      return h("div", {class: "kanban-box"}, listed, noTaskState(taskView.dom));
    }
    bindLayers();
    bindDragEnd();
    kanban.queue = {marks: Kanban.queued(rows, state.queue_line, state.queue_jobs), ...Kanban.layers(ViewStore.get(KANBAN_LAYERS))};
    const pick = boardPick();
    const laid = waitsLaid(rows, shown);
    kanban.under = laid.under;
    const counted = kanban.only ? rows : rows.map((row) => Waits.withCount(row, (laid.under[row.task] || []).length));
    const loose = kanban.only ? [] : laid.rows.filter((row) => Object.hasOwn(laid.loose, row.task)).map((row) => Waits.cardOf(row, laid.loose[row.task]));
    const others = kanban.running || kanban.stale ? [] : [...loose, ...boardOthers()];
    const columns = kanban.only ? [kanban.only] : pick.columns;
    const look = {now: state.now, old: kanban.old, columns, lanes: pick.lanes, reveal: kanban.reveal, waits: !kanban.only};
    const asked = Kanban.flowBoard(counted, others, {...look, hiddenOnly: kanban.hiddenOnly});
    const folded = kanban.reveal ? 0 : asked.folded;
    const flow = kanban.hiddenOnly && !folded ? Kanban.flowBoard(counted, others, look) : asked;
    kanban.hiddenOnly = kanban.hiddenOnly && folded > 0;
    const eye = boardEye();
    eye.paint(folded, kanban.hiddenOnly, 0, false);
    const cards = flow.lanes.flatMap((lane) => Object.values(lane.cells).flat());
    const tasks = cards.filter((row) => Kanban.sourceOf(row) === "agent");
    const wip = wipMarks();
    const head = h("div", {class: "kanban-head"}, flow.columns.map(([id, label]) => h("h3", {class: "task-column group-title", "data-column": id}, Object.hasOwn(KANBAN_COLUMN_ICONS, id) ? icon(KANBAN_COLUMN_ICONS[id]) : null, label,
      counter(cards.filter((row) => Kanban.flowColumn(row) === id).length), id === "running" ? wipSessions(wip) : null)));
    const paged = boardLanes(flow.lanes, pick.lanes);
    const lanes = h("div", {class: "kanban", "data-columns": String(flow.columns.length), "data-lanes": pick.lanes, "data-paged": paged.key}, head,
      paged.shown.map((lane) => kanbanLane(lane, tasks, flow.columns, pick.lanes, flow.lanes.indexOf(lane))), s("svg", {class: "kanban-lines", "aria-hidden": "true"}), h("div", {class: "kanban-edges"}));
    const laneOf = new Map(flow.lanes.flatMap((lane) => Object.values(lane.cells).flat().map((row) => [row.task, lane])));
    const away = paged.pageOf ? {page: paged.page, open: paged.open, pageOf: (task) => (laneOf.has(task) ? paged.pageOf(laneOf.get(task)) : -1)} : null;
    let attached = false;
    // fadeSwap() inserts the board after a view transition starts, and Chrome first reports it unplaced at 0×0: only a board that was in the page and left it stops watching.
    const watch = new ResizeObserver(() => {
      if (lanes.isConnected) {
        attached = true;
        kanbanLines(lanes, tasks, away);
      } else if (attached) {
        watch.disconnect();
      }
    });
    watch.observe(lanes);
    const {bar, listed} = kanbanBar(Kanban.board(rows, {now: state.now, old: false}).hidden, stale.length, marked.length);
    kanban.bar = bar;
    const box = h("div", {class: "kanban-scroll"}, lanes);
    return h("div", {class: "kanban-box"}, listed, boardViewBar(pick, ui.screen === "tasks" ? null : eye.root), stateLegend(), box, paged.pager ? h("div", {class: "kanban-pager"}, paged.pager) : null);
  }
