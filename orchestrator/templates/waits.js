const Waits = (() => {
  "use strict";
  const HANDS = ["✋", "👋"];
  const WAVE_MS = 1000;
  const OPERATOR = "operator/";
  const SOURCE = "operator";
  const PARENT_KINDS = ["task", "hotfix"];

  /**
   * @param {number} tick the count of wave steps since the page loaded.
   * @param {boolean} calm whether prefers-reduced-motion asks for no motion.
   * @returns {string} the glyph the waving hand shows at that step: ✋ and 👋 in turn, ✋ for good under calm.
   */
  const hand = (tick, calm) => (calm ? HANDS[0] : HANDS[Math.abs(Math.trunc(tick)) % HANDS.length]);

  /**
   * @param {Object[]} inbox state.inbox.
   * @returns {Object[]} the operator rows that wait on the operator: open, not a settled console of a gone row.
   */
  const open = (inbox) => (inbox || []).filter((item) => item.kind === "operator" && !item.settled);

  const isParent = (row) => PARENT_KINDS.includes(row.kind);

  /**
   * @param {Object} item an open operator row of the inbox.
   * @param {Object[]} tasks every row of state.tasks.
   * @returns {string} the task the row hangs under, "" for none: the first task whose after names the row, else the
   * task the row's own after names, else the longest task whose id the slug after operator/ is or starts as id/, else
   * the one open task of the agent that added the row; a command or queue row is never a parent.
   */
  function taskOf(item, tasks) {
    const parents = tasks.filter(isParent);
    const known = new Set(parents.map((row) => row.task));
    const follows = parents.find((row) => (row.after || []).includes(item.id));
    if (follows) {
      return follows.task;
    }
    const own = tasks.find((row) => row.task === item.id);
    const before = own ? (own.after || []).find((task) => known.has(task)) : undefined;
    if (before) {
      return before;
    }
    const slug = String(item.id).startsWith(OPERATOR) ? String(item.id).slice(OPERATOR.length) : "";
    const named = parents.filter((row) => slug === row.task || slug.startsWith(`${row.task}/`)).sort((a, b) => b.task.length - a.task.length);
    if (named.length) {
      return named[0].task;
    }
    const worked = item.agent ? parents.filter((row) => !row.ended && row.worker === item.agent) : [];
    return worked.length === 1 ? worked[0].task : "";
  }

  /**
   * @param {Object[]} tasks every row of state.tasks.
   * @param {Object[]} inbox state.inbox.
   * @returns {Object} {items, ids, parent}: the open operator rows, their ids, and per id the task it hangs under
   * ("" for a row without one).
   */
  function plan(tasks, inbox) {
    const items = open(inbox);
    return {items, ids: items.map((item) => item.id), parent: Object.fromEntries(items.map((item) => [item.id, taskOf(item, tasks)]))};
  }

  /**
   * @param {Object} found plan().
   * @param {Object} row a row of state.tasks, or one rowOf() made.
   * @returns {boolean} whether waits:operator keeps it: a waiting operator row, or a task one of them hangs under.
   */
  const holds = (found, row) => found.ids.includes(row.task) || Object.values(found.parent).includes(row.task);

  /**
   * @param {Object} item an open operator row the register rows the page holds lack.
   * @returns {Object} a task row for it, as the hub lists an operator row, so the filter and the sort take it.
   */
  function rowOf(item) {
    return {
      task: item.id, title: item.title || item.command || item.id, status: "queued", kind: "command", source: "agent", worker: item.agent || "-", responsible: "-", accountable: "-",
      objective: "-", why: item.detail || "-", branch: "-", workdir: item.directory || "-", worktree: "", worktree_branch: "", repo: "", flow: null, open_work: [], met: 0, total: 0,
      ended: false, editable: false, movable: false, prio: null, estimates: {}, wsjf: null, value: null, points: null, start: null, end: null, updated: null, after: [], refs: [],
      base: "-", roles: {}, queue: null,
    };
  }

  /**
   * @param {Object} found plan().
   * @param {Object[]} parents the rows a waiting row may hang under here: the shown tasks, or the cards on the board.
   * @param {Object[]} shown the rows the filter lets through, in their order.
   * @param {Object[]} tasks every row of state.tasks.
   * @param {function} passes (row) => whether the filter lets a row of rowOf() through.
   * @returns {Object} {rows, under, loose}: rows the shown rows without the waiting rows that hang under a parent
   * here, then a rowOf() row for each other waiting row the register rows lack and the filter passes; under per
   * parent task its waiting rows; loose per id the waiting rows that stand as their own entry.
   */
  function arrange(found, parents, shown, tasks, passes) {
    const here = new Set(parents.map((row) => row.task));
    const under = {};
    const loose = {};
    for (const item of found.items) {
      const task = found.parent[item.id];
      if (task && here.has(task)) {
        (under[task] = under[task] || []).push(item);
      } else {
        loose[item.id] = item;
      }
    }
    const held = new Set(tasks.map((row) => row.task));
    const kept = shown.filter((row) => !found.ids.includes(row.task) || Object.hasOwn(loose, row.task));
    const extra = Object.values(loose).filter((item) => !held.has(item.id)).map(rowOf).filter(passes);
    return {rows: [...kept, ...extra], under, loose};
  }

  /**
   * @param {Object} row a task row.
   * @param {number} count the waiting rows that hang under it.
   * @returns {Object} the row as the board places it: with waiting set while something of it waits, else unchanged.
   */
  const withCount = (row, count) => (count ? {...row, waiting: count} : row);

  /**
   * @param {Object} row a row of arrange() that stands as its own entry.
   * @param {Object} item its waiting operator row.
   * @returns {Object} its board card row: source operator, one waiting, opened when the row was first seen, the
   * operator row itself under operator.
   */
  const cardOf = (row, item) => ({...row, source: SOURCE, waiting: 1, created: item.ts || 0, operator: item});

  return {HANDS, WAVE_MS, SOURCE, hand, open, taskOf, plan, holds, rowOf, arrange, withCount, cardOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Waits;
}
