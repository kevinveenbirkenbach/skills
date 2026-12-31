const vm = require("vm");

const TASK = "operator/commit-x";
const sandbox = {
  RELEASE: "release",
  matchView: {order: [], decisions: new Map(), history: []},
  refusedIds: new Map(),
  diffView: {opened: new Set()},
  Answers: {pair: (card) => card.pair || null},
  ScriptPick: {entryOf: () => ({})},
  expiredWords: () => "expired",
  acceptGate: () => ({disabled: false}),
  unseenWhy: () => "",
  handOwners: () => [],
  drawMatch: () => null,
  calledNow: (name) => name,
  FEEDBACK_LIMIT: 2000,
  MATCH_KINDS: {commit: ["Commit"], decision: ["Decision"]},
  state: {reasons: []},
  feedbackOf: () => "",
  titles: [],
  toasts: [],
};
sandbox.rejectSheet = (card, how) => sandbox.titles.push(how.title);
sandbox.toast = (title) => sandbox.toasts.push(title);
vm.runInNewContext(process.argv[2], sandbox);

const card = (extra) => ({id: "review:r", ref: TASK, kind: "commit", entry: "operator", title: "feat: x", hash: "h", sha256: "c".repeat(64), agent: "Skills", to: "Skills", blocked: "Approval expired", blocked_kind: "approval_expired", declinable: true, ...extra});
const heard = (run) => {
  sandbox.titles = [];
  sandbox.toasts = [];
  run();
  return {titles: sandbox.titles, toasts: sandbox.toasts};
};
const lapsed = card({});
const reject = (feedback) => ({verdict: "reject", feedback, label: ""});
const opened = heard(() => sandbox.rejectCard(lapsed));
const choice = card({kind: "decision", pair: {yes: "Yes", no: "No"}});
const chosen = heard(() => sandbox.rejectCard(choice));
const stuck = card({blocked: "It runs", blocked_kind: "running", declinable: false});
const refused = heard(() => sandbox.rejectCard(stuck));

console.log(JSON.stringify({
  sheet: {...opened, decided: sandbox.matchView.decisions.has(lapsed.id)},
  entries: [sandbox.matchEntry(lapsed, reject("rebase first")), sandbox.matchEntry(lapsed, reject(""))],
  word: sandbox.verdictOf(lapsed, "reject")[0],
  unreleasable: sandbox.unreleasable(lapsed, reject("")),
  rest: sandbox.releasePlan([[lapsed, reject("")]]).rest.map(([one]) => one.ref),
  choice: {titles: chosen.titles, verb: sandbox.matchEntry(choice, reject("")).verb},
  running: {...refused, word: sandbox.verdictOf(stuck, "reject")[0]},
}));
