const {readFileSync} = require("node:fs");
const {compileFunction} = require("node:vm");
const folder = process.argv[2];
const {view, column, typed, answers} = JSON.parse(readFileSync(0, "utf8"));
const read = (name) => readFileSync(`${folder}/${name}`, "utf8");
const seen = {signed: [], sent: [], toasts: [], drawn: 0};
const around = {
  BoardRules: require(`${folder}/boardrules.js`), SignItems: require(`${folder}/signitems.js`), STORE: {boardFold: "fold"}, KANBAN_WIP_MS: 1000, KANBAN_COLUMN_ICONS: {},
  kanban: {focus: null}, stored: () => null, keep: () => null, boardHost: () => ({redraw: () => (seen.drawn += 1)}), getJson: () => new Promise(() => null), fail: (result) => [result.text],
  toast: (title, lines, good) => seen.toasts.push([title, lines, good]),
  signedProof: (path, fields, label, handled, expected) => {
    seen.signed.push({path, fields, label, expected});
    return Promise.resolve(answers.signed ? {proof: "PROOF"} : null);
  },
  sendJson: (path, body) => {
    seen.sent.push({path, body});
    return Promise.resolve(answers.taken ? {ok: true, data: {}} : {ok: false, text: "refused"});
  },
};
const page = compileFunction(`${read("page-principals.js")}\n${read("page-boardsteer.js")}\nreturn {boardSteer, editLimit, sendLimit};`, Object.keys(around))(...Object.values(around));

(async () => {
  page.boardSteer.view = view;
  page.editLimit(column.id, "");
  page.boardSteer.edit.text = typed;
  await page.sendLimit(column);
  process.stdout.write(JSON.stringify({...seen, open: page.boardSteer.edit !== null, asked: page.boardSteer.at > 0}));
})();
