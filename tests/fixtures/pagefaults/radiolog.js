const {load, page, Element, Node} = require("./dom.js");

const doc = page();
const row = (from, to, more) => ({ts: 100, from: "Skills", from_now: from, to: ["Main"], to_now: to, class: "post", text: "one", source: "s1", readers: [], acks: [], ...more});
const person = (now, ...names) => ({name: names[0], now, names});
const state = {radio: [row("Skills", ["Main"])], messages: [], people: {s1: person("Skills", "Skills"), s2: person("Main", "Main")}, now: 200, inbox: []};
const stored = new Map();
const given = {
  document: doc, Element, Node, state, HUMAN: "Operator", NS: "svg", DAY: 86400, settings: {agents: {}}, Date: class extends Date {
    static now() {
      return 200000;
    }
  }, radioParts: {logs: []},
  CHIP_LABELS: {class: "Class", from: "Sender", to: "Recipient", agent: "Agent"}, CLASSES: {post: "Post"}, TAB_LABELS: {all: ["a", "All", ""], mine: ["b", "Mine", ""], sent: ["c", "Sent", ""]},
  lifeSig: () => "", agentRowShown: () => true, liveParts: (name) => given.radioParts[name], keepRadio: (change) => {
    given.radioSet = given.RadioSet.valid({...given.radioSet, ...change});
    stored.set("log", given.radioSet.log);
  },
};
const {RadioSet, Receipts} = load(["receipts.js", "radioset.js"], {}, ["RadioSet", "Receipts"]);
Object.assign(given, {RadioSet, Receipts, radioSet: RadioSet.valid({})});
const {drawLog, historyCard} = load(["page-dom.js", "page-radiolog.js"], given, ["drawLog", "historyCard"]);
const card = historyCard();
doc.body.append(card.root);
const seen = () => {
  drawLog();
  const chip = (name) => [...card.chips.children].find((one) => one.dataset.chip === name).querySelectorAll("option").filter((one) => one.hasAttribute("selected") && one.getAttribute("value")).map((one) => one.textContent);
  return {chips: {...given.radioSet.log.chips}, says: chip("from"), rows: card.list.querySelectorAll(".radio-route").map((one) => one.textContent), kept: stored.has("log") ? {...stored.get("log").chips} : null};
};
const pick = (chips) => {
  given.radioSet = RadioSet.valid({log: {tab: "all", chips, q: ""}});
  stored.clear();
};

const out = {};
pick({class: "", from: "", to: "", agent: ""});
out.before = seen().rows;
state.radio = [row("Tests", ["Main"])];
state.people.s1 = person("Tests", "Skills", "Tests");
out.renamed = seen().rows;
pick({from: "Skills", to: "", agent: "Skills", class: "post"});
out.moved = seen();
pick({from: "Gone", to: "", agent: "", class: ""});
out.gone = seen();
state.people.s3 = person("Gone", "Gone");
pick({from: "Gone", to: "", agent: "", class: ""});
out.quiet = seen();
delete state.people.s3;
state.people.s4 = person("Two", "Skills", "Two");
pick({from: "Skills", to: "", agent: "", class: ""});
out.two = seen();
console.log(JSON.stringify(out));
