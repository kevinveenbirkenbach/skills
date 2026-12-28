const {load, page, Element, Node} = require("./dom.js");

const LINE = 20;
const VIEW = 100;
const doc = page();
const job = (lines) => ({id: "j1", status: "running", started: 0, created_ts: 0, output: Array.from({length: lines}, (_, at) => `line ${at}`).join("\n")});
const given = {document: doc, Element, Node, ResizeObserver: class {
  observe() {}

  unobserve() {}
}, window: {setInterval: () => 0}, status: () => doc.createElement("span"), nowSeconds: () => 9};
const {consoleOf, repaintConsoles, settleConsoles} = load(["page-dom.js", "page-keep.js", "page-console.js"], given, ["consoleOf", "repaintConsoles", "settleConsoles"]);

/**
 * @param {number} lines how many lines the job wrote.
 * @returns {Object} its console in the page, scrolled to the end as the page leaves it.
 */
function shown(lines) {
  const box = consoleOf(job(lines));
  const out = box.querySelector(".console-out");
  let at = 0;
  const most = () => (out.isConnected ? Math.max(0, out.textContent.split("\n").length * LINE - VIEW) : 0);
  Object.defineProperty(out, "clientHeight", {get: () => (out.isConnected ? VIEW : 0)});
  Object.defineProperty(out, "scrollHeight", {get: () => (out.isConnected ? most() + VIEW : 0)});
  Object.defineProperty(out, "scrollTop", {get: () => (out.isConnected ? Math.min(at, most()) : 0), set: (value) => {
    at = Math.max(0, Math.min(value, most()));
  }});
  doc.body.append(box);
  settleConsoles([{job: job(lines)}]);
  out.fire("scroll", {bubbles: false});
  return {box, out, rewind: () => {
    at = 0;
  }};
}

const {box, out, rewind} = shown(50);
const end = out.scrollTop;
const redraw = (lines, during) => {
  const next = doc.createElement("div");
  next.append(consoleOf(job(lines)));
  rewind();
  during();
  doc.body.replaceChildren(next);
  settleConsoles([{job: job(lines)}]);
};
redraw(60, () => null);
const followed = out.scrollTop - end;
out.scrollTop = 300;
out.fire("scroll", {bubbles: false});
repaintConsoles([{job: job(70)}]);
const read = out.scrollTop;
out.scrollTop = 200;
redraw(80, () => out.fire("scroll", {bubbles: false}));
const taken = out.scrollTop;
out.fire("scroll", {bubbles: false});
repaintConsoles([{job: job(85)}]);
const later = out.scrollTop;
out.scrollTop = out.scrollHeight;
out.fire("scroll", {bubbles: false});
out.scrollTop = 100;
repaintConsoles([{job: job(90)}]);
const quick = out.scrollTop;
out.scrollTop = out.scrollHeight;
out.fire("scroll", {bubbles: false});
repaintConsoles([{job: job(95)}]);
console.log(JSON.stringify({followed, read, taken, later, quick, back: out.scrollHeight - out.scrollTop - VIEW, kept: box.isConnected}));
