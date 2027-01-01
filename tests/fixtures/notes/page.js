const fs = require("fs");
const vm = require("vm");
const [dir, asked] = process.argv.slice(1);
const {answers, note, filter} = JSON.parse(asked);
const Notes = require(`${dir}/notes.js`);
const SignItems = require(`${dir}/signitems.js`);
const main = new El("main", {id: "main"});
main.connected = true;
const read = [];
const signed = [];
const sent = [];
const toasts = [];
const stamp = (at) => `t${at}`;
const context = vm.createContext({
  Notes, SignItems, Nav: require(`${dir}/nav.js`), h, icon, dash: (value) => (value === "" ? "–" : value), Object, String, Array, Promise, encodeURIComponent, document: doc,
  pill: (text, tone) => h("span", {class: "pill", "data-tone": tone}, text), when: (at) => h("time", {}, stamp(at)), stampOf: (at) => at, absolute: {format: stamp},
  commandChip: (text) => h("code", {}, text), copyButton: (text) => h("button", {"data-copy": text}), window: {setTimeout: (run) => run(), innerHeight: 1080, requestAnimationFrame: () => 1},
  getJson: async (path) => {
    read.push(path);
    if (!(path in answers)) {
      throw new Error(`no answer for ${path}`);
    }
    const data = answers[path];
    return typeof data === "object" ? {ok: true, data, text: ""} : {ok: false, data: null, text: data};
  },
  proofFor: async (items, label, handled, expected) => {
    signed.push({items, label, same: JSON.stringify(items) === JSON.stringify(expected)});
    return {proof: {signed: label}};
  },
  sendJson: async (path, body) => {
    sent.push([path, body]);
    return {ok: true, data: {}, text: ""};
  },
  toast: (title, lines, good) => toasts.push([title, good]), fail: (result) => [result.text],
});
for (const file of ["page-leafpager.js", "page-notes.js"]) {
  vm.runInContext(fs.readFileSync(`${dir}/${file}`, "utf8"), context);
}
const settled = () => new Promise((resolve) => setImmediate(() => setImmediate(() => setImmediate(resolve))));
const texts = (selector) => main.querySelectorAll(selector).map((node) => node.textContent);

(async () => {
  main.append(context.notesPanel());
  await settled();
  const out = {notes: texts("[data-open-note]"), targets: texts("[data-target]"), noTarget: texts("[data-no-target]"), held: texts("[data-held]"), looked: texts("[data-looked]")};
  const search = main.querySelectorAll("input").find((node) => node.attrs.type === "search");
  search.value = filter;
  search.fire("input", {});
  out.filtered = texts("[data-open-note]");
  main.querySelectorAll("[data-open-note]").find((node) => node.attrs["data-open-note"] === note).click();
  await settled();
  out.versions = texts("[data-version]");
  out.problem = main.querySelectorAll("p").filter((node) => node.attrs.role === "alert").map((node) => node.textContent);
  out.changes = main.querySelectorAll("[data-kind]").map((node) => [node.attrs["data-kind"], node.textContent]);
  out.ways = main.querySelectorAll("[data-note-back]").map((node) => node.attrs["data-note-back"]);
  main.querySelector("[data-note-back]").click();
  await settled();
  main.querySelectorAll("[data-memory-back]").at(-1).click();
  await settled();
  main.querySelectorAll("input").forEach((node) => Object.assign(node, {value: node.attrs.value}));
  main.querySelector("textarea").value = " /disk/notes \n\nsftp:ada@backup.example:/srv/notes\n";
  main.querySelectorAll("input").find((node) => node.attrs.name === "hours").value = "6";
  main.querySelector("form").fire("submit", {});
  await settled();
  console.log(JSON.stringify({...out, read, signed, sent, toasts}));
})();
