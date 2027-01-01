const Backlog = (() => {
  "use strict";
  const {BACKLOG, unregistered} = typeof BoardRules === "object" ? BoardRules : require("./boardrules.js");
  const POINT = "point";
  const GROUP = "group";
  const NOTE = "note";
  const NEXT = 8;
  const TRAIL = 5;
  const KEPT = 80;
  const PRIORITY = "priority";
  const REGULAR = "regular";
  const GROUPS = [["reader", "Needs a second reader"], ["issue", "Open issues"], ["nearly", "Nearly done"], ["begun", "Begun"], ["fresh", "Not begun"]];
  const HOUR = 3600;
  const SPANS_LEAST = 3;
  const SPANS_MOST = 20;
  const NO_ORDER = {first: [], next: []};

  /**
   * @param {Object[]} points the points of the hub, in the order of the queue.
   * @param {Object} placed {first, next}: the ids the operator put into the Priority lane, and a trail() of each point
   * the operator moved within the Regular lane.
   * @returns {Object[]} the queue, each point with its lane and its place from 1. A moved point stands right behind the
   * nearest point of its trail that is there; once all of those are gone, before the nearest one it stood before that
   * nobody moved.
   */
  function order(points, placed) {
    const known = new Map(points.map((point) => [point.id, point]));
    const first = placed.first.filter((id) => known.has(id));
    const put = new Set(first);
    const rest = points.map(({id}) => id).filter((id) => !put.has(id));
    const shifted = new Set(placed.next.map(({id}) => id));
    for (const {id, behind, before} of placed.next) {
      const from = rest.indexOf(id);
      if (from !== -1) {
        rest.splice(from, 1);
        const near = behind.find((one) => rest.includes(one));
        const next = behind.length ? before.find((one) => !shifted.has(one) && rest.includes(one)) : undefined;
        rest.splice(near !== undefined ? rest.indexOf(near) + 1 : next !== undefined ? rest.indexOf(next) : 0, 0, id);
      }
    }
    return [...first, ...rest].map((id, index) => ({...known.get(id), lane: index < first.length ? PRIORITY : REGULAR, place: index + 1}));
  }

  /**
   * @param {string[]} ids a lane in its order, without the moved point.
   * @param {string} id the moved point.
   * @param {Object} to {before} or {after} a point of the lane; the end without both.
   * @returns {string[]} the lane with it.
   */
  function inserted(ids, id, to) {
    const at = to.after ? ids.indexOf(to.after) + 1 : to.before ? ids.indexOf(to.before) : ids.length;
    return [...ids.slice(0, at), id, ...ids.slice(at)];
  }

  /**
   * @param {string[]} lane the ids of the Regular lane in their order.
   * @param {number} at the place of a moved point in it, from 0.
   * @returns {Object} {id, behind, before}: its id, and those of the TRAIL points it stands behind and before, the nearest
   * one first, so it finds its place again when some of them are gone.
   */
  const trail = (lane, at) => ({id: lane[at], behind: lane.slice(Math.max(0, at - TRAIL), at).reverse(), before: lane.slice(at + 1, at + 1 + TRAIL)});

  /**
   * @param {Array} kept ids or trails.
   * @param {Function} there (entry) => whether its point is in the list of the hub.
   * @returns {Array} at most KEPT of them, less the first ones whose point is gone; more only when so many are there.
   */
  function trimmed(kept, there) {
    let over = kept.length - KEPT;
    return kept.filter((entry) => {
      const drop = over > 0 && !there(entry);
      over -= drop ? 1 : 0;
      return !drop;
    });
  }

  /**
   * @param {Object[]} points the points of the hub.
   * @param {Object} placed as order() takes it.
   * @param {string} id the moved point.
   * @param {Object} to {lane, before, after}: the lane it goes to, and the point it stands before or after there. Without
   * one it goes to the end of the Priority lane, or back to its own place in the Regular one.
   * @returns {Object} the new {first, next}. A point before the first one of the whole queue goes to the Priority lane. A
   * point that is away for a look keeps its place, and nothing moves when the one to stand beside has left its lane.
   */
  function moved(points, placed, id, to) {
    const queue = order(points, placed).filter((point) => point.id !== id);
    const known = new Set(points.map((point) => point.id));
    const first = placed.first.filter((one) => one !== id);
    const beside = to.before || to.after;
    const regular = queue.filter((point) => point.lane === REGULAR).map((point) => point.id);
    const others = placed.next.filter((one) => one.id !== id);
    const held = new Set(others.map((one) => one.id));
    const away = others.filter((one) => !known.has(one.id));
    const trails = (lane) => lane.flatMap((one, at) => (held.has(one) ? [trail(lane, at)] : []));
    const found = (lane, ids) => ({first: trimmed(ids, (one) => known.has(one)), next: trimmed([...trails(lane), ...away], (one) => known.has(one.id))});
    if (to.lane !== PRIORITY && to.before && queue[0].id === to.before) {
      return found(regular, inserted(first, id, {}));
    }
    if (beside && !(to.lane === PRIORITY ? first : regular).includes(beside)) {
      return placed;
    }
    if (to.lane === PRIORITY) {
      return found(regular, inserted(first, id, to));
    }
    if (!beside) {
      return found(regular, first);
    }
    held.add(id);
    return found(inserted(regular, id, to), first);
  }

  /**
   * @param {Object[]} queue order().
   * @param {string} id a point.
   * @param {number} by -1 for one place up, 1 for one down.
   * @returns {Object|null} what moved() takes for that step; null at the end of the queue.
   */
  function step(queue, id, by) {
    const at = queue.findIndex((point) => point.id === id);
    const [own, beside] = [queue[at], queue[at + by]];
    if (!beside) {
      return null;
    }
    if (by < 0) {
      return own.lane === beside.lane ? {lane: own.lane, before: beside.id} : {lane: PRIORITY};
    }
    return own.lane === beside.lane || at === 0 ? {lane: beside.lane, after: beside.id} : {lane: REGULAR, before: beside.id};
  }

  /**
   * @param {Object} point a point of order().
   * @returns {Object} its row on the board, with the fields the Tasks filter and the board read on every row.
   */
  function rowOf(point) {
    return {...unregistered(BACKLOG), task: point.id, source: BACKLOG, kind: POINT, title: point.title, worker: "-", lane: point.lane, repo: point.repo, created: point.since, url: point.url, point};
  }

  const extra = (kind, id, fields) => ({...unregistered(BACKLOG), task: `backlog-${kind}:${id}`, source: BACKLOG, kind, title: "", worker: "-", ...fields});

  /**
   * @param {Object[]} rows the rows of one cell.
   * @param {string} lane the id of its lane.
   * @param {Set<number>} next the places that stand open.
   * @param {Set<string>} opened the opened groups, "<lane>:<group>".
   * @returns {Object[]} the rows as the cell shows them: the open points in their order, then the head of each group that
   * holds one, below an opened head its points.
   */
  function folded(rows, lane, next, opened) {
    const sorted = [...rows].sort((a, b) => a.point.place - b.point.place);
    const rest = sorted.filter((row) => !next.has(row.point.place));
    const groups = GROUPS.map(([id, label]) => [id, label, rest.filter((row) => row.point.group === id)]).filter(([, , held]) => held.length);
    return [...sorted.filter((row) => next.has(row.point.place)), ...groups.flatMap(([id, label, held]) => {
      const key = `${lane}:${id}`;
      return [extra(GROUP, key, {title: label, key, count: held.length, open: opened.has(key)}), ...(opened.has(key) ? held : [])];
    })];
  }

  /**
   * @param {Object} flow BoardRules.layout().
   * @param {Set<string>} opened as folded() takes it.
   * @param {Function} shut (lane id) => whether the lane is folded.
   * @returns {Object} flow with the cells of the backlog folded(): the first NEXT points of all lanes together stand open,
   * and the first open lane begins with the note on the age of the list.
   */
  function seated(flow, opened, shut) {
    if (!flow.columns.some(({id}) => id === BACKLOG)) {
      return flow;
    }
    const places = flow.lanes.flatMap((lane) => lane.cells[BACKLOG]).map((row) => row.point.place).sort((a, b) => a - b);
    const next = new Set(places.slice(0, NEXT));
    const noted = flow.lanes.find((lane) => !shut(lane.id));
    return {...flow, lanes: flow.lanes.map((lane) => ({...lane, cells: {...lane.cells, [BACKLOG]: [...(lane === noted ? [extra(NOTE, lane.id, {})] : []), ...folded(lane.cells[BACKLOG], lane.id, next, opened)]}}))};
  }

  /**
   * @param {Object[]} points the ticked points in the order of the queue.
   * @returns {Object[]} {repo, points} per task of the round: the small issues of one repository are one task, every other
   * point is one of its own.
   */
  function tasksOf(points) {
    const tasks = [];
    for (const point of points) {
      const small = point.kind === "issue" && point.small;
      const same = small ? tasks.find((task) => task.small && task.repo === point.repo) : undefined;
      if (same) {
        same.points.push(point);
      } else {
        tasks.push({repo: point.repo, small, points: [point]});
      }
    }
    return tasks.map(({repo, points: held}) => ({repo, points: held}));
  }

  function median(values) {
    const sorted = [...values].sort((a, b) => a - b);
    const half = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2;
  }

  /**
   * @param {Object[]|null} lanes the remote agents of /api/cloud-agents.
   * @param {number|null} places how many more may start now, null while nobody knows.
   * @param {number} count the tasks of the round.
   * @param {number} now the time now in epoch seconds.
   * @returns {Object} {hours, of, end}: the agent hours the round costs at the median of the newest SPANS_MOST agents that
   * ended, of how many that is, and when its last task probably ends; hours is null with fewer than SPANS_LEAST of them,
   * end also while no place is free or nobody knows.
   */
  function estimate(lanes, places, count, now) {
    const done = (lanes || []).map((lane) => ({start: lane.start, end: lane.handed || lane.ended})).filter(({start, end}) => start && end && end > start).sort((a, b) => b.end - a.end).slice(0, SPANS_MOST);
    if (done.length < SPANS_LEAST) {
      return {hours: null, of: done.length, end: null};
    }
    const span = median(done.map(({start, end}) => end - start));
    return {hours: (count * span) / HOUR, of: done.length, end: places ? now + Math.ceil(count / places) * span : null};
  }

  /**
   * @param {Object} point a point.
   * @returns {string} what it is called in words, such as "issue #12", "requirement 497" or "package cart".
   */
  function nameOf(point) {
    if (point.kind === "issue") {
      return `issue #${point.number}`;
    }
    return point.kind === "document" ? `requirement ${point.number}` : `package ${point.id.split(":")[2]}`;
  }

  /**
   * @param {Object[]} tasks tasksOf().
   * @returns {string} the words that go to the coordinator: every task with its points and their links.
   */
  function orderText(tasks) {
    const about = (point) => `${nameOf(point)}${point.kind === "package" ? ", read it with fresh eyes" : ""}${point.url ? ` ${point.url}` : ""}`;
    const lines = tasks.map((task, index) => `${index + 1}. ${task.repo}: ${task.points.map(about).join("; ")}${task.points.length > 1 ? " (small issues, one task)" : ""}`);
    return ["Please make a round of remote agents from the backlog of the board, one task per line:", ...lines, "Write the briefs and propose the waiting list. This starts no agent: the list itself still waits for the operator."].join("\n");
  }

  return {COLUMN: BACKLOG, GROUP, GROUPS, NEXT, NOTE, NO_ORDER, POINT, PRIORITY, REGULAR, estimate, moved, nameOf, order, orderText, rowOf, seated, step, tasksOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Backlog;
}
