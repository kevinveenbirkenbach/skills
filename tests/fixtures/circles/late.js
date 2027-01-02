const fs = require("fs");
const path = require("path");
const vm = require("vm");

const dir = process.argv[2];
const loaded = JSON.parse(process.argv[3]);
const raised = [];
const closed = [];
const boxes = [];
const idle = ["forgetRevealed", "matchRevealKeys", "adoptSettings", "tuneMusic", "drawSky", "announce", "render", "drawTime", "drawAgent", "drawPerson", "drawOperatorAvatar", "drawQueueJobs", "drawStream", "fieldMarksAll", "relayout", "pulses", "tick", "icon", "named"];
const context = vm.createContext({
  ...Object.fromEntries(idle.map((name) => [name, () => undefined])),
  AbortController, FADE: 1000, MOVE: 1, STATE_TIMEOUT: 1, settingsSig: "{}", ui: {}, motion: {current: new Map()}, state: {page: "app.1.js", queue_jobs: []},
  Placing: require(path.join(dir, "placing.js")), QueueTab: {ACTIONS: [{verb: "jump"}], reason: () => "the CPU"},
  document: {}, window: {setTimeout: () => 1, clearTimeout: () => undefined, getSelection: () => ""}, windowQuery: () => "", withHumans: (next) => next,
  h: (tag, attrs, ...children) => ({tag, attrs, children}),
  notice: (spec) => {
    raised.push([spec.title, spec.attrs["data-late-jobs"]]);
    boxes.push({isConnected: true, ids: spec.attrs["data-late-jobs"]});
    return boxes.at(-1);
  },
  closeNotice: (box) => closed.push(box.ids),
  fetch: async () => ({ok: true, status: 200, json: async () => ({page: "app.1.js", settings: {}, radio: [], now: 1, queue_jobs: loaded.shift()})}),
});
for (const file of ["page-placing.js", "page-load.js"]) {
  vm.runInContext(fs.readFileSync(path.join(dir, file), "utf8"), context);
}
(async () => {
  const after = [];
  while (loaded.length) {
    if (loaded[0] === "close") {
      boxes.at(-1).isConnected = false;
      loaded.shift();
      continue;
    }
    await context.load();
    after.push(raised.length);
  }
  const unranked = ["", "the reason"].map((words) => {
    context.state.unranked = words;
    const line = context.unrankedLine();
    return line && line.children.at(-1);
  });
  process.stdout.write(JSON.stringify({offline: context.ui.offline, after, raised, closed, unranked}));
})();
