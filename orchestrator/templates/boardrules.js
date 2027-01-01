const BoardRules = (() => {
  "use strict";
  const {FLOW, LANE_MODES, accountOf, board, flowColumn, laneOf, sourceOf} = typeof Kanban === "object" ? Kanban : require("./kanban.js");
  const Cloud = typeof CloudBoard === "object" ? CloudBoard : require("./cloudboard.js");
  const WORKERS = [["operator", "Operator", "bi-person-fill"], ["internal", "Internal", "bi-laptop"], ["remote", "Remote", "bi-cloud"], ["subagent", "Subagent", "bi-cpu"], ["external", "External", "bi-globe2"]];
  const ALWAYS = ["waits", "laptop", "remote", "done"];
  const NAMES = {...Object.fromEntries(FLOW), backlog: "Backlog", waits: "Waits on you", laptop: "Laptop", remote: "Remote", running: "In progress"};
  const BACKLOG = "backlog";
  const BEFORE = [BACKLOG, "waits", "open"];
  const AFTER = ["queued", "laptop", "remote", "running", "draft", "review", "changes", "ready", "done"];
  const SESSION = "session";
  const HERE = ["agent", "artifact", SESSION];
  const LANES = [["priority", "Priority"], ["regular", "Regular"]];
  const FIRST_PINS = ["p1", "p2", "p3"];
  const TYPES = [["agents", "Agent tasks"], ["remote", "Remote agents"], ["pr", "Pull requests"], ["issue", "Issues"], ["openproject", "Work packages"], ["gantt", "Gantt plan"], ["artifact", "Artifacts"], [BACKLOG, "Backlog"]];
  const NO_NAME = {repo: "No repository", account: "No account"};
  const HELPER = "helper";
  const REMOTE = "remote";
  const OPERATOR = "operator";
  const SUBAGENT = /^subagent\b/i;
  const REMOTE_COLUMNS = {"needs you": "waits", "not started": "queued", "handed over": "review", done: "review", closed: "done", merged: "done"};
  const OPEN_LIMIT = 40;
  const HELD = ["laptop", REMOTE];
  const LIMIT_MOST = 999;
  const UNSEEN = 600;
  const CARD = {height: 52, gap: 5, pad: 6, pager: 30, width: 300};
  const LANE = {toggle: 26, frame: 38, gap: 4, between: 6};
  const isHelper = (row) => sourceOf(row) === HELPER;
  const counted = (rows) => rows.filter((row) => !isHelper(row)).length;

  /**
   * @param {Object} row a card of any source.
   * @returns {string} the column it stands in: waits while something of it waits for the operator, the column a remote
   * agent, a helper or a point of the backlog names, the own name of an OpenProject status no column stands for, laptop for work that runs on
   * this machine, else its state.
   */
  function columnOf(row) {
    const state = flowColumn(row);
    if (state === "waits") {
      return state;
    }
    if ([REMOTE, BACKLOG].includes(sourceOf(row)) || isHelper(row)) {
      return row.column;
    }
    if (row.own_status) {
      return row.own_status;
    }
    return state === "running" && HERE.includes(sourceOf(row)) ? "laptop" : state;
  }

  /**
   * @param {string} id a column.
   * @returns {string} its name in words.
   */
  const nameOf = (id) => (Object.hasOwn(NAMES, id) ? NAMES[id] : id);

  /**
   * @param {string[]} held the columns of the shown cards.
   * @param {string[]} statuses the names of the OpenProject statuses, in the order OpenProject gives.
   * @returns {string[]} the columns of the board: those that always stand, and each other one a shown card is in; the own
   * names of OpenProject stand between Open and the work.
   */
  function columnsOf(held, statuses) {
    const known = [...BEFORE, ...AFTER];
    const own = [...statuses.filter((name) => held.includes(name)), ...held.filter((name) => !statuses.includes(name))].filter((name) => !known.includes(name));
    const kept = (ids) => ids.filter((id) => ALWAYS.includes(id) || held.includes(id));
    return [...kept(BEFORE), ...new Set(own), ...kept(AFTER)];
  }

  /**
   * @param {Object} row a card.
   * @returns {string} its lane: the one it names, else priority for a pin P1 to P3 and regular for every other one.
   */
  const laneName = (row) => row.lane || (FIRST_PINS.includes(laneOf(Number.isFinite(row.prio) ? row.prio : null)) ? "priority" : "regular");

  /**
   * @param {Object} row an agent task's row, staged changes applied.
   * @param {string} lane priority or regular.
   * @param {Object} hub the hub's row of the task.
   * @returns {string|null} the pin lane Kanban.stage() takes for a move there: the hub's own one takes a staged pin back;
   * null while the task is in the lane.
   */
  function pinFor(row, lane, hub) {
    if (laneName(row) === lane) {
      return null;
    }
    if (laneName(hub) === lane) {
      return laneOf(hub.prio);
    }
    return lane === "priority" ? "p3" : "unpinned";
  }

  const typeOf = (row) => ({agent: "agents", [OPERATOR]: "agents", [HELPER]: "agents", [SESSION]: "agents", github: row.kind}[sourceOf(row)] || sourceOf(row));

  const nameOrDash = (name) => (name ? String(name) : "-");
  const LANE_KEYS = {priority: laneName, repo: (row) => nameOrDash(row.repo), account: (row) => nameOrDash(accountOf(row)), type: typeOf, none: () => "all"};

  /**
   * @param {Object[]} rows the shown cards.
   * @param {string} mode a Kanban.LANE_MODES id.
   * @returns {string[][]} [id, label] of its lanes: Priority above Regular, the types that hold a card, one lane for none,
   * else one per repository or account by name, the empty name last.
   */
  function lanesOf(rows, mode) {
    const held = new Set(rows.map(LANE_KEYS[mode]));
    const fixed = {priority: LANES, type: TYPES.filter(([id]) => held.has(id)), none: [["all", "All"]]};
    return Object.hasOwn(fixed, mode) ? fixed[mode] : [...held].sort((a, b) => (a === "-") - (b === "-") || a.localeCompare(b, "en")).map((name) => [name, name === "-" ? NO_NAME[mode] : name]);
  }

  /**
   * @param {Object} row a card.
   * @returns {string} what no other card has: a remote agent may bear the name of a task of the register.
   */
  const idOf = (row) => `${sourceOf(row)}:${row.task}`;

  /**
   * @param {Object[]} rows cards in the order of the board.
   * @returns {Object[]} the same, each helper right after the card it works for, so both stand on one page.
   */
  function besideParent(rows) {
    const held = new Set(rows.map(idOf));
    const helpers = rows.filter((row) => isHelper(row) && held.has(row.beside));
    return rows.filter((row) => !helpers.includes(row)).flatMap((row) => [row, ...helpers.filter((one) => one.beside === idOf(row))]);
  }

  const opened = (a, b) => (a.created || 0) - (b.created || 0) || a.task.localeCompare(b.task, "en");

  /**
   * @param {Object[]} tasks the agent task rows, staged changes applied.
   * @param {Object[]} others the cards of every other source.
   * @param {Object} options {now, old: true shows the Done cards older than a day, lanes: a Kanban.LANE_MODES id, statuses:
   * the names of the OpenProject statuses in order, backlog: true while a list of the backlog is known, whose column then
   * stands also without a point}.
   * @returns {Object} {columns, lanes, hidden}: columns {id, label, count, cards}, count without the helpers, whose work
   * their session counts already, cards with them; lanes {id, label, count, cells}, a cell of rows per column, tasks
   * first by pin and WSJF, the others by age; hidden the old Done cards left out.
   */
  function layout(tasks, others, options) {
    const ranked = board(tasks, {now: options.now, old: options.old});
    const rows = besideParent([...ranked.rows, ...[...others].sort(opened)]);
    const at = new Map(rows.map((row) => [row, columnOf(row)]));
    const ids = columnsOf([...(options.backlog ? [BACKLOG] : []), ...new Set(at.values())], options.statuses);
    const columns = ids.map((id) => {
      const own = rows.filter((row) => at.get(row) === id);
      return {id, label: nameOf(id), count: counted(own), cards: own.length};
    });
    const lanes = lanesOf(rows, options.lanes).map(([id, label]) => {
      const own = rows.filter((row) => LANE_KEYS[options.lanes](row) === id);
      return {id, label, count: counted(own), cells: Object.fromEntries(ids.map((column) => [column, own.filter((row) => at.get(row) === column)]))};
    });
    return {columns, lanes, hidden: ranked.hidden};
  }

  /**
   * @param {Object} row a card.
   * @param {Object} known {operator, external, agents}: Sets of names in lower case.
   * @returns {string} the WORKERS id of who works on it: a helper by its worker's name, a login or a name by the set that
   * holds it; work of this machine is internal and work of another source external unless a set says otherwise; what
   * nobody holds there is the operator's plan.
   */
  function workerOf(row, known) {
    const source = sourceOf(row);
    const name = nameOrDash(row.worker).toLowerCase();
    if (source === REMOTE) {
      return REMOTE;
    }
    if (source === HELPER || SUBAGENT.test(name)) {
      return "subagent";
    }
    if (source === OPERATOR || known.operator.has(name)) {
      return OPERATOR;
    }
    if (HERE.includes(source)) {
      return known.external.has(name) ? "external" : "internal";
    }
    return known.agents.has(name) ? "internal" : name === "-" ? OPERATOR : "external";
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {string} its column: the one the hub names, else by its state, and in review once a pull request of it is
   * open and no draft any more.
   */
  function remoteColumn(lane) {
    const state = Cloud.stateOf(lane);
    if (lane.column) {
      return lane.column;
    }
    return Object.hasOwn(REMOTE_COLUMNS, state) ? REMOTE_COLUMNS[state] : lane.pull && !lane.pull.draft ? "review" : "remote";
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @param {string[]} keys fields that say the same, the newest first.
   * @returns {*} what the first one the hub fills says.
   */
  const firstTold = (lane, keys) => lane[keys.find((key) => lane[key])];

  /**
   * @param {string} column the column of a card of no task.
   * @returns {Object} the fields the Tasks filter and the board read on every row, for work the register does not hold.
   */
  const unregistered = (column) => ({column, ended: column === "done", prio: null, after: [], roles: {}, project: {id: null}, boards: [], open_work: [], labels: [], queue: null, branch: "", workdir: "-", objective: "-"});

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {Object} its card (480): the fields of the board's rows, lane, session, pull and seen, and the agent itself
   * as remote.
   */
  function remoteCard(lane) {
    return {
      ...unregistered(remoteColumn(lane)), task: firstTold(lane, ["task", "topic"]), source: REMOTE, kind: REMOTE, worker: REMOTE, lane: lane.lane === "priority" ? "priority" : "regular",
      title: firstTold(lane, ["title", "goal", "topic"]), session: firstTold(lane, ["session", "url"]), pull: lane.pull, seen: firstTold(lane, ["seen", "beat"]), created: lane.start, repo: lane.repository, model: lane.model, remote: lane,
      helpers: lane.subagents.filter((one) => one.state === "running").map((one) => ({task: one.text, model: one.model || "", since: null})),
    };
  }

  /**
   * @param {Object} data the answer of /api/cloud-agents.
   * @param {Object[]} tasks the rows of the register.
   * @returns {Object[]} remoteCard() of each remote agent, then of each task of the approved waiting list no agent has yet;
   * one that only waits for a place and that the register holds, by its name or the last part of it, has its card there,
   * which moves between the lanes.
   */
  function remoteCards(data, tasks) {
    const known = new Set(tasks.flatMap((row) => [row.task, row.task.split("/").pop()]));
    const alone = (one) => !one.queue || one.column !== "queued" || !known.has(one.task);
    const lanes = (data.lanes || []).filter(alone);
    const waiting = (data.waiting || []).filter(alone).map((one) => ({...one, state: one.queue.state, questions: [], subagents: [], listed: false}));
    return [...lanes, ...waiting].map(remoteCard);
  }

  /**
   * @param {Object} account a row of use of /api/cloud-agents.
   * @param {number} now the time now in epoch seconds.
   * @returns {string} what the waiting list says of its use, else the share of its week, and when it is used up.
   */
  function useWords({label, week, out, reason}, now) {
    const said = reason || (week === null ? `nobody measured the use of ${label}` : `${label} has used ${Math.floor(week)} percent of its week`);
    return out === null || out <= now ? said : `${said}; used up in ${Cloud.age(now, out)} at this pace`;
  }

  /**
   * @param {Object} data the answer of /api/cloud-agents.
   * @param {number} now the time now in epoch seconds.
   * @returns {Object[]} {sign, words, tone}: why no remote agent starts, then the use of each account; one alone once
   * nobody looked at the waiting list for UNSEEN seconds, as its word is old then; none before it was filled first.
   */
  function startNotes({queue, use}, now) {
    if (queue && queue.at !== null && now - queue.at > UNSEEN) {
      return [{sign: "bi-moon", words: `Nothing looked at the waiting list for ${Cloud.age(queue.at, now)}, so it starts no remote agent`, tone: "warn"}];
    }
    const why = queue && queue.reason ? [{sign: "bi-sign-stop", words: `No remote agent starts: ${queue.reason}`, tone: "warn"}] : [];
    const account = (one) => ({sign: one.level === "open" ? "bi-speedometer2" : "bi-battery", words: useWords(one, now), tone: one.level === "open" ? null : "warn"});
    return [...why, ...(use || []).map(account)];
  }

  /**
   * @param {Object[]} tasks the shown agent task rows, in the order of the board.
   * @param {Object[]} sessions the sessions with live helpers of Kanban.wipBoard().
   * @param {Function} keyOf (name) => the session of that agent.
   * @returns {Object} {marks, rows}: marks a session per task, on the card its agent works on, else on the first open one;
   * rows a card of its own for each session no shown card belongs to.
   */
  function seated(tasks, sessions, keyOf) {
    const marks = {};
    const rows = [];
    for (const session of sessions) {
      const own = tasks.filter((row) => !row.ended && row.worker !== "-" && keyOf(row.worker) === session.session);
      const card = own.find((row) => columnOf({...row, waiting: 0}) === "laptop") || own[0];
      const task = card ? card.task : `session:${session.session}`;
      marks[task] = session;
      if (!card) {
        rows.push({...unregistered("running"), task, source: SESSION, kind: SESSION, title: `Session ${session.name}`, worker: session.name, status: "running"});
      }
    }
    return {marks, rows};
  }

  /**
   * @param {Object} row the card a session or remote agent works on.
   * @param {Object[]} helpers its live helpers {task, model, since}.
   * @returns {Object[]} a card per helper, which names it as parent and stands beside it.
   */
  function helperCards(row, helpers) {
    const column = columnOf(row) === REMOTE || sourceOf(row) === REMOTE ? REMOTE : "laptop";
    return helpers.map((one, index) => ({...unregistered(column), task: `${row.task}:${index + 1}`, source: HELPER, kind: HELPER, worker: "subagent", parent: row.task, beside: idOf(row), lane: laneName(row), title: one.task, model: one.model, created: one.since || row.created, repo: row.repo}));
  }

  /**
   * @param {*} raw what this browser kept of the folding, null before the first time.
   * @returns {Object} {columns, lanes, cards, front}: per column {folded, empty}, per lane true while it is folded, the
   * ids of the opened cards, and the open column of a narrow window, null before a pick; anything of another form is left
   * out.
   */
  function kept(raw) {
    const part = (value) => (value && typeof value === "object" && !Array.isArray(value) ? value : {});
    const entries = (value, fits) => Object.fromEntries(Object.entries(part(value)).filter(([, one]) => fits(one)));
    const {columns, lanes, cards, front} = part(raw);
    return {columns: entries(columns, (one) => typeof part(one).folded === "boolean" && typeof one.empty === "boolean"), lanes: entries(lanes, (one) => one === true), cards: (Array.isArray(cards) ? cards : []).filter((id) => typeof id === "string").slice(-OPEN_LIMIT), front: typeof front === "string" ? front : null};
  }

  /**
   * @param {Object[]} columns the columns of layout().
   * @param {Object} kept {columns: {id: {folded, empty}}, front}: what this browser folded or opened, with whether the
   * column was empty then, and the one open column of a narrow window.
   * @param {boolean} narrow whether the window has room for one column only.
   * @returns {Set<string>} the folded columns: the choice of the operator while the column is as empty or as filled as it
   * was then, else the empty ones; in a narrow window all but the picked one, else but the first that holds a card, the
   * backlog last.
   */
  function foldedColumns(columns, kept, narrow) {
    const folded = ({id, cards}) => {
      const choice = kept.columns[id];
      return choice && choice.empty === (cards === 0) ? choice.folded : cards === 0;
    };
    const shut = columns.filter(folded).map(({id}) => id);
    if (!narrow) {
      return new Set(shut);
    }
    const open = columns.filter(({id}) => !shut.includes(id));
    const first = open.find(({id}) => id !== BACKLOG) || open[0];
    const front = kept.front === "" || columns.some(({id}) => id === kept.front) ? kept.front : first ? first.id : "";
    return new Set(columns.map(({id}) => id).filter((id) => id !== front));
  }

  /**
   * @param {number[]} needs the height each lane would fill.
   * @param {number} room the height they share.
   * @returns {number[]} the height each one gets: what it needs, and equal parts of the rest for those that need more.
   */
  function shares(needs, room) {
    const given = needs.map(() => 0);
    let open = [...needs.keys()];
    let left = room;
    while (open.length) {
      const part = left / open.length;
      const small = open.filter((at) => needs[at] <= part);
      (small.length ? small : open).forEach((at) => {
        given[at] = small.length ? needs[at] : Math.floor(part);
        left -= given[at];
      });
      open = small.length ? open.filter((at) => !small.includes(at)) : [];
    }
    return given;
  }

  const rowsIn = (height) => Math.max(1, Math.floor((height - 2 * CARD.pad + CARD.gap) / (CARD.height + CARD.gap)));

  /**
   * @param {number} cards how many cards a cell holds.
   * @param {number} height the height of the cell in pixels.
   * @param {number} across how many cards stand side by side in it.
   * @returns {number} how many cards one page of it shows, with room for the pager while it needs one.
   */
  function pageOf(cards, height, across) {
    const whole = rowsIn(height) * across;
    return cards <= whole ? whole : rowsIn(height - CARD.pager) * across;
  }

  /**
   * @param {number} height the height a lane was given.
   * @param {number} cards the cards of its fullest cell.
   * @param {number} across how many of them stand side by side.
   * @returns {number} the part of it that whole rows and their pager fill, so another lane can use the rest.
   */
  function snapped(height, cards, across) {
    const page = pageOf(cards, height, across);
    return Math.min(height, heightFor(Math.min(page, cards), across) + (page < cards ? CARD.pager : 0));
  }

  /**
   * @param {number} width the width of an open column in pixels.
   * @returns {number} how many cards stand side by side in it.
   */
  const acrossIn = (width) => Math.max(1, Math.floor((width - 2 * CARD.pad + CARD.gap) / (CARD.width + CARD.gap)));

  /**
   * @param {number} cards the cards of the fullest cell of a lane.
   * @param {number} across how many of them stand side by side.
   * @returns {number} the height that shows them all, at least one row.
   */
  const heightFor = (cards, across) => Math.max(1, Math.ceil(cards / across)) * (CARD.height + CARD.gap) - CARD.gap + 2 * CARD.pad;

  /**
   * @param {Object[]} lanes the lanes of one page: {id, open, fullest}, fullest the cards of its fullest open cell.
   * @param {Object} room {height, width}: the height below the heads and the width of an open column, in pixels.
   * @returns {Object} {across, heights}: how many cards stand side by side in a cell, and the height of the cells per open
   * lane; what they do not need goes to the last open one, so the board ends where the room ends.
   */
  function plan(lanes, room) {
    const across = acrossIn(room.width);
    const open = lanes.filter((lane) => lane.open);
    const free = room.height - lanes.length * (LANE.frame + LANE.between) - open.length * LANE.gap;
    const given = shares(open.map((lane) => heightFor(lane.fullest, across)), Math.max(free, open.length * heightFor(1, 1))).map((height, at) => snapped(height, open[at].fullest, across));
    const rest = Math.max(0, free - given.reduce((sum, height) => sum + height, 0));
    return {across, heights: Object.fromEntries(open.map((lane, at) => [lane.id, given[at] + (at === open.length - 1 ? rest : 0)]))};
  }

  /**
   * @param {number} height the height below the heads in pixels.
   * @returns {number} how many lanes one page of the board holds, each with one row of cards at least.
   */
  const lanesIn = (height) => Math.max(1, Math.floor(height / (LANE.frame + LANE.between + LANE.gap + heightFor(1, 1))));

  /**
   * @param {number|null} limit a limit, null for none.
   * @returns {string} it in the head of a column.
   */
  const wordOf = (limit) => (limit === null ? "∞" : String(limit));

  /**
   * @param {Object} column a column of layout().
   * @param {number|null} limit its limit.
   * @returns {string} how many remote agents the timer starts where the limit names more than requirement 480 allows.
   */
  const cappedWord = (column, limit) => (column.id === REMOTE && (limit === null || limit > Cloud.MOST) ? `, of which at most ${Cloud.MOST} are started` : "");

  /**
   * @param {Object|null} view the answer of /api/board, null without one.
   * @param {Object} column a column of layout().
   * @returns {Object} {works, word, limit, known, full, steer, hint} of its head: "n of limit", n the places the hub counts
   * in a column of HELD, null while it does not know them, else the cards; an endless limit reads ∞, and a column the hub
   * gives no limit shows the number alone.
   */
  function limitOf(view, column) {
    const known = view !== null && Object.hasOwn(view.limits, column.id);
    const limit = known ? view.limits[column.id] : null;
    const works = known && HELD.includes(column.id) && Object.hasOwn(view.working, column.id) ? view.working[column.id] : column.count;
    const told = `${limit === null ? "no limit" : `a limit of ${limit}`}${cappedWord(column, limit)}`;
    return {works, word: wordOf(limit), limit, known, full: limit !== null && works !== null && works > limit, steer: known && view.may_steer === true, hint: `${column.label}: ${works === null ? "nobody knows how many" : works} at work, ${column.count} cards${known ? `, ${told}` : ""}`};
  }

  /**
   * @param {*} raw the answer of /api/board.
   * @returns {Object|null} it when it holds limits and working, else null.
   */
  const steering = (raw) => (raw && typeof raw.limits === "object" && raw.limits !== null && typeof raw.working === "object" && raw.working !== null ? raw : null);

  /**
   * @param {string} text what the operator typed as a limit.
   * @returns {Object} {limit} a whole number from 0, or null for an empty field, which lifts the limit; {problem} in words
   * for everything else.
   */
  function limitFrom(text) {
    const typed = text.trim();
    if (typed === "") {
      return {limit: null};
    }
    return /^[0-9]+$/.test(typed) && Number(typed) <= LIMIT_MOST ? {limit: Number(typed)} : {problem: `A limit is a whole number from 0 to ${LIMIT_MOST}, or empty for none.`};
  }

  return {BACKLOG, CARD, HELPER, LANE, OPERATOR, REMOTE, WORKERS, columnOf, foldedColumns, heightFor, helperCards, idOf, kept, laneName, lanesIn, layout, limitFrom, limitOf, nameOf, pageOf, pinFor,
    plan, remoteCard, remoteCards, seated, shares, startNotes, steering, unregistered, wordOf, workerOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = BoardRules;
}
