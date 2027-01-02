const fs = require("fs");
const vm = require("vm");
const [folder, casesText] = process.argv.slice(1);
const ImageDiff = require(`${folder}/imagediff.js`);
const {files, sides} = JSON.parse(casesText);
const source = {kind: "review", id: "0123456789abcdef", digest: "d1"};
const asked = [];
let answers = [];
const fetch = async (path) => {
  asked.push(path);
  const answer = answers.shift();
  if (answer === "down") {
    throw new TypeError("no network");
  }
  return {ok: answer.status === 200, status: answer.status, json: async () => answer.body};
};
const page = vm.createContext({ImageDiff, fetch});
for (const file of ["page-images.js", "page-pictures.js"]) {
  vm.runInContext(fs.readFileSync(`${folder}/${file}`, "utf8"), page);
}
const views = new Map();
const kept = (key) => {
  const event = {key, stopped: false, stopPropagation() { this.stopped = true; }};
  page.imageKeys(event);
  return event.stopped;
};
const focused = [];
const article = (view, thumb) => ({querySelector: (selector) => ({'details[open] .image-view[aria-pressed="true"]': view, ".picture-thumb": thumb})[selector] || null});
const view = {focus: () => focused.push("view")};
(async () => {
  const found = {
    asks: Object.fromEntries(Object.entries(files).map(([name, file]) => [name, ImageDiff.asks(file)])),
    signed: Object.fromEntries(Object.entries(files).map(([name, file]) => [name, ImageDiff.signedSide(file)])),
    drawn: Object.fromEntries(Object.entries(sides).map(([name, both]) => [name, ImageDiff.drawn(source, files[name], both)])),
    comparable: Object.fromEntries(Object.entries(sides).map(([name, both]) => [name, ImageDiff.comparable(ImageDiff.drawn(source, files[name], both))])),
    views: [ImageDiff.changed(views, "a", {}), ImageDiff.changed(views, "a", {view: "swipe"}), ImageDiff.changed(views, "a", {at: 70}), ImageDiff.changed(views, "b", {})],
    still: [[6, 4], [100000, 50], [0, 0]].map((size) => ImageDiff.stillSize(...size)),
    keys: ["Tab", "Enter", " ", "d", "a", "Escape", "ArrowRight"].map(kept),
    focus: [page.frontPicture(article(view, null)), page.frontPicture(article(null, null)), page.frontPicture(article(view, {click: () => focused.push("large")})), focused],
  };
  answers = [{status: 200, body: {images: {"a.png": {}}}}, {status: 200, body: {images: {"b.png": {}}}}];
  found.once = [await page.imageList(source), await page.imageList(source), await page.imageList({...source, digest: "d2"}), asked.splice(0)];
  answers = ["down", {status: 500}, {status: 200, body: {images: {"c.png": {}}}}];
  const other = {...source, id: "1123456789abcdef"};
  found.failed = [await page.imageList(other), await page.imageList(other), await page.imageList(other), asked.splice(0).length];
  answers = [{status: 404}];
  const gone = {...source, kind: "ask"};
  found.gone = [await page.imageList(gone), await page.imageList(gone), asked.splice(0)];
  process.stdout.write(JSON.stringify(found));
})();
