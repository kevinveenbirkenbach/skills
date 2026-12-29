(async (args, {all, card, key, pick, releasing, screenShown, sleep, text, until}) => {
  const order = () => all("#main .match-deck-dot").sort((one, other) => one.dataset.turn - other.dataset.turn).map((dot) => dot.dataset.card);
  const polls = () => performance.getEntriesByType("resource").filter((entry) => new URL(entry.name).pathname === "/api/match").length;
  const sheet = () => document.querySelector("#sheet:not([hidden]) .match-feedback");
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const found = {orders: [order()]};
  const started = Date.now();
  for (let round = 0; round < args.polls; round += 1) {
    const seen = polls();
    await until(() => polls() > seen, 20000);
    await sleep(300);
    found.orders.push(order());
  }
  await sleep(Math.max(0, args.watched - (Date.now() - started)));
  found.orders.push(order());
  found.polled = polls();
  await pick(args.card);
  const stamp = card().querySelector(".match-stamp");
  const reject = document.querySelector("#main .match-reject");
  found.stamp = [stamp.dataset.stamp, text(stamp)];
  found.reject = [reject.disabled, reject.dataset.tip || reject.title];
  key("a");
  const field = await until(sheet, 4000);
  found.sheet = Boolean(field);
  if (!field) {
    return found;
  }
  found.tabs = all("#sheet .reject-tab").map(text);
  found.named = [text(document.querySelector("#sheet .sheet-head h2")), text(document.querySelector("#sheet .match-feedback-reject"))];
  found.note = text(document.querySelector("#sheet .reject-note"));
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  if (!args.decline) {
    return found;
  }
  field.value = args.feedback;
  field.dispatchEvent(new Event("input", {bubbles: true}));
  document.querySelector("#sheet .match-feedback-reject").click();
  await until(() => !sheet(), 4000);
  document.querySelector("#page-tools .match-open-overview").click();
  await until(releasing, 4000);
  await sleep(400);
  const row = document.querySelector(`#main .match-decision[data-card="${args.card}"]`);
  found.row = row ? [row.dataset.verdict, row.dataset.bad, text(row.querySelector(".match-verdict-text")), text(row.querySelector(".match-decision-feedback"))] : null;
  found.releaseWide = document.documentElement.scrollWidth > innerWidth + 1;
  if (args.release) {
    document.querySelector("#main .match-release").click();
    found.gone = Boolean(await until(() => !order().includes(args.card) && !releasing(), 15000));
  }
  return found;
});
