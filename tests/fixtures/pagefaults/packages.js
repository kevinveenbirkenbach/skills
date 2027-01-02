const {load, page, clock, settle, real, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const given = {document: doc, Element, Node};
const {h, icon, asWritten} = load(["page-dom.js"], {...given}, ["h", "icon", "asWritten"]);
const answers = {list: {at: null, packages: [], refused: [], stopped: false, free: 0, error: ""}, reads: 0, works: false};
const scope = {
  ...given, h, icon, asWritten, Packages: real("packages.js"), leafPages: {}, nowSeconds: () => time.now() / 1000, pill: (words) => h("span", {}, words), when: (at) => h("time", {}, String(at)),
  emptyState: (title, words) => h("p", {}, title, words), sectionPages: (name, parts) => h("div", {}, parts), fail: (found) => [found.text], getJson: async () => ({ok: true, data: answers.list}),
  pagedInto: (name, list, rows) => {
    list.replaceChildren(...rows);
    return null;
  },
  sendJson: async () => {
    answers.reads += 1;
    return answers.works ? {ok: true, data: {files: [], patch: "", handover: "All is done", questions: [], more: []}} : {ok: false, text: "The host did not answer"};
  },
};
const {packagesPage, fetchPackages, openPackage, drawPackages} = load(["page-packages.js"], scope, ["packagesPage", "fetchPackages", "openPackage", "drawPackages"]);
const box = h("div", {});
doc.body.append(box);
packagesPage.dom = box;
const row = {topic: "one", fingerprint: "f1", version: 1, state: "ready", finished: true, at: 1, owner: "Skills", repository: "", reason: "", held: [], lifted: false, stands: "", kept: true, private: false, tests: null, pull: null, commit: "", branch: "", checks: {}, e2e: "", answers: [], settings: {}};

/**
 * @param {number|null} at when the host looked for packages.
 * @returns {Promise<Array>} [whether the page says that it has not looked, whether it was drawn anew].
 */
const look = async (at) => {
  const [before] = box.childNodes;
  answers.list = {...answers.list, at};
  await fetchPackages();
  return [box.textContent.includes("has not looked"), box.childNodes[0] !== before];
};

const read = async (act) => {
  act();
  await settle();
  return {reads: answers.reads, failed: box.textContent.includes("The host did not answer"), shown: box.textContent.includes("All is done")};
};

(async () => {
  const looks = [await look(null), await look(100), await look(200)];
  answers.list = {...answers.list, packages: [row]};
  await fetchPackages();
  const out = {looks, opened: await read(() => openPackage("one")), soon: await read(drawPackages)};
  time.run(11000);
  out.later = await read(drawPackages);
  answers.works = true;
  const again = box.querySelector("[data-again]");
  out.clicked = again ? await read(() => again.click()) : null;
  out.focus = doc.activeElement.hasAttribute("data-back");
  time.run(60000);
  out.rest = await read(drawPackages);
  console.log(JSON.stringify(out));
})();
