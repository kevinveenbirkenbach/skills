const {load, page, real, settle, Element, Node} = require("./dom.js");

const doc = page();
const given = {document: doc, Element, Node};
const {h, icon, named} = load(["page-dom.js"], {...given}, ["h", "icon", "named"]);
const scope = {
  ...given, h, icon, named, revealed: String, circlesPage: {view: {circles: [{id: "lost", name: "Lost"}, {id: "known", name: "Known"}, {id: "none", name: "None"}, {id: "far", name: "Far"}]}},
  CircleBoards: real("circleboards.js"), opView: {data: {url: "https://op.example", further: [], discovered: {projects: [{id: 7, name: "Shop"}]}}},
  settings: {task_boards: {on: true, size: 8, boards: {lost: 41, known: 7, far: "flat:3"}, rights: []}}, saveSettings: async (next) => {
    scope.settings = next;
    return true;
  },
};
const {circleBoards} = load(["page-circletask.js", "page-taskboards.js"], scope, ["circleBoards"]);
const pickers = () => circleBoards().querySelectorAll("select");
const read = () => Object.fromEntries(pickers().map((node) => [node.getAttribute("data-task-board"), {shown: node.querySelector("option[selected]").textContent, choices: node.querySelectorAll("option").map((option) => option.textContent)}]));
(async () => {
  const {data} = scope.opView;
  scope.opView = {data: null};
  const unread = read();
  scope.opView = {data};
  const before = read();
  const [lost] = pickers();
  lost.value = "";
  lost.fire("change");
  await settle();
  console.log(JSON.stringify({unread, before, after: read(), boards: scope.settings.task_boards.boards}));
})();
