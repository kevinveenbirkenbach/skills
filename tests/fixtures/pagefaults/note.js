const {load, page, clock, settle, real, Element, Node} = require("./dom.js");

const doc = page();
const time = clock();
const heard = new Map();
const COVER = "••••";
const KEY = process.argv[2];
const given = {document: doc, Element, Node};
const {h, icon, named, iconBtn} = load(["page-dom.js"], {...given}, ["h", "icon", "named", "iconBtn"]);
const plain = {id: "b".repeat(16), provider: "Anthropic", email: "two@example.org", reset: {day: 1, time: "09:00"}, resubscribe: "", autorenew: true, limit: null, note: "team seat"};
const covered = {...plain, id: "a".repeat(16), email: "one@example.org", note: `laptop: ${COVER}`};
const seen = {posts: [], toasts: []};
let signs = true;
const scope = {
  ...given, h, icon, named, iconBtn, MASK: COVER, AccountState: real("accountstate.js"), SignItems: {items: {accountNote: (id) => ({kind: "account-note", id})}}, fail: (result) => [result.text], toast: (title, lines) => seen.toasts.push([title, ...lines]),
  window: {setTimeout: time.setTimeout, clearTimeout: time.clearTimeout, addEventListener: (name, run) => heard.set(name, run)}, fetch: () => new Promise(() => null), signedProof: async (route, fields, label, handled, items) => {
    seen.posts.push([route, fields, items]);
    return signs ? {proof: "signed"} : null;
  },
  sendJson: async (route, body) => {
    seen.posts.push([route, body]);
    return route === "/api/accounts/note" ? {ok: true, data: {id: body.id, note: `laptop: ${KEY}`}} : {ok: true, data: {...body.account, id: body.id, note: body.account.note.replace(KEY, COVER)}};
  },
};
const {accountsView, noteCell, accountNoteBoot, editCell} = load(["page-accounts.js", "page-account-cells.js", "page-account-note.js"], scope, ["accountsView", "noteCell", "accountNoteBoot", "editCell"]);
accountsView.data = {accounts: [covered, plain]};
accountNoteBoot();
const tile = h("div", {});
doc.body.append(tile);
const draw = () => tile.replaceChildren(...accountsView.data.accounts.map((account) => h("tr", {}, noteCell(account))));
const button = () => tile.querySelector("button");
const shown = () => tile.textContent.includes(KEY);
const press = async () => {
  button().focus();
  button().click();
  await settle();
  return {shown: shown(), name: button().getAttribute("aria-label"), focus: doc.activeElement === button(), editing: tile.querySelectorAll("input").length};
};

/**
 * @param {Function} leave what covers the note again.
 * @returns {Promise<boolean[]>} whether the key was on the page before it and after it.
 */
const around = async (leave) => {
  await press();
  const before = shown();
  await leave();
  return [before, shown()];
};

const typed = async (words) => {
  draw();
  const cell = tile.querySelectorAll("td")[1];
  editCell(cell, accountsView.data.accounts[1], "note");
  const field = cell.querySelector("input");
  const attributes = [field.hasAttribute("data-history"), Boolean(field.getAttribute("data-no-history"))];
  field.value = words;
  field.fire("keydown", {key: "Enter"});
  await settle();
  return attributes;
};

(async () => {
  draw();
  const out = {start: {text: tile.textContent, html: tile.outerHTML.includes(KEY), buttons: tile.querySelectorAll("button").length}};
  out.pressed = await press();
  out.posts = seen.posts.splice(0);
  out.again = await press();
  out.timer = await around(() => time.run(30000));
  out.early = await around(() => time.run(29000));
  time.run(1000);
  out.pagehide = await around(() => heard.get("pagehide")());
  out.hash = await around(() => heard.get("hashchange")());
  out.hidden = await around(() => {
    doc.hidden = true;
    doc.fire("visibilitychange");
    doc.hidden = false;
  });
  out.edited = await around(() => {
    editCell(tile.querySelector("td"), covered, "note");
    out.field = tile.querySelector("input").value;
  });
  accountsView.held.clear();
  draw();
  signs = false;
  out.unsigned = await press();
  out.input = await typed(`laptop: ${KEY}`);
  out.hint = seen.toasts.splice(0);
  out.saved = seen.posts.pop()[1].account.note === `laptop: ${KEY}`;
  await typed("team seat");
  out.quiet = seen.toasts;
  console.log(JSON.stringify(out));
})();
