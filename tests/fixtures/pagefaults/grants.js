const {load, page, settle, Element, Node} = require("./dom.js");

const doc = page();
const answers = [];
const given = {
  document: doc, Element, Node, window: {}, askedAgo: () => "", signsAlone: () => false, bindRow: (row) => row,
  getJson: () => new Promise((resolve) => {
    answers.push((agents) => resolve({ok: true, data: {callers: {pending: [], bound: agents.map((agent) => ({agent, fingerprint: agent}))}}}));
  }),
};
const {callerSheet} = load(["page-dom.js", "page-keep.js", "page-principals.js"], given, ["callerSheet"]);
(async () => {
  const sheet = callerSheet();
  doc.body.append(sheet);
  const bound = () => sheet.querySelectorAll(".caller-bound li").map((row) => row.getAttribute("data-caller"));
  const open = () => {
    sheet.open = true;
    sheet.fire("toggle", {bubbles: false});
  };
  open();
  open();
  answers[1](["newer"]);
  await settle();
  const first = bound();
  answers[0](["older"]);
  await settle();
  const late = bound();
  open();
  answers[2](["newest"]);
  await settle();
  console.log(JSON.stringify({first, late, next: bound()}));
})();
