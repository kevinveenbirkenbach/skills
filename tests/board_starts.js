const {readFileSync} = require("node:fs");
const {compileFunction} = require("node:vm");
const folder = process.argv[2];
const {answers, screen, now} = JSON.parse(readFileSync(0, "utf8"));
const words = (part) => (Array.isArray(part) ? part.flatMap(words) : part && typeof part === "object" ? words(part.parts) : part === null || part === undefined ? [] : [String(part)]);
const cloudBoard = {data: answers[0], at: 0};
const drawn = [];
const around = {
  cloudBoard, CLOUD_POLL: 60, BoardRules: require(`${folder}/boardrules.js`), BoardSources: require(`${folder}/boardsources.js`), state: {tasks: []}, ui: {screen}, nowSeconds: () => now,
  h: (tag, attrs, ...parts) => ({tag, attrs, parts}), cloudNote: (sign, text, tone) => ({sign, tone, parts: [text]}), boardHost: () => ({redraw: () => drawn.push(page.boardRemote().map((row) => row.task))}),
  fetchCloudAgents: async () => {
    cloudBoard.at = now;
    cloudBoard.data = answers.shift();
  },
};
const page = compileFunction(`${readFileSync(`${folder}/page-openproject.js`, "utf8")}\nreturn {boardRemote, boardStarts};`, Object.keys(around))(...Object.values(around));

async function polled() {
  while (answers.length) {
    cloudBoard.at = 0;
    page.boardRemote();
    await new Promise(setImmediate);
  }
  process.stdout.write(JSON.stringify({drawn, notes: words(page.boardStarts())}));
}

polled();
