const {readFileSync} = require("node:fs");
const folder = process.argv[2];
const rules = require(`${folder}/boardrules.js`);
const inbox = require(`${folder}/openproject.js`);
const sources = require(`${folder}/boardsources.js`);
const {dropPlan} = require(`${folder}/sourceedit.js`);
const {matches, parse} = require(`${folder}/taskquery.js`);

const sets = (known) => Object.fromEntries(Object.entries(known).map(([kind, names]) => [kind, new Set(names)]));
const CALLS = {
  ...rules,
  dropped: (row, column, view, overrides) => dropPlan(row, column, {columns: inbox.standing(view.statuses, overrides), statuses: view.statuses, words: {}, now: 0, undo: 0}),
  filtered: (rows, text) => rows.filter((row) => matches(parse(text), row, {})),
  foldedColumns: (columns, kept, narrow) => [...rules.foldedColumns(columns, kept, narrow)],
  merged: (groups, view, out) => sources.merge(groups, {view, out: new Set(out), members: false}),
  openproject: (view, overrides, now) => inbox.rowsOf(view, overrides, now),
  overriding: inbox.overriding,
  seated: (tasks, sessions, keys) => rules.seated(tasks, sessions, (name) => keys[name]),
  workerOf: (row, known) => rules.workerOf(row, sets(known)),
};
const asked = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(asked.map(({call, args}) => CALLS[call](...args))));
