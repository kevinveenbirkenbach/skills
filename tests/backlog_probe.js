const Backlog = require(process.argv[2]);

const HOUR = 3600;
const FREE = {first: [], next: []};
const REST = {issue: "issue", document: "begun", package: "reader"};
const point = (name, fields) => {
  const {kind} = {kind: "issue", ...fields};
  const made = {kind, group: REST[kind], repo: "o/r", number: Number(name.replace(/\D/g, "")) || null, area: "r", title: `Point ${name}`, url: `https://github.com/o/r/${name}`, ticked: 0, boxes: 0, small: false, private: false, since: null, ...fields};
  return {...made, id: `${kind}:${made.repo}:${name}`};
};
const ids = (points) => points.map((entry) => entry.id.split(":")[2]);
const id = (name) => `issue:o/r:${name}`;
const queue = [..."abcdef"].map((name) => point(name));
const named = (list) => ids(list.map((one) => ({id: one})));
const words = (trail) => [trail.id, ...trail.behind].map((one) => named([one])[0]).join("") + "|" + named(trail.before).join("");
const told = (placed) => ({first: named(placed.first), next: placed.next.map(words), order: ids(Backlog.order(queue, placed))});
const forward = Backlog.moved(queue, FREE, id("e"), {lane: "regular", before: id("b")});
const front = Backlog.moved(queue, FREE, id("e"), {lane: "regular", before: id("a")});
const second = Backlog.moved(queue, front, id("c"), {lane: "priority"});
const stepped = (placed, name, by) => {
  const to = Backlog.step(Backlog.order(queue, placed), id(name), by);
  return to && told(Backlog.moved(queue, placed, id(name), to));
};
const newer = [point("new"), ...queue.filter((entry) => entry.id !== id("a"))];
const without = (...names) => queue.filter((entry) => !names.map(id).includes(entry.id));
const both = Backlog.moved(queue, second, id("f"), {lane: "regular", after: id("a")});
const between = Backlog.moved(without("e", "f"), both, id("d"), {lane: "regular", before: id("b")});
const long = Array.from({length: 1200}, (_, at) => point(`n${at}`));
const far = Array.from({length: 20}, (_, at) => point(`m${at + 1}`));
const behind = Backlog.moved(far, FREE, id("m20"), {lane: "regular", after: id("m8")});
const taken = far.filter((entry) => !["m4", "m5", "m6", "m7", "m8"].map(id).includes(entry.id));
const deep = Backlog.moved(long, FREE, id("n900"), {lane: "regular", before: id("n899")});
let [mixed, seed, wrong] = [FREE, 7, 0];
const next = (most) => {
  seed = (seed * 48271) % 2147483647;
  return seed % most;
};
for (let turn = 0; turn < 400; turn += 1) {
  const now = Backlog.order(queue, mixed);
  const at = next(now.length);
  const by = next(2) ? 1 : -1;
  const to = Backlog.step(now, now[at].id, by);
  if (to) {
    mixed = Backlog.moved(queue, mixed, now[at].id, to);
    const wanted = now.map((entry) => entry.id);
    if (now[at].lane === now[at + by].lane || (at === 0 && by === 1)) {
      [wanted[at], wanted[at + by]] = [wanted[at + by], wanted[at]];
    }
    wrong += Backlog.order(queue, mixed).map((entry) => entry.id).join() === wanted.join() ? 0 : 1;
  }
}
const crowd = Array.from({length: 79}, (_, at) => ({id: id(`gone${at}`), behind: [], before: []}));
const full = Backlog.moved(queue, {first: Array.from({length: 80}, (_, at) => id(`old${at}`)), next: [...crowd, {id: id("f"), behind: [id("a")], before: []}]}, id("e"), {lane: "regular", after: id("a")});

const cells = (points, placed) => {
  const rows = Backlog.order(points, placed || FREE).map(Backlog.rowOf);
  return {columns: [{id: "backlog"}, {id: "queued"}], lanes: ["priority", "regular"].map((lane) => ({id: lane, cells: {backlog: rows.filter((row) => row.lane === lane).reverse(), queued: [{task: "work/x"}]}}))};
};
const laid = (flow) => flow.lanes.map((lane) => lane.cells.backlog.map((row) => (row.kind === "point" ? `${row.point.place} ${row.point.id.split(":")[2]}` : row.kind === "group" ? `${row.title}: ${row.count}` : row.kind)));
const never = () => false;
const many = [...Array.from({length: 2}, (_, at) => point(`p${at}`, {kind: "package"})), ...Array.from({length: 5}, (_, at) => point(`i${at}`)), ...["nearly", "nearly", "begun", "fresh"].map((group, at) => point(`d${at}`, {kind: "document", group}))];

const small = (name, repo, fields) => point(name, {repo, small: true, ...fields});
const round = [small("1", "o/shop"), point("2", {repo: "o/shop"}), small("3", "o/shop"), small("4", "o/other"), point("cart", {repo: "o/shop", kind: "package", small: true}), point("497", {repo: "o/shop", kind: "document"})];
const lane = (start, end, fields) => ({start: start * HOUR, ended: end * HOUR, handed: null, ...fields});
const lanes = [lane(1, 2), lane(1, 4), lane(1, 9, {handed: 3 * HOUR}), lane(5, 5), {start: null, ended: 3, handed: null}, {start: 4 * HOUR, ended: null, handed: null}];
const numbers = Array.from({length: 40}, (_, at) => lane(at, at + (at < 20 ? 100 : 2)));

console.log(JSON.stringify({
  order: Backlog.order(queue, FREE).map((entry) => [entry.id.split(":")[2], entry.lane, entry.place]),
  forward: told(forward),
  front: told(front),
  second: told(second),
  lookedAgain: [ids(Backlog.order(newer, forward)), ids(Backlog.order(newer, front))],
  behind: told(Backlog.moved(queue, forward, id("a"), {lane: "regular", before: id("d")})),
  back: told(Backlog.moved(queue, front, id("e"), {lane: "regular"})),
  backBefore: told(Backlog.moved(queue, Backlog.moved(queue, forward, id("f"), {lane: "regular", after: id("e")}), id("e"), {lane: "regular"})),
  away: {gone: ids(Backlog.order(without("e", "f"), both)), returned: told(between)},
  deep: {held: deep.next.map((trail) => [trail.id, trail.behind, trail.before].map((part) => named([].concat(part)))), places: [long, long.filter((entry) => entry.id !== id("n898"))].map((points) => Backlog.order(points, deep).find((entry) => entry.id === id("n900")).place)},
  wrong,
  leading: ids(Backlog.order(newer, Backlog.moved(queue, second, id("f"), {lane: "regular", before: id("a")}))),
  pair: ids(Backlog.order(without("a"), Backlog.moved(queue, Backlog.moved(queue, FREE, id("f"), {lane: "regular", after: id("a")}), id("e"), {lane: "regular", after: id("f")}))),
  taken: ids(Backlog.order(taken, behind)).slice(0, 5),
  lost: [{lane: "priority", before: id("a")}, {lane: "regular", after: id("c")}, {lane: "regular", before: id("c")}].map((to) => Backlog.moved(queue, second, id("f"), to) === second),
  crowded: {first: [full.first.length, named(full.first)[0]], next: [full.next.length, ...full.next.slice(0, 3).map(words)]},
  beforePriority: told(Backlog.moved(queue, second, id("f"), {lane: "priority", before: id("c")})),
  steps: {up: stepped(FREE, "c", -1), upOver: stepped(FREE, "a", -1), firstUp: stepped(front, "a", -1), down: stepped(FREE, "a", 1), downOut: stepped(front, "e", 1), last: stepped(FREE, "f", 1)},
  eight: laid(Backlog.seated(cells(many.slice(0, 8)), new Set(), never)),
  folded: laid(Backlog.seated(cells(many), new Set(), never)),
  opened: laid(Backlog.seated(cells(many), new Set(["regular:nearly"]), never)),
  lanes: laid(Backlog.seated(cells(many, {first: many.slice(-2).map((entry) => entry.id), next: []}), new Set(), (which) => which === "priority")),
  absent: Backlog.seated({columns: [{id: "queued"}], lanes: "untouched"}, new Set(), never).lanes,
  tasks: Backlog.tasksOf(round).map((task) => [task.repo, ids(task.points)]),
  text: Backlog.orderText(Backlog.tasksOf(round)),
  estimate: Backlog.estimate(lanes, 2, 3, 100 * HOUR),
  newest: Backlog.estimate(numbers, 1, 1, 0).hours,
  full: Backlog.estimate(lanes, 0, 3, 100 * HOUR),
  few: Backlog.estimate(lanes.slice(0, 2), 2, 3, 100 * HOUR),
  nobody: Backlog.estimate(null, null, 1, 0),
}));
