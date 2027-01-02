const fs = require("fs");
const vm = require("vm");
const [dir, asked] = process.argv.slice(1);
const {view, press, type, then, refused} = JSON.parse(asked);
const Circles = require(`${dir}/circles.js`);
const SignItems = require(`${dir}/signitems.js`);
const main = new El("main", {id: "main"});
main.connected = true;
const signed = [];
const sent = [];
const context = vm.createContext({
  Circles, SignItems, Nav: require(`${dir}/nav.js`), h, icon, Object, String, Array, Promise, Boolean, document: Object.assign(doc, {getElementById: (id) => (id === "emoji-bases" ? {textContent: "[]"} : null)}),
  pill: (text, tone) => h("span", {class: "pill", "data-tone": tone}, text), when: (at) => h("time", {}, `t${at}`),
  window: {setTimeout: (run) => run(), innerHeight: 1080, requestAnimationFrame: () => 1}, getJson: async () => ({ok: true, data: view, text: ""}),
  proofFor: async (items, label, handled, expected) => {
    signed.push({argvs: items.map((item) => item.argv), label, same: JSON.stringify(items) === JSON.stringify(expected)});
    return {proof: {signed: label}};
  },
  sendJson: async (path, body) => {
    sent.push([path, body.items.length]);
    return {ok: !refused, data: {}, text: ""};
  },
  toast: () => null, fail: (result) => [result.text],
  circleOrderBlock: () => h("section", {"aria-label": "Order of the circles"}),
  channelSections: () => [],
  fetchChannels: async () => undefined,
  personTaskCard: () => null,
  instancesCard: () => null,
  taskBoardsCard: () => h("section", {"aria-label": "Tasks in OpenProject"}),
});
for (const file of ["page-reveal.js", "page-leafpager.js", "page-notes.js", "page-circles.js"]) {
  vm.runInContext(fs.readFileSync(`${dir}/${file}`, "utf8"), context);
}
const settled = () => new Promise((resolve) => setImmediate(() => setImmediate(() => setImmediate(resolve))));
const having = (attr, value) => main.querySelectorAll(`[${attr}]`).filter((node) => value === undefined || node.attrs[attr] === value);
const texts = (attr) => having(attr).map((node) => node.textContent);

(async () => {
  main.append(context.circlesPanel());
  await settled();
  const out = {};
  for (const attr of ["data-circle", "data-task", "data-script", "data-climb", "data-leaks", "data-released", "data-no-climb", "data-handing", "data-leaving"]) {
    out[attr] = texts(attr);
  }
  out.locked = having("data-tick").map((node) => "disabled" in node.attrs);
  for (const [attr, value] of press) {
    if (attr === "next") {
      Object.assign(view, then);
      context.fetchCircles();
      await settled();
      continue;
    }
    const node = having(attr, value)[0];
    if (type && node.tag === "form") {
      node.querySelectorAll("input").forEach((input) => Object.assign(input, {value: type}));
    }
    if (attr === "data-tick") {
      node.checked = true;
      node.fire("change", {});
    } else if (node.tag === "form") {
      node.fire("submit", {});
    } else {
      node.click();
    }
    await settled();
  }
  console.log(JSON.stringify({...out, signed, sent}));
})();
