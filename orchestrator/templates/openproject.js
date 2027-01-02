const OpenProjectInbox = (() => {
  "use strict";
  const {FLOW} = typeof Kanban === "object" ? Kanban : require("./kanban.js");
  const COLUMNS = FLOW.map(([id]) => id);
  const PLACES = ["waits", "laptop", "remote"];
  const PREFIX = "op.";
  const SLUG = 40;
  const DAY = 86400;
  const WORDS = [
    [/reject|cancel|duplicate|closed|done|resolved|finished/i, "done"],
    [/review|test|qa\b|verif|approv/i, "review"],
    [/hold|wait|block|feedback|paused/i, "queued"],
    [/progress|develop|doing|work|implement|build/i, "running"],
    [/new|open|to ?do|backlog|scheduled|specified|confirmed/i, "open"],
  ];
  const DATE = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/;
  const GLOB = /[*?]/;
  const lower = (value) => String(value === null || value === undefined ? "" : value).toLowerCase();

  /**
   * @param {Object} status a served status {id, name, closed, default}.
   * @returns {string} the board column the generated mapping gives it: Done for a closed status, else the first column
   * whose words its name holds, else Open for the default status and Running for the rest.
   */
  function defaultColumn(status) {
    if (status.closed) {
      return "done";
    }
    const found = WORDS.find(([pattern]) => pattern.test(String(status.name || "")));
    return found ? found[1] : status.default ? "open" : "running";
  }

  /**
   * @param {Object} status a served status {id, name, closed, default}.
   * @param {Object} overrides the openproject.statuses of the hub settings: status id to column.
   * @returns {string} its name when no column stands for it, so that it becomes a column of its own (480), else "", also
   * for the name of a column whose cards a program works on. The hub counts by the same rule (package_column()).
   */
  function ownStatus(status, overrides) {
    const told = PLACES.includes(status.name) || COLUMNS.includes((overrides || {})[String(status.id)]) || status.closed || status.default || WORDS.some(([pattern]) => pattern.test(String(status.name || "")));
    return told ? "" : String(status.name || "");
  }

  /**
   * @param {Object[]} statuses the served statuses.
   * @param {Object} overrides the openproject.statuses of the hub settings: status id to column.
   * @returns {Object} status id (a string) to its board column: the operator's override where it names a known column,
   * else defaultColumn().
   */
  function mapping(statuses, overrides) {
    const own = overrides && typeof overrides === "object" ? overrides : {};
    return Object.fromEntries((Array.isArray(statuses) ? statuses : []).map((status) => {
      const id = String(status.id);
      return [id, COLUMNS.includes(own[id]) ? own[id] : defaultColumn(status)];
    }));
  }

  /**
   * @param {Object[]} statuses the served statuses.
   * @param {Object} overrides the openproject.statuses of the hub settings: status id to column.
   * @returns {Object} status id (a string) to the column its cards stand in: ownStatus(), else mapping().
   */
  function standing(statuses, overrides) {
    const own = Object.fromEntries(statuses.map((status) => [String(status.id), ownStatus(status, overrides)]).filter(([, name]) => name));
    return {...mapping(statuses, overrides), ...own};
  }

  /**
   * @param {Object} status a served status.
   * @param {string} column the column the operator picks for it.
   * @param {Object} overrides the openproject.statuses of the hub settings: status id to column.
   * @returns {Object} the overrides to save: without the status where column is the one it has by itself.
   */
  function overriding(status, column, overrides) {
    const id = String(status.id);
    const others = Object.fromEntries(Object.entries(overrides).filter(([key]) => key !== id));
    return column === standing([status], {})[id] ? others : {...others, [id]: column};
  }

  /**
   * @param {string} text a day YYYY-MM-DD.
   * @returns {number|null} its UTC midnight in epoch seconds; null for anything else.
   */
  function dayEpoch(text) {
    const found = DATE.exec(String(text || ""));
    return found ? Date.UTC(Number(found[1]), Number(found[2]) - 1, Number(found[3])) / 1000 : null;
  }

  const epochOf = (text) => {
    const ms = typeof text === "string" ? Date.parse(text) : NaN;
    return Number.isFinite(ms) ? ms / 1000 : null;
  };

  /**
   * @param {string} name a field's display name.
   * @returns {string} it lower-cased with every run of other characters than a-z and 0-9 as one underscore, at most SLUG
   * characters, "" when nothing is left.
   */
  function slug(name) {
    return lower(name).replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, SLUG).replace(/_+$/g, "");
  }

  const placed = (value, given) => {
    if (!GLOB.test(given)) {
      return lower(value) === given;
    }
    const pattern = new RegExp(`^${given.split("").map((char) => (char === "*" ? "[\\s\\S]*" : char === "?" ? "[\\s\\S]" : char.replace(/[\\^$.|+(){}[\]]/g, "\\$&"))).join("")}$`);
    return pattern.test(lower(value));
  };

  /**
   * @param {Object} schema the served schema: field key to {name, type, custom, values}.
   * @returns {Object[]} one filter key per field, sorted by key: {key: op.<slug of the name>, field, label, custom,
   * values, holds(value, row)}; a name another field already took gets _<field key> appended, a nameless one the field
   * key. holds tells whether a row's values of the field hold the lower-cased value, * and ? as globs. The same schema
   * always gives the same keys: no AI, no order of arrival.
   */
  function filterKeys(schema) {
    const fields = Object.entries(schema && typeof schema === "object" ? schema : {}).filter(([, field]) => field && typeof field.name === "string")
      .sort(([a], [b]) => a.localeCompare(b, "en"));
    const taken = new Set();
    const found = fields.map(([field, entry]) => {
      const base = slug(entry.name) || lower(field);
      const name = taken.has(base) ? `${base}_${lower(field)}` : base;
      taken.add(name);
      const holds = (value, row) => (row.op && Array.isArray(row.op[field]) ? row.op[field] : []).some((own) => placed(own, value));
      return {key: `${PREFIX}${name}`, field, label: entry.name, custom: entry.custom === true, values: Array.isArray(entry.values) ? entry.values : [], holds};
    });
    return found.sort((a, b) => a.key.localeCompare(b.key, "en"));
  }

  const refsOf = (list) => (Array.isArray(list) ? list : []).filter((ref) => ref && typeof ref.repo === "string" && Number.isInteger(ref.number))
    .map((ref) => ({repo: ref.repo, number: ref.number, task: `${ref.repo}#${ref.number}`, url: typeof ref.url === "string" ? ref.url : ""}));

  /**
   * @param {Object} wp a served work package.
   * @param {Object} columns mapping() of the statuses.
   * @returns {Object} it as a board row: task OP#<id>, source openproject, kind wp, the assignee as worker, the project
   * name as repo, column the mapped status (Open for a status the mapping lacks), start and due as epochs for the Gantt,
   * op the field values by schema key for the op.<field>: filters, github the pull requests OpenProject links, text its
   * subject and description for the link rules, and ref {source, id, lock_version, project} that a write back of
   * requirements 151 to 153 sends with its change.
   */
  function rowOf(wp, columns) {
    const status = wp.status || {};
    const column = Object.hasOwn(columns, String(status.id)) ? columns[String(status.id)] : "open";
    const project = wp.project || {id: null, name: ""};
    return {
      task: `OP#${wp.id}`, source: "openproject", kind: "wp", id: wp.id, number: wp.id, title: wp.subject || "", worker: (wp.assignee && wp.assignee.name) || "-",
      repo: project.name || "", project: {id: project.id, name: project.name || ""}, boards: Array.isArray(wp.boards) ? wp.boards : [], status: status.name || "", status_id: status.id === undefined ? null : status.id,
      column, type: (wp.type && wp.type.name) || "", priority: (wp.priority && wp.priority.name) || "", version: (wp.version && wp.version.name) || "", url: wp.url,
      created: epochOf(wp.created), updated: epochOf(wp.updated), start: dayEpoch(wp.start), due: dayEpoch(wp.due), op: wp.fields || {}, github: refsOf(wp.github),
      text: `${wp.subject || ""}\n${wp.description || ""}`, lock_version: wp.lock_version || 0, ref: {source: "openproject", id: wp.id, lock_version: wp.lock_version || 0, project: project.id},
      ended: column === "done", state: column === "done" ? "CLOSED" : "OPEN", branch: "", base: "", workdir: "-", worktree: "", worktree_branch: "", objective: "-",
      open_work: [], roles: {}, queue: null, labels: [], waits: [], prio: null, after: [],
    };
  }

  /**
   * @param {Object} version a served version (an OpenProject Gantt plan entry).
   * @param {number} now epoch seconds.
   * @returns {Object} it as a board row of the source gantt: Done once closed, Open before its start, Waiting past its
   * due day, else Running.
   */
  function versionRow(version, now) {
    const start = dayEpoch(version.start);
    const due = dayEpoch(version.due);
    const column = version.status === "closed" ? "done" : start !== null && start > now ? "open" : due !== null && due + DAY < now ? "queued" : "running";
    return {
      task: `OP-version#${version.id}`, source: "gantt", kind: "version", id: version.id, title: version.name, worker: "-", repo: "", project: {id: version.project, name: ""}, boards: [],
      status: version.status, column, url: version.url || "", created: start, updated: null, start, due, op: {}, github: [], text: version.name, ended: column === "done", state: column === "done" ? "CLOSED" : "OPEN",
      branch: "", base: "", workdir: "-", worktree: "", worktree_branch: "", objective: "-", open_work: [], roles: {}, queue: null, labels: [], waits: [], prio: null, after: [],
    };
  }

  /**
   * @param {Object|null} view the /api/openproject answer; null before the first.
   * @param {Object} overrides the openproject.statuses of the hub settings.
   * @param {number} now epoch seconds.
   * @returns {Object} {rows, versions, columns, statuses}: rowOf() of every work package with own_status, versionRow() of
   * every version with the project names filled in, the status mapping used, and the ownStatus() names in their order;
   * then those of every further instance (375) under the mapping its own statuses give, each row naming its instance
   * and its task as OP@<instance>#<id>, so the same id on two instances is two rows.
   */
  function rowsOf(view, overrides, now) {
    if (!view) {
      return {rows: [], versions: [], columns: {}, statuses: []};
    }
    const columns = mapping(view.statuses, overrides);
    const own = new Map((Array.isArray(view.statuses) ? view.statuses : []).map((status) => [String(status.id), ownStatus(status, overrides)]).filter(([, name]) => name));
    const names = new Map(((view.discovered || {}).projects || []).map((project) => [project.id, project.name]));
    const rows = (Array.isArray(view.work_packages) ? view.work_packages : []).filter((wp) => wp && Number.isInteger(wp.id)).map((wp) => rowOf(wp, columns)).map((row) => ({...row, own_status: own.get(String(row.status_id)) || ""}));
    const versions = (Array.isArray(view.versions) ? view.versions : []).filter((entry) => entry && Number.isInteger(entry.id)).map((entry) => {
      const row = versionRow(entry, now);
      return {...row, repo: names.get(entry.project) || "", project: {id: entry.project, name: names.get(entry.project) || ""}};
    });
    const more = (view.further || []).map((one) => ({at: one.name, ...rowsOf({...one, further: []}, {}, now)}));
    const placed = (at, row) => ({...row, instance: at, task: row.task.replace("#", `@${at}#`), ref: null});
    return {rows: [...rows, ...more.flatMap((one) => one.rows.map((row) => placed(one.at, row)))], versions: [...versions, ...more.flatMap((one) => one.versions.map((row) => placed(one.at, row)))],
      columns, statuses: [...new Set([...own.values(), ...more.flatMap((one) => one.statuses)])]};
  }

  /**
   * @param {Object[]} rows rowOf() rows.
   * @param {string} field a schema key.
   * @returns {Object[]} {value, count} of every value the rows hold for it, by value.
   */
  function valueCounts(rows, field) {
    const counts = new Map();
    for (const row of rows) {
      for (const value of new Set(row.op && Array.isArray(row.op[field]) ? row.op[field] : [])) {
        counts.set(value, (counts.get(value) || 0) + 1);
      }
    }
    return [...counts].map(([value, count]) => ({value, count})).sort((a, b) => a.value.localeCompare(b.value, "en"));
  }

  /**
   * @param {Object[]} rows rowOf() and versionRow() rows.
   * @returns {Object[]} one Gantt bar {task, start, end, column, dot} per row with a start or a due day, by start: a
   * row with only one of them is a dot at that day, an end runs to the end of its due day.
   */
  function ganttBars(rows) {
    return rows.filter((row) => row.start !== null || row.due !== null).map((row) => {
      const start = row.start !== null ? row.start : row.due;
      const end = row.due !== null ? row.due + DAY : start;
      return {task: row.task, start, end: Math.max(end, start), column: row.column, dot: row.start === null || row.due === null};
    }).sort((a, b) => a.start - b.start || a.task.localeCompare(b.task, "en"));
  }

  /**
   * @param {Object} host the served host {script, file}.
   * @param {string} url the instance base the hub served, checked against the client's URL pattern.
   * @param {Object} picks {projects, boards}: the ticked ids as Sets.
   * @param {string} name the further instance meant, "" for the default one.
   * @returns {string} the operator row that writes the ticks into the host file, as openproject_sources.command()
   * builds it: words joined unquoted, so the shell expands the leading ~, the ids in ascending order.
   */
  function pickCommand(host, url, picks, name) {
    const ids = (set) => [...set].filter(Number.isInteger).sort((a, b) => a - b).map(String);
    const [projects, boards] = [ids(picks.projects), ids(picks.boards)];
    return ["python3", host.script, "pick", "--file", host.file, "--url", url, ...(projects.length ? ["--projects", ...projects] : []), ...(boards.length ? ["--boards", ...boards] : []), ...(name ? ["--name", name] : [])].join(" ");
  }

  return {PREFIX, pickCommand, defaultColumn, ownStatus, mapping, standing, overriding, dayEpoch, slug, filterKeys, rowOf, versionRow, rowsOf, valueCounts, ganttBars};
})();
if (typeof module === "object" && module.exports) {
  module.exports = OpenProjectInbox;
}
