const {load, page, clock, settle, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const asked = [];
let works = false;
const card = {id: "review:one", ref: "review:one", kind: "commit", title: "one", hash: "h1", created_ts: 100, blocked: "", stale: false, files: [{path: "a.py", status: "M"}]};
const given = {
  document: doc, Element, Node, STORE: {}, stored: (key, fallback) => fallback, Date: class extends Date {
    static now() {
      return time.now();
    }
  },
  keepDrafts: (root, swap) => swap(), keepTyping: (root, swap) => swap(),
  window: {getSelection: () => null, setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, addEventListener: () => null, setInterval: () => 0},
  settings: {match: {refresh: 5}}, state: {now: 1, jobs: [], inbox: [], tasks: [], claims: []}, prJoined: (one) => one, ProgressStamp: {kept: (cards) => cards, next: () => null},
  fetch: async (url) => {
    asked.push(url.split("?")[0]);
    if (url === "/api/match") {
      return {ok: true, status: 200, headers: {get: () => ""}, json: async () => ({cards: [card], bindings: []})};
    }
    return works ? {ok: true, status: 200, json: async () => ({hash: card.hash, files: card.files, pr_diffs: []})} : {ok: false, status: 502};
  },
};
const names = ["matchclock.js", "needsyou.js", "releasestates.js", "matchhold.js", "page-dom.js", "page-keep.js", "page-match-feed.js", "page-match.js"];
const {fetchMatch, matchView} = load(names, given, ["fetchMatch", "matchView"]);
(async () => {
  const stack = doc.createElement("div");
  doc.body.append(stack);
  const part = () => doc.createElement("span");
  matchView.dom = {stack, count: part(), tally: part(), peeks: part(), decisions: part(), answer: part(), places: part(), reach: part(), eye: {paint: () => null}, hidden: part()};
  const words = [];
  const swap = stack.replaceChildren.bind(stack);
  stack.replaceChildren = (...nodes) => {
    swap(...nodes);
    words.push(stack.textContent.includes("did not load") ? "failed" : stack.textContent.includes("Loading") ? "loading" : "shown");
  };
  for (let read = 0; read < 3; read += 1) {
    await fetchMatch();
    await settle();
  }
  const diffs = asked.filter((url) => url === "/api/match/diff").length;
  const failing = words.splice(0);
  works = true;
  await fetchMatch();
  await settle();
  console.log(JSON.stringify({diffs, failing, loaded: matchView.cards.map((one) => Boolean(one.unshipped)), told: stack.textContent.includes("did not load")}));
})();
