const Kanban = (() => {
  "use strict";
  const {BEAT_S, MARKS, span, head, marks} = typeof KanbanMarks === "object" ? KanbanMarks : require("./kanban-marks.js");
  const COLUMNS = [["queued", "Waiting"], ["running", "Running"], ["done", "Done"]];
  const LANES = [["p1", "P1"], ["p2", "P2"], ["p3", "P3"], ["p4", "P4+"], ["unpinned", "Unpinned"]];
  const PINS = {p1: 1, p2: 2, p3: 3};
  const FREE_FROM = 4;
  const OFF = ["command"];
  const DAY = 86400;
  const MINUTE = 60;
  const REFUSED = ["failed", "refused"];
  const QUEUE = "queue/";
  const RUNNING = "run";
  const QUEUE_LAYERS = [["line", "Queue line", "k-queue-line"], ["jobs", "Queue jobs", "k-queue-jobs"]];

  const onBoard = (row) => !OFF.includes(row.kind);
  const laneOf = (prio) => (prio === null ? "unpinned" : prio >= FREE_FROM ? "p4" : `p${Math.max(prio, 1)}`);
  const labelOf = (row) => (row.status === "blocked" || row.status === "stopped" ? row.status : null);
  const old = (row, now) => columnOf(row) === "done" && row.end !== null && now - row.end > DAY;
  const score = (row) => (row.wsjf ? row.wsjf.score : null);

  /**
   * @param row - a task row.
   * @returns "done" for done and stopped, "running" for running and for blocked once started, else "queued".
   */
  function columnOf(row) {
    if (row.status === "done" || row.status === "stopped") {
      return "done";
    }
    return row.status === "running" || (row.status === "blocked" && row.start !== null) ? "running" : "queued";
  }

  function ranked(a, b) {
    const pins = (a.prio === null) - (b.prio === null) || (a.prio || 0) - (b.prio || 0);
    const scores = (score(a) === null) - (score(b) === null) || (score(b) || 0) - (score(a) || 0);
    return pins || scores || a.task.localeCompare(b.task, "en");
  }

  /**
   * @param rows - the task rows to place, staged changes applied.
   * @param options - {now, old: true shows Done cards that ended more than 24 h ago}.
   * @returns {lanes, hidden}: per lane of LANES {id, label, count, cells: {column: rows}}, each cell in pin then WSJF
   * order (WSJF rank alone in Unpinned), and the count of hidden old Done cards. Operator commands are never placed;
   * a pin below 1 counts as P1.
   */
  function board(rows, options) {
    const placed = rows.filter(onBoard);
    const hidden = options.old ? [] : placed.filter((row) => old(row, options.now));
    const shown = placed.filter((row) => !hidden.includes(row)).sort(ranked);
    const lanes = LANES.map(([id, label]) => {
      const own = shown.filter((row) => laneOf(row.prio) === id);
      return {id, label, count: own.length, cells: Object.fromEntries(COLUMNS.map(([column]) => [column, own.filter((row) => columnOf(row) === column)]))};
    });
    return {lanes, hidden: hidden.length};
  }

  /**
   * @param rows - every task row, staged changes applied.
   * @param task - the task that moves into P4+.
   * @returns the lowest pin from 4 no other open task holds.
   */
  function freePin(rows, task) {
    const held = new Set(rows.filter((row) => row.task !== task && !row.ended && row.prio !== null).map((row) => row.prio));
    let pin = FREE_FROM;
    while (held.has(pin)) {
      pin += 1;
    }
    return pin;
  }

  const slotOf = (target) => (target.after ? `after:${target.after}` : target.drop ? `after:${target.drop}` : target.lane ? "prio" : "status");
  const slotOfArgv = (argv) => (argv[2] === "--after" || argv[2] === "--drop-after" ? `after:${argv[3]}` : argv[2] === "--status" ? "status" : "prio");

  /**
   * @param row - the hub's row of the moved card.
   * @param target - {column}, {status}, {lane}, {after: the task it follows} or {drop: the task it no longer follows}.
   * @param rows - every task row, staged changes applied, for the free pin.
   * @returns the rasci.py argv of the move against the hub's row, or null when the row already reads so.
   */
  function move(row, target, rows) {
    if (target.column) {
      return columnOf(row) === target.column ? null : ["set", row.task, "--status", target.column];
    }
    if (target.status) {
      return row.status === target.status ? null : ["set", row.task, "--status", target.status];
    }
    if (target.lane) {
      if (laneOf(row.prio) === target.lane) {
        return null;
      }
      return target.lane === "unpinned" ? ["set", row.task, "--unpin"] : ["set", row.task, "--prio", String(PINS[target.lane] || freePin(rows, row.task))];
    }
    if (target.after) {
      return target.after === row.task || row.after.includes(target.after) ? null : ["set", row.task, "--after", target.after];
    }
    return target.drop && row.after.includes(target.drop) ? ["set", row.task, "--drop-after", target.drop] : null;
  }

  /**
   * @param staged - the staged changes, each {task, argv}.
   * @param row - the hub's row of the moved card.
   * @param target - as move() takes it.
   * @param rows - every task row, staged changes applied.
   * @returns the new staged list: the move replaces an earlier one of the same task and kind (status, pin, or one
   * dependency), and a move back to the hub's state leaves only the drop of that earlier one.
   */
  function stage(staged, row, target, rows) {
    const slot = slotOf(target);
    const kept = staged.filter((change) => !(change.task === row.task && slotOfArgv(change.argv) === slot));
    const argv = move(row, target, rows);
    return argv ? [...kept, {task: row.task, argv}] : kept;
  }

  /**
   * @param rows - the hub's task rows.
   * @param staged - the staged changes.
   * @returns the rows as they read once the staged changes are applied, a changed row with pending, the argv
   * staged for it; the others unchanged.
   */
  function pending(rows, staged) {
    return rows.map((row) => {
      const own = staged.filter((change) => change.task === row.task);
      if (!own.length) {
        return row;
      }
      const next = {...row, after: [...row.after], pending: own.map((change) => change.argv)};
      for (const {argv} of own) {
        const [, , flag, value] = argv;
        if (flag === "--status") {
          Object.assign(next, {status: value, ended: value === "done" || value === "stopped", end: null});
        } else if (flag === "--prio") {
          next.prio = Number(value);
        } else if (flag === "--unpin") {
          next.prio = null;
        } else if (flag === "--after") {
          next.after.push(value);
        } else {
          next.after = next.after.filter((task) => task !== value);
        }
      }
      return next;
    });
  }

  /**
   * @param rows - the shown cards' rows, staged changes applied.
   * @param line - the hub's queue_line: tasks holding a live queue entry, in grant order.
   * @returns {arrows, queue}: one {from, to} per after dependency between two shown cards, and the shown tasks of the
   * queue line in its order.
   */
  function lines(rows, line) {
    const shown = new Set(rows.map((row) => row.task));
    const arrows = rows.flatMap((row) => row.after.filter((task) => task !== row.task && shown.has(task)).map((from) => ({from, to: row.task})));
    return {arrows, queue: line.filter((task) => shown.has(task))};
  }

  /**
   * @param jobs - the hub's jobs.
   * @param task - a card's task.
   * @returns {failed, applied, total} over the task's changes in its newest signed batch (a job without a batch is
   * one of its own): failed the jobs rasci.py or the runner refused, oldest first, applied the count rasci.py ran;
   * null when none of them failed.
   */
  function why(jobs, task) {
    const own = jobs.filter((job) => job.kind === "task" && job.task === task).sort((a, b) => a.created_ts - b.created_ts);
    const newest = own[own.length - 1];
    const batch = !newest ? [] : newest.batch ? own.filter((job) => job.batch === newest.batch) : [newest];
    const failed = batch.filter((job) => REFUSED.includes(job.status));
    return failed.length ? {failed, applied: batch.filter((job) => job.status === "done").length, total: batch.length} : null;
  }

  /**
   * @param rows - the shown cards' rows.
   * @param line - the hub's queue_line: tasks holding a live queue entry, in grant order.
   * @param jobs - the hub's queue_jobs: the rows of `queue.py list --json` in grant order, null where the installed
   * queue.py lists no JSON.
   * @returns {task: {place, of, jobs}} for each shown card the queue concerns: place its 1-based stop on the queue
   * line (null for a card off the line), of the line's length, and jobs its queue jobs in grant order, a queue card's
   * own job and a task card's jobs by task; jobs stays empty without queue_jobs.
   */
  function queued(rows, line, jobs) {
    const found = {};
    for (const row of rows) {
      const place = line.indexOf(row.task);
      const own = (jobs || []).filter((job) => (row.kind === "queue" ? `${QUEUE}${job.id}` === row.task : job.task === row.task));
      if (place >= 0 || own.length) {
        found[row.task] = {place: place >= 0 ? place + 1 : null, of: line.length, jobs: own};
      }
    }
    return found;
  }

  const placeOf = (job) => (typeof job.position === "number" ? `#${job.position}` : job.position === RUNNING ? "running" : job.position || "?");

  /**
   * @param job - one queue_jobs row.
   * @returns the chips of its card overlay in display order, each {key, text, hint, tone}: its grant position, class,
   * pin, WSJF, the gate it runs (its kind), how long it waits and its ETA; a class, pin, WSJF or wait the row lacks
   * leaves its chip out, an unknown ETA reads "ETA ?".
   */
  function jobChips(job) {
    const running = job.position === RUNNING;
    const chips = [{key: "position", text: placeOf(job), hint: `${job.id}: ${running ? "granted, running now" : `grant position ${placeOf(job)}`}`, tone: "neutral"}];
    if (job.class) {
      chips.push({key: "class", text: job.class, hint: `${job.id}: class ${job.class}`, tone: "neutral"});
    }
    if (job.prio !== null) {
      chips.push({key: "prio", text: `P${job.prio}`, hint: `${job.id}: its task is pinned P${job.prio}`, tone: "neutral"});
    }
    if (job.wsjf !== null) {
      chips.push({key: "wsjf", text: `WSJF ${Number(job.wsjf.toFixed(2))}`, hint: `${job.id}: WSJF ${job.wsjf} of its task`, tone: "neutral"});
    }
    chips.push({key: "gate", text: job.kind || "?", hint: `${job.id}: runs the gate ${job.kind || "of an unknown kind"}`, tone: "teal"});
    if (job.waited_s !== null) {
      chips.push({key: "waited", text: `${running ? "waited" : "waits"} ${span(job.waited_s)}`, hint: `${job.id}: ${running ? "waited" : "waits"} ${span(job.waited_s)} in the queue`, tone: "neutral"});
    }
    const eta = job.eta_s === null ? "no ETA learned yet" : `${running ? "ends" : "starts"} in about ${span(job.eta_s)}`;
    chips.push({key: "eta", text: job.eta_s === null ? "ETA ?" : `ETA ${span(job.eta_s)}`, hint: `${job.id}: ${eta}`, tone: "neutral"});
    return chips;
  }

  /**
   * @param job - one queue_jobs row.
   * @returns {label, place, steps}: the popover's name, where the job stands (#n, running or the word queue.py gave)
   * and the rule trace that put it there, in the order queue.py applied it; a row without a trace shows its reason
   * as the only step, one without either says so.
   */
  function whyHere(job) {
    const steps = job.trace.length ? job.trace : [job.reason || "queue.py gave no trace and no reason for this job"];
    return {label: `Why here: ${job.id} at ${placeOf(job)}`, place: placeOf(job), steps};
  }

  /**
   * @param hidden - the kanban.hidden view-store list: the queue layers switched off.
   * @returns {line, jobs}: whether the numbered queue line and the job overlay of the cards show.
   */
  function layers(hidden) {
    return Object.fromEntries(QUEUE_LAYERS.map(([id]) => [id, !hidden.includes(id)]));
  }

  /**
   * @param jobs - the hub's queue_jobs.
   * @returns them with waited_s and eta_s in whole minutes.
   */
  function queueSig(jobs) {
    const minutes = (value) => (value === null ? null : Math.floor(value / MINUTE));
    return jobs === null ? null : jobs.map((job) => ({...job, waited_s: minutes(job.waited_s), eta_s: minutes(job.eta_s)}));
  }

  /**
   * @param row - a row of state.tasks.
   * @returns {string} the command a queue job shows below its title headline (130): the held command of a queue row
   * that carries a title, else "", since an untitled row's title already is its command.
   */
  function commandOf(row) {
    return row.kind === "queue" && row.queue && row.queue.title ? String(row.queue.cmd || "") : "";
  }

  /**
   * @param row - a row of state.tasks.
   * @returns {string[]} the plain texts the Tasks search matches, lower-cased: task, title (a queue job's title,
   * 130), worker, branch, workdir, objective and a titled queue job's command.
   */
  function searchTexts(row) {
    return [row.task, row.title, row.worker, row.branch, row.workdir, row.objective, commandOf(row)].map((text) => String(text).toLowerCase());
  }

  const FLOW = [["open", "Open"], ["draft", "Draft"], ["review", "Review"], ["changes", "Changes requested"], ["queued", "Waiting"], ["running", "Running"], ["ready", "Ready to merge"], ["done", "Done"]];
  const FLOW_IDS = FLOW.map(([id]) => id);
  const WAITS = ["waits", "🙋 Waits on you"];
  const PRESETS = [
    ["agents", "Agents", ["queued", "running", "done"]],
    ["prs", "PRs", ["draft", "review", "changes", "queued", "ready", "done"]],
    ["issues", "Issues", ["open", "running", "done"]],
    ["all", "All", FLOW_IDS],
  ];
  const LANE_MODES = [["priority", "Priority"], ["repo", "Repository"], ["account", "Account"], ["type", "Type"], ["none", "None"]];
  const TYPES = [["agents", "Agent tasks"], ["pr", "Pull requests"], ["issue", "Issues"], ["openproject", "Work packages"], ["gantt", "Gantt plan"], ["artifact", "Artifacts"]];
  const BASE_TYPES = 3;
  const ENDED = ["MERGED", "CLOSED"];
  const PENDING = ["PENDING", "EXPECTED"];
  const RED = ["FAILURE", "ERROR"];
  const NO_REPO = "No repository";
  const NO_ACCOUNT = "No account";
  const ACCOUNT_PATH = /\/github\.com\/([^/]+)\//;
  const stateOf = (row) => String(row.state || "OPEN").toUpperCase();

  /**
   * @param row - a GitHubInbox.rowOf() PR row.
   * @returns its FLOW column: Done once merged or closed, Draft, Changes requested, Waiting while its checks run, Ready
   * to merge once approved with no red check, else Review.
   */
  function prColumn(row) {
    if (ENDED.includes(stateOf(row))) {
      return "done";
    }
    if (row.draft) {
      return "draft";
    }
    if (row.review === "CHANGES_REQUESTED") {
      return "changes";
    }
    if (PENDING.includes(row.checks)) {
      return "queued";
    }
    return row.review === "APPROVED" && !RED.includes(row.checks) ? "ready" : "review";
  }

  /**
   * @param row - a GitHubInbox.rowOf() issue row.
   * @returns its FLOW column: Done once closed, Running while a linked PR is open, else Open.
   */
  function issueColumn(row) {
    if (ENDED.includes(stateOf(row))) {
      return "done";
    }
    return (row.prs || []).length ? "running" : "open";
  }

  /**
   * @param row - a board row of any source (146).
   * @returns its source: the row's source, agent for a row that names none, as the hub's task rows did before 146.
   */
  const sourceOf = (row) => (typeof row.source === "string" && row.source ? row.source : "agent");

  /**
   * @param row - a board row of any source.
   * @returns its column: WAITS while an operator row of it waits (234), else its FLOW column by source: columnOf for
   * an agent task, prColumn or issueColumn for GitHub, else the column its source mapped it to (an OpenProject status
   * through the mapping table, a collector its slowest member's), Open for one outside FLOW.
   */
  function flowColumn(row) {
    if (row.waiting > 0) {
      return WAITS[0];
    }
    const source = sourceOf(row);
    if (source === "agent") {
      return columnOf(row);
    }
    if (source === "github") {
      return row.kind === "pr" ? prColumn(row) : issueColumn(row);
    }
    return FLOW_IDS.includes(row.column) ? row.column : "open";
  }

  /**
   * @param picked - the column ids a menu ticked.
   * @returns the known ones in FLOW order without repeats; every column for none.
   */
  function shownColumns(picked) {
    const kept = FLOW_IDS.filter((id) => picked.includes(id));
    return kept.length ? kept : FLOW_IDS;
  }

  /**
   * @param columns - the shown column ids.
   * @returns the PRESETS id whose columns are exactly these, "" for a hand-picked set.
   */
  function presetOf(columns) {
    const found = PRESETS.find(([, , ids]) => ids.length === columns.length && ids.every((id) => columns.includes(id)));
    return found ? found[0] : "";
  }

  /**
   * @param row - a task row or a GitHubInbox.rowOf() row.
   * @returns the account it belongs to: the owner of an owner/name repo, else the owner in a github.com path of its
   * worktree or workdir, else "".
   */
  function accountOf(row) {
    const repo = String(row.repo || "");
    if (repo.includes("/") && !repo.startsWith("/")) {
      return repo.split("/")[0];
    }
    const found = ACCOUNT_PATH.exec(String(row.worktree || "") || String(row.workdir || ""));
    return found ? found[1] : "";
  }

  const typeOf = (row) => ({agent: "agents", operator: "agents", github: row.kind}[sourceOf(row)] || sourceOf(row));

  /**
   * @param rows - the placed rows.
   * @param mode - a LANE_MODES id.
   * @returns [[id, label], ...] of the mode's lanes: LANES for priority, TYPES for type (the source lanes past the first
   * three only while a row holds them), one lane for none, else one per distinct repository or account by name, the
   * empty one last.
   */
  function laneSet(rows, mode) {
    if (mode === "priority") {
      return LANES;
    }
    if (mode === "type") {
      return TYPES.filter(([id], index) => index < BASE_TYPES || rows.some((row) => typeOf(row) === id));
    }
    if (mode === "none") {
      return [["all", "All"]];
    }
    const of = mode === "repo" ? (row) => String(row.repo || "") : accountOf;
    const names = [...new Set(rows.map(of))].sort((a, b) => (a === "") - (b === "") || a.localeCompare(b, "en"));
    return names.map((name) => [name || "-", name || (mode === "repo" ? NO_REPO : NO_ACCOUNT)]);
  }

  /**
   * @param row - a placed row.
   * @param mode - a LANE_MODES id.
   * @returns the id of its lane under laneSet(): a GitHub row is Unpinned under priority.
   */
  function laneKey(row, mode) {
    const keys = {
      priority: () => (sourceOf(row) === "agent" ? laneOf(row.prio) : "unpinned"),
      repo: () => String(row.repo || "") || "-",
      account: () => accountOf(row) || "-",
      type: () => typeOf(row),
      none: () => "all",
    };
    return keys[mode]();
  }

  const opened = (a, b) => (a.created || 0) - (b.created || 0) || a.task.localeCompare(b.task, "en");

  /**
   * @param tasks - the agent task rows to place, staged changes applied.
   * @param others - the rows of every other source to place (146): GitHub, work packages and collectors, Gantt
   * versions and artifacts.
   * @param options - {now, old, columns: the shown column ids, lanes: a LANE_MODES id, reveal: true draws the cards of
   * hidden columns as well, hiddenOnly: true draws only the hidden columns that hold a card (221), waits: false leaves
   * the WAITS column out}.
   * @returns {columns, lanes, hidden, folded}: columns the drawn [[id, label]], WAITS first and never folded (234),
   * then FLOW order; lanes as board() names them with a cell per column, tasks first in pin then WSJF order, the other
   * rows by opening; hidden the old Done tasks board() hides, folded the cards whose column is not shown, counted while
   * reveal is off too. hiddenOnly leaves WAITS out too, since it holds no hidden card.
   */
  function flowBoard(tasks, others, options) {
    const ranked = board(tasks, {now: options.now, old: options.old});
    const shown = [...ranked.lanes.flatMap((lane) => COLUMNS.flatMap(([column]) => lane.cells[column])), ...[...others].sort(opened)];
    const picked = shownColumns(options.columns);
    const folded = shown.filter((row) => flowColumn(row) !== WAITS[0] && !picked.includes(flowColumn(row)));
    const holding = FLOW_IDS.filter((id) => !picked.includes(id) && folded.some((row) => flowColumn(row) === id));
    const lead = options.waits === false ? [] : [WAITS[0]];
    const drawn = options.hiddenOnly ? holding : [...lead, ...(options.reveal ? FLOW_IDS.filter((id) => picked.includes(id) || holding.includes(id)) : picked)];
    const placed = shown.filter((row) => drawn.includes(flowColumn(row)));
    const ids = [WAITS[0], ...FLOW_IDS];
    const lanes = laneSet(placed, options.lanes).map(([id, label]) => {
      const own = placed.filter((row) => laneKey(row, options.lanes) === id);
      return {id, label, count: own.length, cells: Object.fromEntries(ids.map((column) => [column, own.filter((row) => flowColumn(row) === column)]))};
    });
    return {columns: [WAITS, ...FLOW].filter(([id]) => drawn.includes(id)), lanes, hidden: ranked.hidden, folded: folded.length};
  }

  /**
   * @param view - the /api/wip answer {setting: {per_session, hub}, live: {sessions: [{session, live, units}], units}},
   * null before it arrived.
   * @param claims - state.claims, whose session and agent name a session.
   * @returns {Object|null} the board's WIP marks (329 decision 4): {hub, full, sessions: [{session, name, live, text,
   * full}]}, hub and each text "n of limit" in model units, full once the units reach the limit (the WIP mark); a session
   * without a claim is named by its first 8 characters; null without a valid answer.
   */
  function wipBoard(view, claims) {
    const setting = view && view.setting;
    const live = view && view.live;
    if (!setting || !live || !Array.isArray(live.sessions) || typeof setting.per_session !== "number" || typeof setting.hub !== "number") {
      return null;
    }
    const names = new Map((claims || []).filter((claim) => claim.session && claim.agent).map((claim) => [claim.session, claim.agent]));
    const unit = (value) => String(Math.round(value * 100) / 100);
    const sessions = live.sessions.map((row) => ({session: row.session, name: names.get(row.session) || String(row.session).slice(0, 8), live: row.live,
      text: `${unit(row.units)} of ${setting.per_session}`, full: row.units >= setting.per_session}));
    return {hub: `${unit(live.units)} of ${setting.hub}`, full: live.units >= setting.hub, sessions};
  }

  return {COLUMNS, LANES, FREE_FROM, QUEUE_LAYERS, BEAT_S, MARKS, FLOW, WAITS, PRESETS, LANE_MODES, TYPES, onBoard, columnOf, laneOf, labelOf, board, freePin, move, stage, pending, lines, why, span, queued, jobChips, whyHere, layers, queueSig, head, marks, commandOf, searchTexts,
    sourceOf, prColumn, issueColumn, flowColumn, shownColumns, presetOf, accountOf, laneSet, laneKey, flowBoard, wipBoard};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Kanban;
}
