const path = require("path");
const {load, page, Element, Node} = require("./dom.js");

const real = (name) => require(path.join(__dirname, "../../../orchestrator/templates", name));
const doc = page();
const given = {document: doc, Element, Node};
const {h, icon} = load(["page-dom.js"], {...given}, ["h", "icon"]);
const point = {id: "issue:o/r:1", kind: "issue", number: 1, repo: "o/r", title: "The basket forgets", url: "https://github.com/o/r/issues/1", private: false, since: null, small: false};
const seen = {toasts: [], words: []};
const state = {claims: []};
const scope = {
  ...given, h, icon, state, revealed: String, Backlog: real("backlog.js"), Organigram: real("organigram.js"), ViewStore: {get: () => ({first: [], next: []}), on: () => null}, steerView: () => ({backlog: {points: [point]}}),
  cloudBoard: {data: {lanes: [], queue: null, use: []}}, nowSeconds: () => 0, toast: (title, lines) => seen.toasts.push([title, ...lines]), openSheet: (title, body) => {
    seen.words.push(body.textContent);
    doc.body.replaceChildren(h("div", {id: "sheet"}, body));
  },
};
const {backlogRound, backlog} = load(["page-backlog.js"], scope, ["backlogRound", "backlog"]);
backlog.ticked.add(point.id);
const round = (claims) => {
  Object.assign(seen, {toasts: [], words: []});
  state.claims = claims;
  backlogRound();
  return {...seen, ticked: backlog.ticked.size};
};
console.log(JSON.stringify({vacant: round([]), held: round([{office: "chair", kind: "chair", agent: process.argv[2]}])}));
