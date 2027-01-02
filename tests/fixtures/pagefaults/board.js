const {load, page, clock, settle, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const task = (name, prio, after) => ({task: name, title: `Title ${name}`, kind: "task", status: "running", worker: "Main", branch: "-", worktree_branch: "", total: 0, met: 0, prio, wsjf: null, roles: {}, after, editable: true, movable: true, ended: null, start: 1, end: null,
  objective: "-", open_work: [], updated: 1, flow: null, why: "-", workdir: "-", worktree: ""});
const state = {now: 100, tasks: [task("one", 1, []), task("two", 1, []), task("far", 5, ["one"])], task_edges: [], jobs: [], inbox: [], queue_line: [], queue_jobs: [], claims: [], beats: {}, runner: null, agent_order: [], graph: {nodes: []}, people: {}};
const watchers = [];
const store = new Map();
const main = doc.createElement("main");
main.setAttribute("id", "main");
doc.body.append(main);
const given = {
  document: doc, Element, Node, state, ui: {screen: "tasks", views: {tasks: "board"}}, settings: {}, ResizeObserver: class {
    constructor(run) {
      watchers.push(run);
    }

    observe() {}

    disconnect() {}
  }, HUMAN: "Operator", STORE: {boardFold: "fold", boardHelpers: "helpers"}, stored: (key, other) => (store.has(key) ? store.get(key) : other), keep: (key, value) => store.set(key, value), stripNarrow: {matches: false}, wipMarks: () => null, opView: {view: "agent"}, opSourceRows: () => ({statuses: []}), sweepHidden: () => false, boardShows: () => true, boardOthers: () => [], markSources: () => ({now: state.now, tasks: state.tasks, beats: state.beats, runner: state.runner}), taskWorking: () => false, calm: {matches: true}, getJson: () => new Promise(() => {}),
  fadeTransition: (run) => new Promise((resolve) => setImmediate(() => {
    run();
    resolve();
  })),
  window: {getSelection: () => null, setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, innerHeight: Number(process.argv[2]), innerWidth: 1400, requestAnimationFrame: () => 0, getComputedStyle: () => ({})}, Date: class extends Date {
    static now() {
      return time.now();
    }
  },
};
const names = ["plan.js", "kanban-marks.js", "prune.js", "kanban.js", "waits.js", "nav.js", "taskquery.js", "cloudboard.js", "boardrules.js", "backlog.js", "page-dom.js", "page-keep.js", "page-leafpager.js", "page-placing.js", "page-tasks.js", "page-kanban.js", "page-boardcard.js", "page-backlog.js", "page-boardsteer.js", "page-boardgrid.js", "page-waits.js", "page-tasks-views.js"];
const {drawTasks, taskView, boardSteer} = load(names, given, ["drawTasks", "taskView", "boardSteer"]);
boardSteer.view = {limits: {laptop: 4}, working: {laptop: 3}, may_steer: true};
const part = () => doc.createElement("div");
const body = part();
main.append(body);
taskView.dom = {count: part(), body, inbox: false, view: "board", stage: null, chip: part(), status: part(), boardFilters: part(), boardActions: part(), search: null, marker: part(), query: part()};
const inner = (selector) => body.querySelector(selector);
const card = (name) => inner(`li[data-task="${name}"]`);
const place = () => watchers.splice(0).forEach((run) => run());
const seat = () => {
  const node = doc.activeElement;
  const item = node.closest("[data-task]");
  return node === doc.body ? "none" : [node.tagName, node.getAttribute("aria-label") || "", item ? item.dataset.task : ""].join("|");
};
const minute = () => {
  time.run(61000);
  drawTasks();
  place();
  return seat();
};

const jump = async (fades) => {
  const edge = inner(".kanban-edge");
  if (!edge) {
    return null;
  }
  doc.startViewTransition = fades;
  edge.focus();
  edge.click();
  await settle();
  doc.startViewTransition = false;
  place();
  return {seat: seat(), page: inner(".leaf-pager-at").textContent, main: main.contains(doc.activeElement)};
};

const limit = async () => {
  inner('[data-focus="limit:laptop"]').click();
  place();
  const old = inner(".column-limit-field");
  const opened = doc.activeElement === old;
  doc.startViewTransition = true;
  time.run(61000);
  drawTasks();
  old.value = "12";
  old.fire("input");
  await settle();
  doc.startViewTransition = false;
  place();
  const field = inner(".column-limit-field");
  return {opened, redrawn: field !== old, value: field.value, focus: doc.activeElement === field};
};

const resized = () => {
  card("two").focus();
  time.run(61000);
  drawTasks();
  const both = [...watchers];
  place();
  const before = seat();
  doc.activeElement.blur();
  both.forEach((run) => run());
  return [before, seat()];
};

(async () => {
  drawTasks();
  place();
  const pager = inner(".leaf-pager-at");
  const out = {pages: pager ? pager.textContent : "1/1", minute: {}, jumped: await jump(false)};
  const again = {card: () => card("two"), move: () => card("two").querySelector("summary"), lane: () => inner(".lane-toggle"), edge: () => inner(".kanban-edge")};
  if (out.jumped) {
    out.faded = await jump(true);
  }
  for (const [name, find] of Object.entries(again)) {
    const node = find();
    if (node) {
      node.focus();
      out.minute[name] = [seat(), minute(), !node.isConnected];
    }
  }
  const menu = () => card("two").querySelector("details.kanban-menu");
  const pick = (act) => {
    menu().open = true;
    const item = menu().querySelectorAll("button").find((node) => node.textContent === "P1");
    item.focus();
    act(item);
    place();
    return [seat().split("|")[0], menu().open];
  };
  out.reading = pick(() => minute());
  out.picked = pick((item) => item.click());
  out.resized = resized();
  out.limit = await limit();
  console.log(JSON.stringify(out));
})();
