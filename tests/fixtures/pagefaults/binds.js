const {load, page, settle} = require("./dom.js");

const row = (name) => ({agent: `${name} 2.0`, fingerprint: `${name} ${name}`});
let waiting = [row("Main"), row("Stage"), row("Tools")];
const holds = [];
const answer = async () => {
  holds.shift()();
  await settle();
};
const seen = {signed: [], toasts: [], drawn: null};
const matchView = {cards: null, backlog: [], loading: false, epoch: 0, fetched: 0, timer: 0, turn: 0, drafts: new Map(), decisions: new Map(), judged: new Map(), history: [], undone: null, order: [], sig: ""};
const given = {
  document: page(), matchView, window: {setTimeout: () => 0, clearTimeout: () => null, addEventListener: () => null}, matchShown: () => true, matchCycle: () => null,
  prJoined: (card) => card, ProgressStamp: {kept: (cards) => cards, next: () => null}, toast: (title) => seen.toasts.push(title),
  drawMatch: (force) => {
    const sig = JSON.stringify(matchView.cards.map((card) => [card.id, card.hash]));
    if (force || sig !== matchView.sig) {
      matchView.sig = sig;
      [seen.drawn] = matchView.cards;
    }
  },
  sendJson: async (url, body) => {
    waiting = waiting.filter((one) => one.fingerprint !== body.fingerprint);
    return {ok: true, data: {}};
  },
  principalSigned: async (sign, route, fields) => {
    seen.signed.push(fields.bindings.map((one) => one.agent));
    return true;
  },
  fetch: () => {
    const bindings = waiting;
    return new Promise((resolve) => {
      holds.push(() => resolve({ok: true, status: 200, headers: {get: () => ""}, json: async () => ({cards: [], bindings})}));
    });
  },
};
const {boundHere, fetchMatch} = load(["matchbind.js", "page-match-feed.js"], given, ["boundHere", "fetchMatch"]);
(async () => {
  fetchMatch();
  await answer();
  if (process.argv[2] === "refreshing") {
    fetchMatch();
  }
  boundHere(seen.drawn, "reject");
  await settle();
  if (process.argv[2] === "refreshing") {
    await answer();
  }
  const {agent} = seen.drawn;
  boundHere(seen.drawn, "accept");
  await settle();
  console.log(JSON.stringify({next: agent, signed: seen.signed, toasts: seen.toasts}));
})();
