const {load, page, clock, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const part = (tag, name) => {
  const node = doc.createElement(tag);
  node.setAttribute("class", name);
  return node;
};
const dialog = part("dialog", "popup");
dialog.setAttribute("id", "popup");
const line = doc.createElement("line");
const leader = part("svg", "leader");
leader.append(line);
const box = part("div", "popup-box");
dialog.append(leader, box);
doc.body.append(dialog);
Object.assign(dialog, {open: false, clientWidth: 1280, clientHeight: 800, show: () => {
  dialog.open = true;
}, close: () => {
  dialog.open = false;
}});
Object.assign(box, {offsetWidth: 300, offsetHeight: 200});
let looks = 0;
let covered = true;
const anchor = () => {
  looks += 1;
  return covered ? null : {left: 100, top: 100, width: 16, height: 16};
};
const given = {document: doc, Element, Node, window: {getSelection: () => null, setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, setInterval: time.setInterval, clearInterval: time.clearInterval}, getComputedStyle: () => ({flexShrink: "0", minHeight: "0"})};
const {openPopup, closePopup, placePopup} = load(["popup.js", "page-dom.js", "page-keep.js", "page-popup.js"], given, ["openPopup", "closePopup", "placePopup"]);
const shown = () => line.getAttribute("display") === "inline";
const within = (ms) => {
  for (let past = 0; past < ms; past += 50) {
    if (shown()) {
      return true;
    }
    time.run(50);
  }
  return shown();
};

const out = {};
openPopup("Node", [], anchor);
time.run(700);
out.covered = shown();
covered = false;
out.uncovered = within(1000);
const quiet = looks;
time.run(5000);
out.quiet = looks - quiet;

covered = true;
openPopup("Node", [], anchor);
time.run(20000);
covered = false;
out.late = within(1000);

covered = true;
openPopup("Node", [], anchor);
time.run(700);
placePopup();
placePopup();
const once = looks;
time.run(1000);
out.one = looks - once <= 5;
closePopup();
const closed = looks;
time.run(5000);
out.closed = looks - closed;
out.waiting = time.waiting();

openPopup("Free", [], null);
time.run(5000);
out.free = time.waiting();
console.log(JSON.stringify(out));
