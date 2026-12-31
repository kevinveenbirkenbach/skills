async ({free, held}, {all, card, text, until}) => {
  const places = {
    operator: {hash: "tasks/operator", row: (ref) => document.querySelector(`#main .inbox-list > li[data-ref="${ref}"]`)},
    home: {hash: "home", row: (ref) => document.querySelector(`#main .home-inbox > li[data-wait="${ref}"]`)},
    stream: {hash: "stream", row: (ref) => document.querySelector(`#main li.entry[data-ref="${ref}"]`), open: wholeEntry},
    entry: {hash: "tasks/operator", row: (ref) => document.querySelector(`#main .inbox-list > li[data-ref="${ref}"]`), open: (row) => {
      row.querySelector(".headline").click();
      return document.querySelector("#sheet .sheet-box");
    }},
  };
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path).startsWith("/api/sign") || String(path) === "/api/inbox/approve") {
      signs.push(String(path));
    }
    return send(path, init);
  };
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "tasks/operator", w: 12, h: 8}]);
  const offered = (node) => all("button", node).filter((button) => name(button) === "Run");
  const inFront = (ref) => until(() => location.hash.startsWith("#tasks/match") && document.getElementById("sheet").hidden && card() && card().dataset.card === ref, 8000);
  const show = async (place, ref) => {
    location.hash = `#${place.hash}`;
    await screenShown(8000);
    const row = await until(() => place.row(ref), 8000);
    return row && place.open ? place.open(row) : row;
  };
  const found = {offers: {}, opens: {}};
  for (const [where, place] of Object.entries(places)) {
    found.offers[where] = {};
    for (const ref of [free, ...held]) {
      const node = await show(place, ref);
      if (!node) {
        return {error: `${where} shows no ${ref}: ${text(document.getElementById("main")).slice(0, 300)}`};
      }
      const buttons = offered(node);
      found.offers[where][ref] = buttons.map((button) => Object.hasOwn(button.dataset, "onCard"));
      if (!buttons.length) {
        return {error: `${where} offers nothing for ${ref}: ${text(node).slice(0, 300)}`};
      }
      if (ref !== free) {
        buttons[0].click();
        found.opens[`${where} ${ref}`] = Boolean(await inFront(ref));
      } else if (!document.getElementById("sheet").hidden) {
        document.querySelector("#sheet .sheet-head button").click();
        await until(() => document.getElementById("sheet").hidden, 4000);
      }
    }
  }
  const [first] = held;
  await show(places.operator, first);
  found.why = text(places.operator.row(first).querySelector(".code-where"));
  await cursorTo(first);
  await pressKey("a");
  found.key = await until(() => all("#toasts .toast").map(text).find((words) => words.startsWith("Approve on its card")), 4000);
  found.keyOpens = Boolean(await inFront(first));
  await show(places.operator, first);
  await selectRow(first);
  const grant = () => all("#grant-bar button").find((button) => /^Grant selection/.test(name(button)));
  (await until(grant, 4000)).click();
  found.aloneOpens = Boolean(await inFront(first));
  await show(places.operator, free);
  await selectRow(free);
  await until(() => grant() && name(grant()) === "Grant selection (2)", 4000);
  grant().click();
  const sheet = await until(() => document.querySelector("#sheet .bulk-carded"), 4000);
  const confirm = all("#sheet .actions button").find((button) => /^Grant \d/.test(text(button)));
  found.sheet = [sheet && text(sheet.querySelector("p")), confirm && text(confirm), all("#sheet ul.mini > li strong").map(text)];
  sheet.querySelector("button").click();
  found.sheetOpens = Boolean(await inFront(first));
  return {...found, signs, wide: document.documentElement.scrollWidth > innerWidth + 1};
}
