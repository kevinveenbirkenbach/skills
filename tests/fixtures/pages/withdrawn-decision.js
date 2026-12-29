const fs = require("fs");
const vm = require("vm");

class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: []});
  }

  setAttribute(key, value) {
    this.attrs[key] = String(value);
  }

  addEventListener() {}

  append(...nodes) {
    this.kids.push(...nodes);
  }

  get textContent() {
    return this.kids.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join("");
  }
}

const [entry, rows, ...scripts] = process.argv.slice(2);
const notices = [];
const document = {currentScript: null, createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag)};
const context = vm.createContext({document, window: {matchMedia: () => ({matches: false})}, Node: El, Intl, revealed: String, mentionNodes: String, known: {withdrawn: null}, ui: {asOf: null}, noted: (shown) => notices.push(shown)});
vm.runInContext(`${scripts.map((path) => fs.readFileSync(path, "utf-8")).join("\n")}\nnotice = noted;\nObject.assign(this, {extras, body, toastWithdrawn});`, context);
const shown = JSON.parse(entry);
const times = (node) => (node instanceof El ? [...(node.tag === "time" ? [node.attrs["data-ts"]] : []), ...node.kids.flatMap(times)] : []);
const drawn = context.body(shown).filter(Boolean);
context.toastWithdrawn([]);
context.toastWithdrawn(JSON.parse(rows));
context.toastWithdrawn(JSON.parse(rows));
console.log(JSON.stringify({pills: context.extras(shown).filter(Boolean).map((node) => node.textContent), body: drawn.map((node) => node.textContent), times: drawn.flatMap(times), toasts: notices.map(({title, lines}) => ({title, lines}))}));
