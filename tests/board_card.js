const {readFileSync} = require("node:fs");
const {compileFunction} = require("node:vm");
const folder = process.argv[2];
const {data, tasks, column, pulls} = JSON.parse(readFileSync(0, "utf8"));
const BoardRules = require(`${folder}/boardrules.js`);
const words = (part) => (Array.isArray(part) ? part.flatMap(words) : part && typeof part === "object" ? words(part.parts) : part === null || part === undefined ? [] : [String(part)]);
const h = (tag, attrs, ...parts) => ({tag, attrs, parts});
const around = {
  BoardRules, h, Kanban: require(`${folder}/kanban.js`), CloudBoard: require(`${folder}/cloudboard.js`), SourceEdit: require(`${folder}/sourceedit.js`), STORE: {}, stored: () => null, keep: () => null, state: {now: 0, tasks, beats: {}},
  KANBAN_STATES: ["operator", "queued", "ended", "running", "blocked", "stale"].map((key) => ({key})), kanban: {models: {}, helpers: {}, github: pulls.map(require(`${folder}/github.js`).rowOf), known: {operator: new Set(), external: new Set(), agents: new Set()}},
  agentKey: (name) => name, icon: () => null, named: () => ({}), revealed: (text) => String(text), revealedLines: (text) => text, pill: (text) => text, meta: (pairs) => pairs.map(([label, value]) => `${label}: ${value}`), stateTint: (node) => node,
};
const page = compileFunction(`${readFileSync(`${folder}/page-boardcard.js`, "utf8")}\nreturn {remoteBoardCard, taskLinks};`, Object.keys(around))(...Object.values(around));
const cards = BoardRules.remoteCards(data, tasks).map((row) => words(page.remoteBoardCard(row, "regular", column)));
process.stdout.write(JSON.stringify({cards, links: tasks.map((row) => words(page.taskLinks(row)))}));
