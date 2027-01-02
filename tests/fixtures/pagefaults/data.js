const {load, page, clock, settle, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const cut = {keys: ["j3", "j2", "j1"]};
const job = (key) => [key, "done", `task ${key}`, 1760000000];
const table = () => ({columns: ["id", "status", "task", "created_ts"], keys: cut.keys, rows: cut.keys.map(job), count: cut.keys.length, matched: cut.keys.length});
const place = {hash: ""};
const main = doc.createElement("main");
main.setAttribute("id", "main");
doc.body.append(main);
const given = {
  document: doc, Element, Node, state: {now: 100}, settings: {}, ui: {screen: "data", views: {}}, calm: {matches: true}, nowSeconds: () => 1760000100, people: () => ({}),
  window: {getSelection: () => null, setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, setInterval: time.setInterval, clearInterval: time.clearInterval, addEventListener: () => {}, location: place, innerHeight: 800},
  getJson: (route) => {
    const asked = new URL(route, "http://hub").searchParams;
    const key = asked.get("key");
    const data = !asked.get("db") ? {stores: [{name: "jobs", rows: 3}]} : !asked.get("table") ? {tables: {rows: table()}} : {...table(), found: key ? cut.keys.indexOf(key) : null};
    return Promise.resolve({ok: true, data, text: ""});
  },
  pagedRows: (key, rows) => ({shown: rows, pager: null}), Funnel: {section: () => {}, flipped: () => new Set(), button: () => null, PATH: "funnel"}, ViewStore: {on: () => {}}, PageBar: {tools: () => null},
};
const {dataScreen, landOn} = load(["datagrid.js", "datalinks.js", "page-dom.js", "page-keep.js", "page-data.js"], given, ["dataScreen", "landOn"]);
const row = (key) => main.querySelector(`.data-row[data-key="${key}"]`);
const outlined = () => main.querySelectorAll(".data-landed").map((node) => node.dataset.key);
const seat = () => {
  const node = doc.activeElement;
  const item = node.closest(".data-row");
  return item ? [node.tagName, item.dataset.key].join(" ") : node.tagName;
};
const pass = async (ms) => {
  for (let left = ms; left > 0; left -= 100) {
    time.run(100);
    await settle();
  }
};
const open = async (hash) => {
  place.hash = hash;
  main.replaceChildren(dataScreen());
  await pass(300);
};
const arrive = async (key) => {
  const before = row("j2");
  cut.keys = [key, ...cut.keys];
  await pass(5000);
  return Boolean(row(key)) && !before.isConnected;
};

(async () => {
  const out = {};
  await open("#data/jobs/rows/j2");
  out.linked = seat();
  out.redrawn = await arrive("j4");
  out.row = seat();
  out.still = row("j2").scrolled.length;
  row("j2").querySelector(".data-time").focus();
  await arrive("j5");
  out.control = seat();
  doc.activeElement.blur();
  await arrive("j6");
  out.nobody = seat();

  landOn('.data-row[data-key="j2"]', 0);
  out.marked = outlined();
  await pass(2500);
  out.after = outlined();
  await arrive("j7");
  out.redraw = outlined();
  landOn('.data-row[data-key="j1"]', 0);
  out.other = outlined();
  await pass(2500);
  out.passed = outlined();
  row("j3").click();
  out.cleared = outlined();
  console.log(JSON.stringify(out));
})();
