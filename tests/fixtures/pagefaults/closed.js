const {load, page, settle} = require("./dom.js");

const doc = page();
const names = ["matchclock.js", "matchbind.js", "page-match-feed.js", "page-load.js"];
let listed = ["old"];
const holds = [];
const reads = [];
const matchView = {cards: null, backlog: [], loading: false, epoch: 0, fetched: 0, timer: 0, turn: 0, drafts: new Map(), decisions: new Map(), judged: new Map(), history: [], undone: null, order: []};
let count = 1;
const given = {
  document: doc, matchView, window: {setTimeout: () => 0, clearTimeout: () => null, addEventListener: () => null, getSelection: () => ""}, ui: {busy: true}, matchShown: () => true,
  prJoined: (card) => card, ProgressStamp: {kept: (cards) => cards, next: () => null},
  drawMatch: () => null, matchCycle: () => null,
  fetch: (url) => {
    if (url === "/api/match/closed") {
      return Promise.resolve({ok: true, json: async () => ({closed: count})});
    }
    const answer = {ok: true, status: 200, headers: {get: () => ""}, json: async () => ({cards: reads[holds.length - 1], bindings: []})};
    reads.push(listed.map((id) => ({id, kind: "decision", hash: id})));
    return new Promise((resolve) => {
      holds.push(() => resolve(answer));
    });
  },
};
const {watchClosed, fetchMatch} = load(names, given, ["watchClosed", "fetchMatch"]);
(async () => {
  await watchClosed();
  fetchMatch();
  await settle();
  listed = [];
  count = 2;
  await watchClosed();
  holds[0]();
  await settle();
  const late = (matchView.cards || []).map((card) => card.id);
  (holds[1] || (() => null))();
  await settle();
  console.log(JSON.stringify({late, reads: reads.length, cards: matchView.cards.map((card) => card.id)}));
})();
