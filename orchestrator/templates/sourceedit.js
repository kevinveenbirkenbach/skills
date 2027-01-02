const SourceEdit = (() => {
  "use strict";
  const KIND = "source";
  const CONFLICT = "conflict: ";
  const OPEN = ["queued", "running"];
  const GITHUB_FIELDS = [["title", "Title", "text"], ["body", "Body", "textarea"], ["state", "State", "state"], ["labels", "Labels", "list"], ["assignees", "Assignees", "list"], ["milestone", "Milestone", "text"]];
  const OP_FIELDS = [["subject", "Subject", "text"], ["description", "Description", "textarea"], ["status", "Status", "status"], ["start", "Start", "date"], ["due", "Due", "date"], ["version", "Version", "version"], ["assignee", "Assignee", "user"]];
  const CREATE = {github: ["title", "body", "labels", "assignees"], openproject: ["subject", "description", "assignee"]};
  const NUMBERS = ["Integer", "Float"];
  const WORDS = {edit: "Save", create: "Create", comment: "Reply", status: "Move", link: "Link", unlink: "Unlink", delete: "Delete"};
  const PR_COLUMNS = {draft: {draft: true}, review: {draft: false}};
  const ISSUE_COLUMNS = {open: {state: "open"}, done: {state: "closed"}};
  const ONE_WAY = {pr: {done: "Done means merged or closed and no drop takes it back: merge from Match, close in the popup."}};

  /**
   * @param {Object} row a board row.
   * @returns {string} the source a write goes to: github, openproject (a collector card writes its work package), or ""
   * for a row no source write reaches, as one of a further instance (375).
   */
  const sourceOf = (row) => (row && !row.instance && (row.source === "github" || row.source === "openproject") ? row.source : "");

  /**
   * @param {Object} row a GitHub or work package row.
   * @returns {Object} the signed target: {repo, number, type} or {id, project}.
   */
  const targetOf = (row) => (sourceOf(row) === "github" ? {repo: row.repo, number: row.number, type: row.kind === "pr" ? "pr" : "issue"} : {id: row.id, project: row.project.id});

  /**
   * @param {string} source github or openproject.
   * @param {Object} target targetOf() a row.
   * @returns {string} the key the hub keeps jobs and details under, as source_items.key_of() builds it.
   */
  const keyOf = (source, target) => (source === "github" ? `github:${target.repo}#${target.number}` : `openproject:${target.id}`);

  const rowKey = (row) => (sourceOf(row) ? keyOf(sourceOf(row), targetOf(row)) : "");

  /**
   * @param {Object} field a schema entry {name, type, custom, values}.
   * @returns {string} the input a custom field takes: bool, date, number, textarea for a long text, select over its
   * allowed values, else text.
   */
  function customType(field) {
    if (field.type === "Boolean") {
      return "bool";
    }
    if (field.type === "Date") {
      return "date";
    }
    if (NUMBERS.includes(field.type)) {
      return "number";
    }
    if (field.type === "Formattable") {
      return "textarea";
    }
    return Array.isArray(field.values) && field.values.length ? "select" : "text";
  }

  /**
   * @param {Object} row a GitHub or work package row.
   * @param {Object} schema the served OpenProject schema.
   * @returns {Object[]} the fields the popup edits, {key, label, type, values}: title, body, state, labels, assignees
   * and milestone of a PR or issue; subject, description, status, dates, version, assignee and every custom field of
   * the schema of a work package.
   */
  function fieldsOf(row, schema) {
    if (sourceOf(row) === "github") {
      return GITHUB_FIELDS.map(([key, label, type]) => ({key, label, type, values: type === "state" ? ["open", "closed"] : []}));
    }
    const custom = Object.entries(schema && typeof schema === "object" ? schema : {}).filter(([key, field]) => /^customField[1-9][0-9]*$/.test(key) && field && field.custom === true)
      .sort(([a], [b]) => a.localeCompare(b, "en")).map(([key, field]) => ({key, label: field.name, type: customType(field), values: Array.isArray(field.values) ? field.values : []}));
    return [...OP_FIELDS.map(([key, label, type]) => ({key, label, type, values: []})), ...custom];
  }

  const day = (epoch) => (Number.isFinite(epoch) && epoch !== null ? new Date(epoch * 1000).toISOString().slice(0, 10) : "");

  /**
   * @param {Object} row a GitHub or work package row.
   * @param {Object|null} detail the details the runner read for it: {version, values}; null before they are in.
   * @param {Object[]} fields fieldsOf() the row.
   * @returns {Object} {version, values, full}: the values the popup starts from, the detail's where it holds them, else
   * what the sample shows, "" for a long text, of which the sample holds the start alone; full false while the body or
   * description and the version are unknown, so Save waits.
   */
  function valuesOf(row, detail, fields) {
    const known = detail && !detail.error && detail.values && typeof detail.values === "object";
    const own = sourceOf(row) === "github"
      ? {title: row.title || "", body: "", state: String(row.state || "OPEN").toLowerCase() === "open" ? "open" : "closed", labels: Array.isArray(row.labels) ? row.labels : [], assignees: [], milestone: null}
      : {subject: row.title || "", description: "", status: row.status_id, start: day(row.start), due: day(row.due), version: null, assignee: null, ...Object.fromEntries(Object.entries(row.op || {}).filter(([key]) => /^customField[1-9][0-9]*$/.test(key)).map(([key, list]) => [key, list[0]]))};
    const unread = Object.fromEntries(fields.filter((field) => field.type === "textarea").map((field) => [field.key, ""]));
    return {version: known ? String(detail.version || "") : "", values: {...own, ...unread, ...(known ? detail.values : {})}, full: Boolean(known && detail.version)};
  }

  /**
   * @param {Array[]} options [id, name] of each choice the last reading holds.
   * @param {*} chosen the value of the field now.
   * @returns {Array[]} options and, when none of them is chosen, chosen itself: a value the reading lacks is shown
   * as it is, not as "none".
   */
  function choicesOf(options, chosen) {
    const held = chosen === null || chosen === undefined || chosen === "" || options.some(([id]) => String(id) === String(chosen));
    return held ? options : [...options, [chosen, `${chosen} (not in the last reading)`]];
  }

  /**
   * @param {string[]} names the entries of a list field, such as labels.
   * @returns {string} them parted by commas; one that holds a comma or a quote stands in quotes, as in a CSV line.
   */
  const listText = (names) => names.map((name) => (/[",]/.test(name) ? `"${name.replaceAll('"', '""')}"` : name)).join(", ");

  /**
   * @param {string} text a list field as a person typed it, in the form of listText().
   * @returns {string[]} its entries, each once and none empty.
   */
  function listOf(text) {
    const entries = [...text.matchAll(/\s*(?:"((?:[^"]|"")*)"\s*(?=,|$)|([^,]*))(?:,|$)/g)].map(([, quoted, plain]) => (quoted === undefined ? plain : quoted.replaceAll('""', '"')).trim());
    return [...new Set(entries.filter(Boolean))];
  }

  /**
   * @param {Object} field an entry of fieldsOf().
   * @param {*} opened the value its input held when the popup opened, before the details were in.
   * @param {*} typed the value it holds now.
   * @param {*} source the value the details brought.
   * @param {string} shown that value in words, "" for none.
   * @returns {Object} {ahead, said} for a field a person typed into meanwhile: ahead the text to put before the typed
   * one, so a body or a list that looked empty loses nothing of the source; said what the person has to know: that
   * text, or the source's value when it differs from the one the popup showed; both "" when nothing differs.
   */
  function arrived(field, opened, typed, source, shown) {
    if ([opened, typed].some((value) => same(value, source))) {
      return {ahead: "", said: ""};
    }
    if (field.type === "textarea" && !opened) {
      return {ahead: `${source}\n\n`, said: `${field.label}: the text of the source stands before yours now.`};
    }
    if (field.type === "list" && !opened.length) {
      const missing = source.filter((name) => !typed.includes(name));
      return {ahead: missing.length ? `${listText(missing)}, ` : "", said: missing.length ? `${field.label}: the source's entries stand before yours now.` : ""};
    }
    return {ahead: "", said: field.type === "textarea" ? `${field.label} has another text at the source by now; Save writes yours.` : `${field.label} at the source: ${shown === "" ? "none" : shown}; Save writes yours.`};
  }

  const same = (a, b) => JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b);

  /**
   * @param {Object} before the values the popup opened with.
   * @param {Object} after the values of its inputs now.
   * @returns {Object} the changed fields only, with their new values; {} when nothing changed.
   */
  function diff(before, after) {
    return Object.fromEntries(Object.entries(after).filter(([key, value]) => !same(before[key], value)));
  }

  /**
   * @param {string} action a source_items action.
   * @param {string} source github or openproject.
   * @param {Object} target the signed target.
   * @param {string} base the version the popup showed.
   * @param {Object} changes the fields, body, status or partner the write carries.
   * @param {number|null} notBefore the epoch the runner waits for, the undo window of a drop; null for at once.
   * @returns {Object} the item one passkey signs, the shape of source_items.source_item().
   */
  const item = (action, source, target, base, changes, notBefore) => ({kind: KIND, action, source, target, base, changes, not_before: notBefore});

  /**
   * @param {Object} row a GitHub or work package row.
   * @param {string} version the version the popup showed (valuesOf()).
   * @param {Object} changes diff() of its fields.
   * @returns {Object} the edit item of one Save carrying every changed field.
   */
  const editItem = (row, version, changes) => item("edit", sourceOf(row), targetOf(row), version, changes, null);

  /**
   * @param {string} source github or openproject.
   * @param {Object} place {repo} or {project, instance}: the picked repository or project, instance only for a further one.
   * @param {Object} values the typed fields; empty ones stay out.
   * @returns {Object} the create item: an issue of the repository or a work package of the project.
   */
  function createItem(source, place, values) {
    const changes = Object.fromEntries(CREATE[source].filter((key) => Array.isArray(values[key]) ? values[key].length : values[key]).map((key) => [key, values[key]]));
    return item("create", source, source === "github" ? {repo: place.repo, number: 0, type: "issue"} : {id: 0, project: place.project, ...(place.instance ? {instance: place.instance} : {})}, "", changes, null);
  }

  const commentItem = (row, body) => item("comment", sourceOf(row), targetOf(row), "", {body}, null);

  /**
   * @param {Object} columns the status mapping in force: status id to board column.
   * @param {Object[]} statuses the served statuses.
   * @param {string} column the board column a work package was dropped on.
   * @returns {Object|null} the status a drop writes: the default status among those mapped to the column, else the
   * first by position; null when none maps there.
   */
  function statusFor(columns, statuses, column) {
    const found = (Array.isArray(statuses) ? statuses : []).filter((status) => columns && columns[String(status.id)] === column)
      .sort((a, b) => Number(b.default === true) - Number(a.default === true) || (a.position || 0) - (b.position || 0));
    return found.length ? found[0] : null;
  }

  const standsIn = (row) => row.own_status || (row.collector ? row.own_column : row.column);

  /**
   * @param {Object} row the dropped board row.
   * @param {string} column the FLOW column it was dropped on.
   * @param {Object} context {columns: OpenProjectInbox.standing(), statuses, words: column id to name, now, undo: seconds}.
   * @returns {Object} {item, reason, allow}: the status item the drop signs, held back by the undo window, or the
   * reason the drop is refused: a source or column without a write path (Done of a PR is one-way), a work package
   * column no status maps to; allow names a write that waits for the host Allow (closing an issue).
   */
  function dropPlan(row, column, context) {
    const source = sourceOf(row);
    const word = (context.words && context.words[column]) || column;
    const refuse = (reason) => ({item: null, reason, allow: false});
    const held = context.undo > 0 ? Math.ceil(context.now + context.undo) : null;
    if (!source) {
      return refuse(`${row.task}: its source has no write path; a drop changes nothing.`);
    }
    const target = targetOf(row);
    if (source === "openproject") {
      const status = statusFor(context.columns, context.statuses, column);
      if (!status) {
        return refuse(`No OpenProject status maps to ${word}: map one in the OpenProject menu.`);
      }
      if (status.id === row.status_id || standsIn(row) === column) {
        return refuse(`${row.task} is in ${word} already.`);
      }
      return {item: item("status", source, target, "", {status: status.id}, held), reason: "", allow: false, status};
    }
    const kind = target.type;
    const oneWay = (ONE_WAY[kind] || {})[column];
    if (oneWay) {
      return refuse(oneWay);
    }
    const changes = (kind === "pr" ? PR_COLUMNS : ISSUE_COLUMNS)[column];
    if (!changes) {
      return refuse(`${word} follows from GitHub itself (reviews, checks, linked PRs); a ${kind === "pr" ? "PR" : "issue"} has no write path to it.`);
    }
    return {item: item("status", source, target, "", changes, held), reason: "", allow: changes.state === "closed"};
  }

  /**
   * @param {Object} row a GitHub, work package or agent task row.
   * @returns {string} the register reference of requirement 153 a task keeps to it: github:owner/name#n or
   * openproject:<id>; "" for an agent task.
   */
  const refOf = (row) => (sourceOf(row) === "github" ? `github:${row.repo}#${row.number}` : sourceOf(row) === "openproject" ? `openproject:${row.id}` : "");

  /**
   * @param {Object} a the row the popup shows.
   * @param {Object} b the row the link picker chose.
   * @param {boolean} unlink true removes the link again.
   * @returns {Object} {item} for a PR or issue with a work package (OP#<id> into the GitHub text, owner/name#n into the
   * description) or a PR with an issue (Closes into the PR body); {task: {task, argv}} for an agent task with a PR,
   * issue or work package, kept as a reference in the register; {reason} for any other pair.
   */
  function linkPlan(a, b, unlink) {
    const action = unlink ? "unlink" : "link";
    const [sa, sb] = [sourceOf(a), sourceOf(b)];
    const agent = !sa ? a : !sb ? b : null;
    if (agent) {
      const other = agent === a ? b : a;
      return refOf(other) && agent.task ? {task: {task: agent.task, argv: ["set", agent.task, unlink ? "--drop-ref" : "--ref", refOf(other)]}} : {reason: "Two agent tasks link through Follows, not here."};
    }
    if (sa !== sb) {
      const [gh, wp] = sa === "github" ? [a, b] : [b, a];
      return {item: item(action, "github", targetOf(gh), "", {other: targetOf(wp)}, null)};
    }
    const kinds = [a, b].map((row) => targetOf(row).type);
    if (sa === "github" && kinds.includes("pr") && kinds.includes("issue")) {
      const [pr, issue] = kinds[0] === "pr" ? [a, b] : [b, a];
      return {item: item(action, "github", targetOf(pr), "", {other: targetOf(issue)}, null)};
    }
    return {reason: sa === "github" ? "Two PRs or two issues share no link GitHub keeps; link a PR to an issue." : "Two work packages relate in OpenProject itself."};
  }

  /**
   * @param {Object} one a source item.
   * @returns {boolean} whether the host asks for Allow first, as source_items.needs_allow(): a close, a delete, an unlink.
   */
  const needsAllow = (one) => ["delete", "unlink"].includes(one.action) || (one.source === "github" && ["edit", "status"].includes(one.action) && one.changes.state === "closed");

  /**
   * @param {Object} one a source item.
   * @returns {string} what the passkey prompt and the toast name.
   */
  function lineOf(one) {
    const target = one.action === "create" ? (one.source === "github" ? `new issue in ${one.target.repo}` : `new work package in project ${one.target.project}${one.target.instance ? ` on ${one.target.instance}` : ""}`) : keyOf(one.source, one.target).replace(/^[a-z]+:/, one.source === "openproject" ? "OP#" : "");
    const fields = ["edit", "create"].includes(one.action) ? `: ${Object.keys(one.changes).join(", ")}` : one.action === "status" ? `: ${JSON.stringify(one.changes)}` : "";
    const other = one.changes.other ? ` with ${one.changes.other.id ? `OP#${one.changes.other.id}` : `${one.changes.other.repo}#${one.changes.other.number}`}` : "";
    return `${WORDS[one.action]} ${target}${other}${fields}${needsAllow(one) ? " (host Allow)" : ""}`;
  }

  /**
   * @param {string} output a job's output.
   * @returns {Object|null} the conflict the host reported instead of saving: {key, base, now, fields: [{field, yours,
   * theirs}]}; null for any other output.
   */
  function conflictOf(output) {
    const text = String(output || "");
    if (!text.startsWith(CONFLICT)) {
      return null;
    }
    try {
      const found = JSON.parse(text.slice(CONFLICT.length));
      return found && Array.isArray(found.fields) ? found : null;
    } catch {
      return null;
    }
  }

  /**
   * @param {Object|null} view the /api/sources answer.
   * @param {string} key a row key.
   * @returns {Object|null} its last source job {action, status, output, busy, conflict}; null for none.
   */
  function lastJob(view, key) {
    const rows = view && view.jobs && Array.isArray(view.jobs[key]) ? view.jobs[key] : [];
    const last = rows[rows.length - 1];
    return last ? {...last, busy: OPEN.includes(last.status), conflict: conflictOf(last.output)} : null;
  }

  return {KIND, CREATE, ONE_WAY, sourceOf, targetOf, keyOf, rowKey, fieldsOf, valuesOf, choicesOf, listText, listOf, arrived, diff, item, editItem, createItem, commentItem, statusFor, dropPlan, refOf, linkPlan, needsAllow, lineOf, conflictOf, lastJob};
})();
if (typeof module === "object" && module.exports) {
  module.exports = SourceEdit;
}
