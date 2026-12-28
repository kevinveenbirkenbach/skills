const {readFileSync} = require("node:fs");
const {compileFunction} = require("node:vm");
const folder = process.argv[2];
const {view, press} = JSON.parse(readFileSync(0, "utf8"));
const read = (name) => readFileSync(`${folder}/${name}`, "utf8");
const seen = {signed: [], sent: [], toasts: []};
const h = (tag, attrs, ...children) => ({tag, attrs, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined)});
const wordsOf = (node) => (typeof node === "string" ? node : node.children.map(wordsOf).join(""));
const all = (node, tag) => (typeof node === "string" ? [] : [...(node.tag === tag ? [node] : []), ...node.children.flatMap((child) => all(child, tag))]);
const around = {
  h, BoardRules: require(`${folder}/boardrules.js`), SignItems: require(`${folder}/signitems.js`), STORE: {boardFold: "fold"}, KANBAN_WIP_MS: 1e9, KANBAN_COLUMN_ICONS: {}, kanban: {focus: null}, stored: () => null, keep: () => null,
  boardHost: () => ({redraw: () => null}), getJson: () => new Promise(() => null), fail: (result) => [result.text], toast: (title) => seen.toasts.push(title), revealed: String, icon: () => "", named: (label, hint) => ({"aria-label": label, "data-tip": hint}), when: () => "",
  signedProof: (path, fields, label, handled, expected) => {
    seen.signed.push({path, fields, label, expected});
    return Promise.resolve({proof: "PROOF"});
  },
  sendJson: (path, body) => {
    seen.sent.push({path, body});
    return Promise.resolve({ok: true, data: {}});
  },
};
const page = compileFunction(`${read("page-principals.js")}\n${read("page-boardsteer.js")}\n${read("page-boardhistory.js")}\nreturn {boardSteer, boardHistory};`, Object.keys(around))(...Object.values(around));

(async () => {
  page.boardSteer.view = view;
  page.boardSteer.at = Date.now();
  const drawn = page.boardHistory();
  const rows = drawn === null ? [] : all(drawn, "li").map((row) => ({id: row.attrs["data-change"], words: wordsOf(row.children[0]), by: wordsOf(row.children[1]), buttons: all(row, "button").length}));
  if (press !== "") {
    const button = all(drawn, "button").find((one) => one.attrs.id === `board-back-${press}`);
    await Promise.all([button.attrs.on.click(), button.attrs.on.click()]);
  }
  process.stdout.write(JSON.stringify({...seen, rows}));
})();
