const fs = require("fs");
const vm = require("vm");
const [dir, asked] = process.argv.slice(1);
const {view, models, days, classes, names, steps, then, refused} = JSON.parse(asked);
const AgentLines = require(`${dir}/agentlines.js`);
const SignItems = require(`${dir}/signitems.js`);
Object.defineProperty(El.prototype, "disabled", {
  get() {
    return "disabled" in this.attrs;
  },
  set(off) {
    if (off) {
      this.attrs.disabled = "";
    } else {
      delete this.attrs.disabled;
    }
  },
});
const main = new El("main", {id: "main"});
main.connected = true;
const out = {signed: [], sent: [], saved: [], opened: [], told: []};
const answers = {"/api/agent-settings": view, "/api/models": models, "/api/agent-days": days};
const settings = {routing: {general: {classes}}};
const waits = [];
const context = vm.createContext({
  AgentLines, SignItems, Nav: require(`${dir}/nav.js`), h, icon, settings, Object, String, Array, Map, Set, Promise, Boolean, Number, Math, document: Object.assign(doc, {getElementById: (id) => (id === "emoji-bases" ? {textContent: "[]"} : null)}),
  pill: (text, tone) => h("span", {class: "pill", "data-tone": tone}, text), when: (at) => h("time", {}, `t${at}`), compactCount: (count) => `${count} in short`, commandChip: (command) => h("code", {"data-command": ""}, command),
  boxHead: (label) => h("div", {"aria-label": label}), PageBar: {tools: (_, node) => node}, agentNames: () => names, placePopup: () => null, savedSpace: () => "space", openAgent: (name) => out.opened.push(name),
  window: {setTimeout: (run, wait) => (wait ? waits.push(run) : run()), innerHeight: 5000, requestAnimationFrame: () => 1}, getJson: async (path) => ({ok: Boolean(answers[path]), data: answers[path], text: "no answer"}),
  homeFetch: (_, work) => work(), homeWait: (title) => h("p", {}, title), emptyState: (title, text) => h("p", {}, `${title}: ${text}`),
  proofFor: async (items, label, _, expected) => {
    out.signed.push({argvs: items.map((item) => item.argv), label, same: JSON.stringify(items) === JSON.stringify(expected)});
    return refused === "passkey" ? null : {proof: {signed: label}};
  },
  sendJson: async (path, body) => {
    out.sent.push([path, body.items.map((item) => item.argv), body.proof]);
    return {ok: refused !== "hub", data: {}, text: "refused"};
  },
  saveSettings: async (wanted) => {
    out.saved.push(wanted.routing.general.classes);
    settings.routing = wanted.routing;
    return true;
  },
  toast: (text, lines, ok) => out.told.push([text, ok]), fail: (result) => [result.text],
});
for (const file of ["page-reveal.js", "page-leafpager.js", "page-models.js", "page-agentlines.js"]) {
  vm.runInContext(fs.readFileSync(`${dir}/${file}`, "utf8"), context);
}
const settled = () => new Promise((resolve) => setImmediate(() => setImmediate(() => setImmediate(resolve))));
const having = (attr, value) => main.querySelectorAll(`[${attr}]`).filter((node) => value === undefined || node.attrs[attr] === value);
const picked = (node) => node.all().find((option) => "selected" in option.attrs);
const control = (node) => ({
  label: node.attrs["aria-label"], off: "disabled" in node.attrs, ...(node.tag === "select" ? {options: node.all().map((option) => [option.attrs.value, option.textContent]), value: picked(node) ? picked(node).attrs.value : undefined} : {}),
  ...(node.attrs.type === "range" ? {min: node.attrs.min, max: node.attrs.max, step: node.attrs.step, value: node.attrs.value, spoken: node.attrs["aria-valuetext"]} : {}),
});
const shown = () => ({
  rows: having("data-line").map((node) => ({line: node.attrs["data-line"], head: node.querySelector("th").textContent, cells: Object.fromEntries(node.all().filter((cell) => cell.tag === "td").map((cell) => [cell.attrs["data-label"], cell.textContent])), controls: node.all().filter((found) => "aria-label" in found.attrs).map(control)})),
  panels: having("data-panel").map((node) => node.attrs["data-panel"]), beaten: having("data-beaten").map((node) => node.textContent), buttons: having("data-lines-sign").map((node) => node.textContent.trim()), text: main.textContent, days: having("data-day").map((node) => node.all().filter((cell) => ["th", "td"].includes(cell.tag)).map((cell) => cell.textContent)),
  fields: Object.fromEntries(having("data-field-of").map((node) => [node.attrs["data-field-of"], node.textContent])), command: having("data-command").map((node) => node.textContent), focus: doc.activeElement && doc.activeElement.isConnected ? doc.activeElement.attrs["aria-label"] || doc.activeElement.attrs["data-pane"] : null,
});

(async () => {
  const pages = {
    table: () => context.agentLinesPanel(),
    days: () => context.agentDaysScreen(),
    tile: () => context.homeAgentDays({w: 12, h: 1}),
    dialog: (name) => {
      const pane = context.agentLinePane(name);
      pane.hidden = false;
      return pane;
    },
  };
  const deeds = {
    open: (page, name) => main.replaceChildren(pages[page](name)),
    pick: (label, value) => having("aria-label", label)[0].fire("change", {target: {value}}),
    slide: (label, value) => {
      const node = having("aria-label", label)[0];
      node.value = value;
      node.fire("input", {});
    },
    press: (attr, value) => having(attr, value)[0].click(),
    focus: (label) => having("aria-label", label)[0].focus(),
    lost: () => { answers["/api/agent-days"] = null; },
    later: (looks) => {
      Object.assign(view, then);
      waits.splice(0, looks).forEach((run) => run());
    },
  };
  const seen = [];
  for (const [deed, ...args] of steps) {
    deeds[deed](...args);
    await settled();
    seen.push(shown());
  }
  console.log(JSON.stringify({...out, seen}));
})();
