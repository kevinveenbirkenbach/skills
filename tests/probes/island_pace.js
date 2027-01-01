const fs = require("fs");
const vm = require("vm");

const [pacePath, pagePath] = process.argv.slice(2);
const HZ = 144;
const queued = [];
const drawn = [];
const listeners = [];
const motion = {reduce: false};
let clock = 0;
let cost = 0;
let look = null;
let ratio = 0;
let changed = null;

const element = (tag, attrs = {}) => ({
  tag, dataset: {detail: attrs["data-detail"]}, style: {}, hidden: false, isConnected: true, clientWidth: 800, clientHeight: 600, firstChild: null,
  id: attrs["data-camera"] || "", append() {}, appendChild: (node) => node, insertBefore: (node) => node, addEventListener() {}, setAttribute() {},
});
const sandbox = {
  HarbourPace: require(pacePath), HarbourIsland: {CAMERAS: [{id: "overview", key: "1", label: "Overview"}, {id: "close", key: "2", label: "Close"}], ZOOM: {step: 1.2}, clampZoom: (zoom) => zoom},
  HarbourDiorama: {create: (three, canvas, table, loaded) => {
    changed = loaded;
    return {sync() {}, resize: (width, height, dpr) => {
      ratio = dpr;
    }, dispose() {}, frame: ({now, calm: still, effects}) => {
      drawn.push(now);
      look = {still, effects, ratio};
      return [];
    }};
  }},
  HarbourModel: {build: () => ({repos: [], queue: {running: []}})}, HarbourFigure: {actorsOf: () => []}, HARBOUR_POSES: {}, HARBOUR_READ_MS: Infinity, state: {},
  harbourView: {reading: false, readAt: 0, read: {cpu: {cpu: 20, upper: 80}}}, harbourRead() {}, drawHarbour: () => sandbox.islandDraw(),
  h: element, named: () => ({}), icon: element, iconBtn: element, boxHead: element, Nav: {hashOf: () => "#"}, PageBar: {hidden: element, tools: element}, vanish() {},
  document: {hidden: false, addEventListener() {}, removeEventListener() {}}, performance: {now: () => clock + cost},
  window: {devicePixelRatio: 1, requestAnimationFrame: (run) => queued.push(run), cancelAnimationFrame() {}},
  ResizeObserver: class { observe() {} disconnect() {} },
  calm: {get matches() { return motion.reduce; }},
  systemCalm: {addEventListener: (name, run) => listeners.push(run), removeEventListener: (name, run) => listeners.splice(listeners.indexOf(run), 1)},
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(pagePath, "utf8"), sandbox);

const detail = () => vm.runInContext("islandView.dom.screen.dataset.detail", sandbox);

function frames(count) {
  const until = drawn.length + count;
  for (let tick = 0; tick < HZ && drawn.length < until; tick += 1) {
    clock += 1000 / HZ;
    queued.splice(0).forEach((run) => run(clock));
  }
  return {...look, detail: detail()};
}

function second() {
  const before = drawn.length;
  for (let tick = 0; tick < HZ; tick += 1) {
    clock += 1000 / HZ;
    queued.splice(0).forEach((run) => run(clock));
  }
  return drawn.length - before;
}

(async () => {
  sandbox.islandScreen();
  await new Promise((resolve) => setTimeout(resolve, 50));
  const out = {cool: second()};
  sandbox.harbourView.read.cpu.cpu = 95;
  sandbox.islandDraw();
  out.hot = second();
  motion.reduce = true;
  second();
  out.calm = second();
  sandbox.islandCamera("close");
  out.camera = second();
  sandbox.islandZoom(1.2);
  out.zoom = second();
  sandbox.islandDraw();
  out.poll = second();
  sandbox.islandResize();
  out.resize = second();
  if (changed) {
    changed();
  }
  out.picture = second();
  motion.reduce = false;
  sandbox.harbourView.read.cpu.cpu = 20;
  listeners.forEach((run) => run());
  second();
  sandbox.islandDraw();
  second();
  out.again = second();
  out.full = frames(1);
  cost = 60;
  frames(2);
  out.lower = frames(1);
  frames(1);
  out.lowest = frames(1);
  out.rest = second();
  sandbox.islandDraw();
  out.drawnWhileSlow = {frames: second(), detail: detail()};
  cost = 0;
  for (const name of ["rises", "risen"]) {
    clock += sandbox.HarbourPace.RISE_MS;
    sandbox.islandDraw();
    out[name] = frames(2);
  }
  out.after = second();
  sandbox.islandClose();
  out.listening = listeners.length;
  process.stdout.write(JSON.stringify(out));
})();
