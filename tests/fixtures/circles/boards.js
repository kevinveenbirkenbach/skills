const [dir, asked] = process.argv.slice(1);
const CircleBoards = require(`${dir}/circleboards.js`);
const OpenProjectInbox = require(`${dir}/openproject.js`);
const BoardSources = require(`${dir}/boardsources.js`);
const SourceEdit = require(`${dir}/sourceedit.js`);
const {calls, view} = JSON.parse(asked);
const out = {calls: calls.map(([name, ...args]) => CircleBoards[name](...args))};
if (view) {
  const {rows, versions} = OpenProjectInbox.rowsOf(view, {}, view.t);
  const further = view.further.map(({name, discovered}) => ({name, ...discovered}));
  out.rows = [...rows, ...versions].map((row) => [row.task, row.title, row.instance || "", SourceEdit.sourceOf(row), BoardSources.boardsOf(row)]);
  out.choices = BoardSources.choices(rows, {...view.discovered, further}).filter((one) => one.id.startsWith("op:")).map((one) => one.label);
}
console.log(JSON.stringify(out));
