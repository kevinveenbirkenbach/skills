const {load, page, clock, settle, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const sent = [];
const answers = [];
const asked = (words) => {
  sent.push(words);
  return new Promise((resolve) => answers.push(resolve));
};
const host = doc.createElement("section");
const toasts = doc.createElement("div");
toasts.setAttribute("id", "toasts");
doc.body.append(host, toasts);
const person = {id: "person:kim", label: "Kim", person: {id: "kim", matrix: "@kim:hub", identities: [], belt: {key: "kim"}}, matrix: []};
const given = {
  document: doc, Element, Node, Event: class {
    constructor(type) {
      this.type = type;
    }
  }, state: {now: 100, tasks: [], graph: {nodes: []}, night_parts: {}, night: "day", radio: [], messages: [], agent_order: [], inbox: [], belts: {}, humans: {belt: {names: {}}, people: [person], matrix: {ready: true}}}, settings: {}, ui: {views: {}}, calm: {matches: true}, nowSeconds: () => 100, people: () => ({}), HUMAN: "Operator",
  window: {getSelection: () => null, setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, setInterval: time.setInterval, clearInterval: time.clearInterval, addEventListener: () => {}},
  agentKey: (who) => who, nameOf: (who) => who, picked: () => "post", mentionWire: (field) => field.value.trim(), radioSend: ({text}) => asked(text),
  signedProof: (route, fields, label, more, items) => asked(items[0]).then((ok) => (ok ? {proof: {}} : null)), proofFor: ([item]) => asked(item.words).then((ok) => (ok ? {proof: {}} : null)),
  sendJson: () => Promise.resolve({ok: true, data: {jobs: ["job"]}}), SignItems: {items: {matrix: (id, user, words) => words, source: () => null}},
  SourceEdit: {rowKey: () => "src", valuesOf: () => ({values: {}, full: true}), fieldsOf: () => [], lastJob: () => null, sourceOf: () => "github", lineOf: () => "comment", needsAllow: () => false, commentItem: (row, words) => ({words})},
  ringedFace: () => {
    const face = doc.createElement("span");
    face.setAttribute("class", "avatar-rings");
    return face;
  },
  micFrame: (field) => {
    const frame = doc.createElement("div");
    const foot = doc.createElement("div");
    foot.setAttribute("class", "mic-foot");
    frame.append(field, foot);
    return frame;
  },
  openPopup: (label, nodes) => host.replaceChildren(...nodes.filter((node) => node instanceof Element)), popupHead: () => null, closePopup: () => host.replaceChildren(),
  fetch: () => Promise.resolve({ok: false}), load: () => Promise.resolve(),
};
const {openAgent, openPerson, srcSelect} = load(["humanagents.js", "page-dom.js", "page-keep.js", "page-agent.js", "page-humans.js", "page-sources.js"], given, ["openAgent", "openPerson", "srcSelect"]);
const dialogs = {
  agent: [() => openAgent("Main"), "Message to Main", () => host.querySelector("form").fire("submit")],
  person: [() => openPerson(person.id), "Matrix message to Kim", () => host.querySelector(".person-send").fire("submit")],
  source: [() => srcSelect({task: "gh#1", title: "One", url: "https://hub"}), "Reply", () => host.querySelector('[data-src-action="reply"]').click()],
};

(async () => {
  const out = {};
  for (const [name, [open, label, send]] of Object.entries(dialogs)) {
    open();
    const field = host.querySelectorAll("textarea").find((node) => node.getAttribute("aria-label") === label);
    const round = async (first, later, ok) => {
      field.value = first;
      send();
      await settle();
      field.value = later;
      answers.shift()(ok);
      await settle();
      return field.value;
    };
    out[name] = {quiet: await round("first", "first", true), more: await round("first", "first and more", true), other: await round("first", "changed", true), refused: await round("first", "first and more", false)};
  }
  out.sent = sent;
  console.log(JSON.stringify(out));
})();
