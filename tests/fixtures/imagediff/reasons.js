const fs = require("fs");
const vm = require("vm");
const folder = process.argv[1];
const ImageDiff = require(`${folder}/imagediff.js`);
const files = {
  picture: [{path: "logo.png", status: "B", note: ""}, ""],
  font: [{path: "logo.woff2", status: "B", note: ""}, "binary"],
  drawing: [{path: "logo.svg", status: "M", note: ""}, ""],
};
const cards = {
  empty: ["review", async () => ({ok: false, status: 404})],
  unasked: ["decision", null],
  failed: ["review", async () => ({ok: false, status: 503})],
  offline: ["review", async () => { throw new TypeError("no network"); }],
};
const settled = () => new Promise((resolve) => setImmediate(() => setImmediate(resolve)));
const reasons = async (kind, fetch, [file, closed]) => {
  const page = vm.createContext({
    ImageDiff, h, fetch, revealed: (text) => text, filesSource: () => ({kind, id: "0123456789abcdef", digest: ""}),
    IntersectionObserver: class {
      constructor(run) { this.run = run; }
      observe() { this.run([{isIntersecting: true}]); }
      disconnect() {}
    },
  });
  vm.runInContext(fs.readFileSync(`${folder}/page-images.js`, "utf8"), page);
  const block = page.imageBlock({}, file, closed);
  await settled();
  return block.querySelectorAll(".image-reason").map((node) => node.textContent);
};
(async () => {
  const found = {};
  for (const [name, [kind, fetch]] of Object.entries(cards)) {
    found[name] = {};
    for (const [file, given] of Object.entries(files)) {
      found[name][file] = await reasons(kind, fetch, given);
    }
  }
  process.stdout.write(JSON.stringify(found));
})();
