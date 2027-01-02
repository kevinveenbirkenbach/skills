const {load, page, clock, settle, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const store = {keys: []};
const columns = () => (store.keys.length ? ["id", "status"] : []);
const place = {hash: "#data"};
const main = doc.createElement("main");
main.setAttribute("id", "main");
doc.body.append(main);
const table = (words) => {
  const keys = store.keys.filter((key) => key.includes(words));
  return {columns: columns(), keys, rows: keys.map((key) => [key, "done"]), count: store.keys.length, matched: keys.length};
};
const given = {
  document: doc, Element, Node, state: {now: 100}, settings: {}, ui: {screen: "data", views: {}}, calm: {matches: true}, nowSeconds: () => 1760000100, people: () => ({}),
  window: {getSelection: () => null, setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, setInterval: time.setInterval, clearInterval: time.clearInterval, addEventListener: () => {}, location: place, innerHeight: 800},
  getJson: (route) => {
    const asked = new URL(route, "http://hub").searchParams;
    const data = !asked.get("db") ? {stores: [{name: "jobs", rows: 0}]} : !asked.get("table") ? {tables: {rows: table("")}} : {...table(asked.get("q") || ""), found: null};
    return Promise.resolve({ok: true, data, text: ""});
  },
  pagedRows: (key, rows) => ({shown: rows, pager: null}), Funnel: {section: () => {}, flipped: () => new Set(), button: () => null, PATH: "funnel"}, ViewStore: {on: () => {}}, PageBar: {tools: () => null},
};
const {dataScreen, dataView, searchSoon} = load(["datagrid.js", "datalinks.js", "page-dom.js", "page-keep.js", "page-data.js"], given, ["dataScreen", "dataView", "searchSoon"]);
const shown = () => ({rows: main.querySelectorAll(".data-row").map((node) => node.dataset.key), says: main.querySelector(".data-grid tbody").textContent.includes("No rows"),
  cells: main.querySelectorAll(".data-row td").length, count: dataView.dom.count.textContent});
const pass = async (ms) => {
  for (let left = ms; left > 0; left -= 100) {
    time.run(100);
    await settle();
  }
};

(async () => {
  main.replaceChildren(dataScreen());
  await pass(300);
  const out = {empty: shown()};
  store.keys = ["j1"];
  await pass(5100);
  out.arrived = shown();
  dataView.q = "x";
  searchSoon();
  await pass(400);
  out.hidden = shown();
  store.keys = ["j2", "j1"];
  await pass(5100);
  out.still = shown();
  store.keys = ["x3", "j2", "j1"];
  await pass(5100);
  out.matched = shown();
  console.log(JSON.stringify(out));
})();
