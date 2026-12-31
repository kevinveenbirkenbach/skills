async ({ref}, {all, card, pick, text, until}) => {
  const row = () => document.querySelector(`#main .inbox-list > li[data-ref="${ref}"]`);
  const run = () => row() && all("button", row()).find((button) => name(button) === "Run");
  if (!(await until(run, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  run().click();
  await until(() => !run(), 15000);
  location.hash = "#tasks/match";
  await until(async () => (await (await fetch("/api/match", {cache: "no-store"})).json()).cards.some((one) => one.id === ref && one.refused), 15000);
  await until(() => document.querySelector(`#main .match-deck-dot[data-card="${ref}"]:not([data-blocked])`), 15000);
  await pick(ref);
  const why = await until(() => card() && card().dataset.card === ref && card().querySelector(".match-refused"), 30000);
  return {why: why ? text(why) : text(document.getElementById("main")).slice(0, 300)};
}
